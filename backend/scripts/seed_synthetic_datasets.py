"""Generate the 3 labeled synthetic corporate EV fleet CSV datasets.

Each file uses the 3-section CSV layout:
1) Vehicles CSV (10 cols)
2) Chargers CSV (9 cols)
3) Workers CSV  (9 cols)

All rows explicitly carry ``source=synthetic`` (Non-Negotiable Rule #1).
"""

from __future__ import annotations

import csv
import io
import random
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
SYNTHETIC_DIR = BACKEND_ROOT / "data" / "synthetic"

VEHICLE_HEADER = [
    "vehicleId",
    "workerId",
    "batteryKwh",
    "arrivalSoc",
    "targetSoc",
    "arrivalSlot",
    "deadlineSlot",
    "maxChargeKw",
    "connectorType",
    "source",
]
CHARGER_HEADER = [
    "chargerId",
    "stationId",
    "lot",
    "connectorType",
    "maxKw",
    "status",
    "voltageV",
    "maxCurrentA",
    "source",
]
WORKER_HEADER = [
    "workerId",
    "workerName",
    "department",
    "email",
    "workShiftStart",
    "workShiftEnd",
    "preferredDeparture",
    "vehicleId",
    "source",
]

MEDIUM_30_EXACT_CSV = "\n".join(
    [
        ",".join(VEHICLE_HEADER),
        """VEH001,WRK001,40,0.52,0.85,3,24,22.0,Type2,synthetic
VEH002,WRK002,65,0.36,0.8,1,26,7.2,Type2,synthetic
VEH003,WRK003,75,0.47,0.95,3,34,22.0,CCS2,synthetic
VEH004,WRK004,82,0.55,0.95,5,28,7.2,Type2,synthetic
VEH005,WRK005,40,0.2,0.8,5,31,22.0,CCS2,synthetic
VEH006,WRK006,75,0.38,0.8,6,22,22.0,CCS2,synthetic
VEH007,WRK007,65,0.25,0.8,0,27,11.0,Type2,synthetic
VEH008,WRK008,82,0.2,0.9,7,31,7.2,CCS2,synthetic
VEH009,WRK009,45,0.49,0.8,9,25,22.0,Type2,synthetic
VEH010,WRK010,60,0.34,0.85,10,30,7.2,Type2,synthetic
VEH011,WRK011,82,0.31,0.9,1,26,22.0,CCS2,synthetic
VEH012,WRK012,75,0.4,0.95,2,28,7.2,Type2,synthetic
VEH013,WRK013,75,0.44,0.95,5,27,7.2,CCS2,synthetic
VEH014,WRK014,82,0.17,0.8,2,25,22.0,CCS2,synthetic
VEH015,WRK015,60,0.34,0.95,8,28,22.0,Type2,synthetic
VEH016,WRK016,75,0.59,0.9,12,30,7.2,CCS2,synthetic
VEH017,WRK017,45,0.38,0.9,8,25,22.0,Type2,synthetic
VEH018,WRK018,82,0.47,0.85,2,31,7.2,Type2,synthetic
VEH019,WRK019,60,0.16,0.9,12,29,7.2,Type2,synthetic
VEH020,WRK020,65,0.62,0.8,11,35,7.2,Type2,synthetic
VEH021,WRK021,75,0.39,0.85,4,33,7.2,Type2,synthetic
VEH022,WRK022,60,0.65,0.9,7,34,7.2,Type2,synthetic
VEH023,WRK023,40,0.32,0.85,9,27,7.2,Type2,synthetic
VEH024,WRK024,45,0.18,0.8,5,22,22.0,Type2,synthetic
VEH025,WRK025,75,0.39,0.85,11,35,7.2,CCS2,synthetic
VEH026,WRK026,45,0.2,0.95,5,33,11.0,CCS2,synthetic
VEH027,WRK027,75,0.48,0.8,0,32,22.0,CCS2,synthetic
VEH028,WRK028,45,0.25,0.95,2,33,7.2,CCS2,synthetic
VEH029,WRK029,45,0.59,0.8,7,23,7.2,Type2,synthetic
VEH030,WRK030,82,0.57,0.85,6,35,11.0,Type2,synthetic
chargerId,stationId,lot,connectorType,maxKw,status,voltageV,maxCurrentA,source
CHG001,CHG001,Lot-A,Type2,7.2,available,230,31.3,synthetic
CHG002,CHG002,Lot-A,Type2,11.0,available,230,47.8,synthetic
CHG003,CHG003,Lot-A,CCS2,22.0,available,400,55.0,synthetic
CHG004,CHG004,Lot-B,Type2,7.2,available,230,31.3,synthetic
CHG005,CHG005,Lot-B,CCS2,22.0,available,400,55.0,synthetic
CHG006,CHG006,Lot-B,Type2,11.0,available,230,47.8,synthetic
CHG007,CHG007,Lot-C,Type2,7.2,available,230,31.3,synthetic
CHG008,CHG008,Lot-C,CCS2,22.0,available,400,55.0,synthetic
workerId,workerName,department,email,workShiftStart,workShiftEnd,preferredDeparture,vehicleId,source
WRK001,Employee 01,Engineering,employee01@example.com,09:00,18:00,16:30,VEH001,synthetic
WRK002,Employee 02,Finance,employee02@example.com,09:00,18:00,16:30,VEH002,synthetic
WRK003,Employee 03,HR,employee03@example.com,09:00,18:00,17:00,VEH003,synthetic
WRK004,Employee 04,Operations,employee04@example.com,09:00,18:00,16:30,VEH004,synthetic
WRK005,Employee 05,Sales,employee05@example.com,09:00,18:00,17:30,VEH005,synthetic
WRK006,Employee 06,IT,employee06@example.com,09:00,18:00,16:30,VEH006,synthetic
WRK007,Employee 07,Legal,employee07@example.com,09:00,18:00,17:30,VEH007,synthetic
WRK008,Employee 08,Marketing,employee08@example.com,09:00,18:00,17:00,VEH008,synthetic
WRK009,Employee 09,Engineering,employee09@example.com,09:00,18:00,17:30,VEH009,synthetic
WRK010,Employee 10,Finance,employee10@example.com,09:00,18:00,17:00,VEH010,synthetic
WRK011,Employee 11,HR,employee11@example.com,09:00,18:00,16:30,VEH011,synthetic
WRK012,Employee 12,Operations,employee12@example.com,09:00,18:00,17:00,VEH012,synthetic
WRK013,Employee 13,Sales,employee13@example.com,09:00,18:00,17:30,VEH013,synthetic
WRK014,Employee 14,IT,employee14@example.com,09:00,18:00,16:30,VEH014,synthetic
WRK015,Employee 15,Legal,employee15@example.com,09:00,18:00,16:30,VEH015,synthetic
WRK016,Employee 16,Marketing,employee16@example.com,09:00,18:00,16:30,VEH016,synthetic
WRK017,Employee 17,Engineering,employee17@example.com,09:00,18:00,18:00,VEH017,synthetic
WRK018,Employee 18,Finance,employee18@example.com,09:00,18:00,17:30,VEH018,synthetic
WRK019,Employee 19,HR,employee19@example.com,09:00,18:00,17:30,VEH019,synthetic
WRK020,Employee 20,Operations,employee20@example.com,09:00,18:00,17:00,VEH020,synthetic
WRK021,Employee 21,Sales,employee21@example.com,09:00,18:00,17:00,VEH021,synthetic
WRK022,Employee 22,IT,employee22@example.com,09:00,18:00,17:30,VEH022,synthetic
WRK023,Employee 23,Legal,employee23@example.com,09:00,18:00,17:00,VEH023,synthetic
WRK024,Employee 24,Marketing,employee24@example.com,09:00,18:00,16:30,VEH024,synthetic
WRK025,Employee 25,Engineering,employee25@example.com,09:00,18:00,17:30,VEH025,synthetic
WRK026,Employee 26,Finance,employee26@example.com,09:00,18:00,18:00,VEH026,synthetic
WRK027,Employee 27,HR,employee27@example.com,09:00,18:00,16:30,VEH027,synthetic
WRK028,Employee 28,Operations,employee28@example.com,09:00,18:00,16:30,VEH028,synthetic
WRK029,Employee 29,Sales,employee29@example.com,09:00,18:00,18:00,VEH029,synthetic
WRK030,Employee 30,IT,employee30@example.com,09:00,18:00,16:30,VEH030,synthetic""",
    ]
) + "\n"

DEPARTMENTS = [
    "Engineering",
    "Finance",
    "HR",
    "Operations",
    "Sales",
    "IT",
    "Legal",
    "Marketing",
]


def _generate_scenario_csv(*, seed: int, num_vehicles: int, num_chargers: int) -> str:
    rng = random.Random(seed)
    buf = io.StringIO()
    writer = csv.writer(buf, lineterminator="\n")

    batteries = [40, 45, 60, 65, 75, 82]
    powers = [7.2, 11.0, 22.0]
    connectors = ["Type2", "CCS2"]
    departures = ["16:30", "17:00", "17:30", "18:00"]
    lots = ["Lot-A", "Lot-B", "Lot-C", "Lot-D"]

    writer.writerow(VEHICLE_HEADER)
    for i in range(1, num_vehicles + 1):
        veh_id = f"VEH{i:03d}"
        wrk_id = f"WRK{i:03d}"
        battery = rng.choice(batteries)
        arr_soc = round(rng.uniform(0.16, 0.62), 2)
        arr_slot = rng.randint(0, 12)
        dep_slot = rng.randint(max(arr_slot + 14, 22), 36)
        max_kw = rng.choice(powers)
        conn = rng.choice(connectors)
        # Keep energy demand within window capacity so fleets produce valid comparison benchmarks
        window_kwh = (dep_slot - arr_slot) * 0.25 * max_kw * 0.75
        raw_target = rng.choice([0.8, 0.85, 0.9, 0.95])
        max_feasible_target = min(0.95, arr_soc + window_kwh / battery)
        target_soc = round(max(arr_soc + 0.1, min(raw_target, max_feasible_target)), 2)
        writer.writerow(
            [
                veh_id,
                wrk_id,
                battery,
                arr_soc,
                target_soc,
                arr_slot,
                dep_slot,
                max_kw,
                conn,
                "synthetic",
            ]
        )

    writer.writerow(CHARGER_HEADER)
    specs = [
        ("Type2", 7.2, 230, 31.3),
        ("Type2", 11.0, 230, 47.8),
        ("CCS2", 22.0, 400, 55.0),
    ]
    for i in range(1, num_chargers + 1):
        chg_id = f"CHG{i:03d}"
        lot = lots[((i - 1) // 3) % len(lots)]
        conn, max_kw, voltage, current = specs[(i - 1) % len(specs)]
        writer.writerow(
            [chg_id, chg_id, lot, conn, max_kw, "available", voltage, current, "synthetic"]
        )

    writer.writerow(WORKER_HEADER)
    for i in range(1, num_vehicles + 1):
        wrk_id = f"WRK{i:03d}"
        veh_id = f"VEH{i:03d}"
        dept = DEPARTMENTS[(i - 1) % len(DEPARTMENTS)]
        dep_time = rng.choice(departures)
        writer.writerow(
            [
                wrk_id,
                f"Employee {i:02d}",
                dept,
                f"employee{i:02d}@example.com",
                "09:00",
                "18:00",
                dep_time,
                veh_id,
                "synthetic",
            ]
        )

    return buf.getvalue()


def main() -> None:
    SYNTHETIC_DIR.mkdir(parents=True, exist_ok=True)
    files = {
        "corporate_small_10ev.csv": _generate_scenario_csv(
            seed=101, num_vehicles=10, num_chargers=4
        ),
        "corporate_medium_30ev.csv": MEDIUM_30_EXACT_CSV,
        "corporate_large_50ev.csv": _generate_scenario_csv(
            seed=303, num_vehicles=50, num_chargers=14
        ),
    }
    for name, content in files.items():
        path = SYNTHETIC_DIR / name
        path.write_text(content, encoding="utf-8")
        print(f"Wrote {path} ({len(content)} bytes)")


if __name__ == "__main__":
    main()
