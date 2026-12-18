"""Build the public SMU carpark catalogue from the official visitor page.

SMU publishes three public carparks and a dated tariff table on its visitor
page.  The parser keeps only the tariff schedule active on the refresh date;
this matters when SMU publishes a future schedule alongside the current one.

Usage:
    python fetch_smu_carparks.py
    python fetch_smu_carparks.py path/to/smu-visitor.html
"""
from __future__ import annotations

import argparse
import csv
from datetime import date, datetime
from html.parser import HTMLParser
import re
from pathlib import Path
from typing import Any


SMU_URL = "https://www.smu.edu.sg/campus-life/visiting-smu"
REPO_ROOT = Path(__file__).resolve().parents[2]
OUTPUT_CSV = REPO_ROOT / "backend" / "app" / "data" / "smu_carparks.csv"
RATE_SOURCE = "SMU official visitor page"

# Coordinates are the stable map points for the three access carparks, paired
# with the addresses published on SMU's page.  The refreshable part is the
# names, addresses and dated tariff table, not a one-time geocoder response.
SMU_CARPARKS = (
    {
        "carpark_id": "SMU_ADMINISTRATION",
        "name": "SMU Administration Building",
        "address": "81 Victoria Street S188065",
        "lat": 1.296561,
        "lng": 103.852127,
    },
    {
        "carpark_id": "SMU_LKCSB",
        "name": "SMU Lee Kong Chian School of Business Carpark",
        "address": "50 Stamford Road S178899",
        "lat": 1.2953273,
        "lng": 103.8506022,
    },
    {
        "carpark_id": "SMU_YPHSL",
        "name": "SMU Yong Pung How School of Law",
        "address": "55 Armenian Street S179943",
        "lat": 1.294866,
        "lng": 103.848763,
    },
)


class _SmuTableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[tuple[dict[str, date | None], list[str]]] = []
        self.text_parts: list[str] = []
        self._row: list[str] | None = None
        self._cell: list[str] | None = None
        self._block = {"from": None, "until": None}

    def _update_block(self, value: str) -> None:
        marker = re.search(
            r"rates?\s+effective\s+(from|until)\s+([0-9]{1,2}\s+[A-Za-z]{3,9}\s+[0-9]{4})",
            value,
            flags=re.IGNORECASE,
        )
        if not marker:
            return
        parsed = _parse_human_date(marker.group(2))
        if marker.group(1).lower() == "from":
            self._block = {"from": parsed, "until": None}
        else:
            self._block = {"from": None, "until": parsed}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() == "tr":
            self._row = []
        elif tag.lower() in {"td", "th"} and self._row is not None:
            self._cell = []

    def handle_endtag(self, tag: str) -> None:
        normalized = tag.lower()
        if normalized in {"td", "th"} and self._row is not None and self._cell is not None:
            value = re.sub(r"\s+", " ", "".join(self._cell)).strip()
            self._row.append(value)
            self._cell = None
        elif normalized == "tr" and self._row is not None:
            if self._row:
                self.rows.append((dict(self._block), self._row))
            self._row = None

    def handle_data(self, data: str) -> None:
        if not data.strip():
            return
        self.text_parts.append(data)
        self._update_block(data)
        if self._cell is not None:
            self._cell.append(data)


def _parse_human_date(value: str) -> date | None:
    for format_string in ("%d %b %Y", "%d %B %Y"):
        try:
            return datetime.strptime(value, format_string).date()
        except ValueError:
            continue
    return None


def _normalise_time(value: str) -> str | None:
    normalized = value.lower().replace(" ", "")
    normalized = normalized.replace("hours", "h").replace("hour", "h")
    compact = re.search(r"(\d{4})h?(?:to|-)(\d{4})h?", normalized)
    if compact:
        return f"{compact.group(1)}-{compact.group(2)}"
    match = re.search(r"(\d{1,2})(?::?(\d{2}))?h?(?:to|-)(\d{1,2})(?::?(\d{2}))?h?", normalized)
    if not match:
        return None
    start_hour, start_min, end_hour, end_min = match.groups()
    return f"{int(start_hour):02d}{int(start_min or 0):02d}-{int(end_hour):02d}{int(end_min or 0):02d}"


def _normalise_rate_rows(
    rows: list[tuple[dict[str, date | None], list[str]]],
    as_of: date,
) -> tuple[list[str], date | None, date | None]:
    grouped: dict[tuple[date | None, date | None], list[list[str]]] = {}
    for block, cells in rows:
        if len(cells) < 2:
            continue
        time_text = next((cell for cell in cells if _normalise_time(cell)), "")
        time_range = _normalise_time(time_text)
        if time_range is None:
            continue
        time_index = next(
            (index for index, cell in enumerate(cells) if _normalise_time(cell)),
            -1,
        )
        rate = next((cell for cell in cells[time_index + 1 :] if "$" in cell), "")
        if not rate:
            continue
        key = (block.get("from"), block.get("until"))
        grouped.setdefault(key, []).append([time_range, rate])

    active: list[tuple[tuple[date | None, date | None], list[list[str]]]] = []
    for key, values in grouped.items():
        effective_from, effective_until = key
        if effective_from is not None and as_of < effective_from:
            continue
        if effective_until is not None and as_of > effective_until:
            continue
        active.append((key, values))
    if not active:
        # A page with an undated table is still parseable; a dated future-only
        # table intentionally returns no rates for the current refresh date.
        undated = grouped.get((None, None), [])
        return ([f"{time}: {rate}" for time, rate in undated], None, None)

    active.sort(key=lambda item: item[0][0] or date.min, reverse=True)
    (effective_from, effective_until), values = active[0]
    rate_date = effective_from or (as_of if effective_until is not None else None)
    return ([f"{time}: {rate}" for time, rate in values], rate_date, effective_until)


def parse_smu_page(html: str, as_of: date | None = None) -> list[dict[str, Any]]:
    """Parse the three public SMU locations and the tariff active on ``as_of``."""
    refresh_date = as_of or date.today()
    parser = _SmuTableParser()
    parser.feed(html)
    plain_text = re.sub(r"\s+", " ", " ".join(parser.text_parts)).strip()
    required_markers = ("81 Victoria Street", "50 Stamford Road", "55 Armenian Street")
    if not all(marker.lower() in plain_text.lower() for marker in required_markers):
        raise ValueError("SMU carpark markers are missing from the official page")

    rates, rate_date, rate_valid_until = _normalise_rate_rows(parser.rows, refresh_date)
    rows: list[dict[str, Any]] = []
    for carpark in SMU_CARPARKS:
        row: dict[str, Any] = {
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
        }
        if rates:
            row["weekdays_rate_1"] = rates[0]
            if len(rates) > 1:
                row["weekdays_rate_2"] = "\n".join(rates[1:])
            row["rate_as_of"] = (rate_date or refresh_date).isoformat()
            if rate_valid_until is not None:
                row["rate_valid_until"] = rate_valid_until.isoformat()
            row["rate_source_url"] = SMU_URL
        rows.append(row)
    return rows


def _download_page() -> str:
    import requests

    response = requests.get(SMU_URL, timeout=30, headers={"User-Agent": "ParkCastSG/1.0"})
    response.raise_for_status()
    return response.text


def _load_page(path: Path | None) -> str:
    if path is None:
        return _download_page()
    return path.read_text(encoding="utf-8")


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
    parser.add_argument("source", nargs="?", type=Path)
    args = parser.parse_args()
    rows = parse_smu_page(_load_page(args.source))
    write_rows(rows)
    print(f"Saved {len(rows)} SMU carparks -> {OUTPUT_CSV}")


if __name__ == "__main__":
    main()
