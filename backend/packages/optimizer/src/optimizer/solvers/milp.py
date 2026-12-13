"""Exact MILP solver backed by HiGHS (`highspy`)."""

from __future__ import annotations

import time
from typing import Any

import highspy

from optimizer.contracts import SolverId
from optimizer.domain import (
    Allocation,
    Schedule,
    SchedulingProblem,
    SolverConfig,
    SolverResult,
)
from optimizer.metrics import EPS, compute_metrics
from optimizer.solvers.base import finalize_solver_result
from optimizer.validator import POWER_TOL


def compute_milp_objective(problem: SchedulingProblem, schedule: Schedule) -> float:
    """Evaluate the exact linear MILP objective on any schedule for optimality comparison."""
    m = compute_metrics(problem, schedule)
    w = problem.weights
    total_w = (
        w.waiting_time + w.energy_cost + w.peak_grid_kw + w.renewable_utilization + w.fairness
    )
    norm_wait = m.avg_waiting_slots / max(1, problem.num_slots)
    max_tariff = max((s.tariff_per_kwh for s in problem.slots), default=0.0)
    cost_ref = max(m.total_energy_requested_kwh * max_tariff, EPS)
    norm_cost = (
        m.total_energy_cost / cost_ref
        if m.total_energy_requested_kwh > EPS and max_tariff > EPS
        else 0.0
    )
    max_grid_cap = max((s.grid_import_limit_kw for s in problem.slots), default=1.0)
    norm_peak = m.peak_grid_kw / max(max_grid_cap, EPS)
    ren_penalty = 1.0 - m.renewable_utilization

    return (
        w.waiting_time * norm_wait
        + w.energy_cost * norm_cost
        + w.peak_grid_kw * norm_peak
        + w.renewable_utilization * ren_penalty
    ) / total_w


class MilpHighsSolver:
    """Exact Mixed-Integer Linear Program solver using HiGHS."""

    @property
    def solver_id(self) -> SolverId:
        return SolverId.MILP_HIGHS

    def solve(
        self,
        problem: SchedulingProblem,
        config: SolverConfig | None = None,
    ) -> SolverResult:
        cfg = config or SolverConfig()
        t0 = time.perf_counter()

        if not problem.vehicles or not problem.stations:
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            return finalize_solver_result(
                solver_id=self.solver_id,
                problem=problem,
                raw_schedule=Schedule(),
                wall_time_ms=elapsed_ms,
                allow_repair=False,
                mip_gap=0.0,
                notes="Empty vehicles or stations",
            )

        h: Any = highspy.Highs()  # type: ignore[no-untyped-call]
        h.setOptionValue("output_flag", False)
        h.setOptionValue("time_limit", float(cfg.time_limit_seconds))
        h.setOptionValue("mip_rel_gap", 1e-7)
        h.setOptionValue("mip_abs_gap", 1e-7)
        h.setOptionValue("random_seed", int(cfg.seed))

        slot_hours = problem.slot_hours
        inf = highspy.kHighsInf
        w = problem.weights
        total_w = (
            w.waiting_time + w.energy_cost + w.peak_grid_kw + w.renewable_utilization + w.fairness
        )
        vehicles_with_demand = [v for v in problem.vehicles if v.energy_required_kwh > EPS]
        n_demand = len(vehicles_with_demand)
        total_req_kwh = sum(v.energy_required_kwh for v in problem.vehicles)
        max_tariff = max((s.tariff_per_kwh for s in problem.slots), default=0.0)
        cost_ref = max(total_req_kwh * max_tariff, EPS)
        max_grid_cap = max((s.grid_import_limit_kw for s in problem.slots), default=1.0)
        total_solar_kwh = sum(s.solar_kw * slot_hours for s in problem.slots)

        wait_coef = (
            w.waiting_time / (total_w * max(1, n_demand) * max(1, problem.num_slots))
            if n_demand > 0
            else 0.0
        )

        # 1. Decision variables x[vi, si, t, p_idx] in {0, 1}
        x_vars: dict[tuple[int, int, int, int], int] = {}
        x_meta: list[tuple[int, int, int, float]] = []

        for vi, v in enumerate(problem.vehicles):
            for si, s in enumerate(problem.stations):
                pos_levels = [p for p in problem.feasible_power_levels(v, s) if p > POWER_TOL]
                if not pos_levels:
                    continue
                for t in range(v.arrival_slot, v.deadline_slot):
                    for li, pwr in enumerate(pos_levels):
                        col = int(h.getNumCol())
                        h.addVar(0.0, 1.0)
                        h.changeColIntegrality(col, highspy.HighsVarType.kInteger)
                        h.changeColCost(col, 0.0)
                        x_vars[(vi, si, t, li)] = col
                        x_meta.append((vi, si, t, pwr))

        # Index helpers for fast row construction
        by_vt: dict[tuple[int, int], list[tuple[int, float]]] = {}
        by_st: dict[tuple[int, int], list[tuple[int, float]]] = {}
        by_v: dict[int, list[tuple[int, float]]] = {vi: [] for vi in range(len(problem.vehicles))}
        by_t: dict[int, list[tuple[int, float]]] = {t: [] for t in range(problem.num_slots)}

        for idx, (vi, si, t, pwr) in enumerate(x_meta):
            # col index equals idx since x_vars were added first starting from col 0
            col = idx
            by_vt.setdefault((vi, t), []).append((col, pwr))
            by_st.setdefault((si, t), []).append((col, pwr))
            by_v[vi].append((col, pwr))
            by_t[t].append((col, pwr))

        # 2. Waiting indicator z[vi, t] in {0, 1} for vehicles with energy demand
        z_vars: dict[tuple[int, int], int] = {}
        wait_const_offset = 0.0
        for vi, v in enumerate(problem.vehicles):
            if v.energy_required_kwh <= EPS:
                continue
            for t in range(v.arrival_slot, v.deadline_slot):
                col = int(h.getNumCol())
                h.addVar(0.0, 1.0)
                h.changeColIntegrality(col, highspy.HighsVarType.kInteger)
                h.changeColCost(col, -wait_coef)
                z_vars[(vi, t)] = col
                wait_const_offset += wait_coef

        # 3. Grid import g[t] >= 0 and solar self-consumption u[t] >= 0
        g_vars: list[int] = []
        u_vars: list[int] = []
        for slot in problem.slots:
            t = slot.slot_index
            g_col = int(h.getNumCol())
            h.addVar(0.0, float(slot.grid_import_limit_kw))
            cost_c = (
                (w.energy_cost * slot_hours * slot.tariff_per_kwh) / (total_w * cost_ref)
                if total_req_kwh > EPS and max_tariff > EPS
                else 0.0
            )
            h.changeColCost(g_col, cost_c)
            g_vars.append(g_col)

            u_col = int(h.getNumCol())
            h.addVar(0.0, float(slot.solar_kw))
            ren_c = (
                -(w.renewable_utilization * slot_hours) / (total_w * total_solar_kwh)
                if total_solar_kwh > EPS
                else 0.0
            )
            h.changeColCost(u_col, ren_c)
            u_vars.append(u_col)

        # 4. Peak grid kW G_max >= 0
        peak_col = int(h.getNumCol())
        h.addVar(0.0, inf)
        h.changeColCost(peak_col, w.peak_grid_kw / (total_w * max(max_grid_cap, EPS)))

        ren_offset = (w.renewable_utilization / total_w) if total_solar_kwh > EPS else 0.0
        h.changeObjectiveOffset(wait_const_offset + ren_offset)

        # Constraints:
        # (a) At most 1 station & power level per (v, t)
        for (_vi, _t), entries in by_vt.items():
            cols = [c for c, _ in entries]
            vals = [1.0] * len(cols)
            h.addRow(-inf, 1.0, len(cols), cols, vals)

        # (b) At most 1 vehicle per (s, t) and aggregate station cap
        for (si, _t), entries in by_st.items():
            cols = [c for c, _ in entries]
            vals_one = [1.0] * len(cols)
            h.addRow(-inf, 1.0, len(cols), cols, vals_one)
            vals_pwr = [p for _, p in entries]
            h.addRow(-inf, float(problem.stations[si].max_kw), len(cols), cols, vals_pwr)

        # (c) Vehicle energy fulfillment and battery headroom guard
        positive_levels = [p for p in problem.power_levels_kw if p > POWER_TOL]
        min_step_kwh = min(positive_levels) * slot_hours if positive_levels else 0.0
        for vi, v in enumerate(problem.vehicles):
            entries = by_v[vi]
            if not entries:
                if v.energy_required_kwh > 1e-4:
                    # Immediately infeasible if vehicle has no feasible slot/station
                    elapsed_ms = (time.perf_counter() - t0) * 1000.0
                    return finalize_solver_result(
                        solver_id=self.solver_id,
                        problem=problem,
                        raw_schedule=Schedule(),
                        wall_time_ms=elapsed_ms,
                        allow_repair=False,
                        notes=f"MILP infeasible: no feasible station/levels for {v.vehicle_id}",
                    )
                continue
            cols = [c for c, _ in entries]
            vals_e = [p * slot_hours for _, p in entries]
            lb = max(0.0, v.energy_required_kwh - 1e-4)
            ub = v.max_acceptable_kwh + min_step_kwh + 1e-4
            h.addRow(lb, ub, len(cols), cols, vals_e)

        # (d) Waiting indicator linking: z[v, t] == 1 iff vehicle v has charged in some tau <= t
        for vi, v in enumerate(problem.vehicles):
            if v.energy_required_kwh <= EPS:
                continue
            prefix_cols: list[int] = []
            for t in range(v.arrival_slot, v.deadline_slot):
                z_col = z_vars[(vi, t)]
                vt_entries = by_vt.get((vi, t), [])
                if vt_entries:
                    vt_cols = [c for c, _ in vt_entries]
                    cols = [z_col, *vt_cols]
                    vals = [1.0, *([-1.0] * len(vt_entries))]
                    h.addRow(0.0, inf, len(cols), cols, vals)
                    prefix_cols.extend(vt_cols)
                if t > v.arrival_slot:
                    prev_z = z_vars[(vi, t - 1)]
                    h.addRow(0.0, inf, 2, [z_col, prev_z], [1.0, -1.0])
                # Upper bound: z[v, t] <= sum_{tau <= t, s, l} x[v, s, tau, l]
                ub_cols = [z_col, *prefix_cols]
                ub_vals = [1.0, *([-1.0] * len(prefix_cols))]
                h.addRow(-inf, 0.0, len(ub_cols), ub_cols, ub_vals)

        # (e) Grid import, solar usage, and peak grid constraints per slot
        for slot in problem.slots:
            t = slot.slot_index
            t_entries = by_t[t]
            load_cols = [c for c, _ in t_entries]
            load_vals = [p for _, p in t_entries]

            # g[t] - sum(load) >= -solar[t]
            g_cols = [g_vars[t], *load_cols]
            g_vals = [1.0, *([-p for p in load_vals])]
            h.addRow(-float(slot.solar_kw), inf, len(g_cols), g_cols, g_vals)

            # u[t] - sum(load) <= 0
            u_cols = [u_vars[t], *load_cols]
            u_vals = [1.0, *([-p for p in load_vals])]
            h.addRow(-inf, 0.0, len(u_cols), u_cols, u_vals)

            # G_max - g[t] >= 0
            h.addRow(0.0, inf, 2, [peak_col, g_vars[t]], [1.0, -1.0])

        h.run()
        status = h.getModelStatus()
        info = h.getInfo()
        mip_gap = float(getattr(info, "mip_gap", 0.0))

        allocations: list[Allocation] = []
        note = f"HiGHS status={h.modelStatusToString(status)}"
        if status in (
            highspy.HighsModelStatus.kOptimal,
            highspy.HighsModelStatus.kTimeLimit,
        ):
            sol = h.getSolution()
            col_values = list(sol.col_value)
            if len(col_values) >= len(x_meta):
                for idx, (vi, si, t, pwr) in enumerate(x_meta):
                    if col_values[idx] > 0.5:
                        allocations.append(
                            Allocation(
                                vehicle_id=problem.vehicles[vi].vehicle_id,
                                station_id=problem.stations[si].station_id,
                                slot_index=t,
                                power_kw=pwr,
                            )
                        )
            allocations.sort(key=lambda a: (a.slot_index, a.vehicle_id))

        is_opt = status == highspy.HighsModelStatus.kOptimal
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return finalize_solver_result(
            solver_id=self.solver_id,
            problem=problem,
            raw_schedule=Schedule(allocations=tuple(allocations)),
            wall_time_ms=elapsed_ms,
            allow_repair=False,
            mip_gap=mip_gap if is_opt or mip_gap < 1e6 else None,
            notes=note,
        )
