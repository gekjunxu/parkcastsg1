"""Build the SUSS Clementi campus carpark catalogue from official pages.

SUSS publishes a visitor tariff and operating restrictions on its maintained
student-resources page.  The campus page supplies the address and embedded
map anchor.  This script keeps the single official campus record separately
from third-party inventory so its rate can expire without removing the map
location.

Usage::

    python fetch_suss_carparks.py
    python fetch_suss_carparks.py --fixture-dir fixtures/suss_carparks --as-of 2026-12-18
"""
from __future__ import annotations

import argparse
import csv
from datetime import date
from html.parser import HTMLParser
import re
from pathlib import Path
from typing import Any, Mapping


SUSS_URLS = {
    "parking": "https://www.suss.edu.sg/life-at-suss/onboarding/orientation/student-resources",
    "location": "https://www.suss.edu.sg/about-suss/campus-locations",
}
REPO_ROOT = Path(__file__).resolve().parents[2]
OUTPUT_CSV = REPO_ROOT / "backend" / "app" / "data" / "suss_carparks.csv"
RATE_SOURCE = "SUSS official student-resources page"

SUSS_CARPARK = {
    "carpark_id": "SUSS_CLEMENTI",
    "name": "SUSS Clementi Campus",
    "address": "463 Clementi Road Singapore 599494",
    # Embedded map anchor from SUSS's official campus-locations page.
    "lat": 1.3290863616407644,
    "lng": 103.77362177567913,
}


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


def _require_markers(text: str, markers: tuple[str, ...], page: str) -> None:
    lowered = text.lower()
    missing = [marker for marker in markers if marker.lower() not in lowered]
    if missing:
        raise ValueError(f"SUSS {page} page is missing marker: {missing[0]}")


def parse_suss_pages(pages: Mapping[str, str], as_of: date) -> list[dict[str, Any]]:
    """Parse the maintained SUSS parking and campus-location pages."""
    missing = sorted(set(SUSS_URLS) - set(pages))
    if missing:
        raise ValueError(f"missing SUSS pages: {', '.join(missing)}")

    parking = _plain_text(pages["parking"])
    location = _plain_text(pages["location"])
    _require_markers(
        parking,
        (
            "parking at suss",
            "sim members, suss students and visitors",
            "$1.32 per hour",
            "closed on public holidays",
            "overnight parking is not allowed",
        ),
        "parking",
    )
    _require_markers(
        location,
        ("blk c@clementi campus", "463 clementi road", "explore interactive map"),
        "campus-location",
    )

    amount = re.search(
        r"\$\s*([0-9]+(?:\.[0-9]+)?)\s+per\s+hour",
        parking,
        flags=re.IGNORECASE,
    )
    if amount is None:
        raise ValueError("SUSS parking page is missing the hourly visitor rate")

    rate = f"${amount.group(1)} per hour (30-min block)"
    row = {
        **SUSS_CARPARK,
        "total_lots": 0,
        "is_sheltered": "",
        "night_parking": "NO",
        "free_parking": "NO",
        "short_term_parking": "0600-2359",
        "car_park_type": "CAR PARK",
        "is_central": "NO",
        "is_peak": "NO",
        "weekdays_rate_1": f"0600-2359: {rate}",
        "weekdays_rate_2": "",
        "saturday_rate": f"0600-2359: {rate}",
        # The model has one Sunday/PH field; preserve both cases in one
        # schedule so normal Sundays remain priced while public holidays show
        # the operator's closure text instead of an invented rate.
        "sunday_ph_rate": f"Public holidays: closed; Sunday 0600-2359: {rate}",
        "rate_source": RATE_SOURCE,
        "rate_source_url": SUSS_URLS["parking"],
        "rate_as_of": as_of.isoformat(),
        "rate_valid_until": "",
    }
    return [row]


def _download_pages() -> dict[str, str]:
    import requests

    pages: dict[str, str] = {}
    for key, url in SUSS_URLS.items():
        response = requests.get(url, timeout=45, headers={"User-Agent": "ParkCastSG/1.0"})
        response.raise_for_status()
        pages[key] = response.text
    return pages


def _load_pages(fixture_dir: Path | None) -> dict[str, str]:
    if fixture_dir is None:
        return _download_pages()
    return {
        key: (fixture_dir / f"{key}.html").read_text(encoding="utf-8")
        for key in SUSS_URLS
    }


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
    rows = parse_suss_pages(_load_pages(args.fixture_dir), args.as_of)
    write_rows(rows, args.output)
    print(f"Saved {len(rows)} SUSS carpark -> {args.output}")


if __name__ == "__main__":
    main()
