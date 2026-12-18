"""Build the SIM campus carpark catalogue from the official contact page.

SIM publishes visitor parking charges and operating hours for both its
Clementi campus and Management House on one maintained page.  The records
are kept separately from the third-party inventory so the operator tariff can
expire without removing the locations.

Usage::

    python fetch_sim_carparks.py
    python fetch_sim_carparks.py --fixture-dir fixtures/sim_carparks --as-of 2026-12-18
"""
from __future__ import annotations

import argparse
import csv
from datetime import date
from html.parser import HTMLParser
import re
from pathlib import Path
from typing import Any, Mapping


SIM_URL = "https://www.sim.edu.sg/contact-us"
REPO_ROOT = Path(__file__).resolve().parents[2]
OUTPUT_CSV = REPO_ROOT / "backend" / "app" / "data" / "sim_carparks.csv"
RATE_SOURCE = "SIM official contact page"

# These are campus-level points for the official addresses.  The Management
# House point follows SIM's linked Google Maps destination; the Clementi point
# is intentionally a stable campus address point rather than an invented
# gantry coordinate.
SIM_CARPARKS = (
    {
        "carpark_id": "SIM_CLEMENTI",
        "name": "SIM Clementi Campus",
        "address": "461 Clementi Road Singapore 599491",
        "lat": 1.329511,
        "lng": 103.776232,
    },
    {
        "carpark_id": "SIM_MANAGEMENT_HOUSE",
        "name": "SIM Management House",
        "address": "41 Namly Avenue Singapore 267616",
        "lat": 1.325965,
        "lng": 103.7999604,
    },
)


class _TextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        if data.strip():
            self.parts.append(data)


def _plain_text(html: str) -> str:
    parser = _TextParser()
    parser.feed(html)
    return re.sub(r"\s+", " ", " ".join(parser.parts)).strip()


def _require_markers(text: str, markers: tuple[str, ...]) -> None:
    lowered = text.lower()
    missing = [marker for marker in markers if marker.lower() not in lowered]
    if missing:
        raise ValueError(f"SIM contact page is missing marker: {missing[0]}")


def _base_row(carpark: Mapping[str, Any], as_of: date) -> dict[str, Any]:
    return {
        **carpark,
        "total_lots": 0,
        "is_sheltered": "",
        "night_parking": "NO",
        "free_parking": "NO",
        "short_term_parking": "0600-2359",
        "car_park_type": "CAR PARK",
        "is_central": "NO",
        "is_peak": "NO",
        "rate_source": RATE_SOURCE,
        "rate_source_url": SIM_URL,
        "rate_as_of": as_of.isoformat(),
        "rate_valid_until": "",
    }


def parse_sim_page(html: str, as_of: date) -> list[dict[str, Any]]:
    """Parse both SIM operator carparks from the maintained official page."""
    text = _plain_text(html)
    _require_markers(
        text,
        (
            "SIM Campus",
            "461 Clementi Road, Singapore 599491",
            "S$1.32 per hour",
            "15 minutes grace period",
            "Daily except public holidays",
            "SIM Management House",
            "41 Namly Avenue, Singapore 267616",
            "$2.50 per entry",
        ),
    )
    amount = re.search(r"S?\$\s*(1\.32)\s+per\s+hour", text, flags=re.IGNORECASE)
    if amount is None:
        raise ValueError("SIM contact page is missing the hourly visitor rate")
    hourly = f"${amount.group(1)} per hour (30-min block)"

    campus = _base_row(SIM_CARPARKS[0], as_of)
    campus.update(
        {
            "weekdays_rate_1": f"0600-2300: {hourly}",
            "weekdays_rate_2": "",
            "saturday_rate": f"0600-2300: {hourly}",
            "sunday_ph_rate": f"Sunday 0600-2300: {hourly}; Public holidays: closed",
        }
    )

    management_house = _base_row(SIM_CARPARKS[1], as_of)
    management_house.update(
        {
            "weekdays_rate_1": f"0600-1800: {hourly}",
            "weekdays_rate_2": "1801-2359: $2.50 per entry",
            "saturday_rate": "0600-2359: $2.50 per entry",
            "sunday_ph_rate": "0600-2359: $2.50 per entry; Public holidays: closed",
        }
    )
    return [campus, management_house]


def _download_page() -> str:
    import requests

    response = requests.get(SIM_URL, timeout=45, headers={"User-Agent": "ParkCastSG/1.0"})
    response.raise_for_status()
    return response.text


def _load_page(fixture_dir: Path | None) -> str:
    if fixture_dir is None:
        return _download_page()
    return (fixture_dir / "contact.html").read_text(encoding="utf-8")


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
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fixture-dir", type=Path)
    parser.add_argument("--output", type=Path, default=OUTPUT_CSV)
    parser.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    args = parser.parse_args()
    rows = parse_sim_page(_load_page(args.fixture_dir), args.as_of)
    write_rows(rows, args.output)
    print(f"Saved {len(rows)} SIM carparks -> {args.output}")


if __name__ == "__main__":
    main()
