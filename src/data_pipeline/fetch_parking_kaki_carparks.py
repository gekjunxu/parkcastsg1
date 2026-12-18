"""Build a Singapore-only supplemental catalogue from Parking Kaki.

Parking Kaki (also branded SG Park Where in its public feed) combines public
government inventories with operator and community-maintained private
carparks.  This script deliberately excludes the HDB, LTA and EV-only rows so
the bundled government adapters remain authoritative.  A 40-metre spatial
guard removes records already covered by the other catalogues.

The feed's rate text is useful but not authoritative.  Rates are copied only
when the feed supplies a recent ``rate_as_of`` date; stale rates are removed
while the location remains available.  This keeps a location refresh from
silently turning an old tariff into current advice.
Imported rate rows retain the public feed URL so the UI can show users where
the supplemental tariff was obtained for independent checking.

Usage:
    python fetch_parking_kaki_carparks.py
    python fetch_parking_kaki_carparks.py path/to/carparks.json
"""
from __future__ import annotations

import argparse
import csv
from datetime import date, datetime
import json
import math
import re
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any


CARPARKS_URL = "https://sgparkwhere-ingest.bluepills91.workers.dev/carparks"
REPO_ROOT = Path(__file__).resolve().parents[2]
OUTPUT_CSV = REPO_ROOT / "backend" / "app" / "data" / "parking_kaki_carparks.csv"

DEFAULT_MAX_RATE_AGE_DAYS = 60
DUPLICATE_RADIUS_METRES = 40.0
_LAT_MIN, _LAT_MAX = 1.15, 1.50
_LNG_MIN, _LNG_MAX = 103.55, 104.10
_METRES_PER_DEGREE = 111_320.0
_EXCLUDED_SOURCES = frozenset({"hdb", "lta", "ev", "cl"})
_EXCLUDED_AGENCIES = frozenset({"hdb", "lta", "ura", "jtc", "nparks"})

# The public aggregator can retain a location after the operator has announced
# a closure.  Keep those records out of the location catalogue once the
# published closure date has passed.  The dates are deliberately explicit so
# a future refresh cannot silently resurrect a closed carpark.
_KNOWN_CLOSURES = (
    ("jcube", date(2023, 8, 7)),
    ("singapore turf club", date(2026, 9, 1)),
)


def _distance_metres(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    mean_lat = math.radians((lat1 + lat2) / 2)
    north = (lat2 - lat1) * _METRES_PER_DEGREE
    east = (lng2 - lng1) * _METRES_PER_DEGREE * math.cos(mean_lat)
    return math.hypot(north, east)


def _as_text(value: Any) -> str:
    return str(value).strip() if value is not None else ""


def _parse_date(value: Any) -> date | None:
    text = _as_text(value)
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _optional_bool(value: Any) -> bool | None:
    normalized = _as_text(value).upper()
    if normalized in {"YES", "TRUE", "1"}:
        return True
    if normalized in {"NO", "FALSE", "0"}:
        return False
    return None


def _stable_id(record: Mapping[str, Any]) -> tuple[str, str] | None:
    source = _as_text(record.get("source")).lower()
    external_id = _as_text(record.get("id"))
    if not external_id:
        carpark_no = _as_text(record.get("carpark_no"))
        external_id = f"{source}:{carpark_no}" if source and carpark_no else ""
    if not external_id:
        name = _as_text(record.get("name"))
        external_id = f"{source}:{name}" if source and name else ""
    if not external_id:
        return None
    stable = re.sub(r"[^A-Za-z0-9]+", "_", external_id).strip("_").upper()
    return external_id, f"PK_{stable}" if stable else None


def _rate_entries(record: Mapping[str, Any]) -> list[tuple[str, str]]:
    raw_rates = record.get("rates")
    if isinstance(raw_rates, str):
        try:
            raw_rates = json.loads(raw_rates)
        except json.JSONDecodeError:
            raw_rates = []
    if not isinstance(raw_rates, list):
        raw_rates = []

    entries: list[tuple[str, str]] = []
    for item in raw_rates:
        label = rate = ""
        if isinstance(item, Mapping):
            label = _as_text(item.get("label") or item.get("name") or item.get("period"))
            rate = _as_text(item.get("rate") or item.get("charge") or item.get("value"))
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            label, rate = _as_text(item[0]), _as_text(item[1])
        if rate:
            entries.append((label, rate))
    return entries


def _usable_rate(value: str) -> bool:
    lower = value.lower()
    if not value or value.strip() in {"-", "—"}:
        return False
    if any(marker in lower for marker in ("no parking", "closed", "not available")):
        return False
    if "free" in lower:
        return True
    # A cap alone is not a comparable parking tariff.  Preserve actual hourly,
    # minute, entry and first-period charges, which the frontend can explain.
    return bool(
        re.search(r"(?:/|per\s+)(?:hr|hour|entry|min(?:ute)?s?)\b", lower)
        or re.search(r"\b(?:first|1st|for)\s+\d+\s*(?:min|mins|minute|minutes|hr|hour)", lower)
    )


def _format_rate(label: str, value: str) -> str:
    normalized_label = re.sub(r"[–—−]", "-", label).strip()
    normalized_label = re.sub(r"\bother\s+times\b", "", normalized_label, flags=re.IGNORECASE)
    normalized_label = normalized_label.replace("(", "").replace(")", "")
    normalized_label = re.sub(r"\s+", " ", normalized_label).strip(" -:")
    if normalized_label.lower() in {
        "",
        "daily",
        "all days",
        "every day",
        "sat",
        "saturday",
        "sun",
        "sunday",
        "sun/ph",
        "sunday/ph",
    }:
        return value
    return f"{normalized_label}: {value}"


def _fresh_rate_date(record: Mapping[str, Any], today: date, max_age_days: int) -> date | None:
    rate_date = _parse_date(record.get("rate_as_of"))
    if rate_date is None:
        return None
    age = (today - rate_date).days
    if age < 0 or age > max_age_days:
        return None
    return rate_date


def _is_closed(name: str, refresh_date: date) -> bool:
    normalized = re.sub(r"[^a-z0-9]+", " ", name.lower()).strip()
    return any(
        marker in normalized and refresh_date >= closure_date
        for marker, closure_date in _KNOWN_CLOSURES
    )


def _rate_fields(
    record: Mapping[str, Any],
    today: date,
    max_rate_age_days: int,
) -> dict[str, str]:
    rate_date = _fresh_rate_date(record, today, max_rate_age_days)
    if rate_date is None:
        return {}

    weekday: list[str] = []
    saturday: list[str] = []
    sunday: list[str] = []
    for label, rate in _rate_entries(record):
        if not _usable_rate(rate):
            continue
        formatted = _format_rate(label, rate)
        lower_label = label.lower().replace("/", " ")
        if re.search(r"\bsun(?:day)?\b|public\s*holiday|\bph\b", lower_label):
            sunday.append(formatted)
        elif re.search(r"\bsat(?:urday)?\b", lower_label):
            saturday.append(formatted)
        else:
            weekday.append(formatted)

    if not weekday and not saturday and not sunday:
        fallback = _as_text(record.get("rate"))
        if _usable_rate(fallback):
            weekday.append(fallback)

    fields: dict[str, str] = {}
    if weekday:
        fields["weekdays_rate_1"] = weekday[0]
        if len(weekday) > 1:
            fields["weekdays_rate_2"] = "\n".join(weekday[1:])
    if saturday:
        fields["saturday_rate"] = "\n".join(saturday)
    if sunday:
        fields["sunday_ph_rate"] = "\n".join(sunday)
    if fields:
        fields["rate_source"] = _as_text(record.get("rate_source")) or "Parking Kaki"
        fields["rate_source_url"] = CARPARKS_URL
        fields["rate_as_of"] = rate_date.isoformat()
    return fields


def build_parking_kaki_rows(
    records: Iterable[Mapping[str, Any]],
    existing_points: Iterable[tuple[float, float]] = (),
    today: date | None = None,
    max_rate_age_days: int = DEFAULT_MAX_RATE_AGE_DAYS,
    duplicate_radius: float = DUPLICATE_RADIUS_METRES,
) -> list[dict[str, Any]]:
    """Normalize the feed, retaining only Singapore supplemental locations."""
    refresh_date = today or date.today()
    accepted_points = list(existing_points)
    rows: list[dict[str, Any]] = []
    seen_external_ids: set[str] = set()
    seen_stable_ids: set[str] = set()

    for record in records:
        if not isinstance(record, Mapping):
            continue
        source = _as_text(record.get("source")).lower()
        agency = _as_text(record.get("agency")).lower()
        if source in _EXCLUDED_SOURCES or agency in _EXCLUDED_AGENCIES:
            continue
        identity = _stable_id(record)
        if identity is None:
            continue
        external_id, carpark_id = identity
        if external_id in seen_external_ids or carpark_id in seen_stable_ids:
            continue

        name = _as_text(record.get("name"))
        address = _as_text(record.get("address")) or name
        if not name or not address:
            continue
        if _is_closed(name, refresh_date):
            continue
        try:
            lat, lng = float(record["lat"]), float(record["lng"])
        except (KeyError, TypeError, ValueError):
            continue
        if not (_LAT_MIN <= lat <= _LAT_MAX and _LNG_MIN <= lng <= _LNG_MAX):
            continue
        if any(
            _distance_metres(lat, lng, existing_lat, existing_lng) <= duplicate_radius
            for existing_lat, existing_lng in accepted_points
        ):
            continue

        try:
            total_lots = int(record.get("total_lots") or 0)
        except (TypeError, ValueError):
            total_lots = 0
        row: dict[str, Any] = {
            "carpark_id": carpark_id,
            "external_id": external_id,
            "name": name,
            "address": address,
            "lat": lat,
            "lng": lng,
            "total_lots": max(total_lots, 0),
            "is_sheltered": _optional_bool(record.get("is_sheltered")),
            "night_parking": _optional_bool(record.get("night_parking")),
            "free_parking": _as_text(record.get("free_parking")) or "NO",
            "short_term_parking": _as_text(record.get("short_term_parking")) or "WHOLE DAY",
            "car_park_type": _as_text(record.get("carpark_type")) or "CAR PARK",
            "is_central": "YES" if record.get("central_area") else "NO",
            "is_peak": "NO",
            "updated_at": _as_text(record.get("updated_at")),
        }
        row.update(_rate_fields(record, refresh_date, max_rate_age_days))
        rows.append(row)
        accepted_points.append((lat, lng))
        seen_external_ids.add(external_id)
        seen_stable_ids.add(carpark_id)

    return sorted(rows, key=lambda row: row["carpark_id"])


def _download_records() -> list[dict[str, Any]]:
    import requests

    response = requests.get(CARPARKS_URL, timeout=60, headers={"User-Agent": "ParkCastSG/1.0"})
    response.raise_for_status()
    payload = response.json()
    records = payload.get("carparks") if isinstance(payload, dict) else payload
    if not isinstance(records, list):
        raise ValueError("Parking Kaki did not return a carparks list")
    return [record for record in records if isinstance(record, dict)]


def _load_records(path: Path | None) -> list[dict[str, Any]]:
    if path is None:
        return _download_records()
    with path.open(encoding="utf-8") as handle:
        payload = json.load(handle)
    records = payload.get("carparks") if isinstance(payload, dict) else payload
    if not isinstance(records, list):
        raise ValueError("input is not a Parking Kaki carparks list")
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
        "supplemental_carparks.csv",
        "smu_carparks.csv",
        "ite_carparks.csv",
        "suss_carparks.csv",
        "sim_carparks.csv",
        "capitaland_carparks.csv",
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
        "updated_at",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source", nargs="?", type=Path)
    parser.add_argument("--max-rate-age-days", type=int, default=DEFAULT_MAX_RATE_AGE_DAYS)
    args = parser.parse_args()
    rows = build_parking_kaki_rows(
        _load_records(args.source),
        _load_existing_points(),
        max_rate_age_days=args.max_rate_age_days,
    )
    write_rows(rows)
    print(f"Saved {len(rows)} Parking Kaki carparks -> {OUTPUT_CSV}")


if __name__ == "__main__":
    main()
