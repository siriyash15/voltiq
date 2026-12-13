# VoltIQ — Corporate EV Charging Scheduler

VoltIQ fairly benchmarks classical heuristics, metaheuristics, exact MILP (`highspy`), simulated annealing (`dwave-samplers`), and simulated QAOA (`qiskit` + `qiskit-aer`, <=12 qubits/sub-problem) on identical corporate-office EV charging instances.

## Reproducible Commands

```powershell
# 1. Start Firebase Emulators + API + Web
cd d:\os\backend; docker compose up -d --wait

# 2. Run unit, property, API, simulator & emulator rules tests
python -m ruff check .
python -m mypy apps/api packages/optimizer/src packages/forecast/src packages/simulator/src scripts infra/rules-tests
python -m pytest apps/api/tests packages/simulator/tests infra/rules-tests/test_emulator_and_rules.py packages/forecast/tests packages/optimizer/tests -p no:langsmith -v

# 3. Train XGBoost demand/peak forecaster on Palo Alto data
python scripts\train_forecaster.py --version xgb-pa-v1 --max-days 90

# 4. Reproduce benchmarks and regenerate BENCHMARKS.md & README.md
python scripts\run_benchmarks_and_docs.py --seeds 30 --sizes 4 8 12

# 5. Frontend OpenAPI codegen, typecheck, lint, build & E2E
cd d:\os\frontend; npm run gen:api; npm run typecheck; npm run lint; npm run build; npm run test:e2e
```

## Benchmark Snapshot (Generated from CSV Output)

Across `651` runs (`30` seeds x sizes `[4, 8, 12]` + real ACN/Palo Alto datasets):

| Size | Solver | Feasible | Score (95% CI) | Wall ms |
|---|---|---:|---|---:|
| N=12 | `genetic_algorithm` | 100.0% | 0.1892 [0.1781, 0.2003] | 652.2 |
| N=12 | `greedy_edf` | 100.0% | 0.3105 [0.2952, 0.3258] | 0.4 |
| N=12 | `milp_highs` | 100.0% | 0.1318 [0.1073, 0.1563] | 8266.7 |
| N=12 | `priority` | 100.0% | 0.1985 [0.1807, 0.2162] | 2.0 |
| N=12 | `pso` | 100.0% | 0.1989 [0.1848, 0.2130] | 459.9 |
| N=12 | `qubo_qaoa` | 96.7% | 0.3092 [0.2937, 0.3248] | 8390.5 |
| N=12 | `qubo_sa` | 100.0% | 0.3203 [0.3060, 0.3345] | 245.1 |
| N=4 | `genetic_algorithm` | 70.0% | 0.2442 [0.2329, 0.2555] | 217.7 |
| N=4 | `greedy_edf` | 70.0% | 0.3104 [0.2985, 0.3222] | 0.1 |
| N=4 | `milp_highs` | 70.0% | 0.2743 [0.2268, 0.3218] | 5348.4 |
| N=4 | `priority` | 70.0% | 0.2773 [0.2671, 0.2875] | 0.4 |
| N=4 | `pso` | 70.0% | 0.2500 [0.2370, 0.2631] | 145.1 |
| N=4 | `qubo_qaoa` | 63.3% | 0.3068 [0.2941, 0.3194] | 2890.2 |
| N=4 | `qubo_sa` | 70.0% | 0.3134 [0.3020, 0.3247] | 94.3 |
| N=8 | `genetic_algorithm` | 93.3% | 0.2040 [0.1929, 0.2151] | 370.1 |
| N=8 | `greedy_edf` | 93.3% | 0.3315 [0.3187, 0.3443] | 0.3 |
| N=8 | `milp_highs` | 93.3% | 0.1477 [0.1143, 0.1810] | 7688.7 |
| N=8 | `priority` | 93.3% | 0.2171 [0.2014, 0.2328] | 0.2 |
| N=8 | `pso` | 93.3% | 0.2144 [0.2029, 0.2258] | 279.0 |
| N=8 | `qubo_qaoa` | 93.3% | 0.3288 [0.3165, 0.3412] | 6508.0 |
| N=8 | `qubo_sa` | 93.3% | 0.3419 [0.3320, 0.3518] | 195.8 |

## Short-Term Forecasting Snapshot (Chronological Split)

- **Model**: `xgb-pa-v1` (dataset `PaloAlto-EV`, `source=real`)
- **Train / Test Rows**: `6849` / `1713`
- **15-min Demand MAE / RMSE**: XGBoost `1.9048 / 3.1153` kW vs. Naive Persistence `1.3744 / 3.0779` kW
- **1-hr Peak Load MAE / RMSE**: XGBoost `3.6716 / 5.4623` kW vs. Naive Persistence `3.5943 / 6.3876` kW

See [docs/BENCHMARKS.md](docs/BENCHMARKS.md) and [docs/SOLVERS.md](docs/SOLVERS.md) for full statistical tables and exact-vs-approximate formulations.
