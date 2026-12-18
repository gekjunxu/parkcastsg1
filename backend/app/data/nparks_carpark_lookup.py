"""Static lookup loaded from the maintained NParks carpark catalogue."""
from __future__ import annotations

import csv
from pathlib import Path


_CSV = Path(__file__).parent / "nparks_carparks.csv"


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
            raw_id = carpark_id.removeprefix("NPARKS_")
            try:
                lookup[raw_id] = {
                    "name": name,
                    "address": row.get("address", name).strip() or name,
                    "lat": float(row["lat"]),
                    "lng": float(row["lng"]),
                    "total_lots": int(row.get("total_lots", 0) or 0),
                    "is_sheltered": False,
                    "night_parking": None,
                    "free_parking": row.get("free_parking", "NO").strip() or "NO",
                    "short_term_parking": row.get("short_term_parking", "WHOLE DAY").strip()
                    or "WHOLE DAY",
                    "car_park_type": row.get("car_park_type", "SURFACE CAR PARK").strip()
                    or "SURFACE CAR PARK",
                }
            except (KeyError, TypeError, ValueError):
                continue
    return lookup


NPARKS_CARPARK_LOOKUP = _load()
