"""VoltIQ forecasting & dataset adapter package."""

from forecast.adapters import (
    COMMERCIAL_TOU_WEEKDAY,
    AcnDataAdapter,
    DatasetAdapter,
    DatasetProvenance,
    OpenMeteoPvAdapter,
    PaloAltoAdapter,
    ProblemBuildConfig,
    PvArrayConfig,
    SlotSeries,
    StandardizedDataset,
    StandardizedSession,
    TimeOfUseTariffAdapter,
    TouPeriod,
    sessions_to_scheduling_problem,
    synthetic_clear_sky_pv,
)
from forecast.features import (
    FEATURE_COLUMNS,
    PreparedTimeSeries,
    build_supervised_features,
    features_for_timestamp,
    sessions_to_slot_frame,
)
from forecast.model import (
    ForecastTrainingReport,
    RegressionMetrics,
    train_xgboost_forecaster,
)
from forecast.provider import (
    DemandForecastSeries,
    ForecastProvider,
    NaivePersistenceForecastProvider,
    XgboostForecastProvider,
    apply_demand_forecast_to_problem,
    load_versioned_forecaster,
)

__version__ = "0.1.0"

__all__ = [
    "COMMERCIAL_TOU_WEEKDAY",
    "FEATURE_COLUMNS",
    "AcnDataAdapter",
    "DatasetAdapter",
    "DatasetProvenance",
    "DemandForecastSeries",
    "ForecastProvider",
    "ForecastTrainingReport",
    "NaivePersistenceForecastProvider",
    "OpenMeteoPvAdapter",
    "PaloAltoAdapter",
    "PreparedTimeSeries",
    "ProblemBuildConfig",
    "PvArrayConfig",
    "RegressionMetrics",
    "SlotSeries",
    "StandardizedDataset",
    "StandardizedSession",
    "TimeOfUseTariffAdapter",
    "TouPeriod",
    "XgboostForecastProvider",
    "__version__",
    "apply_demand_forecast_to_problem",
    "build_supervised_features",
    "features_for_timestamp",
    "load_versioned_forecaster",
    "sessions_to_scheduling_problem",
    "sessions_to_slot_frame",
    "synthetic_clear_sky_pv",
    "train_xgboost_forecaster",
]
