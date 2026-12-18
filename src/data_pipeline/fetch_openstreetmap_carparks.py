"""Build a Singapore-only off-street carpark catalogue from OpenStreetMap.

OpenStreetMap is a maintained, structured community map rather than a parking
operator feed.  This adapter therefore imports locations only: it never
invents capacity, availability, or rates.  Named facilities and unnamed
features with explicit access are retained so that malls, campuses,
parks, and other mapped carparks can fill gaps in the agency and operator
catalogues.  Each Overpass tile is constrained to the Singapore
administrative area, not just a rectangular bounding box.

Usage:
    python fetch_openstreetmap_carparks.py
    python fetch_openstreetmap_carparks.py path/to/overpass-response.json
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
import time
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any


OVERPASS_ENDPOINTS = (
    "https://overpass-api.de/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
)
OVERPASS_ATTEMPTS = 5
SINGAPORE_AREA_ID = 3_600_536_780  # OSM relation 536780 + 3,600,000,000
# Keep requests bounded: the public Overpass service is shared and a full
# island query can time out even when each tile is healthy.
OVERPASS_BBOXES = (
    (1.15, 103.55, 1.2375, 103.825),
    (1.15, 103.825, 1.2375, 104.10),
    (1.2375, 103.55, 1.325, 103.825),
    (1.2375, 103.825, 1.325, 104.10),
    (1.325, 103.55, 1.36875, 103.825),
    (1.325, 103.825, 1.36875, 104.10),
    (1.36875, 103.55, 1.4125, 103.825),
    (1.36875, 103.825, 1.4125, 104.10),
    (1.4125, 103.55, 1.45625, 103.825),
    (1.4125, 103.825, 1.45625, 104.10),
    (1.45625, 103.55, 1.50, 103.825),
    (1.45625, 103.825, 1.50, 104.10),
)
REPO_ROOT = Path(__file__).resolve().parents[2]
OUTPUT_CSV = REPO_ROOT / "backend" / "app" / "data" / "openstreetmap_carparks.csv"

DUPLICATE_RADIUS_METRES = 40.0
_LAT_MIN, _LAT_MAX = 1.15, 1.50
_LNG_MIN, _LNG_MAX = 103.55, 104.10
_METRES_PER_DEGREE = 111_320.0
_ALLOWED_ACCESS = frozenset({"", "yes", "public", "permissive", "destination", "customers"})
_EXPLICIT_ACCESS = frozenset({"yes", "public", "permissive", "destination", "customers"})
_EXCLUDED_PARKING = frozenset({"street_side", "lane", "on_kerb", "shoulder", "half_on_kerb"})
_EXCLUDED_NAME = re.compile(
    r"drop\s*[- ]?off|pick\s*[- ]?up|loading|motorcycle|taxi\s+stand|bus\s+parking|coach\s+parking|"
    r"\bprivate\b|\bresidents?\b|\bresidential\b|\bseason\b|"
    r"\b(?:cp|car\s*park)\s+(?:entrance|exit)\b|heavy\s+vehicle|\blorry\b|\btruck\b|"
    r"staff\s+(?:parking|car\s*park)|vip\s+parking|club\s+members|"
    r"hotel\s+guest|coach\s+park",
    re.IGNORECASE,
)


def _distance_metres(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    mean_lat = math.radians((lat1 + lat2) / 2)
    north = (lat2 - lat1) * _METRES_PER_DEGREE
    east = (lng2 - lng1) * _METRES_PER_DEGREE * math.cos(mean_lat)
    return math.hypot(north, east)


def _as_text(value: Any) -> str:
    return str(value).strip() if value is not None else ""


def _point_for_record(record: Mapping[str, Any]) -> tuple[float, float] | None:
    try:
        if _as_text(record.get("type")).lower() == "node":
            lat, lng = float(record["lat"]), float(record["lon"])
        else:
            center = record.get("center")
            if not isinstance(center, Mapping):
                return None
            lat, lng = float(center["lat"]), float(center["lon"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (_LAT_MIN <= lat <= _LAT_MAX and _LNG_MIN <= lng <= _LNG_MAX):
        return None
    return lat, lng


def _car_park_type(parking: str) -> str:
    return {
        "surface": "SURFACE CAR PARK",
        "multi-storey": "MULTI-STOREY CAR PARK",
        "underground": "BASEMENT CAR PARK",
        "garage": "GARAGE CAR PARK",
        "rooftop": "ROOFTOP CAR PARK",
    }.get(parking, "CAR PARK")


def _address(tags: Mapping[str, Any], name: str) -> str:
    full = _as_text(tags.get("addr:full"))
    if full:
        return full
    house = _as_text(tags.get("addr:housenumber"))
    street = _as_text(tags.get("addr:street"))
    postcode = _as_text(tags.get("addr:postcode"))
    address = " ".join(part for part in (house, street) if part).strip()
    if postcode:
        address = f"{address} {postcode}".strip()
    return address or name


def _fallback_name(tags: Mapping[str, Any], source_type: str, source_number: str) -> str:
    reference = _as_text(tags.get("ref"))
    if reference:
        return f"Carpark {reference}"
    address = _address(tags, "")
    if address:
        return f"Mapped carpark — {address}"
    return f"Mapped carpark ({source_type}/{source_number})"


def build_openstreetmap_rows(
    records: Iterable[Mapping[str, Any]],
    existing_points: Iterable[tuple[float, float]] = (),
    duplicate_radius: float = DUPLICATE_RADIUS_METRES,
) -> list[dict[str, Any]]:
    """Normalize OSM parking features into deduplicated location records."""
    accepted_points = list(existing_points)
    rows: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for record in records:
        if not isinstance(record, Mapping):
            continue
        source_type = _as_text(record.get("type")).lower()
        source_number = _as_text(record.get("id"))
        tags = record.get("tags")
        if source_type not in {"node", "way", "relation"} or not source_number:
            continue
        if not isinstance(tags, Mapping) or _as_text(tags.get("amenity")).lower() != "parking":
            continue
        source_id = f"{source_type}/{source_number}"
        if source_id in seen_ids:
            continue

        name = _as_text(tags.get("name")) or _as_text(tags.get("name:en"))
        access = _as_text(tags.get("access")).lower()
        parking = _as_text(tags.get("parking")).lower()
        if access not in _ALLOWED_ACCESS or parking in _EXCLUDED_PARKING:
            continue
        if not name:
            if access not in _EXPLICIT_ACCESS:
                continue
            name = _fallback_name(tags, source_type, source_number)
        if _EXCLUDED_NAME.search(name):
            continue
        location = _point_for_record(record)
        if location is None:
            continue
        lat, lng = location
        if any(
            _distance_metres(lat, lng, existing_lat, existing_lng) <= duplicate_radius
            for existing_lat, existing_lng in accepted_points
        ):
            continue

        sheltered = "YES" if parking in {"multi-storey", "underground", "garage"} or _as_text(tags.get("covered")).lower() in {"yes", "true"} else ""
        rows.append(
            {
                "carpark_id": f"OSM_{source_type.upper()}_{source_number}",
                "external_id": source_id,
                "name": name,
                "address": _address(tags, name),
                "lat": lat,
                "lng": lng,
                # OSM capacity and operator availability are not authoritative;
                # leave them unknown rather than turning map metadata into facts.
                "total_lots": 0,
                "is_sheltered": sheltered,
                "night_parking": "",
                "free_parking": "NO",
                "short_term_parking": "WHOLE DAY",
                "car_park_type": _car_park_type(parking),
                "is_central": "NO",
                "is_peak": "NO",
            }
        )
        accepted_points.append((lat, lng))
        seen_ids.add(source_id)

    return sorted(rows, key=lambda row: row["carpark_id"])


def _download_tile(bbox: tuple[float, float, float, float]) -> list[dict[str, Any]]:
    import requests

    south, west, north, east = bbox
    query = (
        f"[out:json][timeout:60];"
        f"nwr[amenity=parking](area:{SINGAPORE_AREA_ID})({south},{west},{north},{east});"
        "out center tags;"
    )
    headers = {"User-Agent": "ParkCastSG-maintenance/1.0 (+https://github.com/gekjunxu/parkcastsg1)"}
    last_error: Exception | None = None
    for endpoint in OVERPASS_ENDPOINTS:
        for attempt in range(OVERPASS_ATTEMPTS):
            try:
                # POST avoids the URL-length and 406 limits some public
                # Overpass mirrors apply to the equivalent GET request.
                response = requests.post(
                    endpoint,
                    data={"data": query},
                    headers=headers,
                    timeout=90,
                )
                response.raise_for_status()
                payload = response.json()
                elements = payload.get("elements") if isinstance(payload, Mapping) else None
                if not isinstance(elements, list):
                    raise ValueError("Overpass did not return an elements list")
                return [element for element in elements if isinstance(element, dict)]
            except (requests.RequestException, ValueError) as error:
                last_error = error
                if attempt < OVERPASS_ATTEMPTS - 1:
                    time.sleep(2**attempt)
        # Try the next public mirror after the endpoint's retries are exhausted.
    raise RuntimeError(f"OpenStreetMap Overpass tile failed for {bbox}: {last_error}")


def _download_records() -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for bbox in OVERPASS_BBOXES:
        for record in _download_tile(bbox):
            source_id = f"{_as_text(record.get('type')).lower()}/{_as_text(record.get('id'))}"
            if source_id in seen_ids:
                continue
            records.append(record)
            seen_ids.add(source_id)
        time.sleep(1)
    return records


def _load_records(path: Path | None) -> list[dict[str, Any]]:
    if path is None:
        return _download_records()
    with path.open(encoding="utf-8") as handle:
        payload = json.load(handle)
    records = payload.get("elements") if isinstance(payload, Mapping) else payload
    if not isinstance(records, list):
        raise ValueError("input is not an Overpass element list")
    return [record for record in records if isinstance(record, dict)]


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
        "nparks_carparks.csv",
        "nus_carparks.csv",
        "smu_carparks.csv",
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
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source", nargs="?", type=Path)
    args = parser.parse_args()
    rows = build_openstreetmap_rows(_load_records(args.source), _load_existing_points())
    write_rows(rows)
    print(f"Saved {len(rows)} OpenStreetMap carparks -> {OUTPUT_CSV}")


if __name__ == "__main__":
    main()
