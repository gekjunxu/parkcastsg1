"""Refresh maintained official venue tariffs for existing catalogue records.

The operator page is used only for named facilities that already have a
stable coordinate-bearing record.  This adapter does not geocode or create a
second marker: it fails closed if either target disappears from its catalogue.

Usage::

    python fetch_official_venue_rates.py
    python fetch_official_venue_rates.py \
        --fixture-dir fixtures/official_venue_rates --as-of 2026-12-18

The Gardens by the Bay page publishes the same car tariff for Bayfront Plaza
and The Meadow.  The Kallang's maintained getting-here guide publishes the
shared Sports Hub tariff for its seven carparks.  Other named venue carparks
remain location-unknown here unless a stable existing catalogue record can be
matched without guessing.
"""
from __future__ import annotations

import argparse
import csv
from datetime import date
from html.parser import HTMLParser
from pathlib import Path
import re
from typing import Any
from urllib.parse import unquote, urljoin


GARDENS_BY_THE_BAY_URL = (
    "https://www.gardensbythebay.com.sg/en/plan-your-visit/getting-here.html"
)
GARDENS_RATE_SOURCE = "Gardens by the Bay official getting-here page"
THE_KALLANG_PAGE_URL = "https://www.thekallang.com.sg/en/plan-your-visit/get-to-the-kallang.html"
THE_KALLANG_GUIDE_URL = (
    "https://www.thekallang.com.sg/content/dam/tkg/files/coe/"
    "2026%20Getting%20Here%20Guide_07Jan2025.pdf"
)
THE_KALLANG_RATE_SOURCE = "The Kallang official getting-here guide"

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "backend" / "app" / "data"
PARKING_KAKI_CSV = DATA_DIR / "parking_kaki_carparks.csv"
OPENSTREETMAP_CSV = DATA_DIR / "openstreetmap_carparks.csv"
OFFICIAL_VENUE_RATES_CSV = DATA_DIR / "official_venue_rates.csv"

# These are stable external IDs from the maintained catalogues.  The page's
# display names are validation markers, not the join key.
GARDENS_TARGET_IDS = {
    "gp:ChIJ89sRlc8Z2jERpBQOYymQmQQ",  # Parking Kaki: Bayfront Plaza
    "way/171981662",  # OpenStreetMap: The Meadow Carpark
}
THE_KALLANG_TARGET_IDS = {
    "sgcm:673",  # Parking Kaki: Singapore Sports Hub
    "gp:ChIJ8yLWrkkY2jERjjrkJzWh7nQ",  # Parking Kaki: Sports Hub Carpark C
}
PARKING_KAKI_TARGET_IDS = {"gp:ChIJ89sRlc8Z2jERpBQOYymQmQQ"}
OPENSTREETMAP_TARGET_IDS = {"way/171981662"}
_RATE_FIELDS = (
    "weekdays_rate_1",
    "weekdays_rate_2",
    "saturday_rate",
    "sunday_ph_rate",
    "rate_source",
    "rate_source_url",
    "rate_as_of",
    "rate_valid_until",
)


class _TextParser(HTMLParser):
    """Collect visible text without adding a third-party HTML dependency."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in {"br", "p", "div", "li", "tr"}:
            self.parts.append(" ")

    def handle_data(self, data: str) -> None:
        if data.strip():
            self.parts.append(data)


def _plain_text(html: str) -> str:
    parser = _TextParser()
    parser.feed(html)
    return re.sub(r"\s+", " ", " ".join(parser.parts)).strip()


def parse_gardens_by_the_bay_page(html: str, as_of: date) -> dict[str, dict[str, Any]]:
    """Parse the shared car tariff for stable Bayfront Plaza/Meadow targets."""
    text = _plain_text(html)
    lowered = text.lower()
    for marker in (
        "getting here & parking",
        "bay south car park & rates",
        "bayfront plaza",
        "the meadow",
        "sgd 0.035 per minute",
        "capped at $30 per day",
    ):
        if marker not in lowered:
            raise ValueError(f"Gardens by the Bay page is missing expected marker: {marker}")

    hours = re.search(r"5\.00am\s*-\s*2\.00am\s+daily", text, flags=re.IGNORECASE)
    per_minute = re.search(
        r"(?:sgd|s\$|\$)\s*([0-9]+\.[0-9]+)\s+per\s+minute",
        text,
        flags=re.IGNORECASE,
    )
    daily_cap = re.search(
        r"capped\s+at\s+\$\s*([0-9]+(?:\.[0-9]+)?)\s+per\s+day",
        text,
        flags=re.IGNORECASE,
    )
    if hours is None or per_minute is None or daily_cap is None:
        raise ValueError("Gardens by the Bay page is missing the published car tariff")

    schedule = (
        f"Daily 0500-0200: ${per_minute.group(1)} per minute; "
        f"max ${daily_cap.group(1)} per day"
    )
    values = {
        "weekdays_rate_1": schedule,
        "weekdays_rate_2": None,
        "saturday_rate": schedule,
        "sunday_ph_rate": schedule,
        "rate_source": GARDENS_RATE_SOURCE,
        "rate_source_url": GARDENS_BY_THE_BAY_URL,
        "rate_as_of": as_of.isoformat(),
        "rate_valid_until": None,
    }
    return {external_id: dict(values) for external_id in GARDENS_TARGET_IDS}


def parse_the_kallang_guide_text(
    text: str,
    as_of: date,
    *,
    source_url: str = THE_KALLANG_GUIDE_URL,
) -> dict[str, dict[str, Any]]:
    """Parse The Kallang's shared Sports Hub tariff from extracted PDF text."""
    normalized = re.sub(r"\s+", " ", text).strip()
    lowered = normalized.lower()
    for marker in (
        "daily parking rates",
        "mon to sun",
        "public holidays",
        "10 min grace period",
        "per minute charging",
        "there are 7 carparks located across the kallang",
    ):
        if marker not in lowered:
            raise ValueError(f"The Kallang guide is missing expected marker: {marker}")

    per_half_hour = re.search(
        r"(?:s\$|\$)\s*([0-9]+(?:\.[0-9]+)?)\s*per\s+half\s+hour",
        normalized,
        flags=re.IGNORECASE,
    )
    if per_half_hour is None:
        raise ValueError("The Kallang guide is missing the published car tariff")

    schedule = (
        f"Daily 0000-2359: ${per_half_hour.group(1)} per 30 minutes; "
        "10-min grace; per-minute charging"
    )
    values = {
        "weekdays_rate_1": schedule,
        "weekdays_rate_2": None,
        "saturday_rate": schedule,
        "sunday_ph_rate": schedule,
        "rate_source": THE_KALLANG_RATE_SOURCE,
        "rate_source_url": source_url,
        "rate_as_of": as_of.isoformat(),
        "rate_valid_until": None,
    }
    return {external_id: dict(values) for external_id in THE_KALLANG_TARGET_IDS}


def apply_official_venue_rates(
    rows: list[dict[str, Any]],
    overrides: dict[str, dict[str, Any]],
    *,
    expected_ids: set[str] | None = None,
) -> list[dict[str, Any]]:
    """Apply overrides by external ID and fail closed when targets are absent."""
    by_external_id = {
        str(row.get("external_id", "")).strip().lower(): row
        for row in rows
        if str(row.get("external_id", "")).strip()
    }
    target_ids = expected_ids or set(overrides)
    missing = sorted(
        external_id
        for external_id in target_ids
        if external_id.strip().lower() not in by_external_id
    )
    if missing:
        raise ValueError(
            "official venue targets are absent from the current catalogue: "
            + ", ".join(missing)
        )

    for external_id, values in overrides.items():
        row = by_external_id.get(external_id.strip().lower())
        if row is None:
            continue
        row.update({field: values.get(field, "") for field in _RATE_FIELDS})
    return rows


def _read_rows(path: Path) -> tuple[list[dict[str, str]], list[str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        return list(reader), list(reader.fieldnames or [])


def _write_rows(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    for field in _RATE_FIELDS:
        if field not in fieldnames and any(
            str(row.get(field, "") or "").strip() for row in rows
        ):
            fieldnames.append(field)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def _write_openstreetmap_overrides(
    path: Path,
    rows: list[dict[str, Any]],
    overrides: dict[str, dict[str, Any]],
) -> None:
    """Write a tiny sidecar so an OSM refresh cannot erase venue tariffs."""
    by_external_id = {
        str(row.get("external_id", "")).strip().lower(): row
        for row in rows
    }
    fieldnames = ["carpark_id", "external_id", *_RATE_FIELDS]
    output: list[dict[str, Any]] = []
    for external_id in sorted(OPENSTREETMAP_TARGET_IDS):
        row = by_external_id[external_id.lower()]
        values = overrides[external_id]
        output.append(
            {
                "carpark_id": row["carpark_id"],
                "external_id": external_id,
                **{field: values.get(field, "") for field in _RATE_FIELDS},
            }
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(output)


def _download_page() -> str:
    import requests

    response = requests.get(
        GARDENS_BY_THE_BAY_URL,
        timeout=45,
        headers={"User-Agent": "ParkCastSG-maintenance/1.0"},
    )
    response.raise_for_status()
    encoding = response.apparent_encoding or response.encoding or "utf-8"
    return response.content.decode(encoding, errors="replace")


def _download_the_kallang_guide() -> tuple[str, str]:
    """Download the current linked guide and return its text and source URL."""
    import requests

    headers = {"User-Agent": "ParkCastSG-maintenance/1.0"}
    page_response = requests.get(
        THE_KALLANG_PAGE_URL,
        timeout=45,
        headers=headers,
    )
    page_response.raise_for_status()
    page_encoding = page_response.apparent_encoding or page_response.encoding or "utf-8"
    page_html = page_response.content.decode(page_encoding, errors="replace")
    links = re.findall(
        r"href\s*=\s*[\"']([^\"']+\.pdf(?:#[^\"']*)?)[\"']",
        page_html,
        flags=re.IGNORECASE,
    )
    guide_url = next(
        (
            urljoin(THE_KALLANG_PAGE_URL, link)
            for link in links
            if "getting" in unquote(link).lower() and "here" in unquote(link).lower()
        ),
        THE_KALLANG_GUIDE_URL,
    )
    guide_url = guide_url.split("#", 1)[0]
    response = requests.get(
        guide_url,
        timeout=60,
        headers=headers,
    )
    response.raise_for_status()
    try:
        from io import BytesIO
        from pypdf import PdfReader
    except ImportError as exc:
        raise RuntimeError(
            "The Kallang PDF refresh requires pypdf; install "
            "src/data_pipeline/requirements.txt"
        ) from exc

    reader = PdfReader(BytesIO(response.content))
    return "\n".join(page.extract_text() or "" for page in reader.pages), guide_url


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fixture-dir", type=Path)
    parser.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    parser.add_argument("--parking-kaki-input", type=Path, default=PARKING_KAKI_CSV)
    parser.add_argument("--parking-kaki-output", type=Path, default=PARKING_KAKI_CSV)
    parser.add_argument("--openstreetmap-input", type=Path, default=OPENSTREETMAP_CSV)
    parser.add_argument("--overlay-output", type=Path, default=OFFICIAL_VENUE_RATES_CSV)
    args = parser.parse_args()

    if args.fixture_dir is None:
        html = _download_page()
        kallang_text, kallang_source_url = _download_the_kallang_guide()
    else:
        html = (args.fixture_dir / "gardens_by_the_bay.html").read_text(encoding="utf-8")
        kallang_text = (args.fixture_dir / "the_kallang_guide.txt").read_text(encoding="utf-8")
        kallang_source_url = THE_KALLANG_GUIDE_URL
    gardens_overrides = parse_gardens_by_the_bay_page(html, args.as_of)
    kallang_overrides = parse_the_kallang_guide_text(
        kallang_text, args.as_of, source_url=kallang_source_url
    )
    overrides = {**gardens_overrides, **kallang_overrides}

    parking_rows, parking_fieldnames = _read_rows(args.parking_kaki_input)
    updated_parking_rows = apply_official_venue_rates(
        parking_rows,
        overrides,
        expected_ids=PARKING_KAKI_TARGET_IDS | THE_KALLANG_TARGET_IDS,
    )
    _write_rows(args.parking_kaki_output, updated_parking_rows, parking_fieldnames)

    osm_rows, _ = _read_rows(args.openstreetmap_input)
    apply_official_venue_rates(
        osm_rows, gardens_overrides, expected_ids=OPENSTREETMAP_TARGET_IDS
    )
    _write_openstreetmap_overrides(args.overlay_output, osm_rows, gardens_overrides)

    print(f"Applied {len(overrides)} official venue rate overrides")


if __name__ == "__main__":
    main()
