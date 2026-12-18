"""Build a Singapore-only CapitaLand JustPark catalogue.

CapitaLand's public JustPark page publishes the operator site directory and
current lot totals, but not map coordinates.  The maintained Parking Kaki
feed supplies coordinates for the same ``cl:`` site codes.  This script joins
those two maintained inputs, removes locations already represented by the
bundled catalogues, and writes the remaining CapitaLand sites under their
existing ``PK_CL_*`` IDs so saved links remain stable.  The Parking Kaki
importer excludes these ``cl:`` records after this split.

The backend source uses the same public JustPark endpoint for live
availability at request time and falls back to the static catalogue when that
endpoint is unavailable.

Usage::

    python fetch_capitaland_carparks.py
    python fetch_capitaland_carparks.py --locations fixtures/capitaland_carparks/locations.json --sites fixtures/capitaland_carparks/sites.json --as-of 2026-12-18
"""
from __future__ import annotations

import argparse
import csv
from datetime import date
import json
import math
import re
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

if __package__:
    from .fetch_parking_kaki_carparks import _as_text, _optional_bool, _rate_fields
else:  # Running this maintenance script directly from the repository root.
    from fetch_parking_kaki_carparks import _as_text, _optional_bool, _rate_fields


CAPITALAND_PAGE_URL = "https://justpark.capitaland.com/Lot-Availability"
CAPITALAND_POST_URL = "https://justpark.capitaland.com/AjaxNoAuth/OnHttpPost"
PARKING_KAKI_URL = "https://sgparkwhere-ingest.bluepills91.workers.dev/carparks"
REPO_ROOT = Path(__file__).resolve().parents[2]
OUTPUT_CSV = REPO_ROOT / "backend" / "app" / "data" / "capitaland_carparks.csv"

DUPLICATE_RADIUS_METRES = 40.0
_LAT_MIN, _LAT_MAX = 1.15, 1.50
_LNG_MIN, _LNG_MAX = 103.55, 104.10
_METRES_PER_DEGREE = 111_320.0


def _distance_metres(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    mean_lat = math.radians((lat1 + lat2) / 2)
    north = (lat2 - lat1) * _METRES_PER_DEGREE
    east = (lng2 - lng1) * _METRES_PER_DEGREE * math.cos(mean_lat)
    return math.hypot(north, east)


def _site_code(site: Mapping[str, Any]) -> str:
    return _as_text(site.get("SiteCode")).strip()


def _stable_id(site_code: str) -> str:
    """Keep operator-code distinctions such as ``B+`` in the stable ID."""
    normalized = site_code.upper().replace("+", "PLUS").replace("&", "AND")
    normalized = re.sub(r"[^A-Z0-9]+", "_", normalized).strip("_")
    # Keep the existing public PK_CL_* IDs while moving the records behind
    # the operator-backed source. This avoids breaking saved detail links.
    return f"PK_CL_{normalized}"


def _site_total(site: Mapping[str, Any], fallback: Any) -> int:
    for value in (site.get("LotTotal"), fallback):
        try:
            total = int(str(value).strip())
        except (TypeError, ValueError):
            continue
        if total >= 0:
            return total
    return 0


def build_capitaland_rows(
    sites: Iterable[Mapping[str, Any]],
    location_records: Iterable[Mapping[str, Any]],
    existing_points: Iterable[tuple[float, float]] = (),
    today: date | None = None,
    max_rate_age_days: int = 60,
    duplicate_radius: float = DUPLICATE_RADIUS_METRES,
) -> list[dict[str, Any]]:
    """Join operator sites to Singapore coordinates and remove duplicates."""
    refresh_date = today or date.today()
    locations: dict[str, Mapping[str, Any]] = {}
    for record in location_records:
        if not isinstance(record, Mapping):
            continue
        if _as_text(record.get("source")).lower() != "cl":
            continue
        external_id = _as_text(record.get("id"))
        code = external_id.removeprefix("cl:").strip()
        if not code:
            code = _as_text(record.get("carpark_no"))
        if code:
            locations[code.upper()] = record

    accepted = list(existing_points)
    seen_codes: set[str] = set()
    rows: list[dict[str, Any]] = []
    for site in sites:
        if not isinstance(site, Mapping):
            continue
        code = _site_code(site)
        if not code or code.upper() in seen_codes:
            continue
        record = locations.get(code.upper())
        if record is None:
            # The endpoint is authoritative for the current operator site
            # list, but a missing coordinate join is safer to omit than to
            # place using a guessed address or building centroid.
            continue
        try:
            lat, lng = float(record["lat"]), float(record["lng"])
        except (KeyError, TypeError, ValueError):
            continue
        if not (_LAT_MIN <= lat <= _LAT_MAX and _LNG_MIN <= lng <= _LNG_MAX):
            continue
        if any(
            _distance_metres(lat, lng, existing_lat, existing_lng) <= duplicate_radius
            for existing_lat, existing_lng in accepted
        ):
            continue

        name = _as_text(record.get("name")) or _as_text(site.get("SiteDesc"))
        address = _as_text(record.get("address")) or name
        if not name or not address:
            continue
        row: dict[str, Any] = {
            "carpark_id": _stable_id(code),
            "external_id": f"cl:{code}",
            "operator_site_code": code,
            "name": name,
            "address": address,
            "lat": lat,
            "lng": lng,
            "total_lots": _site_total(site, record.get("total_lots")),
            "is_sheltered": _optional_bool(record.get("is_sheltered")),
            "night_parking": _optional_bool(record.get("night_parking")),
            "free_parking": _as_text(record.get("free_parking")) or "NO",
            "short_term_parking": _as_text(record.get("short_term_parking")) or "WHOLE DAY",
            "car_park_type": _as_text(record.get("carpark_type")) or "CAR PARK",
            "is_central": "YES" if record.get("central_area") else "NO",
            "is_peak": "NO",
            "updated_at": _as_text(record.get("updated_at")),
        }
        rate_fields = _rate_fields(record, refresh_date, max_rate_age_days)
        if rate_fields.get("rate_source"):
            # The operator feed supplies availability, while the tariff is
            # inherited from the maintained Parking Kaki location record.
            # Keep both labels visible so users do not mistake a third-party
            # listing for a CapitaLand-published tariff.
            rate_fields["rate_source"] = f"Parking Kaki / {rate_fields['rate_source']}"
        row.update(rate_fields)
        rows.append(row)
        accepted.append((lat, lng))
        seen_codes.add(code.upper())

    return sorted(rows, key=lambda row: row["carpark_id"])


def _download_sites() -> list[dict[str, Any]]:
    import requests

    session = requests.Session()
    page = session.get(CAPITALAND_PAGE_URL, timeout=45, headers={"User-Agent": "ParkCastSG/1.0"})
    page.raise_for_status()
    token_match = re.search(
        r'name="__RequestVerificationToken"\s+type="hidden"\s+value="([^"]+)"',
        page.text,
        flags=re.IGNORECASE,
    )
    if token_match is None:
        raise ValueError("CapitaLand JustPark page is missing its request token")
    token = token_match.group(1)
    response = session.post(
        CAPITALAND_POST_URL,
        data={"JData": json.dumps({"DisplayType": "LotAvail", "LotType": None})},
        headers={
            "__RequestVerificationToken": token,
            "X-APIAction": "SelectSiteNoAuth/OnSelectSite",
            "x-ModID": "FELotAvail",
            "X-Requested-With": "XMLHttpRequest",
            "User-Agent": "ParkCastSG/1.0",
            "Referer": CAPITALAND_PAGE_URL,
        },
        timeout=45,
    )
    response.raise_for_status()
    payload = response.json()
    raw_result = payload.get("Result") if isinstance(payload, dict) else None
    if isinstance(raw_result, str):
        raw_result = json.loads(raw_result)
    if not isinstance(raw_result, list):
        raise ValueError("CapitaLand JustPark did not return a site list")
    return [site for site in raw_result if isinstance(site, dict)]


def _download_locations() -> list[dict[str, Any]]:
    import requests

    response = requests.get(PARKING_KAKI_URL, timeout=60, headers={"User-Agent": "ParkCastSG/1.0"})
    response.raise_for_status()
    payload = response.json()
    records = payload.get("carparks") if isinstance(payload, dict) else payload
    if not isinstance(records, list):
        raise ValueError("Parking Kaki did not return a carparks list")
    return [record for record in records if isinstance(record, dict)]


def _load_json(path: Path) -> list[dict[str, Any]]:
    with path.open(encoding="utf-8") as handle:
        payload = json.load(handle)
    if isinstance(payload, dict):
        payload = payload.get("sites") or payload.get("carparks")
    if not isinstance(payload, list):
        raise ValueError(f"{path} does not contain a list")
    return [item for item in payload if isinstance(item, dict)]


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
        "ura_lot_carparks.csv",
        "jtc_carparks.csv",
        "nparks_carparks.csv",
        "nus_carparks.csv",
        "smu_carparks.csv",
        "ite_carparks.csv",
        "suss_carparks.csv",
        "sim_carparks.csv",
        "parking_kaki_carparks.csv",
        "supplemental_carparks.csv",
        "openstreetmap_carparks.csv",
    ):
        points.extend(_load_points_from_csv(data_dir / filename, "lat", "lng"))
    return points


def write_rows(rows: list[dict[str, Any]], path: Path = OUTPUT_CSV) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = [
        "carpark_id",
        "external_id",
        "operator_site_code",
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
        "rate_valid_until",
        "updated_at",
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--locations", type=Path)
    parser.add_argument("--sites", type=Path)
    parser.add_argument("--output", type=Path, default=OUTPUT_CSV)
    parser.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    args = parser.parse_args()

    sites = _load_json(args.sites) if args.sites else _download_sites()
    locations = _load_json(args.locations) if args.locations else _download_locations()
    rows = build_capitaland_rows(sites, locations, _load_existing_points(), today=args.as_of)
    write_rows(rows, args.output)
    print(f"Saved {len(rows)} uncovered CapitaLand carparks -> {args.output}")


if __name__ == "__main__":
    main()
