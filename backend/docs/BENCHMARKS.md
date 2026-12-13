# VoltIQ Multi-Solver Benchmark Report

> **Auto-generated** by `python scripts/run_benchmarks_and_docs.py` directly from `data/benchmarks/bench_results.csv` and `data/benchmarks/bench_summary.json`. No values are entered manually.

- **Total Solver Evaluations**: `651`
- **Synthetic Size Sweep**: `N = [4, 8, 12]` (`30` seeds per size, identical instances across all 7 solvers)
- **Quantum Disclosure**: `qubo_sa` (`dwave-samplers`) and `qubo_qaoa` (`qiskit_aer.AerSimulator`, <=12 qubits/sub-problem) run **classical simulations** (`isSimulated=true`).

## 1. Synthetic Size Sweep (Mean +/- 95% CI)

| Size | Solver | Feasible Rate | Repaired Rate | Score (95% CI) | Cost $ (Mean) | Peak kW (Mean) | Wall Time ms (Mean) | Max Qubits |
|---|---|---:|---:|---|---:|---:|---:|---:|
| N=12 | `genetic_algorithm` | 100.0% | 0.0% | 0.1892 [0.1781, 0.2003] | 13.75 | 34.62 | 652.2 | 0 |
| N=12 | `greedy_edf` | 100.0% | 0.0% | 0.3105 [0.2952, 0.3258] | 17.09 | 61.71 | 0.4 | 0 |
| N=12 | `milp_highs` | 100.0% | 0.0% | 0.1318 [0.1073, 0.1563] | 11.56 | 24.81 | 8266.7 | 0 |
| N=12 | `priority` | 100.0% | 0.0% | 0.1985 [0.1807, 0.2162] | 11.60 | 40.42 | 2.0 | 0 |
| N=12 | `pso` | 100.0% | 0.0% | 0.1989 [0.1848, 0.2130] | 13.98 | 36.97 | 459.9 | 0 |
| N=12 | `qubo_qaoa` | 96.7% | 3.3% | 0.3092 [0.2937, 0.3248] | 18.00 | 61.38 | 8390.5 | 12 |
| N=12 | `qubo_sa` | 100.0% | 0.0% | 0.3203 [0.3060, 0.3345] | 18.50 | 63.66 | 245.1 | 12 |
| N=4 | `genetic_algorithm` | 70.0% | 30.0% | 0.2442 [0.2329, 0.2555] | 5.66 | 19.84 | 217.7 | 0 |
| N=4 | `greedy_edf` | 70.0% | 0.0% | 0.3104 [0.2985, 0.3222] | 6.10 | 25.11 | 0.1 | 0 |
| N=4 | `milp_highs` | 70.0% | 0.0% | 0.2743 [0.2268, 0.3218] | 3.89 | 9.44 | 5348.4 | 0 |
| N=4 | `priority` | 70.0% | 0.0% | 0.2773 [0.2671, 0.2875] | 6.15 | 22.05 | 0.4 | 0 |
| N=4 | `pso` | 70.0% | 30.0% | 0.2500 [0.2370, 0.2631] | 5.77 | 20.18 | 145.1 | 0 |
| N=4 | `qubo_qaoa` | 63.3% | 36.7% | 0.3068 [0.2941, 0.3194] | 6.18 | 24.66 | 2890.2 | 12 |
| N=4 | `qubo_sa` | 70.0% | 30.0% | 0.3134 [0.3020, 0.3247] | 6.24 | 25.23 | 94.3 | 12 |
| N=8 | `genetic_algorithm` | 93.3% | 6.7% | 0.2040 [0.1929, 0.2151] | 9.51 | 29.28 | 370.1 | 0 |
| N=8 | `greedy_edf` | 93.3% | 0.0% | 0.3315 [0.3187, 0.3443] | 11.66 | 50.48 | 0.3 | 0 |
| N=8 | `milp_highs` | 93.3% | 0.0% | 0.1477 [0.1143, 0.1810] | 7.57 | 14.18 | 7688.7 | 0 |
| N=8 | `priority` | 93.3% | 0.0% | 0.2171 [0.2014, 0.2328] | 9.11 | 31.07 | 0.2 | 0 |
| N=8 | `pso` | 93.3% | 6.7% | 0.2144 [0.2029, 0.2258] | 9.49 | 31.84 | 279.0 | 0 |
| N=8 | `qubo_qaoa` | 93.3% | 6.7% | 0.3288 [0.3165, 0.3412] | 12.08 | 50.02 | 6508.0 | 12 |
| N=8 | `qubo_sa` | 93.3% | 6.7% | 0.3419 [0.3320, 0.3518] | 12.59 | 51.66 | 195.8 | 12 |

## 2. Paired Wilcoxon Signed-Rank Tests

Negative `meanDiff` (`solverA - solverB`) indicates lower (better) weighted score for `solverA`.

| Size | Comparison (`A` vs `B`) | n | Mean Score Diff (`A - B`) | Statistic | p-value |
|---|---|---:|---:|---:|---:|
| N=12 | `milp_highs` vs `greedy_edf` | 30 | -0.17868 | 0.00 | 0.000000 |
| N=12 | `genetic_algorithm` vs `greedy_edf` | 30 | -0.12131 | 0.00 | 0.000000 |
| N=12 | `qubo_sa` vs `greedy_edf` | 30 | +0.00979 | 21.00 | 0.000001 |
| N=12 | `qubo_qaoa` vs `greedy_edf` | 30 | -0.00125 | 207.00 | 0.612006 |
| N=12 | `qubo_qaoa` vs `milp_highs` | 30 | +0.17742 | 0.00 | 0.000000 |
| N=12 | `qubo_sa` vs `milp_highs` | 30 | +0.18847 | 0.00 | 0.000000 |
| N=4 | `milp_highs` vs `greedy_edf` | 30 | -0.03603 | 187.00 | 0.359878 |
| N=4 | `genetic_algorithm` vs `greedy_edf` | 30 | -0.06618 | 0.00 | 0.000003 |
| N=4 | `qubo_sa` vs `greedy_edf` | 30 | +0.00299 | 0.00 | 0.002218 |
| N=4 | `qubo_qaoa` vs `greedy_edf` | 30 | -0.00361 | 133.00 | 0.627170 |
| N=4 | `qubo_qaoa` vs `milp_highs` | 30 | +0.03242 | 196.00 | 0.464545 |
| N=4 | `qubo_sa` vs `milp_highs` | 30 | +0.03902 | 184.00 | 0.328470 |
| N=8 | `milp_highs` vs `greedy_edf` | 30 | -0.18381 | 5.00 | 0.000000 |
| N=8 | `genetic_algorithm` vs `greedy_edf` | 30 | -0.12750 | 0.00 | 0.000000 |
| N=8 | `qubo_sa` vs `greedy_edf` | 30 | +0.01046 | 39.00 | 0.000114 |
| N=8 | `qubo_qaoa` vs `greedy_edf` | 30 | -0.00264 | 194.00 | 0.439967 |
| N=8 | `qubo_qaoa` vs `milp_highs` | 30 | +0.18117 | 5.00 | 0.000000 |
| N=8 | `qubo_sa` vs `milp_highs` | 30 | +0.19427 | 3.00 | 0.000000 |

## 3. Real-Dataset Instances (ACN-Data & Palo Alto + Open-Meteo PV)

| Dataset Instance | Solver | Feasible | Repaired | Score | Cost $ | Peak kW | Wall Time ms |
|---|---|---:|---:|---:|---:|---:|---:|
| ACN-office_01 (2019-04-10) | `genetic_algorithm` | 100% | 0% | 0.1432 | 0.00 | 0.00 | 57.6 |
| ACN-office_01 (2019-04-10) | `greedy_edf` | 100% | 0% | 0.1432 | 0.00 | 0.00 | 0.2 |
| ACN-office_01 (2019-04-10) | `milp_highs` | 100% | 0% | 0.1184 | 0.00 | 0.00 | 5.9 |
| ACN-office_01 (2019-04-10) | `priority` | 100% | 0% | 0.1682 | 0.00 | 0.00 | 0.1 |
| ACN-office_01 (2019-04-10) | `pso` | 100% | 0% | 0.1432 | 0.00 | 0.00 | 30.9 |
| ACN-office_01 (2019-04-10) | `qubo_qaoa` | 100% | 0% | 0.1432 | 0.00 | 0.00 | 824.7 |
| ACN-office_01 (2019-04-10) | `qubo_sa` | 100% | 0% | 0.1432 | 0.00 | 0.00 | 9.0 |
| PaloAlto-N12 (2017-07-12) | `genetic_algorithm` | 0% | 100% | 0.3530 | 11.88 | 75.39 | 171.1 |
| PaloAlto-N12 (2017-07-12) | `greedy_edf` | 0% | 0% | 0.3656 | 13.90 | 75.39 | 0.3 |
| PaloAlto-N12 (2017-07-12) | `milp_highs` | 0% | 0% | 0.3775 | 0.00 | 0.00 | 16.4 |
| PaloAlto-N12 (2017-07-12) | `priority` | 0% | 0% | 0.3456 | 11.06 | 75.39 | 0.2 |
| PaloAlto-N12 (2017-07-12) | `pso` | 0% | 100% | 0.3627 | 13.49 | 75.39 | 107.2 |
| PaloAlto-N12 (2017-07-12) | `qubo_qaoa` | 0% | 100% | 0.3656 | 13.90 | 75.39 | 2716.9 |
| PaloAlto-N12 (2017-07-12) | `qubo_sa` | 0% | 100% | 0.3656 | 13.90 | 75.39 | 41.3 |
| PaloAlto-N8 (2017-07-20) | `genetic_algorithm` | 0% | 100% | 0.2979 | 7.47 | 45.79 | 130.4 |
| PaloAlto-N8 (2017-07-20) | `greedy_edf` | 0% | 0% | 0.3042 | 8.02 | 45.79 | 0.2 |
| PaloAlto-N8 (2017-07-20) | `milp_highs` | 0% | 0% | 0.3787 | 0.00 | 0.00 | 58.6 |
| PaloAlto-N8 (2017-07-20) | `priority` | 0% | 0% | 0.2917 | 6.88 | 45.79 | 0.2 |
| PaloAlto-N8 (2017-07-20) | `pso` | 0% | 100% | 0.2973 | 7.42 | 45.79 | 76.0 |
| PaloAlto-N8 (2017-07-20) | `qubo_qaoa` | 0% | 100% | 0.3042 | 8.02 | 45.79 | 2154.4 |
| PaloAlto-N8 (2017-07-20) | `qubo_sa` | 0% | 100% | 0.3042 | 8.02 | 45.79 | 30.1 |
