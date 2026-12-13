"""Phase 7 tests for structured fact extraction, numeric grounding & deterministic fallback."""

from __future__ import annotations

from datetime import UTC, datetime

from app.core.schemas import DataSource
from app.models.domain import (
    AllocationItem,
    OptimizationMetricsSummary,
    OptimizationRunRecord,
    OptimizationRunStatus,
    QuantumTelemetrySummary,
    SolverResultSummary,
)
from app.services.explanation import (
    DeterministicExplainer,
    explain_optimization_run,
    extract_run_facts,
    verify_numeric_grounding,
)
from optimizer.contracts import SolverId


def _sample_run() -> OptimizationRunRecord:
    now = datetime.now(tz=UTC)
    return OptimizationRunRecord(
        run_id="run-exp-1",
        status=OptimizationRunStatus.COMPLETED,
        problem_id="run-exp-1",
        data_source=DataSource.REAL,
        vehicle_count=2,
        station_count=2,
        num_slots=8,
        requested_solvers=[SolverId.GREEDY_EDF, SolverId.MILP_HIGHS, SolverId.QUBO_QAOA],
        best_solver_id=SolverId.MILP_HIGHS,
        created_at=now,
        completed_at=now,
        results=[
            SolverResultSummary(
                solver_id=SolverId.GREEDY_EDF,
                feasible=True,
                repaired=False,
                metrics=OptimizationMetricsSummary(
                    avg_waiting_slots=0.5,
                    total_waiting_minutes=15.0,
                    total_energy_cost=4.20,
                    peak_grid_kw=18.4,
                    renewable_utilization=0.60,
                    jains_fairness_index=1.0,
                    total_energy_delivered_kwh=14.8,
                    total_energy_requested_kwh=14.8,
                    weighted_score=0.3100,
                ),
                wall_time_ms=1.2,
            ),
            SolverResultSummary(
                solver_id=SolverId.MILP_HIGHS,
                feasible=True,
                repaired=False,
                metrics=OptimizationMetricsSummary(
                    avg_waiting_slots=0.0,
                    total_waiting_minutes=0.0,
                    total_energy_cost=3.10,
                    peak_grid_kw=11.0,
                    renewable_utilization=0.85,
                    jains_fairness_index=1.0,
                    total_energy_delivered_kwh=14.8,
                    total_energy_requested_kwh=14.8,
                    weighted_score=0.2200,
                ),
                wall_time_ms=14.5,
                allocations=[
                    AllocationItem(
                        vehicle_id="EV-1", station_id="ST-01", slot_index=0, power_kw=11.0
                    ),
                    AllocationItem(
                        vehicle_id="EV-1", station_id="ST-01", slot_index=1, power_kw=11.0
                    ),
                    AllocationItem(
                        vehicle_id="EV-2", station_id="ST-02", slot_index=2, power_kw=7.4
                    ),
                ],
            ),
            SolverResultSummary(
                solver_id=SolverId.QUBO_QAOA,
                feasible=True,
                repaired=True,
                raw_feasible=False,
                raw_metrics=OptimizationMetricsSummary(
                    avg_waiting_slots=1.0,
                    total_waiting_minutes=30.0,
                    total_energy_cost=3.80,
                    peak_grid_kw=14.0,
                    renewable_utilization=0.70,
                    jains_fairness_index=0.92,
                    total_energy_delivered_kwh=11.1,
                    total_energy_requested_kwh=14.8,
                    weighted_score=0.3900,
                ),
                metrics=OptimizationMetricsSummary(
                    avg_waiting_slots=0.5,
                    total_waiting_minutes=15.0,
                    total_energy_cost=3.40,
                    peak_grid_kw=14.0,
                    renewable_utilization=0.75,
                    jains_fairness_index=1.0,
                    total_energy_delivered_kwh=14.8,
                    total_energy_requested_kwh=14.8,
                    weighted_score=0.2650,
                ),
                wall_time_ms=420.0,
                quantum_telemetry=QuantumTelemetrySummary(
                    is_simulated=True,
                    qubits_used=16,
                    max_subproblem_qubits=8,
                    circuit_depth=14,
                    shots=128,
                    num_subproblems=2,
                ),
            ),
        ],
    )


class _HallucinatingMockExplainer:
    provider_name = "mock-hallucinating-llm"

    def generate_text(self, facts: list[object]) -> str:
        _ = facts
        return "milp_highs reduced energy cost to $3.10 and saved 99.7% with 42 chargers."


class _GroundedMockExplainer:
    provider_name = "mock-grounded-llm"

    def generate_text(self, facts: list[object]) -> str:
        _ = facts
        return (
            "Run run-exp-1 evaluated 3 solvers across 2 vehicles and 8 slots. "
            "milp_highs achieved weightedScore 0.2200 and energyCostUsd 3.10, "
            "saving 1.10 compared to greedy_edf while qubo_qaoa used simulated 8 qubits."
        )


def test_deterministic_fallback_when_no_api_key(monkeypatch: object) -> None:
    _ = monkeypatch
    run = _sample_run()
    provider, grounded, summary, facts = explain_optimization_run(run)
    assert provider == "deterministic-fallback"
    assert grounded is True
    assert "milp_highs" in summary
    assert "isSimulated=True" in summary
    ok, ungrounded = verify_numeric_grounding(summary, facts)
    assert ok is True, ungrounded


def test_grounding_guard_rejects_hallucinated_numbers_and_falls_back() -> None:
    run = _sample_run()
    facts = extract_run_facts(run)
    hallucinated = _HallucinatingMockExplainer().generate_text(facts)  # type: ignore[arg-type]
    ok, ungrounded = verify_numeric_grounding(hallucinated, facts)
    assert ok is False
    assert "99.7" in ungrounded
    assert "42" in ungrounded

    provider, grounded, summary, _ = explain_optimization_run(
        run,
        explainer=_HallucinatingMockExplainer(),  # type: ignore[arg-type]
    )
    assert provider == "deterministic-fallback-ungrounded"
    assert grounded is True
    assert "99.7" not in summary


def test_grounded_llm_output_passes_and_preserves_provider() -> None:
    run = _sample_run()
    provider, grounded, summary, facts = explain_optimization_run(
        run,
        explainer=_GroundedMockExplainer(),  # type: ignore[arg-type]
    )
    assert provider == "mock-grounded-llm"
    assert grounded is True
    assert "3.10" in summary
    assert DeterministicExplainer().provider_name == "deterministic-fallback"
    assert len(facts) >= 8
