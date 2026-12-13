"""Phase 1 unit tests for ACN-Data, Palo Alto, Open-Meteo PV, and ToU tariff adapters."""

from __future__ import annotations

import gzip
import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from forecast.adapters import (
    AcnDataAdapter,
    OpenMeteoPvAdapter,
    PaloAltoAdapter,
    ProblemBuildConfig,
    TimeOfUseTariffAdapter,
    sessions_to_scheduling_problem,
    synthetic_clear_sky_pv,
)
from optimizer import DataSource


def test_acn_json_adapter_and_provenance() -> None:
    payload = {
        "_items": [
            {
                "_id": "s1",
                "sessionID": "caltech_1",
                "stationID": "CA-101",
                "connectionTime": "Wed, 25 Apr 2018 15:00:00 GMT",
                "disconnectTime": "Wed, 25 Apr 2018 19:00:00 GMT",
                "doneChargingTime": "Wed, 25 Apr 2018 17:30:00 GMT",
                "kWhDelivered": 14.8,
            },
            {
                "_id": "bad_zero",
                "connectionTime": "Wed, 25 Apr 2018 15:00:00 GMT",
                "disconnectTime": "Wed, 25 Apr 2018 19:00:00 GMT",
                "kWhDelivered": 0.0,
            },
        ]
    }
    ds = AcnDataAdapter().load_bytes(json.dumps(payload).encode("utf-8"))
    assert ds.provenance.source == DataSource.REAL
    assert len(ds.provenance.sha256) == 64
    assert len(ds.sessions) == 1
    assert ds.sessions[0].station_id == "CA-101"
    assert ds.sessions[0].energy_delivered_kwh == pytest.approx(14.8)


def test_acn_static_csv_gz_parser() -> None:
    csv_text = (
        ",Charging Current (A),Actual Pilot (A),Voltage (V),Charging State,"
        "Energy Delivered (kWh),Power (kW)\n"
        "2019-03-25T16:00:00+00:00,0.0,32.0,210.0,NOT CHARGING,0.0,0.0\n"
        "2019-03-25T17:00:00+00:00,30.0,32.0,208.0,ADAPTIVE,6.2,6.24\n"
        "2019-03-25T18:00:00+00:00,0.0,32.0,210.0,NOT CHARGING,6.2,0.0\n"
    )
    gz_bytes = gzip.compress(csv_text.encode("utf-8"))
    sess = AcnDataAdapter().parse_static_csv_bytes(
        gz_bytes,
        filename="19-102-260-1633-2019-03-25T16-00-00.csv.gz",
    )
    assert sess is not None
    assert sess.station_id == "19-102-260"
    assert sess.energy_delivered_kwh == pytest.approx(6.2)
    assert sess.max_power_kw == pytest.approx(7.4)
    assert sess.source == DataSource.REAL


def test_palo_alto_csv_adapter() -> None:
    csv_data = (
        "Station Name,Start Date,End Date,Charging Time (hh:mm:ss),Energy (kWh),"
        "Port Type,Plug Type,EVSE ID,Plug In Event Id\n"
        "PALO ALTO CA / HAMILTON #1,7/29/2011 08:15,7/29/2011 11:30,1:54:03,6.25,"
        "Level 2,J1772,EVSE-10,3\n"
        "PALO ALTO CA / HAMILTON #2,7/29/2011 09:00,7/29/2011 09:00,0:00:00,0.0,"
        "Level 2,J1772,EVSE-11,4\n"
    )
    ds = PaloAltoAdapter().load_bytes(csv_data.encode("utf-8"))
    assert ds.provenance.source == DataSource.REAL
    assert len(ds.sessions) == 1
    assert ds.sessions[0].station_id == "EVSE-10"
    assert ds.sessions[0].energy_delivered_kwh == pytest.approx(6.25)


def test_open_meteo_pv_and_tou_problem_builder() -> None:
    meteo_json = {
        "hourly": {
            "time": [
                "2024-06-03T08:00",
                "2024-06-03T12:00",
                "2024-06-03T18:00",
            ],
            "shortwave_radiation": [250.0, 900.0, 100.0],
            "temperature_2m": [18.0, 26.0, 22.0],
        }
    }
    horizon_start = datetime(2024, 6, 3, 8, 0, tzinfo=UTC)
    solar = OpenMeteoPvAdapter().parse_json_bytes(
        json.dumps(meteo_json).encode("utf-8"),
        horizon_start=horizon_start,
        num_slots=40,
    )
    assert solar.source == DataSource.REAL
    assert len(solar.values) == 40
    assert max(solar.values) > 25.0

    tariff = TimeOfUseTariffAdapter().build_series(horizon_start=horizon_start, num_slots=40)
    assert tariff.source == DataSource.REAL
    assert len(tariff.values) == 40
    assert tariff.values[0] == pytest.approx(0.21)
    assert tariff.values[-1] == pytest.approx(0.38)

    synth_pv = synthetic_clear_sky_pv(horizon_start=horizon_start, num_slots=40)
    assert synth_pv.source == DataSource.SYNTHETIC

    # Build a SchedulingProblem from ACN session mapped onto 2024-06-03
    acn_payload = [
        {
            "sessionID": "ev-real-1",
            "stationID": "S-101",
            "connectionTime": "2024-06-03T08:30:00Z",
            "disconnectTime": "2024-06-03T16:30:00Z",
            "kWhDelivered": 18.5,
        }
    ]
    ds = AcnDataAdapter().load_bytes(json.dumps(acn_payload).encode("utf-8"))
    problem = sessions_to_scheduling_problem(
        ds,
        solar,
        tariff,
        ProblemBuildConfig(problem_id="real-day-1", target_date=horizon_start),
    )
    assert problem.source == DataSource.REAL
    assert problem.num_slots == 40
    assert len(problem.vehicles) == 1
    assert problem.vehicles[0].arrival_slot == 2
    assert problem.vehicles[0].deadline_slot == 34
    assert problem.vehicles[0].energy_required_kwh == pytest.approx(18.5, abs=0.05)


def test_real_downloaded_snapshots_parse_if_present() -> None:
    raw_dir = Path(__file__).resolve().parents[3] / "data" / "raw"
    meteo_path = raw_dir / "open_meteo_pasadena.json"
    if meteo_path.exists():
        series = OpenMeteoPvAdapter().parse_json_bytes(
            meteo_path.read_bytes(),
            horizon_start=datetime(2024, 6, 3, 15, 0, tzinfo=UTC),
            num_slots=40,
        )
        assert series.source == DataSource.REAL
        assert max(series.values) > 10.0

    acn_dir = raw_dir / "acn_office_01"
    if acn_dir.exists():
        acn_ds = AcnDataAdapter().load_static_csv_dir(acn_dir)
        assert len(acn_ds.sessions) >= 10
        assert acn_ds.provenance.source == DataSource.REAL

    pa_path = raw_dir / "palo_alto_ev.csv"
    if pa_path.exists():
        pa_ds = PaloAltoAdapter().load_file(pa_path)
        assert len(pa_ds.sessions) >= 100
        assert pa_ds.provenance.source == DataSource.REAL
