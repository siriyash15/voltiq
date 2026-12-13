# VoltIQ Solvers — Objective Representation & Decomposition

Every solver implements `optimizer.solvers.Solver` (`solve(problem, config) -> SolverResult`),
returns a `Schedule`, and is **never** permitted to self-certify feasibility. One independent
`validate_schedule(problem, schedule)` verifies all hard constraints, and `compute_metrics(problem, schedule)`
is the sole authoritative scorer across all 5 objectives.

## Exact vs. Approximate Objective Representation

| Solver ID | Method | Waiting Time | Energy Cost | Peak Grid kW | Renewable Utilization | Fairness (Jain's Index) | Hard Constraints |
|---|---|---|---|---|---|---|---|
| `greedy_edf` | Earliest Deadline First | Heuristic proxy (earliest deadline slot) | Not modeled | Greedy cap respect | Implicitly prefers solar when early | Greedy deficit tie-break | Enforced constructively (may be infeasible if tight) |
| `priority` | Urgency + ToU + Solar rank | Heuristic early bias | Approximate (tariff rank) | Not minimized directly | Approximate (prefers slots with solar headroom) | Slack-urgency ordering | Enforced constructively |
| `genetic_algorithm` | Real-coded GA | **Exact** (`compute_metrics` fitness) | **Exact** (`compute_metrics` fitness) | **Exact** (`compute_metrics` fitness) | **Exact** (`compute_metrics` fitness) | **Exact** (`compute_metrics` fitness) | Penalty + optional `repair_schedule` |
| `pso` | Particle Swarm Optimization | **Exact** (`compute_metrics` fitness) | **Exact** (`compute_metrics` fitness) | **Exact** (`compute_metrics` fitness) | **Exact** (`compute_metrics` fitness) | **Exact** (`compute_metrics` fitness) | Penalty + optional `repair_schedule` |
| `milp_highs` | Exact MILP via HiGHS (`highspy`) | **Exact** (prefix binary indicator $z_{v,t}$) | **Exact** ($g_t \Delta t \cdot \text{tariff}_t$) | **Exact** ($G_{\max} \ge g_t$) | **Exact** ($u_t \le \min(\text{solar}_t, \text{load}_t)$) | Exact $=1.0$ on all feasible schedules ($E_v^{\text{deliv}} \ge E_v^{\text{req}}$) | **Exact** hard constraints |
| `qubo_sa` | Rolling-horizon QUBO + `dwave-samplers` SA (`isSimulated=true`) | Approximate (linear urgency decay) | **Exact** linear slot tariff term | **Approximate** (quadratic load-smoothing proxy) | **Approximate** (slot solar headroom reward) | **Approximate** (deficit/slack variance urgency term) | Soft QUBO penalties + optional `repair_schedule` |
| `qubo_qaoa` | Rolling-horizon QUBO + Qiskit Aer QAOA (`isSimulated=true`) | Approximate (linear urgency decay) | **Exact** linear slot tariff term | **Approximate** (quadratic load-smoothing proxy) | **Approximate** (slot solar headroom reward) | **Approximate** (deficit/slack variance urgency term) | Soft QUBO penalties + optional `repair_schedule` |

## Rolling-Horizon Quantum Decomposition & Simulation Disclosure

- **Qubit budget**: `qubo_qaoa` decomposes the horizon into chronological batches of candidate `(vehicle, station, slot, discrete_power)` binary variables with **at most 12 qubits per sub-problem** (`MAX_QAOA_SUBPROBLEM_QUBITS = 12`).
- **Simulation**: Both `qubo_sa` (`dwave-samplers`) and `qubo_qaoa` (`qiskit_aer.AerSimulator`) execute **purely classical simulations** on CPU (`quantum_telemetry.is_simulated = True`). No physical QPU hardware is invoked.
- **Repair honesty**: Whenever `repair_schedule()` modifies an infeasible raw solver output, `SolverResult` sets `repaired = True` and exposes both `raw_metrics` / `raw_feasible` and the post-repair `metrics` / `feasible` produced by `validate_schedule()`.
