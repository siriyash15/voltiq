"""Download and checksum-pin real EV charging and solar irradiance snapshots."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx

DEFAULT_DATA_DIR = Path(__file__).resolve().parents[1] / "data" / "raw"

DEFAULT_OPEN_METEO_ARCHIVE = (
    "https://archive-api.open-meteo.com/v1/archive"
    "?latitude=34.1377&longitude=-118.1253"
    "&start_date=2024-06-03&end_date=2024-06-16"
    "&hourly=shortwave_radiation,temperature_2m&timezone=UTC"
)

ACN_OFFICE_API_URL = (
    "https://api.github.com/repos/tongxin-li/ACN-Data-Static/contents/"
    "time%20series%20data/office_01/Parking_Lot_01"
)
DEFAULT_PALO_ALTO_CSV_URL = (
    "https://raw.githubusercontent.com/davidhchng/ev-charging-station-analysis/main/"
    "data/extracted/EVChargingStationUsage.csv"
)


def download_with_provenance(url: str, dest: Path, *, dataset_name: str) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with httpx.Client(timeout=60.0, follow_redirects=True) as client:
        resp = client.get(url)
        resp.raise_for_status()
        dest.write_bytes(resp.content)

    sha256 = hashlib.sha256(resp.content).hexdigest()
    prov = {
        "datasetName": dataset_name,
        "sourceUrl": str(resp.url),
        "fetchedAt": datetime.now(tz=UTC).isoformat(),
        "sha256": sha256,
        "bytes": len(resp.content),
        "source": "real",
    }
    prov_path = dest.with_suffix(dest.suffix + ".provenance.json")
    prov_path.write_text(json.dumps(prov, indent=2) + "\n", encoding="utf-8")
    print(
        f"Downloaded {dataset_name} -> {dest} "
        f"({len(resp.content)} bytes, sha256={sha256[:12]}...)"
    )
    return dest


def download_acn_office_sample(dest_dir: Path, *, limit: int = 30) -> Path:
    dest_dir.mkdir(parents=True, exist_ok=True)
    with httpx.Client(timeout=30.0, follow_redirects=True) as client:
        listing = client.get(ACN_OFFICE_API_URL)
        listing.raise_for_status()
        entries = [
            item
            for item in listing.json()
            if isinstance(item, dict) and str(item.get("name", "")).endswith(".csv.gz")
        ][:limit]

        manifest: list[dict[str, object]] = []
        for entry in entries:
            name = str(entry["name"])
            download_url = str(entry["download_url"])
            resp = client.get(download_url)
            resp.raise_for_status()
            target = dest_dir / name
            target.write_bytes(resp.content)
            manifest.append(
                {
                    "file": name,
                    "sourceUrl": download_url,
                    "sha256": hashlib.sha256(resp.content).hexdigest(),
                    "bytes": len(resp.content),
                }
            )

    prov = {
        "datasetName": "ACN-Data-Static-office_01",
        "sourceUrl": "https://github.com/tongxin-li/ACN-Data-Static",
        "fetchedAt": datetime.now(tz=UTC).isoformat(),
        "fileCount": len(manifest),
        "files": manifest,
        "source": "real",
    }
    (dest_dir / "provenance.json").write_text(json.dumps(prov, indent=2) + "\n", encoding="utf-8")
    print(f"Downloaded {len(manifest)} real ACN office_01 session files -> {dest_dir}")
    return dest_dir


def main() -> None:
    parser = argparse.ArgumentParser(description="Fetch real dataset snapshots for VoltIQ")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR)
    parser.add_argument("--open-meteo-url", default=DEFAULT_OPEN_METEO_ARCHIVE)
    parser.add_argument("--palo-alto-url", default=DEFAULT_PALO_ALTO_CSV_URL)
    parser.add_argument("--acn-limit", type=int, default=30)
    parser.add_argument("--skip-acn", action="store_true")
    parser.add_argument("--skip-palo-alto", action="store_true")
    parser.add_argument("--skip-solar", action="store_true")
    args = parser.parse_args()

    if not args.skip_solar:
        download_with_provenance(
            args.open_meteo_url,
            args.data_dir / "open_meteo_pasadena.json",
            dataset_name="Open-Meteo-Pasadena-Irradiance",
        )
    if not args.skip_acn:
        download_acn_office_sample(args.data_dir / "acn_office_01", limit=args.acn_limit)
    if not args.skip_palo_alto:
        download_with_provenance(
            args.palo_alto_url,
            args.data_dir / "palo_alto_ev.csv",
            dataset_name="PaloAlto-EV-Charging",
        )


if __name__ == "__main__":
    main()
