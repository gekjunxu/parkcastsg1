"""Build the ITE carpark catalogue from maintained official pages.

ITE publishes current visitor-carpark tariffs on the locate-us page for each
of its three Singapore colleges.  The official page map anchors are kept as
stable coordinates here; the refreshable part is the tariff text.  The parser
fails closed when a page loses its expected college or rate markers.

Usage::

    python fetch_ite_carparks.py
    python fetch_ite_carparks.py --fixture-dir fixtures/ite_carparks --as-of 2026-12-18
"""
from __future__ import annotations

import argparse
import csv
from datetime import date
from html.parser import HTMLParser
import re
from pathlib import Path
from typing import Any, Mapping


ITE_URLS = {
    "central": "https://www.ite.edu.sg/about-ite/colleges/college-central/locate-us/",
    "east": "https://www.ite.edu.sg/about-ite/colleges/college-east/locate-us/",
    "west": "https://www.ite.edu.sg/about-ite/colleges/college-west/locate-us/",
}
REPO_ROOT = Path(__file__).resolve().parents[2]
OUTPUT_CSV = REPO_ROOT / "backend" / "app" / "data" / "ite_carparks.csv"
RATE_SOURCE = "ITE official locate us page"

# These points come from the Google map anchors embedded in ITE's official
# locate-us pages.  They identify the campus access area, not a guessed
# individual bay or entrance.
ITE_CARPARKS = (
    {
        "carpark_id": "ITE_CENTRAL",
        "name": "ITE College Central",
        "address": "2 Ang Mo Kio Drive Singapore 567720",
        "lat": 1.3777917,
        "lng": 103.8563337,
    },
    {
        "carpark_id": "ITE_EAST",
        "name": "ITE College East",
        "address": "10 Simei Avenue Singapore 486047",
        "lat": 1.3345901,
        "lng": 103.9545642,
    },
    {
        "carpark_id": "ITE_WEST",
        "name": "ITE College West",
        "address": "1 Choa Chu Kang Grove Singapore 688236",
        "lat": 1.3758303,
        "lng": 103.7524199,
    },
)

ITE_CARPARK_URLS = {
    "ITE_CENTRAL": ITE_URLS["central"],
    "ITE_EAST": ITE_URLS["east"],
    "ITE_WEST": ITE_URLS["west"],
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


def _require_markers(text: str, markers: tuple[str, ...], college: str) -> None:
    lowered = text.lower()
    missing = [marker for marker in markers if marker.lower() not in lowered]
    if missing:
        raise ValueError(f"ITE College {college} page is missing marker: {missing[0]}")


def _money(text: str, pattern: str, college: str) -> str:
    match = re.search(pattern, text, flags=re.IGNORECASE)
    if match is None:
        raise ValueError(f"ITE College {college} page is missing a vehicle rate")
    return f"${match.group(1)}"


def _base_row(carpark: Mapping[str, Any], as_of: date) -> dict[str, Any]:
    return {
        **carpark,
        "total_lots": 0,
        "is_sheltered": "",
        "night_parking": "YES",
        "free_parking": "SUN & PH FR 7AM-10.30PM",
        "short_term_parking": "WHOLE DAY",
        "car_park_type": "CAR PARK",
        "is_central": "NO",
        "is_peak": "NO",
        "rate_source": RATE_SOURCE,
        "rate_source_url": ITE_CARPARK_URLS[str(carpark["carpark_id"])],
        "rate_as_of": as_of.isoformat(),
    }


def _parse_central(html: str, as_of: date) -> dict[str, Any]:
    text = _plain_text(html)
    _require_markers(
        text,
        (
            "parking charges for ITE College Central",
            "unsheltered",
            "sheltered",
            "$0.02/min",
            "$0.04/min",
            "free parking on Sundays & Public Holidays",
            "overnight parking charges are capped at $5",
        ),
        "Central",
    )
    unsheltered = _money(text, r"\$(0\.\d{2})\s*/\s*min", "Central")
    sheltered = _money(text, r"\$(0\.\d{2})\s*/\s*min\s+or\s+\$1\.20/half\s+hr", "Central")
    overnight = f"2230-0700: {unsheltered}/min capped at $5 per night"
    row = _base_row(ITE_CARPARKS[0], as_of)
    row.update(
        {
            "weekdays_rate_1": (
                f"Unsheltered 0700-2230: {unsheltered}/min; "
                f"Sheltered 0700-1800: {sheltered}/min; "
                f"Sheltered 1801-2230: {unsheltered}/min"
            ),
            "weekdays_rate_2": overnight,
            "saturday_rate": f"0700-2230: {unsheltered}/min; {overnight}",
            "sunday_ph_rate": f"0700-2230: Free parking; {overnight}",
        }
    )
    return row


def _parse_east(html: str, as_of: date) -> dict[str, Any]:
    text = _plain_text(html)
    _require_markers(
        text,
        (
            "parking charges for ITE College East",
            "mondays - saturdays",
            "$1.20 per hr",
            "sundays & public holidays",
            "overnight parking",
        ),
        "East",
    )
    day_rate = _money(text, r"\$(1\.20)\s+per\s+hr\s*\(vehicles\)", "East")
    schedule = f"0700-2230: {day_rate} per hour"
    overnight = f"2230-0700: {day_rate} per hour capped at $5 per night"
    row = _base_row(ITE_CARPARKS[1], as_of)
    row.update(
        {
            "weekdays_rate_1": schedule,
            "weekdays_rate_2": overnight,
            "saturday_rate": f"{schedule}; {overnight}",
            "sunday_ph_rate": f"0700-2230: Free parking; {overnight}",
        }
    )
    return row


def _parse_west(html: str, as_of: date) -> dict[str, Any]:
    text = _plain_text(html)
    _require_markers(
        text,
        (
            "parking charges for ITE College West",
            "mondays to saturdays",
            "$0.02 per minute",
            "$0.60 per half hour",
            "sundays & public holidays",
            "overnight parking",
        ),
        "West",
    )
    day_rate = _money(text, r"\$(0\.60)\s+per\s+half\s+hour", "West")
    schedule = f"0700-2230: {day_rate} per 30 mins"
    overnight = f"2231-0659: {day_rate} per 30 mins capped at $5 per night"
    row = _base_row(ITE_CARPARKS[2], as_of)
    row.update(
        {
            "weekdays_rate_1": schedule,
            "weekdays_rate_2": overnight,
            "saturday_rate": f"{schedule}; {overnight}",
            "sunday_ph_rate": f"0700-2230: Free parking; {overnight}",
        }
    )
    return row


def parse_ite_pages(pages: Mapping[str, str], as_of: date) -> list[dict[str, Any]]:
    """Parse all three official ITE pages into stable static records."""
    missing = sorted(set(ITE_URLS) - set(pages))
    if missing:
        raise ValueError(f"missing ITE pages: {', '.join(missing)}")
    return [
        _parse_central(pages["central"], as_of),
        _parse_east(pages["east"], as_of),
        _parse_west(pages["west"], as_of),
    ]


def _download_pages() -> dict[str, str]:
    import requests

    pages: dict[str, str] = {}
    for key, url in ITE_URLS.items():
        response = requests.get(url, timeout=45, headers={"User-Agent": "ParkCastSG/1.0"})
        response.raise_for_status()
        pages[key] = response.text
    return pages


def _load_pages(fixture_dir: Path | None) -> dict[str, str]:
    if fixture_dir is None:
        return _download_pages()
    return {
        key: (fixture_dir / f"{key}.html").read_text(encoding="utf-8")
        for key in ITE_URLS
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
    rows = parse_ite_pages(_load_pages(args.fixture_dir), args.as_of)
    write_rows(rows, args.output)
    print(f"Saved {len(rows)} ITE carparks -> {args.output}")


if __name__ == "__main__":
    main()
