"""Population metaheuristic solvers: Genetic Algorithm (GA) and Particle Swarm (PSO)."""

from __future__ import annotations

import time

import numpy as np

from optimizer.contracts import SolverId
from optimizer.domain import (
    Allocation,
    Schedule,
    SchedulingProblem,
    SolverConfig,
    SolverResult,
)
from optimizer.metrics import compute_metrics
from optimizer.solvers.base import finalize_solver_result, repair_schedule
from optimizer.solvers.heuristics import GreedyEdfSolver, PrioritySolver
from optimizer.validator import POWER_TOL, validate_schedule


def _fitness(problem: SchedulingProblem, schedule: Schedule) -> float:
    """Lower is better: exact weighted_score plus explicit penalty for constraint violations."""
    metrics = compute_metrics(problem, schedule)
    val = validate_schedule(problem, schedule)
    unmet_total = sum(val.unmet_energy_kwh_by_vehicle.values())
    penalty = 10.0 * len(val.violations) + 25.0 * unmet_total
    return metrics.weighted_score + penalty


def _decode_priority_matrix(
    problem: SchedulingProblem,
    scores: np.ndarray,
    power_prefs: np.ndarray,
) -> Schedule:
    """Decode continuous (V x T) slot-preference and power-preference matrices to a Schedule."""
    slot_hours = problem.slot_hours
    positive_levels = sorted(p for p in problem.power_levels_kw if p > POWER_TOL)
    min_step_kwh = min(positive_levels) * slot_hours if positive_levels else 0.0

    delivered: dict[str, float] = {v.vehicle_id: 0.0 for v in problem.vehicles}
    stations_sorted = sorted(problem.stations, key=lambda s: -s.max_kw)
    allocations: list[Allocation] = []

    for slot in problem.slots:
        t = slot.slot_index
        cap_kw = slot.solar_kw + slot.grid_import_limit_kw
        used_kw = 0.0
        used_stations: set[str] = set()

        candidates: list[tuple[float, int]] = []
        for v_idx, v in enumerate(problem.vehicles):
            if (
                v.arrival_slot <= t < v.deadline_slot
                and delivered[v.vehicle_id] < v.energy_required_kwh - 1e-4
            ):
                candidates.append((float(scores[v_idx, t]), v_idx))
        candidates.sort(key=lambda item: -item[0])

        for score, v_idx in candidates:
            if score < 0.05:
                continue
            v = problem.vehicles[v_idx]
            headroom_kw = cap_kw - used_kw
            if headroom_kw <= POWER_TOL:
                break
            max_accept = v.max_acceptable_kwh + min_step_kwh
            for s in stations_sorted:
                if s.station_id in used_stations:
                    continue
                feasible = [
                    p
                    for p in problem.feasible_power_levels(v, s)
                    if p > POWER_TOL
                    and p <= headroom_kw + POWER_TOL
                    and delivered[v.vehicle_id] + p * slot_hours <= max_accept + 1e-6
                ]
                if not feasible:
                    continue
                pref = float(np.clip(power_prefs[v_idx, t], 0.0, 1.0))
                lvl_idx = min(len(feasible) - 1, int(pref * len(feasible)))
                chosen = feasible[lvl_idx]
                allocations.append(
                    Allocation(
                        vehicle_id=v.vehicle_id,
                        station_id=s.station_id,
                        slot_index=t,
                        power_kw=chosen,
                    )
                )
                used_stations.add(s.station_id)
                used_kw += chosen
                delivered[v.vehicle_id] += chosen * slot_hours
                break

    return Schedule(allocations=tuple(allocations))


def _encode_schedule(
    problem: SchedulingProblem,
    schedule: Schedule,
) -> tuple[np.ndarray, np.ndarray]:
    n_v = len(problem.vehicles)
    n_t = problem.num_slots
    v_index = {v.vehicle_id: idx for idx, v in enumerate(problem.vehicles)}
    scores = np.full((n_v, n_t), 0.1, dtype=float)
    prefs = np.full((n_v, n_t), 0.75, dtype=float)
    max_lvl = max(problem.power_levels_kw) or 1.0
    for alloc in schedule.allocations:
        if alloc.power_kw > POWER_TOL and alloc.vehicle_id in v_index:
            vi = v_index[alloc.vehicle_id]
            if 0 <= alloc.slot_index < n_t:
                scores[vi, alloc.slot_index] = 0.9
                prefs[vi, alloc.slot_index] = min(1.0, alloc.power_kw / max_lvl)
    return scores, prefs


class GeneticAlgorithmSolver:
    """Real-coded Genetic Algorithm optimizing VoltIQ's exact weighted score."""

    @property
    def solver_id(self) -> SolverId:
        return SolverId.GENETIC_ALGORITHM

    def solve(
        self,
        problem: SchedulingProblem,
        config: SolverConfig | None = None,
    ) -> SolverResult:
        cfg = config or SolverConfig()
        t0 = time.perf_counter()
        rng = np.random.default_rng(cfg.seed)

        n_v = len(problem.vehicles)
        n_t = problem.num_slots
        if n_v == 0 or not problem.stations:
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            return finalize_solver_result(
                solver_id=self.solver_id,
                problem=problem,
                raw_schedule=Schedule(),
                wall_time_ms=elapsed_ms,
                allow_repair=cfg.allow_repair,
                repair_fn=repair_schedule,
            )

        pop_size = max(8, cfg.ga_population_size)
        generations = max(5, cfg.ga_generations)

        # Seed initial population with EDF & Priority encodings + random individuals
        edf_sched = GreedyEdfSolver().solve(problem, cfg).schedule
        prio_sched = PrioritySolver().solve(problem, cfg).schedule
        edf_enc = _encode_schedule(problem, edf_sched)
        prio_enc = _encode_schedule(problem, prio_sched)

        population: list[tuple[np.ndarray, np.ndarray]] = [edf_enc, prio_enc]
        while len(population) < pop_size:
            s_mat = rng.uniform(0.0, 1.0, size=(n_v, n_t))
            p_mat = rng.uniform(0.0, 1.0, size=(n_v, n_t))
            population.append((s_mat, p_mat))

        best_sched = edf_sched
        best_fit = _fitness(problem, best_sched)

        for _gen in range(generations):
            if (time.perf_counter() - t0) >= cfg.time_limit_seconds:
                break

            decoded = [_decode_priority_matrix(problem, s, p) for s, p in population]
            fits = [_fitness(problem, sch) for sch in decoded]

            gen_best_idx = int(np.argmin(fits))
            if fits[gen_best_idx] < best_fit:
                best_fit = fits[gen_best_idx]
                best_sched = decoded[gen_best_idx]

            # Elitism: keep top 2
            order = np.argsort(fits)
            next_pop: list[tuple[np.ndarray, np.ndarray]] = [
                (population[int(order[0])][0].copy(), population[int(order[0])][1].copy()),
                (population[int(order[1])][0].copy(), population[int(order[1])][1].copy()),
            ]

            while len(next_pop) < pop_size:
                # Tournament selection (k=3)
                p1_cands = rng.choice(pop_size, size=min(3, pop_size), replace=False)
                p2_cands = rng.choice(pop_size, size=min(3, pop_size), replace=False)
                p1_idx = int(min(p1_cands, key=lambda idx: fits[int(idx)]))
                p2_idx = int(min(p2_cands, key=lambda idx: fits[int(idx)]))

                mask = rng.random(size=(n_v, n_t)) < 0.5
                child_s = np.where(mask, population[p1_idx][0], population[p2_idx][0])
                child_p = np.where(mask, population[p1_idx][1], population[p2_idx][1])

                mut_mask = rng.random(size=(n_v, n_t)) < 0.12
                child_s = np.clip(
                    child_s + mut_mask * rng.normal(0.0, 0.25, size=(n_v, n_t)), 0.0, 1.0
                )
                child_p = np.clip(
                    child_p + mut_mask * rng.normal(0.0, 0.25, size=(n_v, n_t)), 0.0, 1.0
                )
                next_pop.append((child_s, child_p))

            population = next_pop

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return finalize_solver_result(
            solver_id=self.solver_id,
            problem=problem,
            raw_schedule=best_sched,
            wall_time_ms=elapsed_ms,
            allow_repair=cfg.allow_repair,
            repair_fn=repair_schedule,
            notes=f"Genetic Algorithm (pop={pop_size}, gens={generations}, seed={cfg.seed})",
        )


class PsoSolver:
    """Particle Swarm Optimization over continuous slot/power preference tensors."""

    @property
    def solver_id(self) -> SolverId:
        return SolverId.PSO

    def solve(
        self,
        problem: SchedulingProblem,
        config: SolverConfig | None = None,
    ) -> SolverResult:
        cfg = config or SolverConfig()
        t0 = time.perf_counter()
        rng = np.random.default_rng(cfg.seed)

        n_v = len(problem.vehicles)
        n_t = problem.num_slots
        if n_v == 0 or not problem.stations:
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            return finalize_solver_result(
                solver_id=self.solver_id,
                problem=problem,
                raw_schedule=Schedule(),
                wall_time_ms=elapsed_ms,
                allow_repair=cfg.allow_repair,
                repair_fn=repair_schedule,
            )

        n_particles = max(6, cfg.pso_particles)
        n_iters = max(5, cfg.pso_iterations)

        edf_sched = GreedyEdfSolver().solve(problem, cfg).schedule
        prio_sched = PrioritySolver().solve(problem, cfg).schedule

        # State vector per particle: [scores (V*T), power_prefs (V*T)]
        dim = 2 * n_v * n_t
        pos = rng.uniform(0.0, 1.0, size=(n_particles, dim))
        edf_s, edf_p = _encode_schedule(problem, edf_sched)
        prio_s, prio_p = _encode_schedule(problem, prio_sched)
        pos[0] = np.concatenate([edf_s.ravel(), edf_p.ravel()])
        pos[1] = np.concatenate([prio_s.ravel(), prio_p.ravel()])

        vel = rng.uniform(-0.15, 0.15, size=(n_particles, dim))
        pbest_pos = pos.copy()
        pbest_fit = np.full(n_particles, np.inf)
        gbest_pos = pos[0].copy()
        gbest_fit = float("inf")
        gbest_sched = edf_sched

        half = n_v * n_t
        w_inertia, c1, c2 = 0.65, 1.4, 1.4

        for _it in range(n_iters):
            if (time.perf_counter() - t0) >= cfg.time_limit_seconds:
                break

            for i in range(n_particles):
                s_mat = pos[i, :half].reshape((n_v, n_t))
                p_mat = pos[i, half:].reshape((n_v, n_t))
                sched = _decode_priority_matrix(problem, s_mat, p_mat)
                fit = _fitness(problem, sched)

                if fit < pbest_fit[i]:
                    pbest_fit[i] = fit
                    pbest_pos[i] = pos[i].copy()
                if fit < gbest_fit:
                    gbest_fit = fit
                    gbest_pos = pos[i].copy()
                    gbest_sched = sched

            r1 = rng.random(size=(n_particles, dim))
            r2 = rng.random(size=(n_particles, dim))
            vel = (
                w_inertia * vel
                + c1 * r1 * (pbest_pos - pos)
                + c2 * r2 * (gbest_pos - pos)
            )
            vel = np.clip(vel, -0.35, 0.35)
            pos = np.clip(pos + vel, 0.0, 1.0)

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        return finalize_solver_result(
            solver_id=self.solver_id,
            problem=problem,
            raw_schedule=gbest_sched,
            wall_time_ms=elapsed_ms,
            allow_repair=cfg.allow_repair,
            repair_fn=repair_schedule,
            notes=f"PSO (particles={n_particles}, iters={n_iters}, seed={cfg.seed})",
        )
