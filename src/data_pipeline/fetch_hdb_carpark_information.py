"""Refresh the maintained HDB carpark information catalogue.

The HDB dataset is a monthly Singapore Government Open Data export in SVY21
coordinates.  This command downloads the current CSV, validates that every
row projects inside Singapore, and regenerates both the source-information
snapshot and its WGS84 coordinate companion.  It never reads or modifies any
parking-rate catalogue.

Usage::

    python src/data_pipeline/fetch_hdb_carpark_information.py
    python src/data_pipeline/fetch_hdb_carpark_information.py path/to/HDB.csv

Passing a local CSV makes a refresh reproducible when the portal is
temporarily unavailable.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

from pyproj import Transformer


DATASET_ID = "d_23f946fa557947f93a8043bbef41dd09"
POLL_DOWNLOAD_URL = (
    "https://api-open.data.gov.sg/v1/public/api/datasets/"
    f"{DATASET_ID}/poll-download"
)
REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "backend" / "app" / "data"
INFO_OUTPUT = DATA_DIR / "HDBCarparkInformation.csv"
COORD_OUTPUT = DATA_DIR / "hdb_clean_coords.csv"

HDB_FIELDS = (
    "car_park_no",
    "address",
    "x_coord",
    "y_coord",
    "car_park_type",
    "type_of_parking_system",
    "short_term_parking",
    "free_parking",
    "night_parking",
    "car_park_decks",
    "gantry_height",
    "car_park_basement",
)

_LAT_MIN, _LAT_MAX = 1.15, 1.50
_LNG_MIN, _LNG_MAX = 103.55, 104.10
_SVY21_TO_WGS84 = Transformer.from_crs("EPSG:3414", "EPSG:4326", always_xy=True)


def _text(value: Any) -> str:
    return "" if value is None else str(value).strip()


def project_svy21(x_coord: Any, y_coord: Any) -> tuple[float, float]:
    """Return ``(longitude, latitude)`` for an SVY21 coordinate pair."""
    lng, lat = _SVY21_TO_WGS84.transform(float(x_coord), float(y_coord))
    return float(lng), float(lat)


def build_hdb_rows(records: Iterable[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Validate and de-duplicate HDB rows while retaining projected points.

    The private ``_longitude`` and ``_latitude`` keys are consumed by
    :func:`write_outputs`; keeping them on the normalized rows makes the
    coordinate transformation directly testable without changing the source
    CSV schema.
    """
    rows: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for record in records:
        carpark_id = _text(record.get("car_park_no")).upper()
        address = _text(record.get("address"))
        if not carpark_id or not address or carpark_id in seen_ids:
            continue
        try:
            longitude, latitude = project_svy21(
                record.get("x_coord"), record.get("y_coord")
            )
        except (TypeError, ValueError):
            continue
        if not (
            _LAT_MIN <= latitude <= _LAT_MAX
            and _LNG_MIN <= longitude <= _LNG_MAX
        ):
            continue

        normalized = {field: _text(record.get(field)) for field in HDB_FIELDS}
        normalized["car_park_no"] = carpark_id
        normalized["_longitude"] = longitude
        normalized["_latitude"] = latitude
        rows.append(normalized)
        seen_ids.add(carpark_id)
    return rows


def _read_csv_text(text: str) -> list[dict[str, str]]:
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    if not reader.fieldnames or any(field not in reader.fieldnames for field in HDB_FIELDS):
        raise ValueError("HDB input is missing one or more required columns")
    return [dict(row) for row in reader]


def _load_local_csv(path: Path) -> list[dict[str, str]]:
    return _read_csv_text(path.read_text(encoding="utf-8"))


def _download_csv() -> list[dict[str, str]]:
    import requests

    poll = requests.get(POLL_DOWNLOAD_URL, timeout=30)
    poll.raise_for_status()
    payload = poll.json()
    download_url = payload.get("data", {}).get("url") if isinstance(payload, dict) else None
    if not isinstance(download_url, str) or not download_url:
        raise ValueError("data.gov.sg did not return an HDB download URL")

    download = requests.get(download_url, timeout=120)
    download.raise_for_status()
    return _read_csv_text(download.content.decode("utf-8-sig"))


def write_outputs(
    rows: list[Mapping[str, Any]],
    info_path: Path = INFO_OUTPUT,
    coords_path: Path = COORD_OUTPUT,
) -> None:
    info_path.parent.mkdir(parents=True, exist_ok=True)
    with info_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(HDB_FIELDS), extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

    with coords_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=["carpark_id", "latitude", "longitude"],
        )
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    "carpark_id": row["car_park_no"],
                    "latitude": row["_latitude"],
                    "longitude": row["_longitude"],
                }
            )


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source", nargs="?", type=Path)
    args = parser.parse_args()

    records = _load_local_csv(args.source) if args.source else _download_csv()
    rows = build_hdb_rows(records)
    if not rows:
        raise ValueError("HDB input produced no valid Singapore carpark rows")
    write_outputs(rows)
    print(f"Saved {len(rows)} HDB carparks -> {INFO_OUTPUT}")


if __name__ == "__main__":
    main()
