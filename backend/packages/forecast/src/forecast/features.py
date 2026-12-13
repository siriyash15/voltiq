"""Time-series resampling and causal feature engineering for EV demand forecasting."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np
import pandas as pd

from forecast.adapters.base import StandardizedDataset

FEATURE_COLUMNS: tuple[str, ...] = (
    "hour_sin",
    "hour_cos",
    "dow_sin",
    "dow_cos",
    "is_weekend",
    "lag_1",
    "lag_2",
    "lag_4",
    "lag_96",
    "rolling_mean_4",
    "rolling_max_4",
    "rolling_mean_16",
    "active_sessions_lag_1",
    "arrivals_lag_1",
)


@dataclass(frozen=True)
class PreparedTimeSeries:
    frame: pd.DataFrame
    feature_columns: tuple[str, ...]
    demand_target_col: str
    peak_target_col: str


def sessions_to_slot_frame(
    dataset: StandardizedDataset,
    *,
    slot_duration_minutes: int = 15,
    max_days: int | None = None,
) -> pd.DataFrame:
    """Aggregate standardized sessions into a dense uniform 15-minute slot DataFrame."""
    if not dataset.sessions:
        raise ValueError("Cannot build time series from empty dataset")

    sessions = list(dataset.sessions)
    if max_days is not None and max_days > 0:
        # Take the most recent contiguous window of `max_days` for fast/focused training
        latest_end = max(s.departure_time for s in sessions)
        cutoff = latest_end - timedelta(days=max_days)
        sessions = [s for s in sessions if s.departure_time >= cutoff]
        if not sessions:
            raise ValueError("No sessions found within max_days window")

    min_ts = min(s.arrival_time for s in sessions)
    max_ts = max(s.departure_time for s in sessions)

    # Align grid start/end to exact 15-minute boundaries
    start_ts = min_ts.replace(
        minute=(min_ts.minute // slot_duration_minutes) * slot_duration_minutes,
        second=0,
        microsecond=0,
    )
    end_ts = max_ts.replace(
        minute=(max_ts.minute // slot_duration_minutes) * slot_duration_minutes,
        second=0,
        microsecond=0,
    ) + timedelta(minutes=slot_duration_minutes)

    step_sec = slot_duration_minutes * 60.0
    n_slots = max(1, math.ceil((end_ts - start_ts).total_seconds() / step_sec))

    demand_kw = np.zeros(n_slots, dtype=float)
    active_sessions = np.zeros(n_slots, dtype=float)
    arrivals = np.zeros(n_slots, dtype=float)

    for sess in sessions:
        charge_end = (
            sess.done_charging_time
            if sess.done_charging_time is not None and sess.done_charging_time > sess.arrival_time
            else sess.departure_time
        )
        raw_arr = int((sess.arrival_time - start_ts).total_seconds() // step_sec)
        arr_idx = max(0, min(n_slots - 1, raw_arr))
        dep_idx = max(
            arr_idx + 1,
            min(n_slots, math.ceil((sess.departure_time - start_ts).total_seconds() / step_sec)),
        )
        chg_end_idx = max(
            arr_idx + 1,
            min(n_slots, math.ceil((charge_end - start_ts).total_seconds() / step_sec)),
        )

        arrivals[arr_idx] += 1.0
        active_sessions[arr_idx:dep_idx] += 1.0

        active_charge_slots = max(1, chg_end_idx - arr_idx)
        slot_hours = slot_duration_minutes / 60.0
        avg_kw = min(
            sess.max_power_kw,
            sess.energy_delivered_kwh / (active_charge_slots * slot_hours),
        )
        demand_kw[arr_idx:chg_end_idx] += avg_kw

    timestamps = [start_ts + timedelta(minutes=slot_duration_minutes * i) for i in range(n_slots)]
    return pd.DataFrame(
        {
            "timestamp": pd.DatetimeIndex(timestamps),
            "demand_kw": np.round(demand_kw, 4),
            "active_sessions": active_sessions,
            "arrivals": arrivals,
        }
    )


def build_supervised_features(
    slot_df: pd.DataFrame,
    *,
    peak_horizon_slots: int = 4,
) -> PreparedTimeSeries:
    """Create strictly causal lag/rolling/calendar features and demand/peak targets."""
    df = slot_df.sort_values("timestamp").reset_index(drop=True).copy()
    ts = pd.to_datetime(df["timestamp"], utc=True)

    hours = ts.dt.hour + ts.dt.minute / 60.0
    dow = ts.dt.dayofweek
    df["hour_sin"] = np.sin(2.0 * np.pi * hours / 24.0)
    df["hour_cos"] = np.cos(2.0 * np.pi * hours / 24.0)
    df["dow_sin"] = np.sin(2.0 * np.pi * dow / 7.0)
    df["dow_cos"] = np.cos(2.0 * np.pi * dow / 7.0)
    df["is_weekend"] = (dow >= 5).astype(float)

    demand = df["demand_kw"].astype(float)
    df["lag_1"] = demand.shift(1)
    df["lag_2"] = demand.shift(2)
    df["lag_4"] = demand.shift(4)
    df["lag_96"] = demand.shift(96)
    df["rolling_mean_4"] = demand.shift(1).rolling(window=4, min_periods=1).mean()
    df["rolling_max_4"] = demand.shift(1).rolling(window=4, min_periods=1).max()
    df["rolling_mean_16"] = demand.shift(1).rolling(window=16, min_periods=1).mean()
    df["active_sessions_lag_1"] = df["active_sessions"].shift(1)
    df["arrivals_lag_1"] = df["arrivals"].shift(1)

    # Target 1: current slot demand_kw (forecasted purely from t-1 and earlier lags)
    df["target_demand_kw"] = demand
    # Target 2: forward rolling peak demand over [t, t + peak_horizon_slots - 1]
    forward_peak = (
        demand.iloc[::-1]
        .rolling(window=peak_horizon_slots, min_periods=1)
        .max()
        .iloc[::-1]
    )
    df["target_peak_kw"] = forward_peak

    # Drop rows without complete causal lag history
    df = df.dropna(subset=[*FEATURE_COLUMNS, "target_demand_kw", "target_peak_kw"]).reset_index(
        drop=True
    )
    if len(df) < 20:
        raise ValueError(
            f"Insufficient rows ({len(df)}) after causal lag construction; need >= 20 rows"
        )

    return PreparedTimeSeries(
        frame=df,
        feature_columns=FEATURE_COLUMNS,
        demand_target_col="target_demand_kw",
        peak_target_col="target_peak_kw",
    )


def features_for_timestamp(
    ts: datetime,
    history_demand_kw: list[float],
    history_active_sessions: list[float],
    history_arrivals: list[float],
) -> dict[str, float]:
    """Build a single-row causal feature vector from recent slot history."""
    hour = ts.hour + ts.minute / 60.0
    dow = ts.weekday()

    def _lag(series: list[float], k: int) -> float:
        if len(series) >= k:
            return float(series[-k])
        return float(series[0]) if series else 0.0

    recent_4 = history_demand_kw[-4:] if history_demand_kw else [0.0]
    recent_16 = history_demand_kw[-16:] if history_demand_kw else [0.0]
    return {
        "hour_sin": math.sin(2.0 * math.pi * hour / 24.0),
        "hour_cos": math.cos(2.0 * math.pi * hour / 24.0),
        "dow_sin": math.sin(2.0 * math.pi * dow / 7.0),
        "dow_cos": math.cos(2.0 * math.pi * dow / 7.0),
        "is_weekend": 1.0 if dow >= 5 else 0.0,
        "lag_1": _lag(history_demand_kw, 1),
        "lag_2": _lag(history_demand_kw, 2),
        "lag_4": _lag(history_demand_kw, 4),
        "lag_96": _lag(history_demand_kw, 96),
        "rolling_mean_4": float(sum(recent_4) / len(recent_4)),
        "rolling_max_4": float(max(recent_4)),
        "rolling_mean_16": float(sum(recent_16) / len(recent_16)),
        "active_sessions_lag_1": _lag(history_active_sessions, 1),
        "arrivals_lag_1": _lag(history_arrivals, 1),
    }
