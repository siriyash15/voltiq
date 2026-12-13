"""Rolling-horizon QUBO solvers: Simulated Annealing (dwave-samplers) & QAOA (Qiskit Aer)."""

from __future__ import annotations

import time
from dataclasses import dataclass

import dimod
import numpy as np
from dwave.samplers import SimulatedAnnealingSampler
from scipy.optimize import minimize

from optimizer.contracts import MAX_QAOA_SUBPROBLEM_QUBITS, SolverId
from optimizer.domain import (
    Allocation,
    QuantumTelemetry,
    Schedule,
    SchedulingProblem,
    SolverConfig,
    SolverResult,
)
from optimizer.solvers.base import finalize_solver_result, repair_schedule
from optimizer.validator import POWER_TOL


@dataclass(frozen=True)
class _QuboCandidate:
    vi: int
    si: int
    t: int
    power_kw: float


def estimate_qubo_qubits(problem: SchedulingProblem) -> int:
    """Count binary decision variables (qubits) for an undecomposed QUBO formulation."""
    total = 0
    for v in problem.vehicles:
        active_slots = max(0, v.deadline_slot - v.arrival_slot)
        if active_slots == 0:
            continue
        for s in problem.stations:
            pos_levels = [p for p in problem.feasible_power_levels(v, s) if p > POWER_TOL]
            total += active_slots * len(pos_levels)
    return total


def _build_subproblem_qubo(
    problem: SchedulingProblem,
    candidates: list[_QuboCandidate],
    remaining_kwh: dict[str, float],
    has_started: dict[str, bool],
    slot_used_kw: float,
    t: int,
) -> dict[tuple[int, int], float]:
    """Construct QUBO matrix for <=12 binary variables in one rolling-horizon batch."""
    n = len(candidates)
    q: dict[tuple[int, int], float] = {}
    slot = problem.slots[t]
    slot_hours = problem.slot_hours
    cap_kw = slot.solar_kw + slot.grid_import_limit_kw
    headroom_kw = max(0.0, cap_kw - slot_used_kw)

    w = problem.weights
    max_tariff = max((s.tariff_per_kwh for s in problem.slots), default=1.0) or 1.0
    m_excl = 45.0
    m_grid = 12.0

    for i, c in enumerate(candidates):
        v = problem.vehicles[c.vi]
        rem = remaining_kwh[v.vehicle_id]
        req = max(v.energy_required_kwh, 1e-6)
        delivered = min(c.power_kw * slot_hours, rem)
        slack = max(1, v.deadline_slot - t)

        # Progress + fairness-variance urgency + solar + wait incentives, minus tariff & peak proxy
        prog_reward = -18.0 * (delivered / max(slot_hours * 22.0, 1e-6))
        fairness_bonus = -6.0 * w.fairness * (rem / req) / slack
        wait_bonus = (
            -4.0 * w.waiting_time * (1.0 / (1.0 + t - v.arrival_slot))
            if not has_started[v.vehicle_id]
            else 0.0
        )
        solar_avail = max(0.0, slot.solar_kw - slot_used_kw)
        solar_bonus = -5.0 * w.renewable_utilization * (min(c.power_kw, solar_avail) / 22.0)
        tariff_cost = 4.0 * w.energy_cost * (slot.tariff_per_kwh / max_tariff) * (c.power_kw / 22.0)
        net_load_lin = 0.05 * w.peak_grid_kw * (
            c.power_kw * c.power_kw + 2.0 * c.power_kw * (slot_used_kw - slot.solar_kw)
        ) / 100.0
        over_cap_lin = m_grid * max(0.0, c.power_kw - headroom_kw)

        q[(i, i)] = (
            prog_reward
            + fairness_bonus
            + wait_bonus
            + solar_bonus
            + tariff_cost
            + net_load_lin
            + over_cap_lin
        )

    for i in range(n):
        ci = candidates[i]
        for j in range(i + 1, n):
            cj = candidates[j]
            quad = 0.0
            if ci.vi == cj.vi and ci.t == cj.t:
                quad += m_excl
            if ci.si == cj.si and ci.t == cj.t:
                quad += m_excl
            # Quadratic peak grid smoothing proxy
            quad += 0.10 * w.peak_grid_kw * (ci.power_kw * cj.power_kw) / 100.0
            if ci.t == cj.t and ci.vi != cj.vi and ci.si != cj.si:
                pair_excess = max(0.0, ci.power_kw + cj.power_kw - headroom_kw)
                if pair_excess > 0.0:
                    quad += m_grid * (pair_excess / 22.0)
            if abs(quad) > 1e-12:
                q[(i, j)] = quad

    return q


def _eval_qubo_bitstring(q: dict[tuple[int, int], float], bits: np.ndarray) -> float:
    energy = 0.0
    for (i, j), coeff in q.items():
        if i == j:
            energy += coeff * float(bits[i])
        else:
            energy += coeff * float(bits[i]) * float(bits[j])
    return energy


def _solve_qubo_with_sa(
    q: dict[tuple[int, int], float],
    n_vars: int,
    *,
    num_reads: int,
    seed: int,
) -> np.ndarray:
    bqm = dimod.BinaryQuadraticModel.from_qubo(q)
    for idx in range(n_vars):
        if idx not in bqm.variables:
            bqm.add_variable(idx, 0.0)
    sampler = SimulatedAnnealingSampler()  # type: ignore[no-untyped-call]
    sampleset = sampler.sample(bqm, num_reads=num_reads, seed=seed)
    best = sampleset.first.sample
    return np.array([int(best.get(i, 0)) for i in range(n_vars)], dtype=int)


def _solve_qubo_with_qaoa_aer(
    q: dict[tuple[int, int], float],
    n_vars: int,
    *,
    layers: int,
    shots: int,
    seed: int,
) -> tuple[np.ndarray, int]:
    """Run parameterized QAOA on Qiskit AerSimulator for a sub-problem (<= 12 qubits)."""
    if n_vars > MAX_QAOA_SUBPROBLEM_QUBITS:
        raise ValueError(
            f"Sub-problem qubit count {n_vars} exceeds limit {MAX_QAOA_SUBPROBLEM_QUBITS}"
        )

    from qiskit import QuantumCircuit, transpile
    from qiskit.circuit import ParameterVector
    from qiskit_aer import AerSimulator

    bqm = dimod.BinaryQuadraticModel.from_qubo(q)
    for idx in range(n_vars):
        if idx not in bqm.variables:
            bqm.add_variable(idx, 0.0)
    linear, quadratic, _offset = bqm.to_ising()

    p = max(1, layers)
    gammas = ParameterVector("gamma", p)
    betas = ParameterVector("beta", p)

    qc = QuantumCircuit(n_vars)
    qc.h(range(n_vars))
    for layer_idx in range(p):
        gamma = gammas[layer_idx]
        beta = betas[layer_idx]
        for idx, h_val in linear.items():
            if abs(float(h_val)) > 1e-12:
                qc.rz(2.0 * float(h_val) * gamma, int(idx))
        for (i, j), j_val in quadratic.items():
            if abs(float(j_val)) > 1e-12:
                qc.rzz(2.0 * float(j_val) * gamma, int(i), int(j))
        for idx in range(n_vars):
            qc.rx(2.0 * beta, idx)
    qc.measure_all()

    backend = AerSimulator(seed_simulator=seed)
    transpiled = transpile(qc, backend=backend, optimization_level=1)
    circuit_depth = int(transpiled.depth())

    best_bits = np.zeros(n_vars, dtype=int)
    best_energy = _eval_qubo_bitstring(q, best_bits)

    def objective(params: np.ndarray) -> float:
        nonlocal best_bits, best_energy
        bind: dict[object, float] = {}
        for idx in range(p):
            bind[gammas[idx]] = float(params[idx])
            bind[betas[idx]] = float(params[p + idx])
        bound = transpiled.assign_parameters(bind)
        counts = backend.run(bound, shots=shots, seed_simulator=seed).result().get_counts()

        total_e = 0.0
        total_c = 0
        for bitstr, count in counts.items():
            # Qiskit bitstrings are big-endian (q_{n-1} ... q_0)
            cleaned = bitstr.replace(" ", "")
            bits = np.array([int(cleaned[n_vars - 1 - k]) for k in range(n_vars)], dtype=int)
            e = _eval_qubo_bitstring(q, bits)
            total_e += e * count
            total_c += count
            if e < best_energy:
                best_energy = e
                best_bits = bits
        return total_e / max(1, total_c)

    init_params = np.concatenate([np.full(p, 0.35), np.full(p, 0.45)])
    minimize(objective, init_params, method="COBYLA", options={"maxiter": 8})
    return best_bits, circuit_depth


def _run_rolling_horizon_qubo(
    problem: SchedulingProblem,
    cfg: SolverConfig,
    *,
    use_qaoa: bool,
) -> tuple[Schedule, QuantumTelemetry]:
    slot_hours = problem.slot_hours
    positive_levels = sorted(p for p in problem.power_levels_kw if p > POWER_TOL)
    min_step_kwh = min(positive_levels) * slot_hours if positive_levels else 0.0

    remaining_kwh: dict[str, float] = {
        v.vehicle_id: v.energy_required_kwh for v in problem.vehicles
    }
    delivered_kwh: dict[str, float] = {v.vehicle_id: 0.0 for v in problem.vehicles}
    has_started: dict[str, bool] = {v.vehicle_id: False for v in problem.vehicles}

    allocations: list[Allocation] = []
    qubits_used = 0
    max_subproblem_qubits = 0
    max_circuit_depth = 0
    num_subproblems = 0

    stations_sorted = sorted(problem.stations, key=lambda s: -s.max_kw)

    for slot in problem.slots:
        t = slot.slot_index
        cap_kw = slot.solar_kw + slot.grid_import_limit_kw
        used_kw = 0.0
        used_vehicles: set[int] = set()
        used_stations: set[int] = set()

        while True:
            headroom_kw = cap_kw - used_kw
            if headroom_kw <= POWER_TOL:
                break

            active_vis = [
                vi
                for vi, v in enumerate(problem.vehicles)
                if vi not in used_vehicles
                and v.arrival_slot <= t < v.deadline_slot
                and remaining_kwh[v.vehicle_id] > 1e-4
            ]
            active_vis.sort(
                key=lambda vi: (
                    problem.vehicles[vi].deadline_slot,
                    -remaining_kwh[problem.vehicles[vi].vehicle_id],
                )
            )
            avail_sis = [
                si
                for si, s in enumerate(problem.stations)
                if si not in used_stations
            ]
            # Keep same ordering as stations_sorted
            station_id_to_idx = {s.station_id: idx for idx, s in enumerate(problem.stations)}
            avail_sis = [
                station_id_to_idx[s.station_id]
                for s in stations_sorted
                if station_id_to_idx[s.station_id] not in used_stations
            ]
            if not active_vis or not avail_sis:
                break

            # Build <=12-qubit rolling-horizon sub-problem batch
            candidates: list[_QuboCandidate] = []
            max_pairs = min(len(active_vis), len(avail_sis), 3)
            for p_idx in range(max_pairs):
                vi = active_vis[p_idx]
                v = problem.vehicles[vi]
                max_accept = v.max_acceptable_kwh + min_step_kwh
                for s_off in range(min(2, len(avail_sis))):
                    si = avail_sis[(p_idx + s_off) % len(avail_sis)]
                    s = problem.stations[si]
                    lvls = [
                        p
                        for p in problem.feasible_power_levels(v, s)
                        if p > POWER_TOL
                        and p <= headroom_kw + POWER_TOL
                        and delivered_kwh[v.vehicle_id] + p * slot_hours <= max_accept + 1e-6
                    ]
                    if not lvls:
                        continue
                    # Pick up to 2 representative discrete power tiers (min & max feasible)
                    chosen_lvls = [lvls[0]] if len(lvls) == 1 else [lvls[0], lvls[-1]]
                    for lvl in chosen_lvls:
                        if len(candidates) >= MAX_QAOA_SUBPROBLEM_QUBITS:
                            break
                        candidates.append(_QuboCandidate(vi=vi, si=si, t=t, power_kw=lvl))
                    if len(candidates) >= MAX_QAOA_SUBPROBLEM_QUBITS:
                        break
                if len(candidates) >= MAX_QAOA_SUBPROBLEM_QUBITS:
                    break

            if not candidates:
                break

            n_vars = len(candidates)
            q = _build_subproblem_qubo(
                problem, candidates, remaining_kwh, has_started, used_kw, t
            )
            sub_seed = cfg.seed + num_subproblems * 17
            if use_qaoa:
                bits, depth = _solve_qubo_with_qaoa_aer(
                    q,
                    n_vars,
                    layers=cfg.qaoa_layers,
                    shots=cfg.qaoa_shots,
                    seed=sub_seed,
                )
                max_circuit_depth = max(max_circuit_depth, depth)
            else:
                bits = _solve_qubo_with_sa(
                    q,
                    n_vars,
                    num_reads=cfg.sa_num_reads,
                    seed=sub_seed,
                )

            qubits_used += n_vars
            max_subproblem_qubits = max(max_subproblem_qubits, n_vars)
            num_subproblems += 1

            accepted_any = False
            for idx, bit in enumerate(bits):
                if int(bit) != 1:
                    continue
                cand = candidates[idx]
                if cand.vi in used_vehicles or cand.si in used_stations:
                    continue
                if used_kw + cand.power_kw > cap_kw + POWER_TOL:
                    continue
                v = problem.vehicles[cand.vi]
                s = problem.stations[cand.si]
                allocations.append(
                    Allocation(
                        vehicle_id=v.vehicle_id,
                        station_id=s.station_id,
                        slot_index=t,
                        power_kw=cand.power_kw,
                    )
                )
                used_vehicles.add(cand.vi)
                used_stations.add(cand.si)
                used_kw += cand.power_kw
                delivered_kwh[v.vehicle_id] += cand.power_kw * slot_hours
                remaining_kwh[v.vehicle_id] = max(
                    0.0, v.energy_required_kwh - delivered_kwh[v.vehicle_id]
                )
                has_started[v.vehicle_id] = True
                accepted_any = True

            if not accepted_any:
                break

    telemetry = QuantumTelemetry(
        is_simulated=True,
        qubits_used=qubits_used,
        max_subproblem_qubits=max_subproblem_qubits,
        circuit_depth=max_circuit_depth,
        shots=cfg.qaoa_shots if use_qaoa else cfg.sa_num_reads,
        num_subproblems=num_subproblems,
    )
    return Schedule(allocations=tuple(allocations)), telemetry


class QuboSimulatedAnnealingSolver:
    """Rolling-horizon QUBO solver backed by dwave-samplers SimulatedAnnealingSampler."""

    @property
    def solver_id(self) -> SolverId:
        return SolverId.QUBO_SA

    def solve(
        self,
        problem: SchedulingProblem,
        config: SolverConfig | None = None,
    ) -> SolverResult:
        cfg = config or SolverConfig()
        t0 = time.perf_counter()
        raw_schedule, telemetry = _run_rolling_horizon_qubo(problem, cfg, use_qaoa=False)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return finalize_solver_result(
            solver_id=self.solver_id,
            problem=problem,
            raw_schedule=raw_schedule,
            wall_time_ms=elapsed_ms,
            allow_repair=cfg.allow_repair,
            repair_fn=repair_schedule,
            quantum_telemetry=telemetry,
            notes="Simulated annealing (dwave-samplers) over rolling-horizon QUBO windows",
        )


class QuboQaoaSolver:
    """Rolling-horizon QUBO solver simulated with Qiskit QAOA on AerSimulator (<=12 qubits)."""

    @property
    def solver_id(self) -> SolverId:
        return SolverId.QUBO_QAOA

    def solve(
        self,
        problem: SchedulingProblem,
        config: SolverConfig | None = None,
    ) -> SolverResult:
        cfg = config or SolverConfig()
        t0 = time.perf_counter()
        raw_schedule, telemetry = _run_rolling_horizon_qubo(problem, cfg, use_qaoa=True)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return finalize_solver_result(
            solver_id=self.solver_id,
            problem=problem,
            raw_schedule=raw_schedule,
            wall_time_ms=elapsed_ms,
            allow_repair=cfg.allow_repair,
            repair_fn=repair_schedule,
            quantum_telemetry=telemetry,
            notes="QAOA classically simulated via Qiskit AerSimulator (<=12 qubits/subproblem)",
        )
