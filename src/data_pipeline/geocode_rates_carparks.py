"""
Geocodes every current, dated carpark in CarparkRates.csv that is NOT already
tracked by any bundled Singapore catalogue, then saves the results to
backend/app/data/supplemental_carparks.csv.

The output CSV feeds the ``supplemental_carpark_lookup`` backend module so
that carparks with rate data but no live-availability API (e.g. private
mall carparks not in LTA DataMall) still appear in nearby searches.

Usage
-----
Run AFTER generating the coordinate-bearing catalogues, so names and
40-metre spatial duplicates are correctly suppressed:

    cd src/data_pipeline
    pip install -r requirements.txt
    python geocode_rates_carparks.py

OneMap is the preferred Singapore government geocoder. Since its search API
now requires an access token, set ``ONEMAP_ACCESS_TOKEN`` for a maintained
refresh. If it is unavailable, the script uses the Singapore-scoped Nominatim
fallback and records that source explicitly.

The output is rebuilt from current dated rate rows. Stale or retired tariffs
are not geocoded. When no OneMap token is configured, an already-known
supplemental coordinate is reused; otherwise it is only a fallback when a
fresh lookup is unavailable.
"""
from __future__ import annotations

import csv
from datetime import date
import math
import os
import re
import time
from pathlib import Path
from collections.abc import Mapping

import requests

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------

_REPO_ROOT = Path(__file__).resolve().parents[2]
_RATES_CSV = _REPO_ROOT / "backend" / "app" / "data" / "CarparkRates.csv"
_OUTPUT_CSV = _REPO_ROOT / "backend" / "app" / "data" / "supplemental_carparks.csv"
_HDB_COORDS_CSV = _REPO_ROOT / "backend" / "app" / "data" / "hdb_clean_coords.csv"

ONEMAP_URL = "https://www.onemap.gov.sg/api/common/elastic/search"
DUPLICATE_RADIUS_METRES = 40.0
MAX_RATE_AGE_DAYS = 60
_SINGAPORE_BOUNDS = (1.15, 1.50, 103.55, 104.15)
_CATALOGUE_FILES = (
    ("lta_carparks.csv", ("development", "name")),
    ("ura_carparks.csv", ("name",)),
    ("ura_lot_carparks.csv", ("name",)),
    ("jtc_carparks.csv", ("name",)),
    ("nparks_carparks.csv", ("name",)),
    ("nus_carparks.csv", ("name",)),
    ("smu_carparks.csv", ("name",)),
    ("ite_carparks.csv", ("name",)),
    ("suss_carparks.csv", ("name",)),
    ("sim_carparks.csv", ("name",)),
    ("parking_kaki_carparks.csv", ("name",)),
    ("capitaland_carparks.csv", ("name",)),
    ("openstreetmap_carparks.csv", ("name",)),
)


# ---------------------------------------------------------------------------
# Name normalisation (mirrors backend lta_rates_lookup.py)
# ---------------------------------------------------------------------------


def _normalise(name: str) -> str:
    return re.sub(r"\s+", " ", name.lower().strip())


def _canonical(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", _normalise(name))


def _distance_metres(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    earth_radius = 6_371_000.0
    lat1_rad, lat2_rad = math.radians(lat1), math.radians(lat2)
    delta_lat = math.radians(lat2 - lat1)
    delta_lng = math.radians(lng2 - lng1)
    a = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat1_rad) * math.cos(lat2_rad) * math.sin(delta_lng / 2) ** 2
    )
    return earth_radius * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def _in_singapore(lat: float, lng: float) -> bool:
    lat_min, lat_max, lng_min, lng_max = _SINGAPORE_BOUNDS
    return lat_min <= lat <= lat_max and lng_min <= lng <= lng_max


def _is_current_rate(
    row: Mapping[str, str],
    today: date | None = None,
    max_age_days: int = MAX_RATE_AGE_DAYS,
) -> bool:
    refresh_date = today or date.today()
    if not row.get("rate_source") or not row.get("rate_source_url"):
        return False
    try:
        as_of = date.fromisoformat((row.get("rate_as_of", "") or "")[:10])
        valid_until_text = (row.get("rate_valid_until", "") or "")[:10]
        valid_until = date.fromisoformat(valid_until_text) if valid_until_text else None
    except ValueError:
        return False
    age = (refresh_date - as_of).days
    return 0 <= age <= max_age_days and (valid_until is None or valid_until >= refresh_date)


# ---------------------------------------------------------------------------
# Build coverage indexes
# ---------------------------------------------------------------------------


def _read_points(path: Path, lat_field: str = "lat", lng_field: str = "lng") -> list[tuple[float, float]]:
    if not path.exists():
        return []
    points: list[tuple[float, float]] = []
    with path.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            try:
                lat, lng = float(row[lat_field]), float(row[lng_field])
            except (KeyError, TypeError, ValueError):
                continue
            if _in_singapore(lat, lng):
                points.append((lat, lng))
    return points


def _load_coverage() -> tuple[set[str], list[tuple[float, float]]]:
    """Load every coordinate-bearing non-supplemental catalogue."""
    data_dir = _REPO_ROOT / "backend" / "app" / "data"
    names: set[str] = set()
    points = _read_points(_HDB_COORDS_CSV, "latitude", "longitude")
    for filename, name_fields in _CATALOGUE_FILES:
        path = data_dir / filename
        if not path.exists():
            continue
        with path.open(encoding="utf-8", newline="") as handle:
            for row in csv.DictReader(handle):
                for field in name_fields:
                    name = (row.get(field, "") or "").strip()
                    if name:
                        names.add(_canonical(name))
                        break
                try:
                    lat, lng = float(row["lat"]), float(row["lng"])
                except (KeyError, TypeError, ValueError):
                    continue
                if _in_singapore(lat, lng):
                    points.append((lat, lng))
    return names, points


def _load_previous_supplemental() -> dict[str, tuple[float, float, str]]:
    """Use last-known Singapore coordinates only when OneMap cannot respond."""
    previous: dict[str, tuple[float, float, str]] = {}
    if not _OUTPUT_CSV.exists():
        return previous
    with _OUTPUT_CSV.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            try:
                lat, lng = float(row["lat"]), float(row["lng"])
            except (KeyError, TypeError, ValueError):
                continue
            name = (row.get("name", "") or "").strip()
            if name and _in_singapore(lat, lng):
                previous.setdefault(
                    _canonical(name),
                    (lat, lng, row.get("source", "OneMap") or "OneMap"),
                )
    return previous


# ---------------------------------------------------------------------------
# OneMap geocoder
# ---------------------------------------------------------------------------


_onemap_failure_reported = False


def _geocode_openstreetmap(name: str) -> tuple[tuple[float, float], str] | None:
    """Last-resort Singapore-only geocoding through the public OSM endpoint."""
    try:
        resp = requests.get(
            "https://nominatim.openstreetmap.org/search",
            params={
                "q": f"{name}, Singapore",
                "format": "jsonv2",
                "limit": 1,
                "countrycodes": "sg",
            },
            headers={"User-Agent": "ParkCastSG-maintenance/1.0"},
            timeout=15,
        )
        resp.raise_for_status()
        results = resp.json()
        if not isinstance(results, list) or not results:
            return None
        lat, lng = float(results[0]["lat"]), float(results[0]["lon"])
        if not _in_singapore(lat, lng):
            return None
        return (lat, lng), "OpenStreetMap Nominatim"
    except (KeyError, TypeError, ValueError, requests.RequestException) as exc:
        print(f"    OSM geocoder unavailable for {name!r}: {exc}")
        return None


def _geocode(name: str) -> tuple[tuple[float, float], str] | None:
    """Return Singapore coordinates and the actual geocoder source."""
    global _onemap_failure_reported
    query = name if "singapore" in name.lower() else f"{name} Singapore"
    headers = {}
    token = os.environ.get("ONEMAP_ACCESS_TOKEN", "").strip()
    if not token:
        if not _onemap_failure_reported:
            print("    ONEMAP_ACCESS_TOKEN is not set; using OSM fallback")
            _onemap_failure_reported = True
        return _geocode_openstreetmap(name)
    if token:
        headers["Authorization"] = token
    try:
        resp = requests.get(
            ONEMAP_URL,
            params={
                "searchVal": query,
                "returnGeom": "Y",
                "getAddrDetails": "Y",
                "pageNum": 1,
            },
            headers=headers,
            timeout=10,
        )
        resp.raise_for_status()
        data = resp.json()
    except (requests.RequestException, ValueError, TypeError) as exc:
        if not _onemap_failure_reported:
            print(f"    OneMap unavailable ({exc}); using OSM fallback")
            _onemap_failure_reported = True
        return _geocode_openstreetmap(name)

    if not isinstance(data, dict):
        return _geocode_openstreetmap(name)
    results = data.get("results", [])
    if not results:
        return _geocode_openstreetmap(name)

    first = results[0]
    try:
        lat, lng = float(first["LATITUDE"]), float(first["LONGITUDE"])
        return ((lat, lng), "OneMap") if _in_singapore(lat, lng) else _geocode_openstreetmap(name)
    except (KeyError, ValueError):
        return _geocode_openstreetmap(name)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------


def main() -> None:
    print("Loading existing Singapore catalogue coverage...")
    covered_names, covered_points = _load_coverage()
    print(f"  covered names: {len(covered_names)}; covered points: {len(covered_points)}")
    previous = _load_previous_supplemental()

    print("Reading CarparkRates.csv...")
    with open(_RATES_CSV, encoding="utf-8") as f:
        rates_rows = list(csv.DictReader(f))
    print(f"  {len(rates_rows)} rows")

    to_geocode: list[str] = []
    for row in rates_rows:
        name = row.get("carpark", "").strip()
        if not name:
            continue
        if not _is_current_rate(row):
            continue  # do not create a location for a stale or retired tariff
        if _canonical(name) in covered_names:
            continue  # already tracked by a coordinate-bearing source
        to_geocode.append(name)

    print(f"  {len(to_geocode)} current-rate carparks to geocode (not covered)")

    results: list[dict] = []
    failed: list[str] = []
    accepted_points = list(covered_points)

    for i, name in enumerate(to_geocode, 1):
        print(f"  [{i}/{len(to_geocode)}] Geocoding: {name!r}")
        previous_coords = previous.get(_canonical(name))
        delay = 0.0
        if previous_coords is not None:
            old_lat, old_lng, old_source = previous_coords
            coords = (old_lat, old_lng)
            source = old_source
            print("    Reusing previous Singapore coordinate")
        else:
            geocoded = _geocode(name)
            coords = geocoded[0] if geocoded is not None else None
            source = geocoded[1] if geocoded is not None else ""
            delay = 1.1 if source == "OpenStreetMap Nominatim" else 0.25
        if coords is None:
            print("    No result")
            failed.append(name)
        else:
            lat, lng = coords
            if any(
                _distance_metres(lat, lng, existing_lat, existing_lng) <= DUPLICATE_RADIUS_METRES
                for existing_lat, existing_lng in accepted_points
            ):
                print("    Duplicate within 40m; skipped")
            else:
                print(f"    Added {lat:.6f}, {lng:.6f} ({source})")
                results.append({"name": name, "lat": lat, "lng": lng, "source": source})
                accepted_points.append((lat, lng))
        # Nominatim's public service asks clients to stay at or below 1 req/s.
        if delay:
            time.sleep(delay)

    _OUTPUT_CSV.parent.mkdir(parents=True, exist_ok=True)
    temporary_output = _OUTPUT_CSV.with_suffix(".csv.tmp")
    with temporary_output.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=["name", "lat", "lng", "source"])
        writer.writeheader()
        writer.writerows(results)
    os.replace(temporary_output, _OUTPUT_CSV)

    print(f"\nSaved {len(results)} rows -> {_OUTPUT_CSV}")
    if failed:
        print(f"Could not geocode {len(failed)} entries:")
        for n in failed:
            print(f"  - {n}")


if __name__ == "__main__":
    main()
