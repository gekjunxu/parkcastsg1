"""Shared CSV loader for static carpark catalogues with optional rate metadata."""
from __future__ import annotations

import csv
from pathlib import Path


def _optional_bool(value: str | None) -> bool | None:
    normalized = (value or "").strip().upper()
    if normalized in {"YES", "TRUE", "1"}:
        return True
    if normalized in {"NO", "FALSE", "0"}:
        return False
    return None


def _optional_text(value: str | None) -> str | None:
    normalized = (value or "").strip()
    return normalized or None


def load_static_lookup(csv_path: Path, id_prefix: str) -> dict[str, dict]:
    lookup: dict[str, dict] = {}
    if not csv_path.exists():
        return lookup

    with csv_path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            carpark_id = row.get("carpark_id", "").strip().upper()
            name = row.get("name", "").strip()
            if not carpark_id or not name:
                continue
            raw_id = carpark_id.removeprefix(id_prefix.upper())
            try:
                lookup[raw_id] = {
                    "name": name,
                    "address": row.get("address", name).strip() or name,
                    "operator_site_code": row.get("operator_site_code", "").strip() or raw_id,
                    "lat": float(row["lat"]),
                    "lng": float(row["lng"]),
                    "total_lots": int(row.get("total_lots", 0) or 0),
                    "is_sheltered": _optional_bool(row.get("is_sheltered")),
                    "night_parking": _optional_bool(row.get("night_parking")),
                    "free_parking": row.get("free_parking", "NO").strip() or "NO",
                    "short_term_parking": row.get("short_term_parking", "WHOLE DAY").strip()
                    or "WHOLE DAY",
                    "car_park_type": row.get("car_park_type", "CAR PARK").strip()
                    or "CAR PARK",
                    "is_central": bool(_optional_bool(row.get("is_central"))),
                    "is_peak": bool(_optional_bool(row.get("is_peak"))),
                    "weekdays_rate_1": _optional_text(row.get("weekdays_rate_1")),
                    "weekdays_rate_2": _optional_text(row.get("weekdays_rate_2")),
                    "saturday_rate": _optional_text(row.get("saturday_rate")),
                    "sunday_ph_rate": _optional_text(row.get("sunday_ph_rate")),
                    "rate_source": _optional_text(row.get("rate_source")),
                    "rate_source_url": _optional_text(row.get("rate_source_url")),
                    "rate_as_of": _optional_text(row.get("rate_as_of")),
                    "rate_valid_until": _optional_text(row.get("rate_valid_until")),
                }
            except (KeyError, TypeError, ValueError):
                continue
    return lookup
