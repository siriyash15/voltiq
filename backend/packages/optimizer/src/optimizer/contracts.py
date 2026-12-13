"""Shared Phase 0 contracts and physical constants for the optimizer package."""

from enum import StrEnum

DEFAULT_SLOT_DURATION_MINUTES: int = 15
DEFAULT_HORIZON_START_TIME: str = "08:00"
DEFAULT_HORIZON_END_TIME: str = "18:00"
DEFAULT_HORIZON_SLOTS: int = 40
DEFAULT_POWER_LEVELS_KW: tuple[float, ...] = (0.0, 7.4, 11.0, 22.0)
MAX_QAOA_SUBPROBLEM_QUBITS: int = 12
MAX_QAOA_TOTAL_QUBITS: int = 400
MAX_SA_TOTAL_QUBITS: int = 25000


class DataSource(StrEnum):
    REAL = "real"
    SIMULATED = "simulated"
    SYNTHETIC = "synthetic"


class SolverId(StrEnum):
    GREEDY_EDF = "greedy_edf"
    PRIORITY = "priority"
    GENETIC_ALGORITHM = "genetic_algorithm"
    PSO = "pso"
    MILP_HIGHS = "milp_highs"
    QUBO_SA = "qubo_sa"
    QUBO_QAOA = "qubo_qaoa"
