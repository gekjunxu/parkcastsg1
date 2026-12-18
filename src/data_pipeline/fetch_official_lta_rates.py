"""Refresh official operator rates for existing LTA carpark records.

LTA's maintained location catalogue includes several major malls whose
operator tariffs are published on the operators' own Singapore pages rather
than in the OneMotoring rate tables.  This adapter downloads those maintained
pages, validates the published markers, and writes dated rows consumed by
``fetch_lta_rates.py``.  It never creates a location or guesses a nearby
carpark name; the expected LTA IDs must still be present in the catalogue.

Usage::

    python fetch_official_lta_rates.py
    python fetch_official_lta_rates.py \
        --fixture-dir fixtures/lta_rates --as-of 2026-12-18

The generated ``operator_overrides.json`` is intentionally separate from the
small manually reviewed override file.  Run ``fetch_lta_rates.py`` after this
script so the official rows are merged into ``CarparkRates.csv``.
"""
from __future__ import annotations

import argparse
import csv
from datetime import date
from html.parser import HTMLParser
import json
from pathlib import Path
import re


FUNAN_URL = "https://www.capitaland.com/sg/malls/funan/en/concierge.html"
VIVOCITY_URL = "https://www.vivocity.com.sg/about-us"
PARAGON_URL = "https://paragon.com.sg/services/getting-here/"
RAFFLES_CITY_URL = "https://www.capitaland.com/sg/malls/rafflescity/en/concierge.html"
CLARKE_QUAY_URL = "https://www.capitaland.com/sg/malls/clarkequay/en/concierge.html"
CINELEISURE_URL = "https://cineleisure.com.sg/parking/"
RESORTS_WORLD_URL = "https://www.rwsentosa.com/en/about/getting-here"

REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "backend" / "app" / "data"
LTA_CARPARKS_CSV = DATA_DIR / "lta_carparks.csv"
OUTPUT_JSON = REPO_ROOT / "src" / "data_pipeline" / "fixtures" / "lta_rates" / "operator_overrides.json"

_PAGES = (
    "funan",
    "vivocity",
    "paragon",
    "raffles_city",
    "clarke_quay",
    "cineleisure",
    "resorts_world",
)
_PAGE_URLS = {
    "funan": FUNAN_URL,
    "vivocity": VIVOCITY_URL,
    "paragon": PARAGON_URL,
    "raffles_city": RAFFLES_CITY_URL,
    "clarke_quay": CLARKE_QUAY_URL,
    "cineleisure": CINELEISURE_URL,
    "resorts_world": RESORTS_WORLD_URL,
}
_PAGE_FILENAMES = {key: f"{key}.html" for key in _PAGES}

# Stable IDs from the maintained LTA location catalogue.  The display names
# are checked as well so a changed upstream ID cannot receive another site's
# tariff silently.
_TARGETS = {
    "66": ("Funan Mall", "funan"),
    "16": ("VivoCity P3", "vivocity"),
    "50": ("VivoCity P2", "vivocity"),
    "55": ("Paragon", "paragon"),
    "3": ("Raffles City", "raffles_city"),
    "59": ("CQ @ Clarke Quay", "clarke_quay"),
    "11": ("Cineleisure", "cineleisure"),
    "26": ("Resorts World", "resorts_world"),
}

_RATE_FIELDS = (
    "weekdays_rate_1",
    "weekdays_rate_2",
    "saturday_rate",
    "sunday_publicholiday_rate",
)
_OUTPUT_FIELDS = (
    "carpark",
    "category",
    *_RATE_FIELDS,
    "rate_source",
    "rate_source_url",
    "rate_as_of",
    "rate_valid_until",
)


class _TextParser(HTMLParser):
    """Collect visible page text without adding a third-party HTML parser."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in {"br", "p", "div", "li", "tr", "td", "th"}:
            self.parts.append(" ")

    def handle_data(self, data: str) -> None:
        if data.strip():
            self.parts.append(data)


def _plain_text(html: str) -> str:
    parser = _TextParser()
    parser.feed(html)
    return re.sub(r"\s+", " ", " ".join(parser.parts)).strip()


def _required_match(text: str, pattern: str, label: str) -> re.Match[str]:
    match = re.search(pattern, text, flags=re.IGNORECASE)
    if match is None:
        raise ValueError(f"official {label} page is missing the published tariff")
    return match


def _row(
    carpark: str,
    category: str,
    rates: dict[str, str],
    source: str,
    source_url: str,
    as_of: date,
) -> dict[str, str]:
    return {
        "carpark": carpark,
        "category": category,
        **{field: rates.get(field, "-") for field in _RATE_FIELDS},
        "rate_source": source,
        "rate_source_url": source_url,
        "rate_as_of": as_of.isoformat(),
        "rate_valid_until": "",
    }


def parse_funan_page(html: str, as_of: date) -> list[dict[str, str]]:
    """Parse Funan's public car tariff and map it to its LTA record."""
    text = _plain_text(html)
    lowered = text.lower()
    for marker in (
        "car park facilities are available from",
        "over 400 lots",
        "monday",
        "saturday, sunday and public holidays",
        "grace period: 10 minutes",
    ):
        if marker not in lowered:
            raise ValueError(f"official Funan page is missing expected marker: {marker}")

    weekday = _required_match(
        text,
        r"12am\s+to\s+5\.59pm:\s*s?\$\s*([0-9.]+)\s+for\s+first\s+hour,\s*"
        r"s?\$\s*([0-9.]+)\s+for\s+subsequent\s+15\s+minutes",
        "Funan",
    )
    evening = _required_match(
        text,
        r"6pm\s+to\s+11\.59pm:\s*s?\$\s*([0-9.]+)\s+per\s+entry",
        "Funan",
    )
    early = _required_match(
        text,
        r"12am\s+to\s+2\.59am:\s*s?\$\s*([0-9.]+)\s+for\s+every\s+15\s+minutes",
        "Funan",
    )
    weekend = _required_match(
        text,
        r"3am\s+to\s+5\.59pm:\s*s?\$\s*([0-9.]+)\s+for\s+first\s+2\s+hours,\s*"
        r"s?\$\s*([0-9.]+)\s+for\s+subsequent\s+15\s+minutes",
        "Funan",
    )
    rates = {
        "weekdays_rate_1": (
            f"Mon-Fri/Eve PH 0000-1759: ${weekday.group(1)} 1st hr; "
            f"${weekday.group(2)} per 15 mins; 10-min grace"
        ),
        "weekdays_rate_2": f"Mon-Fri/Eve PH 1800-2359: ${evening.group(1)} per entry",
        "saturday_rate": (
            f"Sat/Sun/PH 0000-0259: ${early.group(1)} per 15 mins; "
            f"0300-1759: ${weekend.group(1)} 1st 2 hrs; ${weekend.group(2)} per 15 mins; "
            f"1800-2359: ${evening.group(1)} per entry; 10-min grace"
        ),
    }
    rates["sunday_publicholiday_rate"] = rates["saturday_rate"]
    return [
        _row(
            "Funan Mall",
            "South & CBD",
            rates,
            "Funan official concierge page",
            FUNAN_URL,
            as_of,
        )
    ]


def parse_vivocity_page(html: str, as_of: date) -> list[dict[str, str]]:
    """Parse VivoCity's current 2026 public car tariff."""
    text = _plain_text(html)
    lowered = text.lower()
    for marker in (
        "parking rates",
        "rates apply with effect from 1 feb 2026",
        "mon - fri",
        "sat, sun",
    ):
        if marker not in lowered:
            raise ValueError(f"official VivoCity page is missing expected marker: {marker}")

    day_matches = list(
        re.finditer(
            r"0400\s*-\s*0000hrs\s+\$\s*([0-9.]+)\s+for\s+1st\s+hour;\s*"
            r"\$\s*([0-9.]+)\s+for\s+subsequent\s+30\s+mins\s+block",
            text,
            flags=re.IGNORECASE,
        )
    )
    night_matches = list(
        re.finditer(
            r"0000\s*-\s*0400hrs\s+\$\s*([0-9.]+)\s+per\s+entry",
            text,
            flags=re.IGNORECASE,
        )
    )
    if len(day_matches) < 2 or len(night_matches) < 2:
        raise ValueError("official VivoCity page is missing the weekday/weekend tariff rows")
    weekday, weekend = day_matches[0], day_matches[-1]
    weekday_night, weekend_night = night_matches[0], night_matches[-1]
    rates = {
        "weekdays_rate_1": (
            f"Mon-Fri 0400-2359: ${weekday.group(1)} 1st hr; "
            f"${weekday.group(2)} per 30 mins"
        ),
        "weekdays_rate_2": f"Mon-Fri 0000-0359: ${weekday_night.group(1)} per entry",
        "saturday_rate": (
            f"Sat/Sun/Eve PH/PH 0400-2359: ${weekend.group(1)} 1st hr; "
            f"${weekend.group(2)} per 30 mins; 0000-0359: ${weekend_night.group(1)} per entry"
        ),
    }
    rates["sunday_publicholiday_rate"] = rates["saturday_rate"]
    return [
        _row(
            carpark,
            "South & CBD",
            rates,
            "VivoCity official about-us page",
            VIVOCITY_URL,
            as_of,
        )
        for carpark in ("VivoCity P2", "VivoCity P3")
    ]


def parse_paragon_page(html: str, as_of: date) -> list[dict[str, str]]:
    """Parse Paragon's current public car tariff."""
    text = _plain_text(html)
    lowered = text.lower()
    for marker in (
        "parking charges",
        "mondays to saturdays",
        "sundays and public holidays",
        "peak hour surcharge",
        "all prices are inclusive of gst",
    ):
        if marker not in lowered:
            raise ValueError(f"official Paragon page is missing expected marker: {marker}")

    first_hour = _required_match(
        text, r"first hour:\s*\$\s*([0-9.]+)", "Paragon"
    )
    half_hour = _required_match(
        text, r"every subsequent 1/2 hour:\s*\$\s*([0-9.]+)", "Paragon"
    )
    entry = _required_match(
        text, r"per entry from 5pm to 2\.59am:\s*\$\s*([0-9.]+)", "Paragon"
    )
    surcharge = _required_match(
        text, r"peak hour surcharge \(11am to 3pm\).*?\$\s*([0-9.]+)", "Paragon"
    )
    weekday_schedule = (
        f"Mon-Sat 0300-1659: ${first_hour.group(1)} 1st hr; "
        f"${half_hour.group(1)} per 30 mins; 1100-1500 peak surcharge +${surcharge.group(1)}"
    )
    entry_schedule = f"Mon-Sat 1700-0259: ${entry.group(1)} per entry"
    sunday_schedule = (
        f"Sun/PH 0300-1659: ${first_hour.group(1)} 1st hr; "
        f"${half_hour.group(1)} per 30 mins; 1700-0259: ${entry.group(1)} per entry"
    )
    return [
        _row(
            "Paragon",
            "Orchard",
            {
                "weekdays_rate_1": weekday_schedule,
                "weekdays_rate_2": entry_schedule,
                "saturday_rate": weekday_schedule,
                "sunday_publicholiday_rate": sunday_schedule,
            },
            "Paragon official getting-here page",
            PARAGON_URL,
            as_of,
        )
    ]


def parse_raffles_city_page(html: str, as_of: date) -> list[dict[str, str]]:
    """Parse Raffles City's current public car tariff."""
    text = _plain_text(html)
    lowered = text.lower()
    for marker in (
        "what are the car park charges?",
        "monday",
        "saturday, sunday and public holidays",
        "grace period",
    ):
        if marker not in lowered:
            raise ValueError(f"official Raffles City page is missing expected marker: {marker}")

    first_hour = _required_match(
        text, r"8am\s+to\s+5\.59pm:\s*s?\$\s*([0-9.]+)\s+for\s+first\s+hour", "Raffles City"
    )
    subsequent = _required_match(
        text, r"s?\$\s*([0-9.]+)\s+for\s+subsequent\s+15\s+minutes", "Raffles City"
    )
    evening = _required_match(
        text,
        r"6pm\s+to\s+7\.59am\s+\(the\s+next\s+day\):\s*s?\$\s*([0-9.]+)\s+per\s+entry",
        "Raffles City",
    )
    weekend_first = _required_match(
        text,
        r"8am\s+to\s+7\.59am\s+\(the\s+next\s+day\):\s*s?\$\s*([0-9.]+)\s+for\s+first\s+2\s+hours",
        "Raffles City",
    )
    weekend_subsequent = _required_match(
        text,
        r"8am\s+to\s+7\.59am\s+\(the\s+next\s+day\):.*?s?\$\s*([0-9.]+)\s+for\s+subsequent\s+15\s+mins",
        "Raffles City",
    )
    weekday = (
        f"Mon-Fri 0800-1759: ${first_hour.group(1)} 1st hr; "
        f"${subsequent.group(1)} per 15 mins; 10-min grace"
    )
    weekend = (
        f"Sat/Sun/PH 0800-0759 next day: ${weekend_first.group(1)} 1st 2 hrs; "
        f"${weekend_subsequent.group(1)} per 15 mins; 10-min grace"
    )
    return [
        _row(
            "Raffles City",
            "South & CBD",
            {
                "weekdays_rate_1": weekday,
                "weekdays_rate_2": f"Mon-Fri 1800-0759 next day: ${evening.group(1)} per entry",
                "saturday_rate": weekend,
                "sunday_publicholiday_rate": weekend,
            },
            "Raffles City official concierge page",
            RAFFLES_CITY_URL,
            as_of,
        )
    ]


def parse_clarke_quay_page(html: str, as_of: date) -> list[dict[str, str]]:
    """Parse CQ @ Clarke Quay's current public car tariff."""
    text = _plain_text(html)
    lowered = text.lower()
    for marker in (
        "what are the carpark charges?",
        "monday - saturday",
        "sunday",
        "grace period",
    ):
        if marker not in lowered:
            raise ValueError(f"official CQ @ Clarke Quay page is missing expected marker: {marker}")

    first_hour = _required_match(
        text, r"1st\s+hour\s*@\s*\$\s*([0-9.]+)", "CQ @ Clarke Quay"
    )
    subsequent = _required_match(
        text,
        r"\$\s*([0-9.]+)\s+for\s+subsequent\s+15\s+mins\s+or\s+part\s+thereof",
        "CQ @ Clarke Quay",
    )
    sunday = _required_match(
        text,
        r"Sunday\s+&\s+Public\s+Holiday.*?\$\s*([0-9.]+)\s+per\s+entry",
        "CQ @ Clarke Quay",
    )
    weekday = (
        f"Mon-Sat/Eve PH 0700-0659 next day: ${first_hour.group(1)} 1st hr; "
        f"${subsequent.group(1)} per 15 mins; 10-min grace"
    )
    sunday_rate = f"Sun/PH 0700-0659 next day: ${sunday.group(1)} per entry; 10-min grace"
    return [
        _row(
            "CQ @ Clarke Quay",
            "South & CBD",
            {
                "weekdays_rate_1": weekday,
                "weekdays_rate_2": weekday,
                "saturday_rate": weekday,
                "sunday_publicholiday_rate": sunday_rate,
            },
            "CQ @ Clarke Quay official concierge page",
            CLARKE_QUAY_URL,
            as_of,
        )
    ]


def parse_cineleisure_page(html: str, as_of: date) -> list[dict[str, str]]:
    """Parse Cineleisure's current public car tariff."""
    text = _plain_text(html)
    lowered = text.lower()
    for marker in (
        "car park rates",
        "mondays – fridays",
        "saturdays & sundays/public holidays",
    ):
        if marker not in lowered:
            raise ValueError(f"official Cineleisure page is missing expected marker: {marker}")

    first_hour = _required_match(
        text,
        r"07\.00am\s*[–-]\s*04\.59pm:\s*\$\s*([0-9.]+)\s+for\s+the\s+first\s+hour",
        "Cineleisure",
    )
    subsequent = _required_match(
        text,
        r"Every\s+subsequent\s+30\s+minutes\s+or\s+part\s+thereof:\s*\$\s*([0-9.]+)",
        "Cineleisure",
    )
    weekday_night = _required_match(
        text,
        r"05\.00pm\s*[–-]\s*06:59am:\s*\$\s*([0-9.]+)\s+per\s+minute",
        "Cineleisure",
    )
    weekend_entry = _required_match(
        text,
        r"07\.00am\s*[–-]\s*10\.59am:\s*\$\s*([0-9.]+)\s+per\s+entry",
        "Cineleisure",
    )
    weekend_hour = _required_match(
        text,
        r"11\.00am\s*[–-]\s*07\.59pm:\s*\$\s*([0-9.]+)\s+per\s+hour",
        "Cineleisure",
    )
    weekend_night = _required_match(
        text,
        r"08\.00pm\s*[–-]\s*06:59am:\s*\$\s*([0-9.]+)\s+per\s+minute",
        "Cineleisure",
    )
    return [
        _row(
            "Cineleisure",
            "Orchard",
            {
                "weekdays_rate_1": (
                    f"Mon-Fri 0700-1659: ${first_hour.group(1)} 1st hr; "
                    f"${subsequent.group(1)} per 30 mins"
                ),
                "weekdays_rate_2": f"Mon-Fri 1700-0659: ${weekday_night.group(1)} per min",
                "saturday_rate": (
                    f"Sat/Sun/PH 0700-1059: ${weekend_entry.group(1)} per entry; "
                    f"1100-1959: ${weekend_hour.group(1)} per hr; "
                    f"2000-0659: ${weekend_night.group(1)} per min"
                ),
                "sunday_publicholiday_rate": "Same as Saturday",
            },
            "Cineleisure official parking page",
            CINELEISURE_URL,
            as_of,
        )
    ]


def parse_resorts_world_page(html: str, as_of: date) -> list[dict[str, str]]:
    """Parse Resorts World Sentosa's current public car tariff."""
    text = _plain_text(html)
    lowered = text.lower()
    for marker in (
        "car park charges",
        "monday - thursday",
        "friday/saturday/sunday/public holiday",
        "grace period",
    ):
        if marker not in lowered:
            raise ValueError(f"official Resorts World Sentosa page is missing expected marker: {marker}")

    weekday_first = _required_match(
        text, r"Monday\s*-\s*Thursday.*?SGD\s*([0-9.]+)\s+for\s+1st\s+hour", "Resorts World Sentosa"
    )
    weekday_subsequent = _required_match(
        text, r"Monday\s*-\s*Thursday.*?SGD\s*([0-9.]+)\s+for\s+half\s+hour\s+or\s+part\s+thereof", "Resorts World Sentosa"
    )
    weekday_cap = _required_match(
        text, r"Monday\s*-\s*Thursday.*?Capped\s+at\s+SGD\s*([0-9.]+)\s+per\s+day", "Resorts World Sentosa"
    )
    weekend_first = _required_match(
        text, r"Friday/Saturday/Sunday/Public\s+Holiday.*?SGD\s*([0-9.]+)\s+for\s+1st\s+hour", "Resorts World Sentosa"
    )
    weekend_cap = _required_match(
        text, r"Friday/Saturday/Sunday/Public\s+Holiday.*?Capped\s+at\s+SGD\s*([0-9.]+)\s+per\s+day", "Resorts World Sentosa"
    )
    weekday = (
        f"Mon-Thu/PH excluded 0000-2359: ${weekday_first.group(1)} 1st hr; "
        f"${weekday_subsequent.group(1)} per 30 mins; cap ${weekday_cap.group(1)}/day; 10-min grace"
    )
    weekend = (
        f"Fri-Sun/PH 0000-2359: ${weekend_first.group(1)} 1st hr; "
        f"${weekday_subsequent.group(1)} per 30 mins; cap ${weekend_cap.group(1)}/day; 10-min grace"
    )
    return [
        _row(
            "Resorts World",
            "Singapore Attractions",
            {
                "weekdays_rate_1": weekday,
                "weekdays_rate_2": weekday,
                "saturday_rate": weekend,
                "sunday_publicholiday_rate": weekend,
            },
            "Resorts World Sentosa official getting-here page",
            RESORTS_WORLD_URL,
            as_of,
        )
    ]


def build_operator_overrides(
    pages: dict[str, str], as_of: date
) -> list[dict[str, str]]:
    """Parse all configured pages and return deterministic override rows."""
    expected = set(_PAGES)
    if set(pages) != expected:
        raise ValueError(f"official LTA pages must be exactly {sorted(expected)}")
    rows = [
        *parse_funan_page(pages["funan"], as_of),
        *parse_vivocity_page(pages["vivocity"], as_of),
        *parse_paragon_page(pages["paragon"], as_of),
        *parse_raffles_city_page(pages["raffles_city"], as_of),
        *parse_clarke_quay_page(pages["clarke_quay"], as_of),
        *parse_cineleisure_page(pages["cineleisure"], as_of),
        *parse_resorts_world_page(pages["resorts_world"], as_of),
    ]
    if {row["carpark"] for row in rows} != {name for name, _ in _TARGETS.values()}:
        raise ValueError("official LTA parser did not produce the expected target names")
    return sorted(rows, key=lambda row: row["carpark"])


def _validate_lta_targets(path: Path = LTA_CARPARKS_CSV) -> None:
    with path.open(encoding="utf-8", newline="") as handle:
        rows = {row.get("carpark_id", "").strip(): row for row in csv.DictReader(handle)}
    missing = sorted(raw_id for raw_id in _TARGETS if raw_id not in rows)
    changed = sorted(
        raw_id
        for raw_id, (expected_name, _) in _TARGETS.items()
        if raw_id in rows and rows[raw_id].get("development", "").strip() != expected_name
    )
    if missing or changed:
        details = []
        if missing:
            details.append("missing IDs: " + ", ".join(missing))
        if changed:
            details.append("changed names: " + ", ".join(changed))
        raise ValueError("official LTA targets changed (" + "; ".join(details) + ")")


def _download(url: str) -> str:
    import requests

    response = requests.get(url, timeout=45, headers={"User-Agent": "ParkCastSG-maintenance/1.0"})
    response.raise_for_status()
    encoding = response.apparent_encoding or response.encoding or "utf-8"
    return response.content.decode(encoding, errors="replace")


def _write_overrides(rows: list[dict[str, str]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as handle:
        json.dump(rows, handle, indent=2, ensure_ascii=False)
        handle.write("\n")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fixture-dir", type=Path)
    parser.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    parser.add_argument("--lta-input", type=Path, default=LTA_CARPARKS_CSV)
    parser.add_argument("--output", type=Path, default=OUTPUT_JSON)
    args = parser.parse_args()

    _validate_lta_targets(args.lta_input)
    if args.fixture_dir is None:
        pages = {key: _download(_PAGE_URLS[key]) for key in _PAGES}
    else:
        pages = {
            key: (args.fixture_dir / _PAGE_FILENAMES[key]).read_text(encoding="utf-8")
            for key in _PAGES
        }
    rows = build_operator_overrides(pages, args.as_of)
    _write_overrides(rows, args.output)
    print(f"Saved {len(rows)} official LTA operator rate rows -> {args.output}")


if __name__ == "__main__":
    main()
