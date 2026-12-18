"""Build a site-level NParks carpark catalogue from maintained GeoJSON feeds.

NParks publishes one carpark-lot feature per lot.  Returning those raw points
would overwhelm nearby searches, so adjacent lot points are clustered into a
site-level record.  The lot count is retained as an indicative capacity.  Park
names come from NParks' maintained Parks point layer when a nearby name exists.

Usage:
    python fetch_nparks_carparks.py
    python fetch_nparks_carparks.py facilities.geojson --parks-source parks.geojson
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
import time
from collections import defaultdict
from collections.abc import Iterable
from pathlib import Path
from typing import Any


FACILITIES_DATASET_ID = "d_14d807e20158338fd578c2913953516e"
PARKS_DATASET_ID = "d_0542d48f0991541706b58059381a6eca"
CARPARK_LOTS_DATASET_ID = "d_d5594e4c43e838380155f05f53f58567"
POLL_DOWNLOAD_URL = "https://api-open.data.gov.sg/v1/public/api/datasets/{}/poll-download"
REPO_ROOT = Path(__file__).resolve().parents[2]
OUTPUT_CSV = REPO_ROOT / "backend" / "app" / "data" / "nparks_carparks.csv"

CLUSTER_RADIUS_METRES = 75.0
DUPLICATE_RADIUS_METRES = 40.0
PARK_NAME_RADIUS_METRES = 500.0
_LAT_MIN, _LAT_MAX = 1.15, 1.50
_LNG_MIN, _LNG_MAX = 103.55, 104.10
_METRES_PER_DEGREE = 111_320.0


def _distance_metres(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    mean_lat = math.radians((lat1 + lat2) / 2)
    north = (lat2 - lat1) * _METRES_PER_DEGREE
    east = (lng2 - lng1) * _METRES_PER_DEGREE * math.cos(mean_lat)
    return math.hypot(north, east)


def _valid_point(feature: Any) -> tuple[float, float] | None:
    if not isinstance(feature, dict):
        return None
    geometry = feature.get("geometry")
    coordinates = geometry.get("coordinates") if isinstance(geometry, dict) else None
    if not isinstance(coordinates, list) or len(coordinates) < 2:
        return None
    try:
        lng, lat = float(coordinates[0]), float(coordinates[1])
    except (TypeError, ValueError):
        return None
    if not (_LAT_MIN <= lat <= _LAT_MAX and _LNG_MIN <= lng <= _LNG_MAX):
        return None
    return lat, lng


def _coordinate_pairs(value: Any) -> list[tuple[float, float]]:
    """Flatten GeoJSON polygon coordinates into ``(lng, lat)`` pairs."""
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


def _valid_polygon_point(feature: Any) -> tuple[float, float] | None:
    """Return a representative point for a maintained polygon feature."""
    if not isinstance(feature, dict):
        return None
    geometry = feature.get("geometry")
    coordinates = geometry.get("coordinates") if isinstance(geometry, dict) else None
    pairs = _coordinate_pairs(coordinates)
    if not pairs:
        return None
    lng = sum(pair[0] for pair in pairs) / len(pairs)
    lat = sum(pair[1] for pair in pairs) / len(pairs)
    if not (_LAT_MIN <= lat <= _LAT_MAX and _LNG_MIN <= lng <= _LNG_MAX):
        return None
    return lat, lng


def _title_name(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip()).title()


def _project(lat: float, lng: float) -> tuple[float, float]:
    mean_lat = math.radians(1.35)
    return lng * _METRES_PER_DEGREE * math.cos(mean_lat), lat * _METRES_PER_DEGREE


def _cluster_points(
    points: list[dict[str, Any]], radius: float
) -> list[list[dict[str, Any]]]:
    parent = list(range(len(points)))

    def find(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    def union(left: int, right: int) -> None:
        left_root, right_root = find(left), find(right)
        if left_root != right_root:
            parent[right_root] = left_root

    grid: dict[tuple[int, int], list[int]] = defaultdict(list)
    for index, point in enumerate(points):
        x, y = _project(point["lat"], point["lng"])
        cell = (math.floor(x / radius), math.floor(y / radius))
        for cell_x in range(cell[0] - 1, cell[0] + 2):
            for cell_y in range(cell[1] - 1, cell[1] + 2):
                for other in grid.get((cell_x, cell_y), []):
                    if _distance_metres(
                        point["lat"],
                        point["lng"],
                        points[other]["lat"],
                        points[other]["lng"],
                    ) <= radius:
                        union(index, other)
        grid[cell].append(index)

    groups: dict[int, list[dict[str, Any]]] = defaultdict(list)
    for index, point in enumerate(points):
        groups[find(index)].append(point)
    return list(groups.values())


def build_nparks_rows(
    features: Iterable[dict[str, Any]],
    park_features: Iterable[dict[str, Any]] = (),
    existing_points: Iterable[tuple[float, float]] = (),
    cluster_radius: float = CLUSTER_RADIUS_METRES,
    duplicate_radius: float = DUPLICATE_RADIUS_METRES,
) -> list[dict[str, Any]]:
    """Return deduplicated site records for NParks carpark lot points."""
    points: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for feature in features:
        properties = feature.get("properties") if isinstance(feature, dict) else None
        if not isinstance(properties, dict) or str(properties.get("CLASS", "")).upper() != "CARPARK":
            continue
        location = _valid_point(feature)
        if location is None:
            continue
        source_id = str(
            properties.get("UNIQUEID")
            or properties.get("OBJECTID")
            or f"{location[0]:.7f}_{location[1]:.7f}"
        ).strip()
        if not source_id or source_id in seen_ids:
            continue
        seen_ids.add(source_id)
        points.append({"source_id": source_id, "lat": location[0], "lng": location[1]})

    parks: list[dict[str, Any]] = []
    for feature in park_features:
        properties = feature.get("properties") if isinstance(feature, dict) else None
        name = str(properties.get("NAME", "")).strip() if isinstance(properties, dict) else ""
        location = _valid_point(feature)
        if not name or location is None:
            continue
        parks.append({"name": _title_name(name), "lat": location[0], "lng": location[1]})

    existing = list(existing_points)
    rows: list[dict[str, Any]] = []
    for group in sorted(_cluster_points(points, cluster_radius), key=lambda items: min(item["source_id"] for item in items)):
        lat = sum(item["lat"] for item in group) / len(group)
        lng = sum(item["lng"] for item in group) / len(group)
        if any(
            _distance_metres(lat, lng, existing_lat, existing_lng) <= duplicate_radius
            for existing_lat, existing_lng in existing
        ):
            continue

        park_name = min(
            parks,
            key=lambda park: _distance_metres(lat, lng, park["lat"], park["lng"]),
            default=None,
        )
        if park_name is not None and _distance_metres(lat, lng, park_name["lat"], park_name["lng"]) <= PARK_NAME_RADIUS_METRES:
            name = f"NParks {park_name['name']} Carpark"
        else:
            name = "NParks Carpark"

        stable_id = re.sub(r"[^A-Za-z0-9]+", "_", min(item["source_id"] for item in group)).strip("_").upper()
        rows.append(
            {
                "carpark_id": f"NPARKS_{stable_id}",
                "name": name,
                "address": name,
                "lat": lat,
                "lng": lng,
                "total_lots": len(group),
                "free_parking": "NO",
                "short_term_parking": "WHOLE DAY",
                "car_park_type": "SURFACE CAR PARK",
            }
        )

    return sorted(rows, key=lambda row: row["carpark_id"])


def build_nparks_lot_rows(
    features: Iterable[dict[str, Any]],
    park_features: Iterable[dict[str, Any]] = (),
    existing_points: Iterable[tuple[float, float]] = (),
    covered_site_points: Iterable[tuple[float, float]] = (),
    cluster_radius: float = CLUSTER_RADIUS_METRES,
    duplicate_radius: float = DUPLICATE_RADIUS_METRES,
) -> list[dict[str, Any]]:
    """Return site records from NParks' maintained car-park-lot polygons.

    The lot-boundary feed has one polygon per parking lot and no site name.
    Nearby polygons are therefore clustered into a site-level fallback. Sites
    already represented by the named Park Facilities feed are omitted, leaving
    this feed to fill genuine catalogue gaps without duplicating existing
    NParks records.
    """
    points: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for feature in features:
        properties = feature.get("properties") if isinstance(feature, dict) else None
        location = _valid_polygon_point(feature)
        if location is None:
            continue
        source_id = str(
            properties.get("GLOBALID")
            or properties.get("OBJECTID")
            or f"{location[0]:.7f}_{location[1]:.7f}"
        ).strip() if isinstance(properties, dict) else f"{location[0]:.7f}_{location[1]:.7f}"
        if not source_id or source_id in seen_ids:
            continue
        seen_ids.add(source_id)
        points.append({"source_id": source_id, "lat": location[0], "lng": location[1]})

    parks: list[dict[str, Any]] = []
    for feature in park_features:
        properties = feature.get("properties") if isinstance(feature, dict) else None
        name = str(properties.get("NAME", "")).strip() if isinstance(properties, dict) else ""
        location = _valid_point(feature)
        if not name or location is None:
            continue
        parks.append({"name": _title_name(name), "lat": location[0], "lng": location[1]})

    accepted = list(existing_points) + list(covered_site_points)
    rows: list[dict[str, Any]] = []
    for group in sorted(_cluster_points(points, cluster_radius), key=lambda items: min(item["source_id"] for item in items)):
        lat = sum(item["lat"] for item in group) / len(group)
        lng = sum(item["lng"] for item in group) / len(group)
        if any(
            _distance_metres(lat, lng, existing_lat, existing_lng) <= duplicate_radius
            for existing_lat, existing_lng in accepted
        ):
            continue

        park_name = min(
            parks,
            key=lambda park: _distance_metres(lat, lng, park["lat"], park["lng"]),
            default=None,
        )
        if park_name is not None and _distance_metres(lat, lng, park_name["lat"], park_name["lng"]) <= PARK_NAME_RADIUS_METRES:
            name = f"NParks {park_name['name']} Carpark"
        else:
            name = "NParks Car Park Lot Cluster"

        stable_id = re.sub(r"[^A-Za-z0-9]+", "_", min(item["source_id"] for item in group)).strip("_").upper()
        rows.append(
            {
                "carpark_id": f"NPARKS_LOT_{stable_id}",
                "name": name,
                "address": name,
                "lat": lat,
                "lng": lng,
                "total_lots": len(group),
                "free_parking": "NO",
                "short_term_parking": "WHOLE DAY",
                "car_park_type": "SURFACE CAR PARK",
            }
        )
        accepted.append((lat, lng))

    return sorted(rows, key=lambda row: row["carpark_id"])


def _download_geojson(dataset_id: str) -> dict[str, Any]:
    import requests

    def get_with_backoff(url: str, timeout: int):
        last_response = None
        for attempt in range(5):
            response = requests.get(url, timeout=timeout)
            last_response = response
            if response.status_code != 429:
                response.raise_for_status()
                return response
            retry_after = response.headers.get("Retry-After", "")
            try:
                delay = max(1, min(60, int(float(retry_after))))
            except (TypeError, ValueError):
                delay = 2**attempt
            if attempt < 4:
                time.sleep(delay)
        if last_response is not None:
            last_response.raise_for_status()
        raise RuntimeError("data.gov.sg request failed without a response")

    poll = get_with_backoff(POLL_DOWNLOAD_URL.format(dataset_id), timeout=30)
    payload = poll.json()
    download_url = payload.get("data", {}).get("url") if isinstance(payload, dict) else None
    if not isinstance(download_url, str) or not download_url:
        raise ValueError(f"data.gov.sg did not return a download URL for {dataset_id}")
    download = get_with_backoff(download_url, timeout=120)
    document = download.json()
    if not isinstance(document, dict) or not isinstance(document.get("features"), list):
        raise ValueError(f"download for {dataset_id} is not a GeoJSON FeatureCollection")
    return document


def _load_geojson(path: Path | None, dataset_id: str) -> dict[str, Any]:
    if path is None:
        return _download_geojson(dataset_id)
    with path.open(encoding="utf-8") as handle:
        document = json.load(handle)
    if not isinstance(document, dict) or not isinstance(document.get("features"), list):
        raise ValueError("input is not a GeoJSON FeatureCollection")
    return document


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
    points = _load_points_from_csv(data_dir / "hdb_clean_coords.csv", "latitude", "longitude")
    for filename in (
        "lta_carparks.csv",
        "ura_carparks.csv",
        "jtc_carparks.csv",
        "nus_carparks.csv",
        "smu_carparks.csv",
        "ite_carparks.csv",
        "suss_carparks.csv",
        "sim_carparks.csv",
        "parking_kaki_carparks.csv",
        "capitaland_carparks.csv",
        "supplemental_carparks.csv",
        "openstreetmap_carparks.csv",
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
    parser.add_argument("--parks-source", type=Path)
    parser.add_argument("--lots-source", type=Path)
    args = parser.parse_args()
    facilities = _load_geojson(args.source, FACILITIES_DATASET_ID)
    parks = _load_geojson(args.parks_source, PARKS_DATASET_ID)
    lots = _load_geojson(args.lots_source, CARPARK_LOTS_DATASET_ID)
    existing_points = _load_existing_points()
    facility_rows = build_nparks_rows(facilities["features"], parks["features"], existing_points)
    facility_points = [(row["lat"], row["lng"]) for row in facility_rows]
    lot_rows = build_nparks_lot_rows(
        lots["features"],
        parks["features"],
        existing_points,
        facility_points,
    )
    rows = facility_rows + lot_rows
    write_rows(rows)
    print(
        f"Saved {len(rows)} NParks carpark sites "
        f"({len(facility_rows)} facilities + {len(lot_rows)} lot clusters) -> {OUTPUT_CSV}"
    )


if __name__ == "__main__":
    main()
