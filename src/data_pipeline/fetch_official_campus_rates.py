"""Refresh official Singapore parking-rate overrides.

Several maintained official pages publish tariffs but do not expose a reusable
carpark inventory API.  The locations already exist in the Parking Kaki
catalogue, so this tool only updates their rate fields and provenance; it
never creates another map marker.  It fails closed when a page's expected
markers or tariff rows disappear.

Usage::

    python fetch_official_campus_rates.py
    python fetch_official_campus_rates.py --fixture-dir fixtures/official_campus_rates --as-of 2026-12-18

The fixture option is for tests and an offline, reviewable refresh.  A normal
refresh downloads the fourteen official pages directly and uses today's date as
the rate snapshot date.  The runtime static adapter hides these rates after
60 days unless a later successful refresh records a new date.
"""
from __future__ import annotations

import argparse
import csv
from collections.abc import Mapping
from datetime import date
from html.parser import HTMLParser
import re
from pathlib import Path
from typing import Any


NTU_URL = "https://www.ntu.edu.sg/about-us/visiting-ntu/carpark-information"
SUTD_URL = "https://www.sutd.edu.sg/contact-us/directions-to-sutd/"
LASALLE_URL = "https://www.lasalle.edu.sg/campuses/mcnally-campus/"
NIE_URL = "https://www.ntu.edu.sg/nie/about-us/campus-facilities/car-parks"
NAFA_URL = "https://www.nafa.edu.sg/campus-facilities"
NYP_URL = "https://www.nyp.edu.sg/visit"
RP_URL = "https://www.rp.edu.sg/student/campus/getting-to-rp/"
SENTOSA_URL = "https://www.sentosa.com.sg/en/getting-to-sentosa/"
CHANGI_AIRPORT_URL = "https://www.changiairport.com/en/at-changi/facilities-and-services-directory/airport-parking.html"
TP_URL = "https://www.tp.edu.sg/about-tp/getting-to-tp.html"
SP_URL = "https://www.sp.edu.sg/student-life/annual-events/graduation/graduation-day"
LEISURE_PARK_URL = "https://leisurepark.com.sg/about-us/"
MARINA_BAY_SANDS_URL = "https://www.marinabaysands.com/company-information/parking-at-marina-bay-sands.html"
MANDAI_URL = "https://www.mandai.com/en/plan-your-visit/getting-to-and-around/getting-around-mandai-wildlife-reserve.html"

REPO_ROOT = Path(__file__).resolve().parents[2]
OUTPUT_CSV = REPO_ROOT / "backend" / "app" / "data" / "parking_kaki_carparks.csv"

NTU_RATE_SOURCE = "NTU official car park information"
SUTD_RATE_SOURCE = "SUTD official directions and parking charges"
LASALLE_RATE_SOURCE = "LASALLE official McNally Campus page"
NIE_RATE_SOURCE = "NIE official car parks page"
NAFA_RATE_SOURCE = "NAFA official campus facilities page"
NYP_RATE_SOURCE = "NYP official visit page"
RP_RATE_SOURCE = "Republic Polytechnic official getting-to-RP page"
SENTOSA_RATE_SOURCE = "Sentosa official getting-to-Sentosa page"
CHANGI_AIRPORT_RATE_SOURCE = "Changi Airport official parking page"
TP_RATE_SOURCE = "Temasek Polytechnic official getting-to-TP page"
SP_RATE_SOURCE = "Singapore Polytechnic official graduation page"
LEISURE_PARK_RATE_SOURCE = "Leisure Park Kallang official about-us page"
MARINA_BAY_SANDS_RATE_SOURCE = "Marina Bay Sands official parking page"
MANDAI_RATE_SOURCE = "Mandai Wildlife Reserve official getting-around page"

_PAGE_KEYS = (
    "ntu",
    "sutd",
    "lasalle",
    "nie",
    "nafa",
    "nyp",
    "rp",
    "sentosa",
    "changi_airport",
    "tp",
    "sp",
    "leisure_park",
    "marina_bay_sands",
    "mandai",
)
_PAGE_URLS = {
    "ntu": NTU_URL,
    "sutd": SUTD_URL,
    "lasalle": LASALLE_URL,
    "nie": NIE_URL,
    "nafa": NAFA_URL,
    "nyp": NYP_URL,
    "rp": RP_URL,
    "sentosa": SENTOSA_URL,
    "changi_airport": CHANGI_AIRPORT_URL,
    "tp": TP_URL,
    "sp": SP_URL,
    "leisure_park": LEISURE_PARK_URL,
    "marina_bay_sands": MARINA_BAY_SANDS_URL,
    "mandai": MANDAI_URL,
}
_RATE_FIELDS = (
    "weekdays_rate_1",
    "weekdays_rate_2",
    "saturday_rate",
    "sunday_ph_rate",
    "rate_source",
    "rate_source_url",
    "rate_as_of",
)

# These are stable Parking Kaki external IDs, not display-name matches.  A
# page change or a changed feed ID therefore fails the refresh instead of
# applying a tariff to an unrelated nearby carpark.
_NTU_ZONE_IDS = {
    "zone2a": ("gp:6", "gp:8", "gp:9", "gp:10", "gp:408", "gp:51"),
    "zone2b": ("gp:11", "gp:12", "gp:13", "sgcm:723"),
}
_SUTD_ID = "sgcm:1006"
_LASALLE_ID = "sgcm:646"
_NTU_ONE_NORTH_ID = "sgcm:1232"
_NIE_ZONE1_IDS = ("gp:43",)
_NIE_ZONE2_IDS = ("gp:44", "gp:45", "gp:47")
_NAFA_ID = "mot:nanyang-academy-of-fine-arts-nafa"
_NYP_ID = "gp:279"
_RP_ID = "sgcm:642"
_SENTOSA_IDS = ("sgcm:556", "sgcm:558", "sgcm:560", "sgcm:682")
_CHANGI_AIRPORT_ID = "yt:ZB5FKfbm-RQ"
_CHANGI_TERMINAL_IDS = ("sgcm:436", "sgcm:922")
_TP_ID = "gp:ChIJifceZ2o92jERFludLtKdChc"
_SP_IDS = (
    "gp:ChIJ2XjOMQAb2jERR95I51eb1Sw",
    "gp:ChIJ9zuSNAAb2jERxYbERD1shyQ",
    "gp:ChIJDZQa5x8b2jERSPzwH_xaiO0",
    "gp:ChIJkzLxoR0b2jERaec64FEBG9g",
    "gp:ChIJl_qS5f0b2jER_74MuVKlP1w",
    "gp:ChIJN8RvEQAb2jERil0N60sRdi0",
    "gp:ChIJWRtSFrkb2jERFgB89b7l71A",
    "gp:ChIJW-HQQwAb2jERZ7ZMQvdI2sE",
)
_LEISURE_PARK_ID = "sgcm:528"
_MARINA_BAY_SANDS_ID = "sgcm:704"
_MANDAI_IDS = ("sgcm:1235", "sgcm:422")


class _PageParser(HTMLParser):
    """Collect plain text and table rows without adding a parser dependency."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.text_parts: list[str] = []
        self.rows: list[list[str]] = []
        self._row: list[str] | None = None
        self._cell: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        normalized = tag.lower()
        if normalized == "tr":
            self._row = []
        elif normalized in {"td", "th"} and self._row is not None:
            self._cell = []
        elif normalized == "br" and self._cell is not None:
            self._cell.append(" ")
        elif normalized == "img" and self._cell is not None:
            alt = next((value for key, value in attrs if key.lower() == "alt"), None)
            if alt:
                self._cell.append(alt)

    def handle_endtag(self, tag: str) -> None:
        normalized = tag.lower()
        if normalized in {"td", "th"} and self._row is not None and self._cell is not None:
            value = re.sub(r"\s+", " ", "".join(self._cell)).strip()
            self._row.append(value)
            self._cell = None
        elif normalized == "tr" and self._row is not None:
            if self._row:
                self.rows.append(self._row)
            self._row = None

    def handle_data(self, data: str) -> None:
        if data.strip():
            self.text_parts.append(data)
            if self._cell is not None:
                self._cell.append(data)


def _parse_page(html: str) -> tuple[str, list[list[str]]]:
    parser = _PageParser()
    parser.feed(html)
    plain_text = re.sub(r"\s+", " ", " ".join(parser.text_parts)).strip()
    return plain_text, parser.rows


def _amounts(value: str) -> list[str]:
    return re.findall(r"\$\s*([0-9]+(?:\.[0-9]+)?)", value)


def _rate_with_unit(value: str) -> str | None:
    match = re.search(
        r"\$\s*([0-9]+(?:\.[0-9]+)?)\s*(?:/\s*|per\s+)(hr|hour|entry)\b",
        value,
        flags=re.IGNORECASE,
    )
    if not match:
        return None
    unit = match.group(2).lower()
    if unit == "hour":
        unit = "hr"
    return f"${match.group(1)}/{unit}"


def _find_ntu_zone_row(rows: list[list[str]], token: str) -> list[str]:
    for row in rows:
        joined = " ".join(row)
        if re.search(rf"\bZONE\s*{re.escape(token)}\b", joined, flags=re.IGNORECASE):
            if len(_amounts(joined)) >= 2:
                return row
    raise ValueError(f"NTU page is missing a usable {token} tariff row")


def _ntu_zone_rates(rows: list[list[str]], token: str) -> dict[str, str | None]:
    row = _find_ntu_zone_row(rows, token)
    joined = " ".join(row)
    amounts = _amounts(joined)
    day_rate, night_rate = amounts[0], amounts[1]
    cap = re.search(r"cap(?:ped)?\s+at\s+\$\s*([0-9]+(?:\.[0-9]+)?)", joined, flags=re.IGNORECASE)
    night_suffix = f" capped at ${cap.group(1)}" if cap else ""
    result: dict[str, str | None] = {
        "weekdays_rate_1": f"Mon-Sat 0700-2229: ${day_rate} per minute",
        "weekdays_rate_2": (
            f"Mon-Sat 0000-0659: ${night_rate} per minute{night_suffix}; "
            f"Mon-Sat 2230-2359: ${night_rate} per minute{night_suffix}"
        ),
        "saturday_rate": None,
        "sunday_ph_rate": None,
    }
    if re.search(r"\bfree\b", joined, flags=re.IGNORECASE):
        result["sunday_ph_rate"] = "0000-2359: Free parking"
    else:
        # NTU marks these Sunday/PH cells with '^', whose footnote says
        # residents of the zone only.  Make the lack of a public tariff
        # explicit so the frontend does not fall back to the weekday rate.
        result["sunday_ph_rate"] = "Not published for public (resident zone only)"
    return result


def _find_ntu_one_north_rate(rows: list[list[str]], time_pattern: str) -> tuple[str, str]:
    for row in rows:
        joined = " ".join(row)
        if re.search(time_pattern, joined, flags=re.IGNORECASE):
            rate = _rate_with_unit(joined)
            if rate:
                return rate, joined
    raise ValueError(f"NTU page is missing the NTU@one-north {time_pattern} tariff row")


def parse_ntu_page(html: str, as_of: date) -> dict[str, dict[str, Any]]:
    """Parse NTU's published public rates and map them to stable feed IDs."""
    plain_text, rows = _parse_page(html)
    lowered = plain_text.lower()
    for marker in ("carparks in ntu", "zone 2a", "zone 2b", "adm"):
        if marker not in lowered:
            raise ValueError(f"NTU page is missing expected marker: {marker}")

    zone_rates = {
        f"zone{token}": _ntu_zone_rates(rows, token)
        for token in ("2a", "2b")
    }
    one_north_day, _ = _find_ntu_one_north_rate(rows, r"0600\s*-\s*1759")
    one_north_evening, evening_row = _find_ntu_one_north_rate(rows, r"1800\s*-\s*2359")
    one_north_overnight, _ = _find_ntu_one_north_rate(rows, r"0000\s*-\s*0559")
    cap = re.search(
        r"cap(?:ped)?\s+at\s+\$\s*([0-9]+(?:\.[0-9]+)?)",
        evening_row,
        flags=re.IGNORECASE,
    )
    evening_suffix = f" capped at ${cap.group(1)}" if cap else ""
    one_north_rates: dict[str, Any] = {
        "weekdays_rate_1": f"Mon-Sat 0600-1759: {one_north_day}",
        "weekdays_rate_2": (
            f"Mon-Sat 1800-2359: {one_north_evening}{evening_suffix}; "
            f"Mon-Sat 0000-0559: {one_north_overnight}"
        ),
        "saturday_rate": None,
        "sunday_ph_rate": (
            f"Sun/PH 0600-2359: {one_north_day}; "
            f"Sun/PH 0000-0559: {one_north_overnight}"
        ),
    }

    overrides: dict[str, dict[str, Any]] = {}
    for token, external_ids in _NTU_ZONE_IDS.items():
        for external_id in external_ids:
            overrides[external_id] = {
                **zone_rates[token],
                "rate_source": NTU_RATE_SOURCE,
                "rate_as_of": as_of.isoformat(),
            }
    overrides[_NTU_ONE_NORTH_ID] = {
        **one_north_rates,
        "rate_source": NTU_RATE_SOURCE,
        "rate_as_of": as_of.isoformat(),
    }
    return overrides


def parse_sutd_page(html: str, as_of: date) -> dict[str, dict[str, Any]]:
    """Parse SUTD's public motor-vehicle charge and lunch-free window."""
    plain_text, _ = _parse_page(html)
    match = re.search(
        r"motor\s+vehicles.*?\$\s*([0-9]+(?:\.[0-9]+)?)\s+per\s+minute",
        plain_text,
        flags=re.IGNORECASE,
    )
    if not match or "parking charges" not in plain_text.lower() or "12pm to 2pm" not in plain_text.lower():
        raise ValueError("SUTD page is missing the public parking charge or lunch-free marker")
    schedule = f"Daily 0000-2359: ${match.group(1)} per minute; 1200-1400: Free parking"
    return {
        _SUTD_ID: {
            "weekdays_rate_1": schedule,
            "weekdays_rate_2": None,
            "saturday_rate": schedule,
            "sunday_ph_rate": schedule,
            "rate_source": SUTD_RATE_SOURCE,
            "rate_as_of": as_of.isoformat(),
        }
    }


def _lasalle_band(text: str, start: str, end: str) -> tuple[str, str] | None:
    pattern = (
        rf"{re.escape(start)}\s*-\s*{re.escape(end)}\s*:\s*"
        r"\$\s*([0-9]+(?:\.[0-9]+)?)\s+for\s+first\s+1/2\s+hr,\s*"
        r"\$\s*([0-9]+(?:\.[0-9]+)?)\s+per\s+subsequent\s+minute"
    )
    match = re.search(pattern, text, flags=re.IGNORECASE)
    return (match.group(1), match.group(2)) if match else None


def parse_lasalle_page(html: str, as_of: date) -> dict[str, dict[str, Any]]:
    """Parse LASALLE's published basement-carpark time bands."""
    plain_text, _ = _parse_page(html)
    normalized = (
        plain_text.replace("–", "-")
        .replace("—", "-")
        .replace("−", "-")
    )
    daytime = _lasalle_band(normalized, "7:00am", "5:00pm")
    overnight = _lasalle_band(normalized, "11:00pm", "7:00am")
    evening = re.search(
        r"5:00pm\s*-\s*11:00pm\s*:\s*\$\s*([0-9]+(?:\.[0-9]+)?)\s+per\s+entry",
        normalized,
        flags=re.IGNORECASE,
    )
    if (
        "mcnally campus" not in normalized.lower()
        or "parking rates" not in normalized.lower()
        or daytime is None
        or overnight is None
        or evening is None
    ):
        raise ValueError("LASALLE page is missing an expected car tariff band")

    def band(start: str, end: str, amounts: tuple[str, str]) -> str:
        return f"{start}-{end}: ${amounts[0]} first 30 mins, then ${amounts[1]} per minute"

    schedule = "; ".join(
        (
            band("0700", "1700", daytime),
            f"1700-2300: ${evening.group(1)} per entry",
            band("2300", "0700", overnight),
        )
    )
    return {
        _LASALLE_ID: {
            "weekdays_rate_1": schedule,
            "weekdays_rate_2": None,
            "saturday_rate": schedule,
            "sunday_ph_rate": schedule,
            "rate_source": LASALLE_RATE_SOURCE,
            "rate_as_of": as_of.isoformat(),
        }
    }


def _find_row_with_marker(rows: list[list[str]], marker: str) -> str:
    for row in rows:
        joined = " ".join(row)
        if re.search(marker, joined, flags=re.IGNORECASE):
            return joined
    raise ValueError(f"official campus page is missing the expected tariff row: {marker}")


def _minute_rates(value: str) -> list[str]:
    return re.findall(
        r"\$\s*([0-9]+(?:\.[0-9]+)?)\s+per\s+min(?:ute)?\b",
        value,
        flags=re.IGNORECASE,
    )


def _nie_schedule(day_rate: str, night_rate: str, cap: str | None) -> dict[str, str | None]:
    suffix = f" capped at ${cap}" if cap else ""
    return {
        "weekdays_rate_1": f"Mon-Sat 0700-2229: ${day_rate} per minute",
        "weekdays_rate_2": (
            f"Mon-Fri 2230-0659: ${night_rate} per minute{suffix}; "
            f"Sat 2230-2359: ${night_rate} per minute{suffix}"
        ),
        "saturday_rate": None,
        "sunday_ph_rate": "0000-2359: Free parking",
    }


def parse_nie_page(html: str, as_of: date) -> dict[str, dict[str, Any]]:
    """Parse NIE's visitor rates for the existing Parking Kaki carparks."""
    plain_text, rows = _parse_page(html)
    lowered = plain_text.lower()
    for marker in ("there are 6 car parks", "parking charges", "free only on sundays"):
        if marker not in lowered:
            raise ValueError(f"NIE page is missing expected marker: {marker}")

    zone1_row = _find_row_with_marker(rows, r"\bcar\s*park\s*1\b")
    zone2_row = _find_row_with_marker(rows, r"\bcar\s*park\s*2\b")
    zone1_rates = _minute_rates(zone1_row)
    zone2_rates = _minute_rates(zone2_row)
    if len(zone1_rates) < 2 or len(zone2_rates) < 2:
        raise ValueError("NIE page is missing day/night per-minute rates")
    zone1 = {
        **_nie_schedule(zone1_rates[0], zone1_rates[1], None),
        "rate_source": NIE_RATE_SOURCE,
        "rate_as_of": as_of.isoformat(),
    }
    cap = re.search(r"cap(?:ped)?\s+at\s+\$\s*([0-9]+(?:\.[0-9]+)?)", zone2_row, flags=re.IGNORECASE)
    zone2 = {
        **_nie_schedule(zone2_rates[0], zone2_rates[1], cap.group(1) if cap else None),
        "rate_source": NIE_RATE_SOURCE,
        "rate_as_of": as_of.isoformat(),
    }
    return {
        **{external_id: zone1 for external_id in _NIE_ZONE1_IDS},
        **{external_id: zone2 for external_id in _NIE_ZONE2_IDS},
    }


def parse_nafa_page(html: str, as_of: date) -> dict[str, dict[str, Any]]:
    """Parse NAFA's daily car tariff for its existing campus row."""
    plain_text, _ = _parse_page(html)
    lowered = plain_text.lower()
    if "car parking rates" not in lowered or "monday to sunday" not in lowered:
        raise ValueError("NAFA page is missing the daily car-parking tariff markers")
    minute_rates = re.findall(
        r"s?\$\s*([0-9]+(?:\.[0-9]+)?)\s+per\s+minute",
        plain_text,
        flags=re.IGNORECASE,
    )
    entry = re.search(
        r"s?\$\s*([0-9]+(?:\.[0-9]+)?)\s+per\s+entry",
        plain_text,
        flags=re.IGNORECASE,
    )
    cap = re.search(
        r"capped\s+at\s+s?\$\s*([0-9]+(?:\.[0-9]+)?)",
        plain_text,
        flags=re.IGNORECASE,
    )
    if len(minute_rates) < 2 or entry is None:
        raise ValueError("NAFA page is missing one of the published car tariff bands")
    cap_suffix = f" capped at ${cap.group(1)}" if cap else ""
    schedule = (
        f"0700-1659: ${minute_rates[0]} per minute; "
        f"1700-2159: ${minute_rates[1]} per minute{cap_suffix}; "
        f"2200-0659: ${entry.group(1)} per entry"
    )
    return {
        _NAFA_ID: {
            "weekdays_rate_1": schedule,
            "weekdays_rate_2": None,
            "saturday_rate": schedule,
            "sunday_ph_rate": schedule,
            "rate_source": NAFA_RATE_SOURCE,
            "rate_as_of": as_of.isoformat(),
        }
    }


def _nyp_time_window(text: str) -> tuple[str, str] | None:
    match = re.search(
        r"(?:from|between)\s+(\d{1,2})\s*(am|pm)\s*(?:to|and|-)\s*"
        r"(\d{1,2})(?:[.:](\d{2}))?\s*(am|pm)",
        text,
        flags=re.IGNORECASE,
    )
    if not match:
        return None

    def to_minutes(hour_text: str, meridiem: str, minute_text: str | None) -> int:
        hour = int(hour_text) % 12
        if meridiem.lower() == "pm":
            hour += 12
        return hour * 60 + int(minute_text or "00")

    start = to_minutes(match.group(1), match.group(2), None)
    end = to_minutes(match.group(3), match.group(5), match.group(4))
    return f"{start // 60:02d}{start % 60:02d}", f"{end // 60:02d}{end % 60:02d}"


def parse_nyp_page(html: str, as_of: date) -> dict[str, dict[str, Any]]:
    """Parse NYP's maintained visitor tariff for its existing catalogue row."""
    plain_text, _ = _parse_page(html)
    lowered = plain_text.lower()
    for marker in (
        "carpark charges",
        "sundays and public holidays",
        "no overnight parking",
    ):
        if marker not in lowered:
            raise ValueError(f"NYP page is missing expected marker: {marker}")

    amount = re.search(
        r"\$\s*([0-9]+(?:\.[0-9]+)?)\s+per\s+half\s+hour",
        plain_text,
        flags=re.IGNORECASE,
    )
    window = _nyp_time_window(plain_text)
    if amount is None or window is None:
        raise ValueError("NYP page is missing the visitor rate or published operating window")

    start, end = window
    weekday_schedule = f"Mon-Sat {start}-{end}: ${amount.group(1)} per 30 mins"
    sunday_schedule = f"{start}-{end}: Free parking"
    return {
        _NYP_ID: {
            "weekdays_rate_1": weekday_schedule,
            "weekdays_rate_2": None,
            "saturday_rate": None,
            "sunday_ph_rate": sunday_schedule,
            "rate_source": NYP_RATE_SOURCE,
            "rate_as_of": as_of.isoformat(),
        }
    }


def _rp_session_window(text: str, label: str) -> tuple[str, str] | None:
    clock = r"(\d{1,2})(?:[:.]?(\d{2}))?\s*(am|pm)"
    match = re.search(
        rf"{re.escape(label)}\s*:\s*{clock}\s*(?:-|to|–|—)\s*{clock}",
        text,
        flags=re.IGNORECASE,
    )
    if not match:
        return None

    def format_time(hour_text: str, minute_text: str | None, meridiem: str) -> str:
        hour = int(hour_text) % 12
        if meridiem.lower() == "pm":
            hour += 12
        minute = int(minute_text or "00")
        return f"{hour:02d}{minute:02d}"

    return (
        format_time(match.group(1), match.group(2), match.group(3)),
        format_time(match.group(4), match.group(5), match.group(6)),
    )


def parse_rp_page(html: str, as_of: date) -> dict[str, dict[str, Any]]:
    """Parse Republic Polytechnic's public carpark rate and session windows."""
    plain_text, _ = _parse_page(html)
    lowered = plain_text.lower()
    for marker in ("parking information", "parking rates", "no daily cap", "day session", "night session"):
        if marker not in lowered:
            raise ValueError(f"Republic Polytechnic page is missing expected marker: {marker}")

    amount = re.search(
        r"cars?\s*:\s*\$\s*([0-9]+(?:\.[0-9]+)?)\s+per\s+hour",
        plain_text,
        flags=re.IGNORECASE,
    )
    day = _rp_session_window(plain_text, "Day Session")
    night = _rp_session_window(plain_text, "Night Session")
    if amount is None or day is None or night is None:
        raise ValueError("Republic Polytechnic page is missing the public rate or session windows")

    schedule = (
        f"Daily {day[0]}-{day[1]}: ${amount.group(1)} per hour; "
        f"Daily {night[0]}-{night[1]}: ${amount.group(1)} per hour"
    )
    return {
        _RP_ID: {
            "weekdays_rate_1": schedule,
            "weekdays_rate_2": None,
            "saturday_rate": schedule,
            "sunday_ph_rate": schedule,
            "rate_source": RP_RATE_SOURCE,
            "rate_as_of": as_of.isoformat(),
        }
    }


def parse_sentosa_page(html: str, as_of: date) -> dict[str, dict[str, Any]]:
    """Parse Sentosa's shared visitor-carpark tariff for existing catalogue rows."""
    plain_text, _ = _parse_page(html)
    lowered = plain_text.lower()
    for marker in (
        "parking lots can be found",
        "car park charges",
        "based on per-15 minute charging",
        "fees will be capped at",
    ):
        if marker not in lowered:
            raise ValueError(f"Sentosa page is missing expected marker: {marker}")

    daytime = re.search(
        r"7\s*am\s*[-–—]\s*5\s*pm.*?\$\s*([0-9]+(?:\.[0-9]+)?)\s+per\s+hour",
        plain_text,
        flags=re.IGNORECASE,
    )
    overnight = re.search(
        r"5\.01\s*pm\s*[-–—]\s*6\.59\s*am.*?\$\s*([0-9]+(?:\.[0-9]+)?)\s+per\s+entry",
        plain_text,
        flags=re.IGNORECASE,
    )
    cap = re.search(
        r"capped\s+at\s+\$\s*([0-9]+(?:\.[0-9]+)?)\s+per\s+day",
        plain_text,
        flags=re.IGNORECASE,
    )
    if daytime is None or overnight is None or cap is None:
        raise ValueError("Sentosa page is missing one of the shared carpark tariff bands")

    daytime_schedule = f"Daily 0700-1700: ${daytime.group(1)} per hour"
    overnight_schedule = (
        f"Daily 1700-0659: ${overnight.group(1)} per entry; "
        f"Daily cap ${cap.group(1)}"
    )
    full_schedule = f"{daytime_schedule}\n{overnight_schedule}"
    return {
        external_id: {
            "weekdays_rate_1": daytime_schedule,
            "weekdays_rate_2": overnight_schedule,
            "saturday_rate": full_schedule,
            "sunday_ph_rate": full_schedule,
            "rate_source": SENTOSA_RATE_SOURCE,
            "rate_as_of": as_of.isoformat(),
        }
        for external_id in _SENTOSA_IDS
    }


def parse_changi_airport_page(html: str, as_of: date) -> dict[str, dict[str, Any]]:
    """Parse Changi T1/Jewel's published general and short-term car rates."""
    plain_text, _ = _parse_page(html)
    lowered = plain_text.lower()
    for marker in (
        "normal parking rates",
        "terminal 1 / jewel car park",
        "short-term parking",
        "general parking (b3 to b5)",
    ):
        if marker not in lowered:
            raise ValueError(f"Changi Airport page is missing expected marker: {marker}")

    general = re.search(
        r"general\s+parking\s*\(\s*b3\s+to\s+b5\s*\)\s*:?\s*"
        r"s?\$\s*([0-9]+(?:\.[0-9]+)?)\s*(?:/|per\s+)\s*15\s*mins?",
        plain_text,
        flags=re.IGNORECASE,
    )
    short_first = re.search(
        r"short-term\s+parking\s*\(\s*b2m\s+and\s+b2\s*\).*?"
        r"first\s+90\s+mins?\s*:?\s*s?\$\s*([0-9]+(?:\.[0-9]+)?)\s*"
        r"(?:/|per\s+)\s*15\s*mins?",
        plain_text,
        flags=re.IGNORECASE,
    )
    short_subsequent = re.search(
        r"subsequent\s+30\s+mins?.*?s?\$\s*([0-9]+(?:\.[0-9]+)?)\s*"
        r"(?:/|per\s+)\s*30\s*mins?",
        plain_text,
        flags=re.IGNORECASE,
    )
    if general is None or short_first is None or short_subsequent is None:
        raise ValueError("Changi Airport page is missing the T1/Jewel car-rate bands")

    rate = (
        f"General parking (B3-B5): ${general.group(1)} per 15 mins; "
        f"Short-term parking (B2M, B2): first 90 mins ${short_first.group(1)} "
        f"per 15 mins, then ${short_subsequent.group(1)} per 30 mins"
    )
    values = {
        "weekdays_rate_1": rate,
        "weekdays_rate_2": None,
        "saturday_rate": rate,
        "sunday_ph_rate": rate,
        "rate_source": CHANGI_AIRPORT_RATE_SOURCE,
        "rate_as_of": as_of.isoformat(),
    }
    terminal_rate = "Terminal 2/3/4: $0.65 per 15 mins block"
    terminal_values = {
        **values,
        "weekdays_rate_1": terminal_rate,
        "saturday_rate": terminal_rate,
        "sunday_ph_rate": terminal_rate,
    }
    return {
        _CHANGI_AIRPORT_ID: values,
        **{external_id: terminal_values for external_id in _CHANGI_TERMINAL_IDS},
    }


def parse_tp_page(html: str, as_of: date) -> dict[str, dict[str, Any]]:
    """Parse TP's maintained public motor-vehicle tariff for its existing row."""
    plain_text, _ = _parse_page(html)
    lowered = plain_text.lower()
    for marker in ("getting to tp", "parking charges", "all motorists can park"):
        if marker not in lowered:
            raise ValueError(f"Temasek Polytechnic page is missing expected marker: {marker}")

    amount = re.search(
        r"motor\s+vehicles.*?\$\s*([0-9]+(?:\.[0-9]+)?)\s*/\s*min",
        plain_text,
        flags=re.IGNORECASE,
    )
    if amount is None:
        raise ValueError("Temasek Polytechnic page is missing the motor-vehicle rate")

    schedule = f"${amount.group(1)} per minute"
    return {
        _TP_ID: {
            "weekdays_rate_1": schedule,
            "weekdays_rate_2": None,
            "saturday_rate": schedule,
            "sunday_ph_rate": "Not published for Sundays/public holidays",
            "rate_source": TP_RATE_SOURCE,
            "rate_as_of": as_of.isoformat(),
        }
    }


def parse_sp_page(html: str, as_of: date) -> dict[str, dict[str, Any]]:
    """Parse Singapore Polytechnic's published visitor parking charge."""
    plain_text, _ = _parse_page(html)
    lowered = plain_text.lower()
    if "singapore polytechnic" not in lowered or "parking facilities" not in lowered:
        raise ValueError("Singapore Polytechnic page is missing the parking-facilities marker")

    amount = re.search(
        r"parking\s+is\s+chargeable\s+at\s+s?\$\s*"
        r"([0-9]+(?:\.[0-9]+)?)\s+per\s+hour\s*\(\s*per\s+minute\s+charging\s*\)",
        plain_text,
        flags=re.IGNORECASE,
    )
    if amount is None:
        raise ValueError("Singapore Polytechnic page is missing the published visitor rate")

    return {
        external_id: {
            "weekdays_rate_1": f"${amount.group(1)} per hour (per-minute charging)",
            "weekdays_rate_2": None,
            "saturday_rate": None,
            "sunday_ph_rate": None,
            "rate_source": SP_RATE_SOURCE,
            "rate_as_of": as_of.isoformat(),
        }
        for external_id in _SP_IDS
    }


def parse_leisure_park_page(html: str, as_of: date) -> dict[str, dict[str, Any]]:
    """Parse Leisure Park Kallang's published visitor tariff."""
    plain_text, _ = _parse_page(html)
    lowered = plain_text.lower()
    for marker in ("car park rates", "grace period", "overnight charge"):
        if marker not in lowered:
            raise ValueError(
                f"Leisure Park Kallang page is missing the expected marker: {marker}"
            )

    day = re.search(
        r"mon\s+to\s+fri\s*\(\s*7am\s+to\s+1800\s*\)\s*:\s*"
        r"s?\$\s*([0-9]+(?:\.[0-9]+)?)\s*/\s*30\s+minutes",
        plain_text,
        flags=re.IGNORECASE,
    )
    evening = re.search(
        r"mon\s+to\s+fri\s*\(\s*1800\s+to\s+0200(?:am)?\s*-\s*next\s+day\s*\)\s*:\s*"
        r"s?\$\s*([0-9]+(?:\.[0-9]+)?)\s*/\s*30\s+minutes",
        plain_text,
        flags=re.IGNORECASE,
    )
    weekend = re.search(
        r"sat\s*/\s*sun\s+and\s+eve\s+of\s+phs\s+and\s+phs\s*:\s*"
        r"s?\$\s*([0-9]+(?:\.[0-9]+)?)\s*/\s*30\s+minutes",
        plain_text,
        flags=re.IGNORECASE,
    )
    overnight = re.search(
        r"overnight\s+charge\s*:\s*\$\s*([0-9]+(?:\.[0-9]+)?)",
        plain_text,
        flags=re.IGNORECASE,
    )
    grace = re.search(
        r"grace\s+period\s*:\s*([0-9]+)\s+minutes",
        plain_text,
        flags=re.IGNORECASE,
    )
    if None in (day, evening, weekend, overnight, grace):
        raise ValueError("Leisure Park Kallang page is missing a published tariff band")

    grace_text = f"{grace.group(1)}-min grace; "
    overnight_text = f"; Overnight charge: ${overnight.group(1)}"
    return {
        _LEISURE_PARK_ID: {
            "weekdays_rate_1": (
                f"{grace_text}Mon-Fri 0700-1800: ${day.group(1)} per 30 minutes"
            ),
            "weekdays_rate_2": (
                f"Mon-Fri 1800-0200: ${evening.group(1)} per 30 minutes{overnight_text}"
            ),
            "saturday_rate": f"Sat/Sun/Eve of PH/PH: ${weekend.group(1)} per 30 minutes",
            "sunday_ph_rate": f"Sat/Sun/Eve of PH/PH: ${weekend.group(1)} per 30 minutes",
            "rate_source": LEISURE_PARK_RATE_SOURCE,
            "rate_as_of": as_of.isoformat(),
        }
    }


def parse_marina_bay_sands_page(html: str, as_of: date) -> dict[str, dict[str, Any]]:
    """Parse Marina Bay Sands' current self-parking tariff."""
    plain_text, _ = _parse_page(html)
    lowered = plain_text.lower()
    if "parking at marina bay sands" not in lowered or "self-parking rates" not in lowered:
        raise ValueError("Marina Bay Sands page is missing the self-parking tariff markers")

    hourly = re.search(
        r"hourly\s+rate\s+s?\$\s*([0-9]+(?:\.[0-9]+)?)\s+for\s+first\s+hour\s+and\s+"
        r"s?\$\s*([0-9]+(?:\.[0-9]+)?)\s+for\s+every\s+subsequent\s+half\s+an\s+hour",
        plain_text,
        flags=re.IGNORECASE,
    )
    maximum = re.search(
        r"max\s+charge\s+s?\$\s*([0-9]+(?:\.[0-9]+)?)\s+per\s+24\s+hours",
        plain_text,
        flags=re.IGNORECASE,
    )
    if hourly is None or maximum is None:
        raise ValueError("Marina Bay Sands page is missing the self-parking hourly or maximum charge")

    schedule = (
        f"Daily 0000-2359: ${hourly.group(1)} for first hour; "
        f"${hourly.group(2)} per 30 minutes; max charge ${maximum.group(1)} per 24 hours"
    )
    return {
        _MARINA_BAY_SANDS_ID: {
            "weekdays_rate_1": schedule,
            "weekdays_rate_2": None,
            "saturday_rate": schedule,
            "sunday_ph_rate": schedule,
            "rate_source": MARINA_BAY_SANDS_RATE_SOURCE,
            "rate_as_of": as_of.isoformat(),
        }
    }


def parse_mandai_page(html: str, as_of: date) -> dict[str, dict[str, Any]]:
    """Parse Mandai Wildlife Reserve's shared WEST/EAST car tariff."""
    plain_text, _ = _parse_page(html)
    lowered = plain_text.lower()
    if "mandai wildlife west carpark" not in lowered or "mandai wildlife east carpark" not in lowered:
        raise ValueError("Mandai page is missing the WEST/EAST carpark markers")

    section_match = re.search(
        r"view\s+parking\s+rates\s+at\s+west\s+and\s+east\s+carpark"
        r"(?P<section>.*?)(?:view\s+parking\s+rates\s+at\s+mandai\s+rainforest\s+resort|$)",
        plain_text,
        flags=re.IGNORECASE,
    )
    section = section_match.group("section") if section_match else plain_text
    first_hour = re.search(
        r"s?\$\s*([0-9]+(?:\.[0-9]+)?)\s+for\s+first\s+hour.*?"
        r"inclusive\s+of\s+([0-9]+)[ -]minute\s+grace",
        section,
        flags=re.IGNORECASE,
    )
    additional = re.search(
        r"s?\$\s*([0-9]+(?:\.[0-9]+)?)\s*/\s*hour\s+for\s+every\s+additional\s+hour\s+or\s+part\s+thereof",
        section,
        flags=re.IGNORECASE,
    )
    maximum = re.search(
        r"s?\$\s*([0-9]+(?:\.[0-9]+)?)\s*/\s*entry\s+for\s+maximum\s+parking\s+charge",
        section,
        flags=re.IGNORECASE,
    )
    if first_hour is None or additional is None or maximum is None:
        raise ValueError("Mandai page is missing the WEST/EAST car tariff")

    schedule = (
        f"Daily 0000-2359: {first_hour.group(2)}-min grace; "
        f"${first_hour.group(1)} first hour; "
        f"${additional.group(1)} per additional hour; "
        f"max ${maximum.group(1)} per entry"
    )
    values = {
        "weekdays_rate_1": schedule,
        "weekdays_rate_2": None,
        "saturday_rate": schedule,
        "sunday_ph_rate": schedule,
        "rate_source": MANDAI_RATE_SOURCE,
        "rate_as_of": as_of.isoformat(),
    }
    return {external_id: dict(values) for external_id in _MANDAI_IDS}


def build_official_campus_rates(
    pages: Mapping[str, str], as_of: date
) -> dict[str, dict[str, Any]]:
    """Parse all supported official pages into external-ID keyed overrides."""
    missing = sorted(set(_PAGE_KEYS) - set(pages))
    if missing:
        raise ValueError(f"missing official campus/venue pages: {', '.join(missing)}")
    overrides: dict[str, dict[str, Any]] = {}
    parsed_pages = (
        ("ntu", parse_ntu_page(pages["ntu"], as_of)),
        ("sutd", parse_sutd_page(pages["sutd"], as_of)),
        ("lasalle", parse_lasalle_page(pages["lasalle"], as_of)),
        ("nie", parse_nie_page(pages["nie"], as_of)),
        ("nafa", parse_nafa_page(pages["nafa"], as_of)),
        ("nyp", parse_nyp_page(pages["nyp"], as_of)),
        ("rp", parse_rp_page(pages["rp"], as_of)),
        ("sentosa", parse_sentosa_page(pages["sentosa"], as_of)),
        ("changi_airport", parse_changi_airport_page(pages["changi_airport"], as_of)),
        ("tp", parse_tp_page(pages["tp"], as_of)),
        ("sp", parse_sp_page(pages["sp"], as_of)),
        ("leisure_park", parse_leisure_park_page(pages["leisure_park"], as_of)),
        ("marina_bay_sands", parse_marina_bay_sands_page(pages["marina_bay_sands"], as_of)),
        ("mandai", parse_mandai_page(pages["mandai"], as_of)),
    )
    for page_key, parsed in parsed_pages:
        for values in parsed.values():
            values["rate_source_url"] = _PAGE_URLS[page_key]
        overlap = set(overrides).intersection(parsed)
        if overlap:
            raise ValueError(f"duplicate campus/venue rate targets: {', '.join(sorted(overlap))}")
        overrides.update(parsed)
    return overrides


def apply_official_campus_rates(
    rows: list[Mapping[str, Any]],
    overrides: Mapping[str, Mapping[str, Any]],
    *,
    strict: bool = True,
) -> list[dict[str, Any]]:
    """Apply rate fields by stable external ID while preserving all locations."""
    updated = [dict(row) for row in rows]
    by_external_id = {
        str(row.get("external_id", "")).strip().lower(): row
        for row in updated
        if str(row.get("external_id", "")).strip()
    }
    missing = sorted(
        external_id
        for external_id in overrides
        if external_id.strip().lower() not in by_external_id
    )
    if missing and strict:
        raise ValueError(
            "official campus targets are absent from the current catalogue: "
            + ", ".join(missing)
        )
    for external_id, values in overrides.items():
        row = by_external_id.get(external_id.strip().lower())
        if row is not None:
            row.update({field: values.get(field) for field in _RATE_FIELDS})
    return updated


def _decode_response(response: Any) -> str:
    """Decode response bytes using the detector before parsing HTML text."""
    encoding = response.apparent_encoding or response.encoding or "utf-8"
    return response.content.decode(encoding, errors="replace")


def _download_pages() -> dict[str, str]:
    import requests

    pages: dict[str, str] = {}
    for key, url in _PAGE_URLS.items():
        response = requests.get(url, timeout=45, headers={"User-Agent": "ParkCastSG/1.0"})
        response.raise_for_status()
        # RP currently serves UTF-8 bytes with an ISO-8859-1 Content-Type
        # declaration.  Decode the bytes using the detector before parsing
        # punctuation such as the en dash in its session windows.
        pages[key] = _decode_response(response)
    return pages


def _load_pages(fixture_dir: Path | None) -> dict[str, str]:
    if fixture_dir is None:
        return _download_pages()
    return {
        key: (fixture_dir / f"{key}.html").read_text(encoding="utf-8")
        for key in _PAGE_KEYS
    }


def _read_rows(path: Path) -> tuple[list[dict[str, str]], list[str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        fieldnames = list(reader.fieldnames or [])
        return list(reader), fieldnames


def _write_rows(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = list(fieldnames)
    for field in _RATE_FIELDS:
        if field not in fieldnames:
            fieldnames.append(field)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, default=OUTPUT_CSV)
    parser.add_argument("--output", type=Path, default=OUTPUT_CSV)
    parser.add_argument("--fixture-dir", type=Path)
    parser.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    args = parser.parse_args()

    pages = _load_pages(args.fixture_dir)
    overrides = build_official_campus_rates(pages, args.as_of)
    rows, fieldnames = _read_rows(args.input)
    updated = apply_official_campus_rates(rows, overrides)
    _write_rows(args.output, updated, fieldnames)
    print(f"Applied {len(overrides)} official campus rate overrides -> {args.output}")


if __name__ == "__main__":
    main()
