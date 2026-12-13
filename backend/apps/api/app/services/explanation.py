"""Structured-fact extraction, Gemini Explainer interface, numeric grounding guard & fallback."""

from __future__ import annotations

import json
import math
import re
from typing import Protocol

from google import genai
from google.genai import types

from app.core.config import get_settings
from app.models.domain import (
    ExplanationFactItem,
    OptimizationRunRecord,
    SolverExecutionStatus,
    SolverResultSummary,
)

# Matches standalone numeric literals (not embedded inside alphanumeric IDs like EV-1 or ST-01)
_NUMBER_RE = re.compile(r"(?<![A-Za-z0-9_-])[-+]?\d+(?:\.\d+)?(?![A-Za-z0-9_-])")
_ANY_DIGITS_RE = re.compile(r"[-+]?\d+(?:\.\d+)?")


class Explainer(Protocol):
    """Interface for optimization run explainers."""

    @property
    def provider_name(self) -> str: ...

    def generate_text(self, facts: list[ExplanationFactItem]) -> str: ...


def extract_run_facts(run: OptimizationRunRecord) -> list[ExplanationFactItem]:
    """Extract strictly verifiable structured facts from an OptimizationRunRecord."""
    facts: list[ExplanationFactItem] = [
        ExplanationFactItem(category="run", label="runId", value=run.run_id),
        ExplanationFactItem(category="run", label="status", value=run.status.value),
        ExplanationFactItem(category="run", label="dataSource", value=run.data_source.value),
        ExplanationFactItem(category="run", label="vehicleCount", value=str(run.vehicle_count)),
        ExplanationFactItem(category="run", label="stationCount", value=str(run.station_count)),
        ExplanationFactItem(category="run", label="numSlots", value=str(run.num_slots)),
        ExplanationFactItem(
            category="run",
            label="solversEvaluated",
            value=str(len(run.results)),
        ),
    ]

    if run.best_solver_id is not None:
        facts.append(
            ExplanationFactItem(
                category="winner",
                label="bestFeasibleSolver",
                value=run.best_solver_id.value,
            )
        )

    best_res: SolverResultSummary | None = (
        next((r for r in run.results if r.solver_id == run.best_solver_id), None)
        if run.best_solver_id is not None
        else None
    )
    baseline_res: SolverResultSummary | None = next(
        (r for r in run.results if r.solver_id.value == "greedy_edf"),
        None,
    )

    for res in run.results:
        if res.status != SolverExecutionStatus.DONE or res.metrics is None:
            reason = res.skip_reason or res.error_message or res.notes or res.status.value
            facts.append(
                ExplanationFactItem(
                    category="solver",
                    label=res.solver_id.value,
                    value=f"status={res.status.value}, reason={reason}",
                )
            )
            continue
        facts.append(
            ExplanationFactItem(
                category="solver",
                label=res.solver_id.value,
                value=(
                    f"feasible={res.feasible}, repaired={res.repaired}, "
                    f"weightedScore={res.metrics.weighted_score:.4f}, "
                    f"energyCostUsd={res.metrics.total_energy_cost:.2f}, "
                    f"peakGridKw={res.metrics.peak_grid_kw:.2f}, "
                    f"renewablePct={res.metrics.renewable_utilization * 100:.1f}%, "
                    f"jainsFairness={res.metrics.jains_fairness_index:.4f}, "
                    f"avgWaitMin={res.metrics.total_waiting_minutes:.1f}, "
                    f"wallTimeMs={res.wall_time_ms:.1f}, "
                    f"violations={res.violation_count}"
                ),
            )
        )
        if res.repaired and res.raw_metrics is not None:
            facts.append(
                ExplanationFactItem(
                    category="constraint",
                    label=f"{res.solver_id.value}:repair",
                    value=(
                        f"rawFeasible={res.raw_feasible}, "
                        f"rawScore={res.raw_metrics.weighted_score:.4f}, "
                        f"repairedScore={res.metrics.weighted_score:.4f}"
                    ),
                )
            )
        if res.unmet_energy_kwh_by_vehicle:
            unmet_parts = ", ".join(
                f"{vid}={kwh:.2f}kWh"
                for vid, kwh in sorted(res.unmet_energy_kwh_by_vehicle.items())
            )
            facts.append(
                ExplanationFactItem(
                    category="constraint",
                    label=f"{res.solver_id.value}:unmetEnergy",
                    value=unmet_parts,
                )
            )
        if res.quantum_telemetry is not None:
            qt = res.quantum_telemetry
            facts.append(
                ExplanationFactItem(
                    category="quantum",
                    label=f"{res.solver_id.value}:telemetry",
                    value=(
                        f"isSimulated={qt.is_simulated}, "
                        f"maxSubproblemQubits={qt.max_subproblem_qubits}, "
                        f"totalQubits={qt.qubits_used}, "
                        f"circuitDepth={qt.circuit_depth}, "
                        f"shots={qt.shots}, "
                        f"subproblems={qt.num_subproblems}"
                    ),
                )
            )

    # Binding / per-vehicle allocation facts from best feasible solver (or first completed result)
    focus_res = best_res or next(
        (
            r
            for r in run.results
            if r.status == SolverExecutionStatus.DONE and r.metrics is not None
        ),
        None,
    )
    if focus_res is not None:
        per_vehicle_kwh: dict[str, float] = {}
        per_vehicle_slots: dict[str, int] = {}
        per_vehicle_peak_kw: dict[str, float] = {}
        slot_load_kw: dict[int, float] = {}

        for alloc in focus_res.allocations:
            if alloc.power_kw <= 0:
                continue
            per_vehicle_kwh[alloc.vehicle_id] = (
                per_vehicle_kwh.get(alloc.vehicle_id, 0.0) + alloc.power_kw * 0.25
            )
            per_vehicle_slots[alloc.vehicle_id] = per_vehicle_slots.get(alloc.vehicle_id, 0) + 1
            per_vehicle_peak_kw[alloc.vehicle_id] = max(
                per_vehicle_peak_kw.get(alloc.vehicle_id, 0.0),
                alloc.power_kw,
            )
            slot_load_kw[alloc.slot_index] = (
                slot_load_kw.get(alloc.slot_index, 0.0) + alloc.power_kw
            )

        for vid in sorted(per_vehicle_kwh):
            facts.append(
                ExplanationFactItem(
                    category="vehicle",
                    label=f"{focus_res.solver_id.value}:{vid}",
                    value=(
                        f"deliveredKwh={per_vehicle_kwh[vid]:.2f}, "
                        f"activeSlots={per_vehicle_slots[vid]}, "
                        f"maxAssignedKw={per_vehicle_peak_kw[vid]:.1f}"
                    ),
                )
            )
        if slot_load_kw:
            peak_slot = max(slot_load_kw, key=lambda s: slot_load_kw[s])
            facts.append(
                ExplanationFactItem(
                    category="constraint",
                    label="peakSlotLoad",
                    value=(
                        f"slot={peak_slot}, totalLoadKw={slot_load_kw[peak_slot]:.1f}, "
                        f"activeSlotsUsed={len(slot_load_kw)}"
                    ),
                )
            )

    # Metric deltas between best feasible solver and greedy_edf baseline
    if (
        best_res is not None
        and best_res.metrics is not None
        and baseline_res is not None
        and baseline_res.metrics is not None
        and best_res.solver_id != baseline_res.solver_id
    ):
        score_delta = best_res.metrics.weighted_score - baseline_res.metrics.weighted_score
        cost_delta = best_res.metrics.total_energy_cost - baseline_res.metrics.total_energy_cost
        peak_delta = best_res.metrics.peak_grid_kw - baseline_res.metrics.peak_grid_kw
        ren_delta_pct = (
            best_res.metrics.renewable_utilization - baseline_res.metrics.renewable_utilization
        ) * 100.0
        facts.append(
            ExplanationFactItem(
                category="delta",
                label=f"{best_res.solver_id.value}_vs_greedy_edf",
                value=(
                    f"scoreDelta={score_delta:+.4f}, "
                    f"costDeltaUsd={cost_delta:+.2f}, "
                    f"peakDeltaKw={peak_delta:+.2f}, "
                    f"renewableDeltaPct={ren_delta_pct:+.1f}%"
                ),
            )
        )

    return facts


def _extract_fact_numbers(facts: list[ExplanationFactItem]) -> tuple[list[float], set[str]]:
    nums: list[float] = []
    known_ids: set[str] = set()
    for fact in facts:
        for text in (fact.label, fact.value):
            for token in re.findall(r"[A-Za-z0-9_-]+", text):
                if any(ch.isalpha() for ch in token) and any(ch.isdigit() for ch in token):
                    known_ids.add(token)
            for match in _ANY_DIGITS_RE.findall(text):
                val = float(match)
                if math.isfinite(val):
                    nums.append(val)
                    nums.append(abs(val))
    return nums, known_ids


def verify_numeric_grounding(
    text: str,
    facts: list[ExplanationFactItem],
    *,
    tolerance: float = 1e-2,
) -> tuple[bool, list[str]]:
    """Verify every number emitted in `text` appears in `facts` within rounding tolerance."""
    fact_nums, known_ids = _extract_fact_numbers(facts)

    # Remove exact alphanumeric identifiers that also appear in facts (e.g. ST-01, run-abc123)
    cleaned = text
    for ident in sorted(known_ids, key=len, reverse=True):
        cleaned = cleaned.replace(ident, " ")

    ungrounded: list[str] = []
    for raw_num in _NUMBER_RE.findall(cleaned):
        val = float(raw_num)
        matched = any(abs(val - fn) <= max(tolerance, abs(fn) * 1e-4) for fn in fact_nums)
        if not matched:
            ungrounded.append(raw_num)

    return len(ungrounded) == 0, ungrounded


class DeterministicExplainer:
    """Deterministic template explainer strictly restating structured facts."""

    def __init__(self, provider_name: str = "deterministic-fallback") -> None:
        self._provider_name = provider_name

    @property
    def provider_name(self) -> str:
        return self._provider_name

    def generate_text(self, facts: list[ExplanationFactItem]) -> str:
        fact_map = {(f.category, f.label): f.value for f in facts}
        run_id = fact_map.get(("run", "runId"), "unknown")
        v_count = fact_map.get(("run", "vehicleCount"), "0")
        s_count = fact_map.get(("run", "stationCount"), "0")
        slots = fact_map.get(("run", "numSlots"), "0")
        solver_count = fact_map.get(("run", "solversEvaluated"), "0")
        winner = fact_map.get(("winner", "bestFeasibleSolver"))

        parts: list[str] = [
            f"Run {run_id} evaluated {solver_count} solvers across {v_count} vehicles, "
            f"{s_count} stations, and {slots} slots."
        ]
        if winner:
            winner_metrics = fact_map.get(("solver", winner), "")
            parts.append(f"Best feasible solver: {winner} ({winner_metrics}).")
        else:
            parts.append("No solver produced a feasible schedule satisfying all hard constraints.")

        deltas = [f for f in facts if f.category == "delta"]
        for d in deltas:
            parts.append(f"Comparison {d.label}: {d.value}.")

        repairs = [f for f in facts if f.category == "constraint" and f.label.endswith(":repair")]
        if repairs:
            rep_str = "; ".join(f"{r.label} ({r.value})" for r in repairs)
            parts.append(f"Repair applied: {rep_str}.")

        unmet = [
            f for f in facts if f.category == "constraint" and f.label.endswith(":unmetEnergy")
        ]
        if unmet:
            unmet_str = "; ".join(f"{u.label}: {u.value}" for u in unmet)
            parts.append(f"Unmet energy constraints: {unmet_str}.")

        quantum = [f for f in facts if f.category == "quantum"]
        if quantum:
            q_str = "; ".join(f"{q.label}: {q.value}" for q in quantum)
            parts.append(f"Simulated quantum telemetry: {q_str}.")

        return " ".join(parts)


class GeminiExplainer:
    """Gemini API explainer constrained strictly to structured facts."""

    def __init__(self, *, api_key: str, model: str) -> None:
        self._client = genai.Client(api_key=api_key)
        self._model = model

    @property
    def provider_name(self) -> str:
        return f"gemini:{self._model}"

    def generate_text(self, facts: list[ExplanationFactItem]) -> str:
        facts_json = json.dumps(
            [{"category": f.category, "label": f.label, "value": f.value} for f in facts],
            indent=2,
        )
        prompt = (
            "Summarize this EV charging optimization run in 3-5 concise sentences.\n"
            "STRICT RULES:\n"
            "1. Only restate facts from the JSON list below.\n"
            "2. Every single number you write MUST appear verbatim in the JSON facts below.\n"
            "3. Do NOT invent deltas, percentages, or hardware claims; if quantum telemetry "
            "has isSimulated=True, state that it is simulated.\n\n"
            f"STRUCTURED FACTS:\n{facts_json}"
        )
        response = self._client.models.generate_content(
            model=self._model,
            contents=prompt,
            config=types.GenerateContentConfig(temperature=0.1, max_output_tokens=350),
        )
        return (response.text or "").strip()


def explain_optimization_run(
    run: OptimizationRunRecord,
    *,
    explainer: Explainer | None = None,
) -> tuple[str, bool, str, list[ExplanationFactItem]]:
    """Generate a numerically grounded explanation with deterministic fallback."""
    facts = extract_run_facts(run)
    fallback = DeterministicExplainer()

    if explainer is None:
        settings = get_settings()
        if settings.gemini_api_key:
            explainer = GeminiExplainer(
                api_key=settings.gemini_api_key,
                model=settings.gemini_model,
            )
        else:
            return (
                fallback.provider_name,
                True,
                fallback.generate_text(facts),
                facts,
            )

    try:
        candidate = explainer.generate_text(facts)
    except Exception:
        return (
            "deterministic-fallback-on-error",
            True,
            fallback.generate_text(facts),
            facts,
        )

    if not candidate:
        return (
            "deterministic-fallback-empty",
            True,
            fallback.generate_text(facts),
            facts,
        )

    grounded, _ungrounded = verify_numeric_grounding(candidate, facts)
    if not grounded:
        return (
            "deterministic-fallback-ungrounded",
            True,
            fallback.generate_text(facts),
            facts,
        )

    return explainer.provider_name, True, candidate, facts
