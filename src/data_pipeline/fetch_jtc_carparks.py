"""Build the static JTC carpark catalogue from data.gov.sg.

JTC publishes SVY21 coordinates and parking-window metadata, but not live
availability or monetary rates.  The generated catalogue therefore keeps the
official operating metadata and deliberately leaves availability/rates
unknown at runtime.

Usage:
    python fetch_jtc_carparks.py
    python fetch_jtc_carparks.py path/to/JTCCarparkInformation.csv
"""
from __future__ import annotations

import argparse
import csv
import math
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any


DATASET_ID = "d_3b0c377cde41041c93f893d0a92e9fe7"
DATASTORE_URL = (
    "https://data.gov.sg/api/action/datastore_search"
    f"?resource_id={DATASET_ID}&limit=1000"
)
REPO_ROOT = Path(__file__).resolve().parents[2]
OUTPUT_CSV = REPO_ROOT / "backend" / "app" / "data" / "jtc_carparks.csv"

_LAT_MIN, _LAT_MAX = 1.15, 1.50
_LNG_MIN, _LNG_MAX = 103.55, 104.10
_METRES_PER_DEGREE = 111_320.0


def _distance_metres(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    mean_lat = math.radians((lat1 + lat2) / 2)
    north = (lat2 - lat1) * _METRES_PER_DEGREE
    east = (lng2 - lng1) * _METRES_PER_DEGREE * math.cos(mean_lat)
    return math.hypot(north, east)


def svy21_to_wgs84(x_coord: float, y_coord: float) -> tuple[float, float]:
    """Convert JTC's SVY21 easting/northing to ``(lng, lat)``."""
    # Keep pyproj out of the backend dependency set.  It is already a pipeline
    # dependency and is imported only when a refresh is actually run.
    from pyproj import Transformer

    transformer = Transformer.from_crs("EPSG:3414", "EPSG:4326", always_xy=True)
    lng, lat = transformer.transform(x_coord, y_coord)
    return float(lng), float(lat)


def build_jtc_rows(
    records: Iterable[dict[str, Any]],
    existing_points: Iterable[tuple[float, float]] = (),
    coordinate_converter: Callable[[float, float], tuple[float, float]] = svy21_to_wgs84,
    duplicate_radius: float = 40,
) -> list[dict[str, Any]]:
    """Normalize JTC records and remove locations already in the catalogue."""
    existing = list(existing_points)
    rows: dict[str, dict[str, Any]] = {}

    for record in records:
        if not isinstance(record, dict):
            continue
        carpark_id = str(record.get("car_park_no", "")).strip().upper()
        address = str(record.get("address", "")).strip()
        if not carpark_id or not address or carpark_id in rows:
            continue
        try:
            x_coord = float(record["x_coord"])
            y_coord = float(record["y_coord"])
            lng, lat = coordinate_converter(x_coord, y_coord)
        except (KeyError, TypeError, ValueError, IndexError):
            continue
        if not (_LAT_MIN <= lat <= _LAT_MAX and _LNG_MIN <= lng <= _LNG_MAX):
            continue
        if any(
            _distance_metres(lat, lng, existing_lat, existing_lng) <= duplicate_radius
            for existing_lat, existing_lng in existing
        ):
            continue

        car_park_type = str(record.get("car_park_type", "CAR PARK")).strip() or "CAR PARK"
        rows[carpark_id] = {
            "carpark_id": carpark_id,
            "name": address,
            "address": address,
            "lat": lat,
            "lng": lng,
            # JTC's public catalogue does not publish capacity.
            "total_lots": 0,
            "is_sheltered": "NO" if car_park_type.upper() == "SURFACE CAR PARK" else "",
            "night_parking": str(record.get("night_parking", "")).strip(),
            "free_parking": str(record.get("free_parking", "NO")).strip() or "NO",
            "short_term_parking": str(record.get("short_term_parking", "WHOLE DAY")).strip()
            or "WHOLE DAY",
            "car_park_type": car_park_type,
        }

    return [rows[carpark_id] for carpark_id in sorted(rows)]


def _download_records() -> list[dict[str, Any]]:
    import requests

    response = requests.get(DATASTORE_URL, timeout=30)
    response.raise_for_status()
    payload = response.json()
    records = payload.get("result", {}).get("records") if isinstance(payload, dict) else None
    if not isinstance(records, list):
        raise ValueError("data.gov.sg did not return JTC records")
    return [record for record in records if isinstance(record, dict)]


def _load_records(path: Path | None) -> list[dict[str, Any]]:
    if path is None:
        return _download_records()
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def _load_points_from_csv(path: Path, lat_field: str, lng_field: str) -> list[tuple[float, float]]:
    if not path.exists():
        return []
    points: list[tuple[float, float]] = []
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            try:
                points.append((float(row[lat_field]), float(row[lng_field])))
            except (KeyError, TypeError, ValueError):
                continue
    return points


def _load_existing_points() -> list[tuple[float, float]]:
    data_dir = REPO_ROOT / "backend" / "app" / "data"
    points: list[tuple[float, float]] = []
    points.extend(_load_points_from_csv(data_dir / "hdb_clean_coords.csv", "latitude", "longitude"))
    for filename in (
        "lta_carparks.csv",
        "ura_carparks.csv",
        "nus_carparks.csv",
        "smu_carparks.csv",
        "nparks_carparks.csv",
        "ite_carparks.csv",
        "suss_carparks.csv",
        "sim_carparks.csv",
        "parking_kaki_carparks.csv",
        "capitaland_carparks.csv",
        "supplemental_carparks.csv",
        "ura_lot_carparks.csv",
    ):
        points.extend(_load_points_from_csv(data_dir / filename, "lat", "lng"))
    return points


def write_rows(rows: list[dict[str, Any]], path: Path = OUTPUT_CSV) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "carpark_id",
        "name",
        "address",
        "lat",
        "lng",
        "total_lots",
        "is_sheltered",
        "night_parking",
        "free_parking",
        "short_term_parking",
        "car_park_type",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source", nargs="?", type=Path)
    args = parser.parse_args()
    rows = build_jtc_rows(_load_records(args.source), _load_existing_points())
    write_rows(rows)
    print(f"Saved {len(rows)} JTC carparks -> {OUTPUT_CSV}")


if __name__ == "__main__":
    main()
