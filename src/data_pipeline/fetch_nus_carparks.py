"""Build the official NUS campus carpark catalogue.

NUS exposes its campus-map search as a small JSON endpoint.  The endpoint is
not a live-lot feed, but it is a maintained Singapore-only inventory with
coordinates, operating hours, and published per-minute rates.

Usage:
    python fetch_nus_carparks.py
    python fetch_nus_carparks.py path/to/nus-carparks.json
"""
from __future__ import annotations

import argparse
import csv
from datetime import date
from html.parser import HTMLParser
import json
import math
import re
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any


NUS_URL = "https://map.nus.edu.sg/search/ajax_auto?maxrows=100&qword=carpark"
REPO_ROOT = Path(__file__).resolve().parents[2]
OUTPUT_CSV = REPO_ROOT / "backend" / "app" / "data" / "nus_carparks.csv"
RATE_SOURCE = "NUS official campus map"
DUPLICATE_RADIUS_METRES = 40.0
_LAT_MIN, _LAT_MAX = 1.15, 1.50
_LNG_MIN, _LNG_MAX = 103.55, 104.10
_METRES_PER_DEGREE = 111_320.0


def _distance_metres(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    mean_lat = math.radians((lat1 + lat2) / 2)
    north = (lat2 - lat1) * _METRES_PER_DEGREE
    east = (lng2 - lng1) * _METRES_PER_DEGREE * math.cos(mean_lat)
    return math.hypot(north, east)


class _TextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        if data.strip():
            self.parts.append(data)


def _plain_text(value: Any) -> str:
    parser = _TextParser()
    parser.feed(str(value or ""))
    return re.sub(r"\s+", " ", " ".join(parser.parts)).strip()


def _time_windows(description: str) -> tuple[str | None, str | None]:
    windows = re.findall(
        r"(\d{1,2}\.\d{2}[ap]m)\s+to\s+(\d{1,2}(?:\.\d{2})?[ap]m)",
        description,
        flags=re.IGNORECASE,
    )
    if not windows:
        return None, None
    weekday = f"{windows[0][0]}-{windows[0][1]}"
    saturday = f"{windows[1][0]}-{windows[1][1]}" if len(windows) > 1 else None
    return weekday, saturday


def _rate_text(description: str) -> str | None:
    match = re.search(
        r"(\$[0-9.]+\s+(?:per\s+)?(?:minute|min|hour|hr|entry)\b)",
        description,
        flags=re.IGNORECASE,
    )
    return match.group(1) if match else None


def build_nus_rows(
    records: Iterable[Mapping[str, Any]],
    existing_points: Iterable[tuple[float, float]] = (),
    today: date | None = None,
    duplicate_radius: float = DUPLICATE_RADIUS_METRES,
) -> list[dict[str, Any]]:
    """Normalize NUS's carpark rows and remove already-covered coordinates."""
    refresh_date = today or date.today()
    accepted_points = list(existing_points)
    rows: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for record in records:
        if not isinstance(record, Mapping) or str(record.get("tbl", "")).lower() != "carpark":
            continue
        raw_id = str(record.get("id", "")).strip()
        name = str(record.get("place_name", "")).strip()
        street = str(record.get("street_name", "")).strip()
        postal = str(record.get("postal", "")).strip()
        if not raw_id or not name or not street or raw_id in seen_ids:
            continue
        try:
            lat, lng = float(record["lat"]), float(record["long"])
        except (KeyError, TypeError, ValueError):
            continue
        if not (_LAT_MIN <= lat <= _LAT_MAX and _LNG_MIN <= lng <= _LNG_MAX):
            continue
        if any(
            _distance_metres(lat, lng, existing_lat, existing_lng) <= duplicate_radius
            for existing_lat, existing_lng in accepted_points
        ):
            continue

        description = _plain_text(record.get("description"))
        weekday_window, saturday_window = _time_windows(description)
        rate = _rate_text(description)
        row: dict[str, Any] = {
            "carpark_id": f"NUS_{re.sub(r'[^A-Za-z0-9]+', '_', raw_id).strip('_').upper()}",
            "external_id": raw_id,
            "name": name,
            "address": f"{street} S{postal}" if postal and not postal.startswith("S") else f"{street} {postal}".strip(),
            "lat": lat,
            "lng": lng,
            "total_lots": 0,
            "is_sheltered": "YES" if str(record.get("place_code", "")).lower() == "underground" else "",
            "night_parking": "NO",
            "free_parking": "NO",
            "short_term_parking": "0830-1930",
            "car_park_type": "CAR PARK",
            "is_central": "NO",
            "is_peak": "NO",
        }
        if rate and weekday_window:
            row["weekdays_rate_1"] = f"{weekday_window}: {rate}"
            if saturday_window:
                row["saturday_rate"] = f"{saturday_window}: {rate}"
            row["rate_source"] = RATE_SOURCE
            row["rate_source_url"] = NUS_URL
            row["rate_as_of"] = refresh_date.isoformat()
        rows.append(row)
        accepted_points.append((lat, lng))
        seen_ids.add(raw_id)

    return sorted(rows, key=lambda row: row["carpark_id"])


def _download_records() -> list[dict[str, Any]]:
    import requests

    response = requests.get(NUS_URL, timeout=30, headers={"User-Agent": "ParkCastSG/1.0"})
    response.raise_for_status()
    payload = response.json()
    if not isinstance(payload, list):
        raise ValueError("NUS campus map did not return a record list")
    return [record for record in payload if isinstance(record, dict)]


def _load_records(path: Path | None) -> list[dict[str, Any]]:
    if path is None:
        return _download_records()
    with path.open(encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, list):
        raise ValueError("input is not an NUS record list")
    return [record for record in payload if isinstance(record, dict)]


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
        "smu_carparks.csv",
        "ite_carparks.csv",
        "suss_carparks.csv",
        "sim_carparks.csv",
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
        "weekdays_rate_1",
        "weekdays_rate_2",
        "saturday_rate",
        "sunday_ph_rate",
        "rate_source",
        "rate_source_url",
        "rate_as_of",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source", nargs="?", type=Path)
    args = parser.parse_args()
    rows = build_nus_rows(_load_records(args.source), _load_existing_points())
    write_rows(rows)
    print(f"Saved {len(rows)} NUS carparks -> {OUTPUT_CSV}")


if __name__ == "__main__":
    main()
