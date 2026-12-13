# VoltIQ — Technical Specification & Phased Implementation Plan

> **Strict Workspace Boundary**: All new code, infrastructure, documentation, and scripts live exclusively inside `frontend/` and `backend/`. Existing workspace directories (`voltiq-api/`, `voltiq-web/`) must remain completely untouched.

---

## 1. Purpose & Core Principles

VoltIQ is a corporate-office EV charging scheduler designed to **fairly and rigorously compare classical and quantum-inspired optimization solvers** using real physical units, real datasets, real authentication/storage via Firebase Emulators and production Firebase, and reproducible benchmarks.

### Non-Negotiable Rules (Anti-Loophole Contract)
1. **No fake data in product code paths**: Mock/demo seed data lives exclusively under `backend/scripts/seed_*` and is explicitly labeled. Every dataset, forecast, tariff, and solar series carries `"source": "real" | "simulated" | "synthetic"`, and the frontend renders a data-source badge on every chart/dataset view.
2. **No hardcoded metrics, deltas, or percentages**: Every dashboard figure is computed dynamically from stored Firestore/dataset records via backend API endpoints. Empty collections render explicit empty states—never placeholder numbers.
3. **Dev and prod share the same code path**: Local development uses Firebase Emulators (Auth + Firestore). The backend verifies real Firebase ID tokens via `firebase-admin`. No self-issued JWT mock mode, no shared demo organization.
4. **Independent schedule validation & honest repair reporting**: Solvers cannot self-certify feasibility. One independent `validate_schedule()` function verifies every hard constraint. If an optional post-solver repair step is applied, the system reports both raw and repaired objective scores, sets `repaired = true`, and runs `validate_schedule()` on the repaired schedule.
5. **No stub returning fake success**: Any blocked or unimplemented dependency fails explicitly with a structured error.
6. **Evidence-gated phase completion**: A feature/phase is complete only when all unit, property, contract, and integration/e2e tests pass, with command output shown as evidence. All README/doc benchmark claims must be generated directly from reproducible CLI commands.
7. **OpenAPI-driven strict typing**: Frontend API types and client contracts are generated from the FastAPI OpenAPI schema (`openapi.json`). No hand-written API types. JSON payloads use `camelCase` everywhere via Pydantic `alias_generator=to_camel`.

---

## 2. Repository Layout (Mapped to `frontend/` and `backend/`)

```text
d:/os/
├── frontend/                         # React 19 + TypeScript (strict) + Vite + Tailwind v4
│   ├── src/
│   │   ├── api/                      # Generated OpenAPI types & typed fetch client (no manual API types)
│   │   ├── components/               # Shared UI components, DataSourceBadge, charts, layout shell
│   │   ├── hooks/                    # Auth context, TanStack Query wrappers
│   │   ├── lib/                      # Firebase client SDK (connects to Emulator in dev), utils
│   │   ├── pages/                    # Landing, Login/Register, Dashboard, Parking, Chargers, Employees,
│   │   │                             # Analytics, Optimization Lab, Energy, Simulation, Settings, Profile
│   │   └── main.tsx
│   ├── tests/e2e/                    # Playwright end-to-end tests
│   ├── package.json
│   ├── tsconfig.json
│   └── vite.config.ts
│
└── backend/                          # Python 3.12 monorepo + infra + docs + scripts
    ├── SPEC.md                       # This specification
    ├── pyproject.toml                # Workspace / tool config (ruff, mypy, pytest)
    ├── .env.example                  # Documented environment variables (no secrets)
    ├── docker-compose.yml            # Full stack: firebase-emulators, api, web, simulator
    ├── apps/
    │   └── api/                      # FastAPI application (REST API, Auth, Firestore repos, async jobs)
    ├── packages/
    │   ├── optimizer/                # Pure Python optimization engine (ZERO web/FastAPI/Firebase deps)
    │   ├── forecast/                 # Dataset adapters (ACN-Data, Palo Alto, Open-Meteo PV, ToU) + XGBoost
    │   └── simulator/                # ESP32 telemetry simulator (+ optional reference C++/MicroPython firmware)
    ├── infra/
    │   ├── firebase/
    │   │   ├── firebase.json         # Emulator ports (Auth 9099, Firestore 8080, UI 4000)
    │   │   ├── firestore.rules       # Org-scoped security rules
    │   │   ├── firestore.indexes.json
    │   │   └── Dockerfile            # Java + Firebase CLI emulator container
    │   └── rules-tests/              # Automated Firestore security rules tests against emulator
    ├── scripts/
    │   ├── seed_demo.py              # Clearly labeled synthetic/replay demo seeder (never imported by product code)
    │   ├── fetch_datasets.py         # Download & checksum-verify ACN-Data / Palo Alto / Open-Meteo snapshots
    │   └── export_openapi.py         # Export FastAPI OpenAPI schema for frontend codegen
    ├── docs/                         # Architecture, QUBO math, solver comparison & generated benchmark tables
    └── .github/                      # CI workflow definitions (mirrored or linked if repo root CI is enabled)
```

---

## 3. Technology Stack & Tooling

- **Frontend (`frontend/`)**:
  - React 19, TypeScript (`strict: true`), Vite, Tailwind CSS v4, React Router, TanStack Query, Recharts, Firebase JS SDK (`firebase/auth`), `openapi-typescript` (or `openapi-ts`) for schema generation.
  - Dark theme tokens:
    - Background: `#0F172A`
    - Primary: `#3B82F6`
    - Secondary: `#22C55E`
    - Accent: `#FACC15`
  - Quality: ESLint, TypeScript (`tsc --noEmit`), Playwright E2E.
- **Backend (`backend/`)**:
  - Python 3.12 (Docker & CI) with host compatibility verified on Python 3.12/3.13.
  - FastAPI, Pydantic v2 (`alias_generator=to_camel`, `populate_by_name=True`), Uvicorn, `firebase-admin`.
  - Standard API envelope:
    - Success: `{ "ok": true, "data": <T>, "meta": { "requestId": "...", "timestamp": "..." } }`
    - Error: `{ "ok": false, "error": { "code": "...", "message": "...", "details": ... }, "meta": { ... } }`
  - Optimizer (`packages/optimizer`): `highspy` (HiGHS MILP), `dwave-samplers` (Simulated Annealing), `qiskit` + `qiskit-aer` (QAOA simulation), `numpy`, `scipy`, `hypothesis`. Zero web dependencies.
  - Forecasting (`packages/forecast`): `scikit-learn`, `xgboost`, `pandas`, `numpy`.
  - GenAI Explanation (`apps/api/services/explanation`): `google-genai` (Gemini API) behind an abstract `Explainer` interface with a strict numeric fact-checker and deterministic template fallback.
  - Quality: `ruff` (lint + format), `mypy` (strict), `pytest`, `hypothesis`.

---

## 4. Domain Model (Physical Units)

### 4.1 Time Discretization
- **Slot duration**: $\Delta t = 15\text{ minutes} = 0.25\text{ h}$ (configurable via `slotDurationMinutes`, default `15`).
- **Default working-day horizon**: `08:00` to `18:00` local site time = **40 slots** ($t \in \{0, \dots, 39\}$), configurable per problem instance (`numSlots`, `horizonStart`).
- **Energy conversion**: Delivering power $P$ (kW) for one slot delivers $P \cdot \Delta t$ (kWh).

### 4.2 Entities
- **Vehicle ($v \in V$)**:
  - `vehicleId`: string
  - `batteryKwh`: float (> 0)
  - `arrivalSoc`: float in $[0, 1]$
  - `targetSoc`: float in $[\text{arrivalSoc}, 1]$
  - `arrivalSlot`: int $\in [0, T-1]$
  - `deadlineSlot`: int $\in [\text{arrivalSlot}+1, T]$ (exclusive end slot; vehicle is present in slots $[\text{arrivalSlot}, \text{deadlineSlot}-1]$)
  - `maxChargeKw`: float (> 0)
  - Derived energy required (kWh): $E_v^{\text{req}} = (\text{targetSoc}_v - \text{arrivalSoc}_v) \cdot \text{batteryKwh}_v$.
- **Station ($s \in S$)**:
  - `stationId`: string
  - `maxKw`: float (> 0)
  - `connectorType`: `"Type2" | "CCS" | "J1772" | "NACS"`
  - `lot`: string
- **Slot Context ($t \in \{0, \dots, T-1\}$)**:
  - `tariffPerKwh`: float ($\ge 0$, currency/kWh)
  - `solarKw`: float ($\ge 0$, PV forecast/actual kW available)
  - `gridImportLimitKw`: float (> 0, site transformer import cap)
  - `source`: `"real" | "simulated" | "synthetic"`
- **Discrete Power Levels**:
  - Default set: $\mathcal{L} = \{0.0, 7.4, 11.0, 22.0\}\text{ kW}$ (configurable per instance).
  - Effective feasible levels for pair $(v, s)$: $\{p \in \mathcal{L} : p \le \min(\text{maxChargeKw}_v, \text{maxKw}_s)\}$ (always includes `0.0`).
- **Decision Variable**:
  - $p_{v,s,t} \in \mathcal{L}$: kW delivered to vehicle $v$ at station $s$ during slot $t$.

### 4.3 Hard Constraints (Enforced by `validate_schedule()`)
1. **Valid discrete power & hardware caps**: $p_{v,s,t} \in \mathcal{L}$ and $p_{v,s,t} \le \min(\text{maxChargeKw}_v, \text{maxKw}_s)$.
2. **Presence window**: $p_{v,s,t} = 0$ if $t < \text{arrivalSlot}_v$ or $t \ge \text{deadlineSlot}_v$.
3. **At most one station per vehicle per slot**: $|\{s \in S : p_{v,s,t} > 0\}| \le 1\ \forall v, t$. (Optionally station-continuity constraint or switching counted cleanly—at minimum, strictly $\le 1$ station per slot).
4. **One vehicle per station per slot**: $|\{v \in V : p_{v,s,t} > 0\}| \le 1\ \forall s, t$.
5. **Station power cap**: $\sum_{v \in V} p_{v,s,t} \le \text{maxKw}_s\ \forall s, t$.
6. **Grid import limit**:
   $$\text{gridImport}_t = \max\left(0,\ \sum_{v,s} p_{v,s,t} - \text{solarKw}_t\right) \le \text{gridImportLimitKw}_t \quad \forall t.$$
7. **Energy need met by deadline (no silent shorting)**:
   $$E_v^{\text{deliv}} = \sum_{t=\text{arrivalSlot}_v}^{\text{deadlineSlot}_v - 1} \sum_{s \in S} p_{v,s,t} \cdot \Delta t \ge E_v^{\text{req}} - \varepsilon$$
   (with overshoot capped so delivered energy never exceeds battery capacity $(1 - \text{arrivalSoc}_v)\cdot \text{batteryKwh}_v$, or bounded by one discrete step tolerance if configured; specifically, any unmet energy $E_v^{\text{req}} - E_v^{\text{deliv}} > \varepsilon$ marks the schedule **infeasible** on energy fulfillment and reports `unmetEnergyKwhByVehicle` explicitly).

### 4.4 Independent Metrics & Scorer (`metrics.py`)
All 5 objectives are computed by a single `compute_metrics(problem, schedule)` module:
1. **Waiting Time (`avgWaitingSlots` / `totalWaitingMinutes`)**: Average elapsed slots between `arrivalSlot` and first active charging slot (or weighted completion/delay across present slots).
2. **Energy Cost (`totalEnergyCost`)**: $\sum_{t=0}^{T-1} \text{gridImport}_t \cdot \Delta t \cdot \text{tariffPerKwh}_t$ (solar self-consumption is zero marginal tariff cost).
3. **Peak Grid kW (`peakGridKw`)**: $\max_{t} \text{gridImport}_t$.
4. **Renewable Utilization (`renewableUtilization`)**:
   $$\frac{\sum_t \min(\text{totalLoad}_t, \text{solarKw}_t) \cdot \Delta t}{\sum_t \text{solarKw}_t \cdot \Delta t}$$
   (defined as `1.0` when total solar generation is `0`).
5. **Fairness — Jain's Index (`jainsFairnessIndex`)**:
   Computed over per-vehicle energy satisfaction ratios $r_v = \min(1.0, E_v^{\text{deliv}} / \max(E_v^{\text{req}}, \varepsilon))$:
   $$J(r) = \frac{(\sum_{v \in V} r_v)^2}{|V| \sum_{v \in V} r_v^2} \in \left[\frac{1}{|V|}, 1\right].$$

**Weighted-Sum Objective Score**:
Normalized scalar cost (lower is better) computed from configurable weights $w = (w_{\text{wait}}, w_{\text{cost}}, w_{\text{peak}}, w_{\text{ren}}, w_{\text{fair}})$ against reference bounds so all solvers are compared on one identical formula, alongside all 5 raw metrics.

---

## 5. Optimization Architecture (`packages/optimizer`)

Pure Python package with **zero web/API/Firebase dependencies**. Every solver implements a single `Solver` protocol:
`solve(problem: SchedulingProblem, config: SolverConfig) -> SolverResult`

### 5.1 Solvers (7 Total)
| Solver | Category | Objective Representation | Notes |
|---|---|---|---|
| `greedy_edf` | Classical Heuristic | Exact heuristic proxy (Earliest Deadline First) | Assigns available stations greedily by earliest `deadlineSlot`. |
| `priority` | Classical Heuristic | Weighted urgency + tariff + solar heuristic | Prioritizes high energy deficit / slack ratio during low-tariff or high-solar slots. |
| `genetic_algorithm` | Metaheuristic | Exact 5-term `compute_metrics` fitness + constraint penalty | Fixed seed, tournament selection, crossover, mutation, optional repair. |
| `pso` | Metaheuristic | Exact 5-term `compute_metrics` fitness + discrete rounding | Continuous particle velocities mapped to discrete $\mathcal{L}$, optional repair. |
| `milp_highs` | Exact Classical | Exact linear MILP formulation of waiting, energy cost, peak grid kW, solar utilization, and linearized fairness proxy (L1 deviation from mean satisfaction) | Uses `highspy`; guaranteed optimal on its linear objective within time limit; reports MIP gap. |
| `qubo_sa` | Quantum-Inspired | QUBO penalty encoding (see §5.2) | Uses `dwave-samplers` (`SimulatedAnnealingSampler`), rolling-horizon decomposition. |
| `qubo_qaoa` | Quantum Simulated | Same QUBO penalty encoding | Uses `qiskit` + `qiskit-aer` QAOA simulator (`p` layers, shots), rolling-horizon decomposition $\le 12$ qubits per window. |

### 5.2 QUBO Decomposition & Honest Representation
- **Rolling-horizon sub-problem decomposition**: At window step $w$, consider a short horizon slice (e.g., 2–3 slots) and top active vehicles/stations such that binary decision variables $x_{v,s,t,\ell} \in \{0,1\}$ (one-hot power level selection) fit strictly within **$\le 12$ qubits** per QUBO sub-problem.
- **Exact vs Approximate Representation**:
  - *Exact in QUBO*: Linear energy cost, solar offset up to linear demand, one-vehicle-per-station, one-station-per-vehicle, and discrete power choice (via quadratic penalties).
  - *Approximate in QUBO*: Peak grid kW (quadratic load-squaring $\sum_t (\sum_{v,s} p_{v,s,t} - \text{solar}_t)^2$ proxy), fairness (variance penalty across vehicle progress ratios instead of rational Jain's index), and grid import cap (soft quadratic slack penalty).
- **Telemetry & Provenance on Quantum/Annealing Results**:
  - `isSimulated: true` (explicitly labeled as classical simulation on Qiskit Aer / dwave-samplers, never real QPU).
  - Reports: `qubitsUsed`, `maxSubproblemQubits` ($\le 12$), `circuitDepth`, `shots`, `numSubproblems`, `wallTimeMs`.
- **Optional Repair**: If QUBO/GA/PSO violates a hard constraint, an explicit repair pass may run; if triggered, `repaired = true`, `rawScore`, `rawFeasible`, `repairedScore`, and `repairedFeasible` are all reported.

### 5.3 Property Tests (`hypothesis`)
- Randomly generated feasible & boundary problem instances.
- Every solver's output must either pass `validate_schedule(problem, schedule)` or be explicitly flagged `feasible = false` with concrete constraint violation records.
- MILP (`milp_highs`) optimal objective value on its own MILP objective must never be worse than any heuristic evaluated on the same MILP objective.

---

## 6. Data Adapters & ML Forecasting (`packages/forecast`)

### 6.1 Dataset Adapters (Unified `DatasetAdapter` Interface)
Every adapter returns standardized sessions + slot context with `provenance` (`datasetName`, `sourceUrl`, `fetchedAt`, `checksum`, `preprocessingSteps`, `source: "real" | "simulated" | "synthetic"`):
1. **ACN-Data Adapter** (Primary): Parses real Caltech/JPL ACN-Data JSON snapshots (static GitHub/public snapshot pinned with SHA-256 checksum). Maps arrival/departure times to 15-min slots, `kWhDelivered` & `doneChargingTime` to vehicle demand profiles.
2. **Palo Alto Adapter** (Secondary): Parses Palo Alto public EV charging CSV dataset, cleaning missing values and mapping port power & session durations.
3. **Solar PV Adapter**: Fetches or reads documented Open-Meteo GHI/DNI irradiance data and converts to PV power (kW) using a documented PV array model (rated kWp, efficiency, temperature derating). Synthetic fallback is strictly labeled `source = "synthetic"`.
4. **Tariff Adapter**: Time-of-Use (ToU) schedule table (off-peak, mid-peak, on-peak $/kWh).

### 6.2 Short-Term Demand & Peak Load Forecasting (XGBoost)
- Features: lag demand (1, 2, 4, 96 slots), rolling mean/max, time-of-day sin/cos, day-of-week, active plugged-in vehicles, historical arrival rate.
- **Strict time-based train/test split** (chronological cutoff, zero data leakage).
- **Evaluated against naive baselines** (persistence / seasonal same-slot-yesterday): reports **MAE** and **RMSE** for both short-term kW demand and peak load.
- **Versioned model artifact**: Saved with JSON metadata (`modelVersion`, `trainedAt`, `trainRange`, `testRange`, `metrics`, `baselineMetrics`, `featureNames`, `datasetProvenance`).
- Exposed via a `ForecastProvider` interface consumed directly by the optimizer.

---

## 7. Backend API, Auth, Firestore & Security Rules (`backend/apps/api`)

### 7.1 Authentication & Multi-Tenancy
- **Firebase Auth ID tokens** verified on every protected request using `firebase_admin.auth.verify_id_token`.
- Organization ID (`orgId`) and role (`admin | operator | employee`) are extracted **strictly from verified token custom claims** (`claims["orgId"]`, `claims["role"]`). Never trusted from request body/query/headers.
- Local development uses Firebase Auth + Firestore Emulators (`FIREBASE_AUTH_EMULATOR_HOST`, `FIRESTORE_EMULATOR_HOST`) — exact same verification code path as production.

### 7.2 Firestore Data Model & Security Rules
- Native Firestore `Timestamp` for all timestamps.
- Deterministic document IDs for time-series documents (e.g., `telemetry/{stationId}_{sequenceId}`, `slotMetrics/{orgId}_{date}_{slotIndex}`).
- Collections scoped under `/orgs/{orgId}/...` (stations, vehicles, employees, sessions, telemetry, optimizationRuns, forecasts, notifications, settings, devices).
- `firestore.rules` enforces `request.auth != null && request.auth.token.orgId == orgId` and role-based write controls.
- Automated emulator rules tests (`backend/infra/rules-tests/`) validate allow/deny matrices.

### 7.3 API Modules
1. `auth`: Token verification, `/auth/me`, org onboarding / claim sync endpoint (admin-gated).
2. `employees` (`users`): CRUD for corporate EV drivers within `orgId`.
3. `vehicles`: Vehicle fleet profiles (`batteryKwh`, `maxChargeKw`, `connectorType`, owner).
4. `stations`: Charger inventory (`maxKw`, `connectorType`, `lot`, device binding, status).
5. `sessions`: Explicit state machine (`REQUESTED -> AUTHORIZED -> CHARGING -> COMPLETED | INTERRUPTED | FAULTED`). Invalid transitions return `409 Conflict`.
6. `telemetry`:
   - Device ingestion endpoint authenticated by **per-device API key (SHA-256/bcrypt hashed in Firestore)** + **`sequenceId` monotonic replay protection** (duplicate or stale `sequenceId` rejected with `409`).
   - Writes into the exact same Firestore telemetry/station state collections the dashboard queries.
7. `optimization`: Async job submission (`POST /optimization/runs`), background worker execution, polling (`GET /optimization/runs/{runId}`), and multi-solver comparison view.
8. `forecasts`: Trigger/read versioned XGBoost forecast + solar/tariff context (`source` labeled).
9. `analytics`: Computed KPIs, cost/peak/fairness/renewable trends from stored runs & sessions (no hardcoded deltas).
10. `explanations`: Generates structured constraint & metric explanations for an optimization run.
11. `notifications`: System alerts (unmet deadlines, charger faults, peak grid warnings).
12. `settings`: Org-level grid import cap, ToU tariff table, solar array config, optimization weights.

---

## 8. ESP32 Telemetry Simulator (`backend/packages/simulator`)

- Python async process simulating physical EVSE behavior (voltage V, current A, active power kW, cumulative energy kWh, status, `vehicleConnected`, monotonic `sequenceId`, ISO/epoch timestamp).
- Authenticates using a provisioned per-device key and posts real HTTP payloads to `POST /api/v1/telemetry/ingest`.
- Supports fault injection, vehicle arrival/departure events, and multi-station simulation so the full live pipeline is testable end-to-end without physical hardware.
- Optional reference ESP32 C++/MicroPython sketch provided in `backend/packages/simulator/firmware_ref/` as a final reference artifact.

---

## 9. Explanation Layer (`apps/api/services/explanation`)

- Input to `Explainer`: **strictly structured facts** extracted from `ValidationResult` + `ScheduleMetrics` + binding constraints + per-vehicle charging allocations + comparison deltas.
- **Numeric Grounding Guard**: Post-generation validator extracts all numbers from the LLM output and asserts every number appears (within formatting tolerance) in the structured input facts. Any ungrounded/hallucinated number fails validation and falls back to the deterministic fact-only template.
- **Deterministic Fallback**: Active automatically when `GEMINI_API_KEY` is unset, producing clear, factual bulleted explanations from the same structured facts.

---

## 10. Frontend (`frontend/`)

- **Generated API client**: Produced from `backend/apps/api` OpenAPI schema; zero hand-written response/request interfaces.
- **Pages (12)**:
  1. `/` — Landing (product overview, honest architecture summary, CTA to login)
  2. `/login` — Login / Register (Firebase Auth email/password against emulator/prod)
  3. `/dashboard` — Live KPIs computed from stored sessions, telemetry, and latest optimization runs (with empty states when no data exists)
  4. `/parking` — Parking Overview (lot/bay occupancy & station assignments)
  5. `/chargers` — Charger inventory, live telemetry status, device key provisioning
  6. `/employees` — Employee & EV fleet management
  7. `/analytics` — Historical solver comparison, cost/peak/fairness/renewable charts with `DataSourceBadge`
  8. `/optimization` — Optimization Lab (select scenario/horizon/solvers, run async comparison, inspect raw vs repaired scores, quantum circuit stats, binding constraints & explanation)
  9. `/energy` — Grid limit, solar PV profile, ToU tariff & XGBoost demand forecast vs baseline
  10. `/simulation` — Simulator control & live telemetry stream monitor
  11. `/settings` — Site grid limit, ToU tariffs, solar parameters, objective weights
  12. `/profile` — Current user, org claims, role
- **UX States**: Every view implements explicit **Loading**, **Empty**, and **Error** states, plus `DataSourceBadge` (`live` / `replay` / `synthetic`) on every chart.

---

## 11. Benchmarking & Documentation (`backend/packages/optimizer/bench`, `backend/docs`)

- CLI command: `python -m optimizer.bench ...`
- Protocol:
  - $\ge 30$ random seeds per problem size across a size sweep (e.g., $N \in \{4, 8, 12, 20\}$ vehicles) + real ACN-Data & Palo Alto instances.
  - Identical problem instances fed to all 7 solvers.
  - Outputs CSV with raw metrics, weighted score, feasibility rate, repair rate, wall-clock runtime, and quantum telemetry (`qubits`, `circuitDepth`, `shots`).
  - Statistical analysis: 95% confidence intervals (bootstrap / t-CI) and paired **Wilcoxon signed-rank** tests comparing solvers.
  - Neutral scientific reporting: reports exact empirical results without assuming quantum advantage.
- Auto-generated Markdown tables/charts script populates `backend/docs/BENCHMARKS.md` and `backend/README.md` directly from the CSV output.

---

## 12. Phased Delivery Plan

Each phase ends with: **(a)** running all relevant tests & linters, **(b)** presenting command output evidence and known limitations, and **(c)** stopping for user review before starting the next phase.

- **Phase 0 — Scaffold + Contracts**:
  - Set up `backend/` Python workspace (`pyproject.toml`, `ruff`, `mypy`, `pytest`), `apps/api` skeleton with response envelope & error model + `to_camel` base schema, `packages/optimizer`, `packages/forecast`, `packages/simulator` skeletons.
  - Set up `frontend/` React 19 + Vite + Tailwind v4 (theme tokens) + TypeScript strict + ESLint + OpenAPI typegen script.
  - Set up `backend/infra/firebase/` emulator config + `.env.example` + initial `docker-compose.yml` structure.
  - **Exit Gate**: Lint/typecheck pass on both `frontend/` and `backend/`, OpenAPI schema exports and generates TS types cleanly.

- **Phase 1 — Domain Model + Metrics + Validator + Data Adapters**:
  - Implement `packages/optimizer/domain.py` (40 slots default 08:00–18:00, discrete levels `[0, 7.4, 11, 22]` kW, physical units), `metrics.py` (5 objectives + weighted score), `validator.py` (`validate_schedule()` checking all 7 hard constraints).
  - Implement `packages/forecast/adapters/` (ACN-Data adapter, Palo Alto adapter, Open-Meteo PV adapter, ToU tariff adapter, dataset provenance schema) + `scripts/fetch_datasets.py`.
  - **Exit Gate**: Unit tests for domain, metrics, validator edge cases, and dataset adapters pass.

- **Phase 2 — Solvers + Property Tests**:
  - Implement all 7 solvers behind `Solver` interface: `greedy_edf`, `priority`, `genetic_algorithm`, `pso`, `milp_highs`, `qubo_sa`, `qubo_qaoa` (rolling horizon $\le 12$ qubits on Qiskit Aer, explicit `isSimulated=true`, raw+repaired reporting).
  - Document exact vs approximate objective representations in `backend/docs/SOLVERS.md`.
  - Write `hypothesis` property tests verifying validator invariants and MILP optimality vs heuristics.
  - **Exit Gate**: All unit & Hypothesis property tests pass; `ruff` and `mypy` clean.

- **Phase 3 — Forecasting (ML)**:
  - Implement XGBoost short-term demand & peak load forecaster with chronological train/test split, naive baselines, MAE/RMSE comparison, versioned artifact serialization, and `ForecastProvider` interface.
  - **Exit Gate**: Training & evaluation tests pass on real ACN-Data/Palo Alto snapshots; metrics & artifact versioning verified.

- **Phase 4 — Backend API + Auth + Firestore + Security Rules**:
  - Implement Firebase Admin Auth token verification (custom claims `orgId`, `role`), Firestore repositories (native `Timestamp`, deterministic time-series IDs), and all 12 API modules including async optimization jobs and device-key + `sequenceId` telemetry ingestion.
  - Implement `firestore.rules` + `firestore.indexes.json` and automated emulator rules tests.
  - **Exit Gate**: API integration tests + Firestore rules tests pass against Firebase Emulators in Docker.

- **Phase 5 — Frontend**:
  - Generate TypeScript API client from backend OpenAPI schema.
  - Build all 12 pages with dark theme (`#0F172A`, `#3B82F6`, `#22C55E`, `#FACC15`), TanStack Query, Recharts, loading/empty/error states, and `DataSourceBadge` on every chart.
  - **Exit Gate**: `tsc --noEmit`, ESLint, production Vite build, and component/route smoke checks pass.

- **Phase 6 — Simulator + Live Pipeline**:
  - Build `packages/simulator` ESP32 telemetry simulator + `scripts/seed_demo.py` (clearly labeled).
  - Verify live end-to-end telemetry ingestion -> Firestore -> dashboard/chargers UI updates + optional reference ESP32 firmware sketch.
  - **Exit Gate**: Simulator integration tests + full `docker compose up` smoke test pass.

- **Phase 7 — Explanation Layer**:
  - Implement Gemini `Explainer` + strict numeric-grounding verifier + deterministic template fallback.
  - Integrate into Optimization Lab UI and `/explanations` endpoint.
  - **Exit Gate**: Unit tests for fact grounding (including hallucinated-number rejection) and fallback mode pass.

- **Phase 8 — Benchmarking + Docs + CI + E2E**:
  - Implement `bench` CLI ($\ge 30$ seeds/size, size sweep, real dataset runs, CSV, 95% CIs, Wilcoxon signed-rank), auto-generate `docs/BENCHMARKS.md` and `backend/README.md`.
  - Write Playwright E2E test (`login -> dashboard shows data -> run optimization -> see compared results`).
  - Finalize Docker Compose + CI workflow + security/secret checks.
  - **Exit Gate**: Full test suite, Playwright E2E, `docker compose up`, and reproducible benchmark commands all pass.
