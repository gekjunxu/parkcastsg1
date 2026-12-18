"""Static lookup loaded from the maintained JTC carpark catalogue."""
from __future__ import annotations

import csv
from pathlib import Path


_CSV = Path(__file__).parent / "jtc_carparks.csv"


def _optional_bool(value: str) -> bool | None:
    normalized = value.strip().upper()
    if normalized == "YES":
        return True
    if normalized == "NO":
        return False
    return None


def _load() -> dict[str, dict]:
    lookup: dict[str, dict] = {}
    if not _CSV.exists():
        return lookup

    with _CSV.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            carpark_id = row.get("carpark_id", "").strip().upper()
            name = row.get("name", "").strip()
            if not carpark_id or not name:
                continue
            try:
                lookup[carpark_id] = {
                    "name": name,
                    "address": row.get("address", name).strip() or name,
                    "lat": float(row["lat"]),
                    "lng": float(row["lng"]),
                    "total_lots": int(row.get("total_lots", 0) or 0),
                    "is_sheltered": _optional_bool(row.get("is_sheltered", "")),
                    "night_parking": _optional_bool(row.get("night_parking", "")),
                    "free_parking": row.get("free_parking", "NO").strip() or "NO",
                    "short_term_parking": row.get("short_term_parking", "WHOLE DAY").strip()
                    or "WHOLE DAY",
                    "car_park_type": row.get("car_park_type", "CAR PARK").strip() or "CAR PARK",
                }
            except (KeyError, TypeError, ValueError):
                continue
    return lookup


JTC_CARPARK_LOOKUP = _load()
