"""Solver registry and exports for all 7 VoltIQ classical and quantum-inspired optimizers."""

from __future__ import annotations

from optimizer.contracts import SolverId
from optimizer.solvers.base import Solver, finalize_solver_result, repair_schedule
from optimizer.solvers.heuristics import GreedyEdfSolver, PrioritySolver
from optimizer.solvers.metaheuristics import GeneticAlgorithmSolver, PsoSolver
from optimizer.solvers.milp import MilpHighsSolver, compute_milp_objective
from optimizer.solvers.qubo import (
    QuboQaoaSolver,
    QuboSimulatedAnnealingSolver,
    estimate_qubo_qubits,
)

ALL_SOLVER_CLASSES: dict[SolverId, type[Solver]] = {
    SolverId.GREEDY_EDF: GreedyEdfSolver,
    SolverId.PRIORITY: PrioritySolver,
    SolverId.GENETIC_ALGORITHM: GeneticAlgorithmSolver,
    SolverId.PSO: PsoSolver,
    SolverId.MILP_HIGHS: MilpHighsSolver,
    SolverId.QUBO_SA: QuboSimulatedAnnealingSolver,
    SolverId.QUBO_QAOA: QuboQaoaSolver,
}


def get_solver(solver_id: SolverId) -> Solver:
    """Instantiate a solver by its SolverId."""
    cls = ALL_SOLVER_CLASSES[solver_id]
    return cls()


def list_solvers() -> list[Solver]:
    """Return fresh instances of all 7 supported solvers."""
    return [cls() for cls in ALL_SOLVER_CLASSES.values()]


__all__ = [
    "ALL_SOLVER_CLASSES",
    "GeneticAlgorithmSolver",
    "GreedyEdfSolver",
    "MilpHighsSolver",
    "PrioritySolver",
    "PsoSolver",
    "QuboQaoaSolver",
    "QuboSimulatedAnnealingSolver",
    "Solver",
    "compute_milp_objective",
    "estimate_qubo_qubits",
    "finalize_solver_result",
    "get_solver",
    "list_solvers",
    "repair_schedule",
]
