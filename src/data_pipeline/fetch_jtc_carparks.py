"""Build the static JTC carpark catalogue from maintained official sources.

JTC publishes SVY21 coordinates and parking-window metadata, but not live
availability or monetary rates for most sites.  The maintained Punggol Digital
District visitor page is the exception: it publishes the current public tariff,
so the refresh appends that site with its direct rate provenance.

Usage:
    python fetch_jtc_carparks.py
    python fetch_jtc_carparks.py path/to/JTCCarparkInformation.csv
    python fetch_jtc_carparks.py path/to/JTCCarparkInformation.csv --pdd-page fixtures/jtc_carparks/punggol_digital_district.html --as-of 2026-12-18
"""
from __future__ import annotations

import argparse
import csv
from datetime import date
from html.parser import HTMLParser
import math
import re
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any


DATASET_ID = "d_3b0c377cde41041c93f893d0a92e9fe7"
DATASTORE_URL = (
    "https://data.gov.sg/api/action/datastore_search"
    f"?resource_id={DATASET_ID}&limit=1000"
)
PDD_PAGE_URL = "https://www.punggoldigitaldistrict.sg/get-to-pdd"
PDD_RATE_SOURCE = "Punggol Digital District official getting-here page"
PDD_CARPARK_ID = "PDD"
# The official page's embedded Google Maps anchor identifies the district
# carpark location. Keep the coordinate explicit and fail closed on the page's
# tariff markers rather than geocoding an address centroid.
PDD_LAT = 1.4126940442720977
PDD_LNG = 103.90302751212536
REPO_ROOT = Path(__file__).resolve().parents[2]
OUTPUT_CSV = REPO_ROOT / "backend" / "app" / "data" / "jtc_carparks.csv"

_LAT_MIN, _LAT_MAX = 1.15, 1.50
_LNG_MIN, _LNG_MAX = 103.55, 104.10
_METRES_PER_DEGREE = 111_320.0


class _PlainTextParser(HTMLParser):
    """Extract page text without depending on a third-party HTML parser."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        if data.strip():
            self.parts.append(data)


def _page_text(html: str) -> str:
    parser = _PlainTextParser()
    parser.feed(html)
    return re.sub(r"\s+", " ", " ".join(parser.parts)).strip()


def _distance_metres(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    mean_lat = math.radians((lat1 + lat2) / 2)
    north = (lat2 - lat1) * _METRES_PER_DEGREE
    east = (lng2 - lng1) * _METRES_PER_DEGREE * math.cos(mean_lat)
    return math.hypot(north, east)


def svy21_to_wgs84(x_coord: float, y_coord: float) -> tuple[float, float]:
    """Convert JTC's SVY21 easting/northing to ``(lng, lat)``."""
    # Keep pyproj out of the backend dependency set.  It is already a pipeline
    # dependency and is imported only when a refresh is actually run.
    from pyproj import Transformer

    transformer = Transformer.from_crs("EPSG:3414", "EPSG:4326", always_xy=True)
    lng, lat = transformer.transform(x_coord, y_coord)
    return float(lng), float(lat)


def build_jtc_rows(
    records: Iterable[dict[str, Any]],
    existing_points: Iterable[tuple[float, float]] = (),
    coordinate_converter: Callable[[float, float], tuple[float, float]] = svy21_to_wgs84,
    duplicate_radius: float = 40,
) -> list[dict[str, Any]]:
    """Normalize JTC records and remove locations already in the catalogue."""
    existing = list(existing_points)
    rows: dict[str, dict[str, Any]] = {}

    for record in records:
        if not isinstance(record, dict):
            continue
        carpark_id = str(record.get("car_park_no", "")).strip().upper()
        address = str(record.get("address", "")).strip()
        if not carpark_id or not address or carpark_id in rows:
            continue
        try:
            x_coord = float(record["x_coord"])
            y_coord = float(record["y_coord"])
            lng, lat = coordinate_converter(x_coord, y_coord)
        except (KeyError, TypeError, ValueError, IndexError):
            continue
        if not (_LAT_MIN <= lat <= _LAT_MAX and _LNG_MIN <= lng <= _LNG_MAX):
            continue
        if any(
            _distance_metres(lat, lng, existing_lat, existing_lng) <= duplicate_radius
            for existing_lat, existing_lng in existing
        ):
            continue

        car_park_type = str(record.get("car_park_type", "CAR PARK")).strip() or "CAR PARK"
        rows[carpark_id] = {
            "carpark_id": carpark_id,
            "name": address,
            "address": address,
            "lat": lat,
            "lng": lng,
            # JTC's public catalogue does not publish capacity.
            "total_lots": 0,
            "is_sheltered": "NO" if car_park_type.upper() == "SURFACE CAR PARK" else "",
            "night_parking": str(record.get("night_parking", "")).strip(),
            "free_parking": str(record.get("free_parking", "NO")).strip() or "NO",
            "short_term_parking": str(record.get("short_term_parking", "WHOLE DAY")).strip()
            or "WHOLE DAY",
            "car_park_type": car_park_type,
        }

    return [rows[carpark_id] for carpark_id in sorted(rows)]


def parse_pdd_page(html: str, as_of: date) -> dict[str, Any]:
    """Parse PDD's published public car tariff into one JTC catalogue row."""
    plain_text = _page_text(html)
    lowered = plain_text.lower()
    for marker in ("punggol digital district", "carpark rates", "15-min grace period"):
        if marker not in lowered:
            raise ValueError(f"PDD page is missing the expected marker: {marker}")

    weekday_day = re.search(
        r"0600hrs\s+to\s+1759hrs\s*\$\s*([0-9]+(?:\.[0-9]+)?)\s+per\s+30\s+minutes",
        plain_text,
        flags=re.IGNORECASE,
    )
    weekday_night = re.search(
        r"1800hrs\s+to\s+0559hrs\s*\$\s*([0-9]+(?:\.[0-9]+)?)\s+per\s+entry",
        plain_text,
        flags=re.IGNORECASE,
    )
    weekend = re.search(
        r"saturdays,?\s*sundays\s+and\s+public\s+holidays.*?"
        r"0600hrs\s+to\s+1759hrs\s*\$\s*([0-9]+(?:\.[0-9]+)?)\s+per\s+entry",
        plain_text,
        flags=re.IGNORECASE,
    )
    if weekday_day is None or weekday_night is None or weekend is None:
        raise ValueError("PDD page is missing one of the published car tariff bands")

    day_rate = weekday_day.group(1)
    night_rate = weekday_night.group(1)
    weekend_rate = weekend.group(1)
    return {
        "carpark_id": PDD_CARPARK_ID,
        "name": "Punggol Digital District",
        "address": "88 Punggol Way Singapore 829913",
        "lat": PDD_LAT,
        "lng": PDD_LNG,
        "total_lots": 0,
        "is_sheltered": "",
        "night_parking": "",
        "free_parking": "NO",
        "short_term_parking": "0600-2359",
        "car_park_type": "CAR PARK",
        "is_central": "NO",
        "is_peak": "NO",
        "weekdays_rate_1": f"15-min grace; Mon-Fri 0600-1759: ${day_rate} per 30 minutes",
        "weekdays_rate_2": f"Mon-Fri 1800-0559: ${night_rate} per entry",
        "saturday_rate": (
            f"15-min grace; Sat/Sun/PH 0600-1759: ${weekend_rate} per entry; "
            f"Sat/Sun/PH 1800-0559: ${weekend_rate} per entry"
        ),
        "sunday_ph_rate": (
            f"15-min grace; Sat/Sun/PH 0600-1759: ${weekend_rate} per entry; "
            f"Sat/Sun/PH 1800-0559: ${weekend_rate} per entry"
        ),
        "rate_source": PDD_RATE_SOURCE,
        "rate_source_url": PDD_PAGE_URL,
        "rate_as_of": as_of.isoformat(),
        "rate_valid_until": "",
    }


def build_pdd_rows(
    html: str,
    as_of: date,
    existing_points: Iterable[tuple[float, float]] = (),
    duplicate_radius: float = 40,
) -> list[dict[str, Any]]:
    """Return PDD only when its official location is not already covered."""
    row = parse_pdd_page(html, as_of)
    if any(
        _distance_metres(row["lat"], row["lng"], existing_lat, existing_lng)
        <= duplicate_radius
        for existing_lat, existing_lng in existing_points
    ):
        return []
    return [row]


def _download_records() -> list[dict[str, Any]]:
    import requests

    response = requests.get(DATASTORE_URL, timeout=30)
    response.raise_for_status()
    payload = response.json()
    records = payload.get("result", {}).get("records") if isinstance(payload, dict) else None
    if not isinstance(records, list):
        raise ValueError("data.gov.sg did not return JTC records")
    return [record for record in records if isinstance(record, dict)]


def _download_pdd_page() -> str:
    import requests

    response = requests.get(PDD_PAGE_URL, timeout=45, headers={"User-Agent": "ParkCastSG/1.0"})
    response.raise_for_status()
    encoding = response.apparent_encoding or response.encoding or "utf-8"
    return response.content.decode(encoding, errors="replace")


def _load_records(path: Path | None) -> list[dict[str, Any]]:
    if path is None:
        return _download_records()
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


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
    points: list[tuple[float, float]] = []
    points.extend(_load_points_from_csv(data_dir / "hdb_clean_coords.csv", "latitude", "longitude"))
    for filename in (
        "lta_carparks.csv",
        "ura_carparks.csv",
        "nus_carparks.csv",
        "smu_carparks.csv",
        "nparks_carparks.csv",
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
    ]
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(sorted(rows, key=lambda row: str(row.get("carpark_id", ""))))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("source", nargs="?", type=Path)
    parser.add_argument("--pdd-page", type=Path)
    parser.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    args = parser.parse_args()
    existing_points = _load_existing_points()
    rows = build_jtc_rows(_load_records(args.source), existing_points)
    pdd_html = (
        args.pdd_page.read_text(encoding="utf-8")
        if args.pdd_page is not None
        else _download_pdd_page()
    )
    rows.extend(
        build_pdd_rows(
            pdd_html,
            args.as_of,
            [*existing_points, *((row["lat"], row["lng"]) for row in rows)],
        )
    )
    write_rows(rows)
    print(f"Saved {len(rows)} JTC carparks (including official PDD page) -> {OUTPUT_CSV}")


if __name__ == "__main__":
    main()
