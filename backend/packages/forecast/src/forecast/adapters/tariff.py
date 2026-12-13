"""Time-of-Use (ToU) electricity tariff adapter."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from forecast.adapters.base import DatasetProvenance, SlotSeries, compute_sha256_bytes
from optimizer.contracts import DataSource


@dataclass(frozen=True)
class TouPeriod:
    start_hour: int
    end_hour: int
    rate_per_kwh: float
    label: str


# Documented commercial weekday ToU structure modeled after California commercial EV ToU schedules
COMMERCIAL_TOU_WEEKDAY: tuple[TouPeriod, ...] = (
    TouPeriod(start_hour=0, end_hour=8, rate_per_kwh=0.14, label="off-peak"),
    TouPeriod(start_hour=8, end_hour=12, rate_per_kwh=0.21, label="mid-peak"),
    TouPeriod(start_hour=12, end_hour=16, rate_per_kwh=0.18, label="solar-super-off-peak"),
    TouPeriod(start_hour=16, end_hour=21, rate_per_kwh=0.38, label="on-peak"),
    TouPeriod(start_hour=21, end_hour=24, rate_per_kwh=0.16, label="off-peak"),
)


class TimeOfUseTariffAdapter:
    """Maps a Time-of-Use tariff schedule table onto 15-minute slots."""

    def __init__(
        self,
        periods: tuple[TouPeriod, ...] = COMMERCIAL_TOU_WEEKDAY,
        *,
        schedule_name: str = "Commercial-EV-TOU-Weekday",
        source_url: str = "tariff://commercial-ev-tou-table",
        source: DataSource = DataSource.REAL,
    ) -> None:
        self.periods = periods
        self.schedule_name = schedule_name
        self.source_url = source_url
        self.source = source

    def build_series(
        self,
        *,
        horizon_start: datetime,
        num_slots: int = 40,
        slot_duration_minutes: int = 15,
    ) -> SlotSeries:
        start_utc = horizon_start if horizon_start.tzinfo else horizon_start.replace(tzinfo=UTC)
        delta = timedelta(minutes=slot_duration_minutes)

        timestamps: list[datetime] = []
        values: list[float] = []

        for idx in range(num_slots):
            dt = start_utc + delta * idx
            hour = dt.hour
            rate = self._rate_for_hour(hour)
            timestamps.append(dt)
            values.append(rate)

        provenance = DatasetProvenance(
            dataset_name=self.schedule_name,
            source_url=self.source_url,
            fetched_at=datetime.now(tz=UTC),
            sha256=compute_sha256_bytes(repr(self.periods).encode("utf-8")),
            preprocessing_steps=("map_hour_to_tou_period", "expand_to_15min_slots"),
            source=self.source,
        )
        return SlotSeries(
            timestamps=tuple(timestamps),
            values=tuple(values),
            unit="USD/kWh",
            source=self.source,
            provenance=provenance,
        )

    def _rate_for_hour(self, hour: int) -> float:
        for period in self.periods:
            if period.start_hour <= hour < period.end_hour:
                return period.rate_per_kwh
        raise ValueError(f"No ToU period configured for hour={hour}")
