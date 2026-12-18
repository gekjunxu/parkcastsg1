"""Audit and import uncovered car sites from URA's quarterly lot GeoJSON.

URA publishes two complementary maintained datasets.  The daily API-backed
catalogue in ``fetch_ura_carparks.py`` is the canonical site/capacity source;
this data.gov.sg export is a polygon for each individual parking lot.  This
adapter aggregates only ``Car Lots`` by ``PP_CODE`` and keeps a record when it
is not already represented by the daily catalogue or another bundled source.

The current snapshot is intentionally allowed to produce zero rows: the
quarterly export contains many lot polygons for sites already covered by the
other catalogues.  Keeping the adapter in the refresh pipeline means a future
URA code can be added without importing thousands of duplicate lot markers.

Usage::

    python fetch_ura_parking_lots.py
    python fetch_ura_parking_lots.py fixtures/ura_parking_lots.geojson
"""
from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from collections.abc import Iterable, Mapping
from pathlib import Path
import json
import math
import re
from typing import Any


DATASET_ID = "d_d959102fa76d58f2de276bfbb7e8f68e"
POLL_DOWNLOAD_URL = "https://api-open.data.gov.sg/v1/public/api/datasets/{}/poll-download"
SOURCE_NAME = "URA Parking Lot (GEOJSON)"
REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "backend" / "app" / "data"
URA_DETAILS_CSV = DATA_DIR / "ura_carparks.csv"
OUTPUT_CSV = DATA_DIR / "ura_lot_carparks.csv"

DUPLICATE_RADIUS_METRES = 40.0
NAME_DUPLICATE_RADIUS_METRES = 110.0
_LAT_MIN, _LAT_MAX = 1.15, 1.50
_LNG_MIN, _LNG_MAX = 103.55, 104.10
_METRES_PER_DEGREE = 111_320.0
_GENERIC_NAME_TOKENS = frozenset({"off", "street", "car", "park", "carpark", "the"})

OUTPUT_FIELDS = (
    "carpark_id",
    "external_id",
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
    "is_central",
    "is_peak",
    "source_dataset",
)


def _distance_metres(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    mean_lat = math.radians((lat1 + lat2) / 2)
    north = (lat2 - lat1) * _METRES_PER_DEGREE
    east = (lng2 - lng1) * _METRES_PER_DEGREE * math.cos(mean_lat)
    return math.hypot(north, east)


def _as_text(value: Any) -> str:
    return str(value).strip() if value is not None else ""


def _coordinate_pairs(value: Any) -> list[tuple[float, float]]:
    """Flatten a GeoJSON Polygon/MultiPolygon into ``(lng, lat)`` pairs."""
    if not isinstance(value, list) or not value:
        return []
    if len(value) >= 2 and all(isinstance(item, (int, float)) for item in value[:2]):
        try:
            return [(float(value[0]), float(value[1]))]
        except (TypeError, ValueError):
            return []
    pairs: list[tuple[float, float]] = []
    for child in value:
        pairs.extend(_coordinate_pairs(child))
    return pairs


def _feature_point(feature: Any) -> tuple[float, float] | None:
    if not isinstance(feature, Mapping):
        return None
    geometry = feature.get("geometry")
    coordinates = geometry.get("coordinates") if isinstance(geometry, Mapping) else None
    pairs = _coordinate_pairs(coordinates)
    if not pairs:
        return None
    lng = sum(pair[0] for pair in pairs) / len(pairs)
    lat = sum(pair[1] for pair in pairs) / len(pairs)
    if not (_LAT_MIN <= lat <= _LAT_MAX and _LNG_MIN <= lng <= _LNG_MAX):
        return None
    return lat, lng


def _name_tokens(name: str) -> set[str]:
    return {
        token
        for token in re.findall(r"[a-z0-9]+", name.lower())
        if token not in _GENERIC_NAME_TOKENS
    }


def _name_matches(left: str, right: str) -> bool:
    left_tokens, right_tokens = _name_tokens(left), _name_tokens(right)
    if not left_tokens or not right_tokens:
        return False
    return left_tokens == right_tokens or left_tokens <= right_tokens or right_tokens <= left_tokens


def _is_duplicate(
    lat: float,
    lng: float,
    name: str,
    existing_records: Iterable[tuple[float, float, str]],
    duplicate_radius: float,
) -> bool:
    for existing_lat, existing_lng, existing_name in existing_records:
        distance = _distance_metres(lat, lng, existing_lat, existing_lng)
        if distance <= duplicate_radius:
            return True
        if distance <= NAME_DUPLICATE_RADIUS_METRES and _name_matches(name, existing_name):
            return True
    return False


def build_ura_lot_rows(
    features: Iterable[Mapping[str, Any]],
    existing_records: Iterable[tuple[float, float, str]] = (),
    existing_pp_codes: Iterable[str] = (),
    duplicate_radius: float = DUPLICATE_RADIUS_METRES,
) -> list[dict[str, Any]]:
    """Return site rows for car-lot codes missing from bundled catalogues."""
    covered_codes = {str(code).strip().upper() for code in existing_pp_codes if str(code).strip()}
    grouped: dict[str, list[tuple[float, float]]] = defaultdict(list)
    names: dict[str, str] = {}

    for feature in features:
        properties = feature.get("properties") if isinstance(feature, Mapping) else None
        if not isinstance(properties, Mapping):
            continue
        if _as_text(properties.get("TYPE")).lower() != "car lots":
            continue
        pp_code = _as_text(properties.get("PP_CODE")).upper()
        name = _as_text(properties.get("PARKING_PL"))
        point = _feature_point(feature)
        if not pp_code or not name or point is None:
            continue
        grouped[pp_code].append(point)
        names.setdefault(pp_code, name)

    accepted_records = list(existing_records)
    rows: list[dict[str, Any]] = []
    for pp_code in sorted(grouped):
        if pp_code in covered_codes:
            continue
        points = grouped[pp_code]
        lat = sum(point[0] for point in points) / len(points)
        lng = sum(point[1] for point in points) / len(points)
        name = re.sub(r"\s+", " ", names[pp_code]).strip()
        if _is_duplicate(lat, lng, name, accepted_records, duplicate_radius):
            continue

        rows.append(
            {
                "carpark_id": f"URA_LOT_{re.sub(r'[^A-Z0-9]+', '_', pp_code).strip('_')}",
                "external_id": pp_code,
                "name": name,
                "address": name,
                "lat": lat,
                "lng": lng,
                "total_lots": len(points),
                "is_sheltered": "",
                "night_parking": "",
                "free_parking": "NO",
                "short_term_parking": "WHOLE DAY",
                "car_park_type": "CAR PARK",
                "is_central": "NO",
                "is_peak": "NO",
                "source_dataset": SOURCE_NAME,
            }
        )
        accepted_records.append((lat, lng, name))

    return rows


def _download_features() -> list[dict[str, Any]]:
    import requests

    metadata = requests.get(
        POLL_DOWNLOAD_URL.format(DATASET_ID),
        timeout=30,
        headers={"User-Agent": "ParkCastSG/1.0"},
    )
    metadata.raise_for_status()
    payload = metadata.json()
    download_url = payload.get("data", {}).get("url") if isinstance(payload, Mapping) else None
    if not isinstance(download_url, str) or not download_url:
        raise ValueError("data.gov.sg did not return a URA GeoJSON download URL")
    response = requests.get(download_url, timeout=120, headers={"User-Agent": "ParkCastSG/1.0"})
    response.raise_for_status()
    document = response.json()
    features = document.get("features") if isinstance(document, Mapping) else None
    if not isinstance(features, list):
        raise ValueError("URA parking-lot download did not contain a GeoJSON feature list")
    return [feature for feature in features if isinstance(feature, dict)]


def _load_features(path: Path | None) -> list[dict[str, Any]]:
    if path is None:
        return _download_features()
    with path.open(encoding="utf-8") as handle:
        document = json.load(handle)
    features = document.get("features") if isinstance(document, Mapping) else document
    if not isinstance(features, list):
        raise ValueError("input is not a URA GeoJSON feature list")
    return [feature for feature in features if isinstance(feature, dict)]


def _load_existing_records() -> list[tuple[float, float, str]]:
    records: list[tuple[float, float, str]] = []
    files = (
        ("hdb_clean_coords.csv", "latitude", "longitude", "name"),
        ("lta_carparks.csv", "lat", "lng", "development"),
        ("ura_carparks.csv", "lat", "lng", "name"),
        ("jtc_carparks.csv", "lat", "lng", "address"),
        ("nparks_carparks.csv", "lat", "lng", "name"),
        ("nus_carparks.csv", "lat", "lng", "name"),
        ("smu_carparks.csv", "lat", "lng", "name"),
        ("ite_carparks.csv", "lat", "lng", "name"),
        ("suss_carparks.csv", "lat", "lng", "name"),
        ("sim_carparks.csv", "lat", "lng", "name"),
        ("parking_kaki_carparks.csv", "lat", "lng", "name"),
        ("capitaland_carparks.csv", "lat", "lng", "name"),
        ("openstreetmap_carparks.csv", "lat", "lng", "name"),
        ("supplemental_carparks.csv", "lat", "lng", "name"),
    )
    for filename, lat_field, lng_field, name_field in files:
        path = DATA_DIR / filename
        if not path.exists():
            continue
        with path.open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                try:
                    lat, lng = float(row[lat_field]), float(row[lng_field])
                except (KeyError, TypeError, ValueError):
                    continue
                name = _as_text(row.get(name_field)) or _as_text(row.get("address"))
                if name:
                    records.append((lat, lng, name))
    return records


def _load_ura_codes() -> set[str]:
    if not URA_DETAILS_CSV.exists():
        return set()
    with URA_DETAILS_CSV.open(encoding="utf-8-sig", newline="") as handle:
        return {
            _as_text(row.get("pp_code")).upper()
            for row in csv.DictReader(handle)
            if _as_text(row.get("pp_code"))
        }


def write_rows(rows: list[dict[str, Any]], path: Path = OUTPUT_CSV) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=OUTPUT_FIELDS, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source", nargs="?", type=Path)
    parser.add_argument("--output", type=Path, default=OUTPUT_CSV)
    args = parser.parse_args()

    features = _load_features(args.source)
    rows = build_ura_lot_rows(
        features,
        existing_records=_load_existing_records(),
        existing_pp_codes=_load_ura_codes(),
    )
    write_rows(rows, args.output)
    print(f"Scanned {len(features)} URA lot features; saved {len(rows)} uncovered car sites -> {args.output}")


if __name__ == "__main__":
    main()
