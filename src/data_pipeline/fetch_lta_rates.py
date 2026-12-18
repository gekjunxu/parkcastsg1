"""Refresh the maintained LTA OneMotoring parking-rate catalogue.

The official OneMotoring site publishes seven Singapore-only parking-rate
tables.  This importer discovers those pages from the site's own selector,
parses only the expected ``parking_rate`` table, and records the refresh date
and source URL with every row.  It fails closed when a page loses its table or
the expected five-column shape.

The small override file is deliberately limited to rates reviewed from
operator pages that LTA does not publish.  Those rows still carry their source
URL and are hidden by the runtime after the normal 60-day freshness window.

Usage::

    python src/data_pipeline/fetch_lta_rates.py
    python src/data_pipeline/fetch_lta_rates.py --as-of 2026-12-18
    python src/data_pipeline/fetch_lta_rates.py --fixture-dir fixtures/lta_rates --as-of 2026-12-18
"""
from __future__ import annotations

import argparse
import csv
from datetime import date, datetime
from html.parser import HTMLParser
import json
import re
from collections.abc import Iterable, Mapping
from pathlib import Path
from urllib.parse import urljoin


LTA_PARKING_URL = (
    "https://onemotoring.lta.gov.sg/content/onemotoring/home/"
    "owning/ongoing-car-costs/parking/parking_rates.html"
)
OUTPUT_CSV = Path(__file__).resolve().parents[2] / "backend" / "app" / "data" / "CarparkRates.csv"
OVERRIDES_PATH = Path(__file__).resolve().parent / "fixtures" / "lta_rates" / "overrides.json"
OPERATOR_OVERRIDES_PATH = Path(__file__).resolve().parent / "fixtures" / "lta_rates" / "operator_overrides.json"
EXPECTED_CATEGORIES = {
    "Orchard",
    "Central, North & North East",
    "East",
    "South & CBD",
    "West",
    "Hotels",
    "Singapore Attractions",
}
CATEGORY_PRECEDENCE = {
    # These pages are more specific than a regional table when the same hotel
    # or attraction is repeated in both places.
    "Singapore Attractions": 0,
    "Hotels": 1,
    "Orchard": 2,
    "Central, North & North East": 3,
    "East": 4,
    "South & CBD": 5,
    "West": 6,
}
RATE_FIELDS = (
    "weekdays_rate_1",
    "weekdays_rate_2",
    "saturday_rate",
    "sunday_publicholiday_rate",
)
OUTPUT_FIELDS = (
    "carpark",
    "category",
    *RATE_FIELDS,
    "rate_source",
    "rate_source_url",
    "rate_as_of",
    "rate_valid_until",
)


def _normalise(value: str) -> str:
    return re.sub(r"\s+", " ", value.replace("\u00a0", " ")).strip()


def _canonical_name(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", _normalise(value).lower())


def _parse_date(value: str) -> date | None:
    text = _normalise(value)
    for fmt in ("%d %B %Y", "%d %b %Y", "%d %B, %Y", "%d %b, %Y"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def _valid_until(text: str) -> str:
    match = re.search(
        r"\b(?:till|until|through|close(?:s|d)?(?:\s+on)?)\s+"
        r"(\d{1,2}\s+[A-Za-z]+\s+\d{4})\b",
        text,
        flags=re.IGNORECASE,
    )
    if not match:
        return ""
    parsed = _parse_date(match.group(1))
    return parsed.isoformat() if parsed else ""


class _PageOptionParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.options: list[tuple[str, str]] = []
        self._option_value = ""
        self._option_text: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() != "option":
            return
        attrs_by_name = dict(attrs)
        self._option_value = attrs_by_name.get("value") or ""
        self._option_text = []

    def handle_data(self, data: str) -> None:
        if self._option_text is not None:
            self._option_text.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag.lower() != "option" or self._option_text is None:
            return
        label = _normalise("".join(self._option_text))
        if self._option_value and label:
            self.options.append((label, self._option_value))
        self._option_value = ""
        self._option_text = None


class _RateTableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[list[str]] = []
        self._table_depth = 0
        self._row: list[str] | None = None
        self._cell: list[str] | None = None
        self._cell_tag = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        lower_tag = tag.lower()
        attrs_by_name = dict(attrs)
        if lower_tag == "table" and "parking_rate" in (attrs_by_name.get("class") or "").split():
            self._table_depth = 1
            return
        if not self._table_depth:
            return
        if lower_tag == "table":
            self._table_depth += 1
        elif lower_tag == "tr":
            self._row = []
        elif lower_tag in {"td", "th"} and self._row is not None:
            self._cell = []
            self._cell_tag = lower_tag
        elif lower_tag == "br" and self._cell is not None:
            self._cell.append(" ")

    def handle_endtag(self, tag: str) -> None:
        lower_tag = tag.lower()
        if not self._table_depth:
            return
        if lower_tag in {"td", "th"} and self._cell is not None and self._row is not None:
            self._row.append(_normalise("".join(self._cell)))
            self._cell = None
            self._cell_tag = ""
        elif lower_tag == "tr" and self._row is not None:
            if self._row:
                self.rows.append(self._row)
            self._row = None
        elif lower_tag == "table":
            self._table_depth -= 1

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell.append(data)


def parse_page_options(html: str, base_url: str = LTA_PARKING_URL) -> dict[str, str]:
    parser = _PageOptionParser()
    parser.feed(html)
    discovered: dict[str, str] = {}
    for label, value in parser.options:
        if label not in EXPECTED_CATEGORIES:
            continue
        discovered[label] = urljoin(base_url, value)
    missing = EXPECTED_CATEGORIES - discovered.keys()
    if missing:
        raise ValueError(f"LTA parking selector is missing categories: {sorted(missing)}")
    return {category: discovered[category] for category in sorted(EXPECTED_CATEGORIES)}


def parse_rate_table(html: str, category: str, source_url: str, as_of: date) -> list[dict[str, str]]:
    parser = _RateTableParser()
    parser.feed(html)
    rows: list[dict[str, str]] = []
    for cells in parser.rows:
        if len(cells) != 5 or cells[0].lower() == "car park":
            continue
        name = cells[0]
        if not name:
            continue
        values = {field: cells[index] or "-" for index, field in enumerate(RATE_FIELDS, start=1)}
        rows.append(
            {
                "carpark": name,
                "category": category,
                **values,
                "rate_source": "LTA OneMotoring parking rates",
                "rate_source_url": source_url,
                "rate_as_of": as_of.isoformat(),
                "rate_valid_until": _valid_until(" ".join((name, *values.values()))),
            }
        )
    if not rows:
        raise ValueError(f"LTA page {source_url} has no parking-rate rows")
    return rows


def merge_rate_rows(
    page_rows: Iterable[Mapping[str, str]],
    overrides: Iterable[Mapping[str, str]] = (),
) -> list[dict[str, str]]:
    merged: dict[str, dict[str, str]] = {}
    page_rows_list = list(page_rows)
    for is_override, raw in [
        *[(False, row) for row in page_rows_list],
        *[(True, row) for row in overrides],
    ]:
        row = {field: _normalise(str(raw.get(field, ""))) for field in OUTPUT_FIELDS}
        if not row["carpark"] or not row["category"]:
            raise ValueError("LTA rate row is missing carpark or category")
        key = _canonical_name(row["carpark"])
        if not key:
            raise ValueError(f"LTA rate row has unusable carpark name: {row['carpark']!r}")
        for field in RATE_FIELDS:
            row[field] = row[field] or "-"
        if not row["rate_source"] or not row["rate_source_url"] or not row["rate_as_of"]:
            raise ValueError(f"LTA rate row is missing provenance: {row['carpark']!r}")
        previous = merged.get(key)
        if previous is not None:
            if is_override:
                # A reviewed operator page is deliberately allowed to replace
                # LTA's generic row (for example, IKEA's receipt promotion).
                merged[key] = row
                continue
            comparable = tuple(previous[field] for field in RATE_FIELDS)
            current = tuple(row[field] for field in RATE_FIELDS)
            if comparable != current and previous["category"] == row["category"]:
                raise ValueError(
                    f"conflicting LTA rate rows for {row['carpark']!r}: "
                    f"{previous['rate_source_url']} vs {row['rate_source_url']}"
                )
            previous_priority = CATEGORY_PRECEDENCE.get(previous["category"], 99)
            current_priority = CATEGORY_PRECEDENCE.get(row["category"], 99)
            if current_priority < previous_priority:
                merged[key] = row
            # Different regional/specialized pages can repeat one physical
            # carpark. Keep the more specific page rather than silently
            # letting request order choose a tariff.
            continue
        merged[key] = row
    return sorted(merged.values(), key=lambda row: (_canonical_name(row["carpark"]), row["carpark"]))


def drop_expired_rate_rows(
    rows: Iterable[Mapping[str, str]],
    as_of: date,
) -> list[dict[str, str]]:
    """Remove rows whose published closure/promotion date has passed."""
    active: list[dict[str, str]] = []
    for raw in rows:
        row = dict(raw)
        valid_until_text = str(row.get("rate_valid_until", "") or "").strip()[:10]
        if valid_until_text:
            try:
                valid_until = date.fromisoformat(valid_until_text)
            except ValueError:
                # Keep malformed metadata visible to the provenance audit; do
                # not silently turn an unparseable expiry into a live rate.
                active.append(row)
                continue
            if valid_until < as_of:
                continue
        active.append(row)
    return active


def load_overrides(path: Path = OVERRIDES_PATH) -> list[dict[str, str]]:
    if not path.exists():
        return []
    with path.open(encoding="utf-8") as handle:
        payload = json.load(handle)
    if not isinstance(payload, list) or not all(isinstance(item, dict) for item in payload):
        raise ValueError(f"{path} must contain a list of rate objects")
    return [dict(item) for item in payload]


def write_rates(rows: Iterable[Mapping[str, str]], path: Path = OUTPUT_CSV) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=OUTPUT_FIELDS)
        writer.writeheader()
        writer.writerows(rows)


def _download(url: str) -> str:
    import requests

    response = requests.get(url, timeout=45, headers={"User-Agent": "ParkCastSG/1.0"})
    response.raise_for_status()
    # LTA declares UTF-8. Prefer that declaration over chardet's guess so
    # tariff characters such as 1/2-hour (½) are not replaced by �.
    encoding = response.encoding or getattr(response, "apparent_encoding", None) or "utf-8"
    return response.content.decode(encoding, errors="replace")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    parser.add_argument("--fixture-dir", type=Path)
    parser.add_argument("--overrides", type=Path, default=OVERRIDES_PATH)
    parser.add_argument("--operator-overrides", type=Path, default=OPERATOR_OVERRIDES_PATH)
    parser.add_argument("--output", type=Path, default=OUTPUT_CSV)
    args = parser.parse_args()

    if args.fixture_dir:
        landing = (args.fixture_dir / "landing.html").read_text(encoding="utf-8")
        pages = parse_page_options(landing, LTA_PARKING_URL)
        page_rows: list[dict[str, str]] = []
        for category, url in pages.items():
            filename = re.sub(r"[^a-z0-9]+", "_", category.lower()).strip("_") + ".html"
            html = (args.fixture_dir / filename).read_text(encoding="utf-8")
            page_rows.extend(parse_rate_table(html, category, url, args.as_of))
    else:
        landing = _download(LTA_PARKING_URL)
        pages = parse_page_options(landing, LTA_PARKING_URL)
        page_rows = []
        for category, url in pages.items():
            print(f"Fetching {category}: {url}")
            page_rows.extend(parse_rate_table(_download(url), category, url, args.as_of))

    override_rows = [*load_overrides(args.overrides), *load_overrides(args.operator_overrides)]
    rows = drop_expired_rate_rows(
        merge_rate_rows(page_rows, override_rows),
        args.as_of,
    )
    write_rates(rows, args.output)
    print(f"Saved {len(rows)} dated LTA rate rows -> {args.output}")


if __name__ == "__main__":
    main()
