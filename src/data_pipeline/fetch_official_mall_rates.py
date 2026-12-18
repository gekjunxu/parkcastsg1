"""Refresh maintained official Singapore mall parking tariffs.

The mall pages below publish rates but do not provide a reusable carpark
inventory API.  Their locations already exist in the Parking Kaki catalogue,
so this adapter only updates rate fields and provenance.  It never geocodes or
creates another map marker, and it fails closed when a page or stable target
changes.

Usage::

    python fetch_official_mall_rates.py
    python fetch_official_mall_rates.py \
        --fixture-dir fixtures/official_mall_rates --as-of 2026-12-18
"""
from __future__ import annotations

import argparse
import csv
from collections.abc import Mapping
from datetime import date
from html import unescape
from html.parser import HTMLParser
import json
from pathlib import Path
import re
from typing import Any


PLQ_URL = "https://www.payalebarquarter.com/getting-here/"
WATERWAY_POINT_URL = "https://www.waterwaypoint.com.sg/visit"
NEX_URL = "https://www.nex.com.sg/Information/Parking"
HILLION_URL = "https://www.hillionmall.com.sg/mall-information/parking-information/"
SELETAR_MALL_URL = "https://theseletarmall.com.sg/explore-the-seletar-mall/getting-here/"
WOODLEIGH_MALL_URL = "https://thewoodleighmall.com/visit"
KINEX_URL = "https://kinex.com.sg/getting_here"
SINGPOST_CENTRE_URL = "https://www.singpostcentre.com/amenities/"
THOMSON_PLAZA_URL = "https://www.thomsonplaza.com.sg/mall-info/amenities/"
CLEMENTI_MALL_URL = "https://theclementimall.com/visit-us/"
THREE_TWO_ONE_CLEMENTI_URL = "https://321clementi.com.sg/mobile/location.aspx"
WISTERIA_MALL_URL = "https://www.wisteriamall.com.sg/getting-here/"
ROCHESTER_MALL_URL = "https://www.rochestermall.com.sg/getting-here/"
YEWTEE_POINT_URL = "https://yewteepoint.com.sg/getting/"
ALEXANDRA_RETAIL_CENTRE_URL = "https://www.arc4u.com.sg/getting-to-arc/"

REPO_ROOT = Path(__file__).resolve().parents[2]
PARKING_KAKI_CSV = REPO_ROOT / "backend" / "app" / "data" / "parking_kaki_carparks.csv"

PLQ_RATE_SOURCE = "Paya Lebar Quarter official getting-here page"
WATERWAY_POINT_RATE_SOURCE = "Waterway Point official visit page"
NEX_RATE_SOURCE = "NEX official parking page"
HILLION_RATE_SOURCE = "Hillion Mall official parking information page"
SELETAR_MALL_RATE_SOURCE = "The Seletar Mall official getting-here page"
WOODLEIGH_MALL_RATE_SOURCE = "The Woodleigh Mall official visit page"
KINEX_RATE_SOURCE = "KINEX official getting-here page"
SINGPOST_CENTRE_RATE_SOURCE = "SingPost Centre official amenities page"
THOMSON_PLAZA_RATE_SOURCE = "Thomson Plaza official amenities page"
CLEMENTI_MALL_RATE_SOURCE = "The Clementi Mall official visit page"
THREE_TWO_ONE_CLEMENTI_RATE_SOURCE = "321 Clementi official location page"
WISTERIA_MALL_RATE_SOURCE = "Wisteria Mall official getting-here page"
ROCHESTER_MALL_RATE_SOURCE = "Rochester Mall official getting-here page"
YEWTEE_POINT_RATE_SOURCE = "YewTee Point official getting-here page"
ALEXANDRA_RETAIL_CENTRE_RATE_SOURCE = "Alexandra Retail Centre official getting-to-ARC page"

_PAGE_KEYS = (
    "plq",
    "waterway_point",
    "nex",
    "hillion",
    "seletar_mall",
    "woodleigh_mall",
    "kinex",
    "singpost_centre",
    "thomson_plaza",
    "clementi_mall",
    "three_two_one_clementi",
    "wisteria_mall",
    "rochester_mall",
    "yewtee_point",
    "alexandra_retail_centre",
)
_PAGE_URLS = {
    "plq": PLQ_URL,
    "waterway_point": WATERWAY_POINT_URL,
    "nex": NEX_URL,
    "hillion": HILLION_URL,
    "seletar_mall": SELETAR_MALL_URL,
    "woodleigh_mall": WOODLEIGH_MALL_URL,
    "kinex": KINEX_URL,
    "singpost_centre": SINGPOST_CENTRE_URL,
    "thomson_plaza": THOMSON_PLAZA_URL,
    "clementi_mall": CLEMENTI_MALL_URL,
    "three_two_one_clementi": THREE_TWO_ONE_CLEMENTI_URL,
    "wisteria_mall": WISTERIA_MALL_URL,
    "rochester_mall": ROCHESTER_MALL_URL,
    "yewtee_point": YEWTEE_POINT_URL,
    "alexandra_retail_centre": ALEXANDRA_RETAIL_CENTRE_URL,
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

# Stable external IDs from the maintained catalogue are the join keys.  The
# display names are deliberately not used to apply a tariff.
PLQ_IDS = {"ll:PLQ", "sgcm:1047", "sgcm:1049"}
WATERWAY_POINT_ID = "gp:ChIJk8YTcI8V2jERKdFlTBRI27Y"
NEX_ID = "sgcm:712"
HILLION_ID = "sgcm:925"
SELETAR_MALL_ID = "sgcm:851"
WOODLEIGH_MALL_ID = "sgcm:1184"
KINEX_ID = "sgcm:852"
SINGPOST_CENTRE_ID = "sgcm:259"
THOMSON_PLAZA_ID = "sgcm:302"
CLEMENTI_MALL_ID = "sgcm:728"
THREE_TWO_ONE_CLEMENTI_ID = "sgcm:1186"
WISTERIA_MALL_ID = "sgcm:984"
ROCHESTER_MALL_ID = "yt:kluBt31fzwI"
YEWTEE_POINT_ID = "sgcm:815"
ALEXANDRA_RETAIL_CENTRE_ID = "sgcm:855"


class _TextParser(HTMLParser):
    """Collect visible HTML text without adding a third-party dependency."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag.lower() in {"br", "p", "div", "li", "tr", "h1", "h2", "h3", "h4"}:
            self.parts.append(" ")

    def handle_data(self, data: str) -> None:
        if data.strip():
            self.parts.append(data)


def _plain_text(html: str) -> str:
    parser = _TextParser()
    parser.feed(html)
    text = re.sub(r"\s+", " ", " ".join(parser.parts)).strip()
    return text.replace("\u2013", "-").replace("\u2014", "-").replace("\u00a0", " ")


def _attribute(html: str, name: str) -> str | None:
    """Read one HTML attribute, including entities used by CMS JSON blobs."""
    match = re.search(
        rf"\b{re.escape(name)}\s*=\s*([\"'])(.*?)\1",
        html,
        flags=re.IGNORECASE | re.DOTALL,
    )
    return None if match is None else unescape(match.group(2))


def _waterway_point_metadata(html: str) -> str | None:
    """Return client-rendered Waterway Point rate data as plain text."""
    items_text = _attribute(html, "data-gettinghere-parkingItems")
    if not items_text:
        return None
    try:
        items = json.loads(items_text)
    except json.JSONDecodeError as exc:
        raise ValueError("Waterway Point page contains invalid parking rate metadata") from exc
    if not isinstance(items, list):
        raise ValueError("Waterway Point parking rate metadata is not a list")
    parts = [
        _attribute(html, "data-gettinghere-parkingRateTitle") or "",
        _attribute(html, "data-gettinghere-notes") or "",
    ]
    for item in items:
        if not isinstance(item, dict):
            raise ValueError("Waterway Point parking rate item is not an object")
        parts.extend((str(item.get("columnLeft", "")), str(item.get("columnRight", ""))))
    return " ".join(parts)


def _require_markers(text: str, page_name: str, markers: tuple[str, ...]) -> None:
    lowered = text.lower()
    for marker in markers:
        if marker.lower() not in lowered:
            raise ValueError(f"{page_name} page is missing expected marker: {marker}")


def _section(text: str, start_marker: str, end_marker: str | None = None) -> str:
    lowered = text.lower()
    start = lowered.find(start_marker.lower())
    if start < 0:
        raise ValueError(f"page is missing section marker: {start_marker}")
    end = len(text) if end_marker is None else lowered.find(end_marker.lower(), start + len(start_marker))
    if end < 0:
        raise ValueError(f"page is missing section marker: {end_marker}")
    return text[start:end]


_MONEY = re.compile(r"(?:s\$|sgd|\$)\s*([0-9]+(?:\.[0-9]+)?)", flags=re.IGNORECASE)


def _amounts(section: str, expected: int, page_name: str) -> list[str]:
    values = [match.group(1) for match in _MONEY.finditer(section)]
    if len(values) < expected:
        raise ValueError(f"{page_name} page is missing published car tariff values")
    return values


def _rate_values(
    *,
    weekdays_rate_1: str,
    weekdays_rate_2: str | None,
    saturday_rate: str,
    sunday_ph_rate: str,
    rate_source: str,
    rate_source_url: str,
    as_of: date,
) -> dict[str, Any]:
    return {
        "weekdays_rate_1": weekdays_rate_1,
        "weekdays_rate_2": weekdays_rate_2,
        "saturday_rate": saturday_rate,
        "sunday_ph_rate": sunday_ph_rate,
        "rate_source": rate_source,
        "rate_source_url": rate_source_url,
        "rate_as_of": as_of.isoformat(),
    }


def parse_plq_page(html: str, as_of: date) -> dict[str, dict[str, Any]]:
    text = _plain_text(html)
    _require_markers(
        text,
        "Paya Lebar Quarter",
        (
            "parking rates across all plq carparks",
            "first 10 mins",
            "hourly parking rate for motor vehicle",
            "plq 1",
            "plq 2",
            "plq 3",
            "plq mall",
        ),
    )
    section = _section(text, "hourly parking rate for motor vehicle", "hourly parking rate for motorcycle")
    values = _amounts(section, 2, "Paya Lebar Quarter")
    schedule = (
        f"Mon-Sun/PH 0600-1759: ${values[0]} per hour; "
        f"1800-0559: ${values[1]} per entry; 10-min grace"
    )
    rate = _rate_values(
        weekdays_rate_1=schedule,
        weekdays_rate_2=None,
        saturday_rate=schedule,
        sunday_ph_rate=schedule,
        rate_source=PLQ_RATE_SOURCE,
        rate_source_url=PLQ_URL,
        as_of=as_of,
    )
    return {external_id: dict(rate) for external_id in PLQ_IDS}


def parse_waterway_point_page(html: str, as_of: date) -> dict[str, dict[str, Any]]:
    text = _plain_text(html)
    metadata = _waterway_point_metadata(html)
    if metadata:
        text = f"{text} {metadata}"
    _require_markers(
        text,
        "Waterway Point",
        ("waterway point", "parking rates", "monday to friday", "saturday, sunday", "grace period"),
    )
    weekday = _amounts(_section(text, "monday to friday", "saturday, sunday"), 2, "Waterway Point")
    weekend = _amounts(_section(text, "saturday, sunday", "motorcycle"), 2, "Waterway Point")
    weekday_schedule = (
        f"Mon-Fri 0600-0559: ${weekday[0]} first hour; ${weekday[1]} per 30 minutes; 10-min grace"
    )
    weekend_schedule = (
        f"Sat/Sun/PH 0600-0559: ${weekend[0]} first hour; ${weekend[1]} per 30 minutes; 10-min grace"
    )
    return {
        WATERWAY_POINT_ID: _rate_values(
            weekdays_rate_1=weekday_schedule,
            weekdays_rate_2=None,
            saturday_rate=weekend_schedule,
            sunday_ph_rate=weekend_schedule,
            rate_source=WATERWAY_POINT_RATE_SOURCE,
            rate_source_url=WATERWAY_POINT_URL,
            as_of=as_of,
        )
    }


def parse_nex_page(html: str, as_of: date) -> dict[str, dict[str, Any]]:
    text = _plain_text(html)
    _require_markers(
        text,
        "NEX",
        ("location & parking", "car", "monday - friday", "saturday, sunday & public holidays", "motorcycle"),
    )
    weekday = _amounts(_section(text, "monday - friday", "saturday, sunday & public holidays"), 2, "NEX")
    weekend = _amounts(_section(text, "saturday, sunday & public holidays", "motorcycle"), 2, "NEX")
    weekday_schedule = (
        f"Mon-Fri: ${weekday[0]} first hour; ${weekday[1]} per 30 minutes; 10-min grace"
    )
    weekend_schedule = (
        f"Sat/Sun/PH: ${weekend[0]} first hour; ${weekend[1]} per 30 minutes; 10-min grace"
    )
    return {
        NEX_ID: _rate_values(
            weekdays_rate_1=weekday_schedule,
            weekdays_rate_2=None,
            saturday_rate=weekend_schedule,
            sunday_ph_rate=weekend_schedule,
            rate_source=NEX_RATE_SOURCE,
            rate_source_url=NEX_URL,
            as_of=as_of,
        )
    }


def parse_hillion_page(html: str, as_of: date) -> dict[str, dict[str, Any]]:
    text = _plain_text(html)
    _require_markers(
        text,
        "Hillion Mall",
        ("parking information", "monday to friday", "saturday, sunday and public holidays", "motorcycle"),
    )
    weekday = _amounts(
        _section(text, "monday to friday", "saturday, sunday and public holidays"),
        5,
        "Hillion Mall",
    )
    weekend = _amounts(
        _section(text, "saturday, sunday and public holidays", "motorcycle"),
        5,
        "Hillion Mall",
    )
    weekday_schedule = (
        f"Mon-Fri 0000-1759: ${weekday[0]} first hour; ${weekday[1]} per 15 mins; "
        f"1800-2300: ${weekday[2]} per entry; "
        f"2301-2359: ${weekday[3]} first hour; ${weekday[4]} per 15 mins; "
        "grace 30 mins 0700-1000, 10 mins otherwise"
    )
    weekend_schedule = (
        f"Sat/Sun/PH 0000-1759: ${weekend[0]} first 2 hours; ${weekend[1]} per 15 mins; "
        f"1800-2300: ${weekend[2]} per entry; "
        f"2301-2359: ${weekend[3]} first 2 hours; ${weekend[4]} per 15 mins; 10-min grace"
    )
    return {
        HILLION_ID: _rate_values(
            weekdays_rate_1=weekday_schedule,
            weekdays_rate_2=None,
            saturday_rate=weekend_schedule,
            sunday_ph_rate=weekend_schedule,
            rate_source=HILLION_RATE_SOURCE,
            rate_source_url=HILLION_URL,
            as_of=as_of,
        )
    }


def parse_seletar_mall_page(html: str, as_of: date) -> dict[str, dict[str, Any]]:
    text = _plain_text(html)
    _require_markers(
        text,
        "The Seletar Mall",
        ("the seletar mall", "carpark rates", "weekday (mon - thu)", "weekend (fri - sun)", "motorcycle rates"),
    )
    weekday = _amounts(_section(text, "weekday (mon - thu)", "weekend (fri - sun)"), 2, "The Seletar Mall")
    weekend = _amounts(_section(text, "weekend (fri - sun)", "motorcycle rates"), 2, "The Seletar Mall")
    weekday_schedule = (
        f"Mon-Thu: ${weekday[0]} first hour; ${weekday[1]} per 30 minutes; 15-min grace"
    )
    weekend_schedule = (
        f"Fri-Sun: ${weekend[0]} first hour; ${weekend[1]} per 30 minutes; 15-min grace"
    )
    sunday_schedule = "Public holidays: not published; " + weekend_schedule
    return {
        SELETAR_MALL_ID: _rate_values(
            weekdays_rate_1=weekday_schedule,
            weekdays_rate_2=None,
            saturday_rate=weekend_schedule,
            sunday_ph_rate=sunday_schedule,
            rate_source=SELETAR_MALL_RATE_SOURCE,
            rate_source_url=SELETAR_MALL_URL,
            as_of=as_of,
        )
    }


def parse_woodleigh_mall_page(html: str, as_of: date) -> dict[str, dict[str, Any]]:
    text = _plain_text(html)
    _require_markers(
        text,
        "The Woodleigh Mall",
        ("the woodleigh mall", "parking", "grace period: 15 minutes", "first hour", "subsequent"),
    )
    section = _section(text, "parking", "motorcycle")
    values = _amounts(section, 2, "The Woodleigh Mall")
    schedule = f"Daily: ${values[0]} first hour; ${values[1]} per 30 minutes; 15-min grace"
    return {
        WOODLEIGH_MALL_ID: _rate_values(
            weekdays_rate_1=schedule,
            weekdays_rate_2=None,
            saturday_rate=schedule,
            sunday_ph_rate=schedule,
            rate_source=WOODLEIGH_MALL_RATE_SOURCE,
            rate_source_url=WOODLEIGH_MALL_URL,
            as_of=as_of,
        )
    }


def parse_kinex_page(html: str, as_of: date) -> dict[str, dict[str, Any]]:
    text = _plain_text(html)
    _require_markers(
        text,
        "KINEX",
        ("kinex shopping mall", "parking charges", "from 2am - 6pm", "from 6pm - 2am", "grace period"),
    )
    values = _amounts(_section(text, "parking charges", "ev charging stations"), 3, "KINEX")
    schedule = (
        f"Daily 0200-1800: ${values[0]} first hour; ${values[1]} per 15 minutes; "
        f"1800-0200: ${values[2]} per entry; 10-min grace"
    )
    return {
        KINEX_ID: _rate_values(
            weekdays_rate_1=schedule,
            weekdays_rate_2=None,
            saturday_rate=schedule,
            sunday_ph_rate=schedule,
            rate_source=KINEX_RATE_SOURCE,
            rate_source_url=KINEX_URL,
            as_of=as_of,
        )
    }


def parse_singpost_centre_page(html: str, as_of: date) -> dict[str, dict[str, Any]]:
    text = _plain_text(html)
    _require_markers(
        text,
        "SingPost Centre",
        ("carpark rates", "mon - fri", "sat", "sun & public holidays", "motorcycle", "grace period"),
    )
    weekday = _amounts(_section(text, "mon - fri:", "sat"), 3, "SingPost Centre")
    saturday = _amounts(_section(text, "sat", "sun & public holidays:"), 3, "SingPost Centre")
    sunday = _amounts(_section(text, "sun & public holidays:", "motorcycle"), 1, "SingPost Centre")
    weekday_schedule = (
        f"Mon-Fri 0600-1759: ${weekday[0]} first hour; ${weekday[1]} per 30 minutes; "
        f"1800-0559: ${weekday[2]} per entry; 10-min grace"
    )
    saturday_schedule = (
        f"Sat 0600-1259: ${saturday[0]} first hour; ${saturday[1]} per 30 minutes; "
        f"1300-0559: ${saturday[2]} per entry; 10-min grace"
    )
    sunday_schedule = f"Sun/PH 0600-0559: ${sunday[0]} per entry; 10-min grace"
    return {
        SINGPOST_CENTRE_ID: _rate_values(
            weekdays_rate_1=weekday_schedule,
            weekdays_rate_2=None,
            saturday_rate=saturday_schedule,
            sunday_ph_rate=sunday_schedule,
            rate_source=SINGPOST_CENTRE_RATE_SOURCE,
            rate_source_url=SINGPOST_CENTRE_URL,
            as_of=as_of,
        )
    }


def parse_thomson_plaza_page(html: str, as_of: date) -> dict[str, dict[str, Any]]:
    text = _plain_text(html)
    _require_markers(
        text,
        "Thomson Plaza",
        (
            "carpark charges",
            "10 minutes grace period",
            "monday to friday",
            "saturday, sunday & public holiday",
            "monday to sunday & ph",
            "for motorcycle",
        ),
    )
    weekday = _amounts(
        _section(text, "monday to friday", "saturday, sunday & public holiday"),
        2,
        "Thomson Plaza",
    )
    weekend = _amounts(
        _section(text, "saturday, sunday & public holiday", "monday to sunday & ph"),
        2,
        "Thomson Plaza",
    )
    overnight = _amounts(
        _section(text, "monday to sunday & ph", "for motorcycle"),
        1,
        "Thomson Plaza",
    )
    weekday_schedule = (
        f"Mon-Fri 0700-2359: ${weekday[0]} first hour; ${weekday[1]} per 30 minutes; "
        f"0000-0659: ${overnight[0]} per entry; 10-min grace; rates excl. GST"
    )
    weekend_schedule = (
        f"Sat/Sun/PH 0700-2359: ${weekend[0]} first hour; ${weekend[1]} per 30 minutes; "
        f"0000-0659: ${overnight[0]} per entry; 10-min grace; rates excl. GST"
    )
    return {
        THOMSON_PLAZA_ID: _rate_values(
            weekdays_rate_1=weekday_schedule,
            weekdays_rate_2=None,
            saturday_rate=weekend_schedule,
            sunday_ph_rate=weekend_schedule,
            rate_source=THOMSON_PLAZA_RATE_SOURCE,
            rate_source_url=THOMSON_PLAZA_URL,
            as_of=as_of,
        )
    }


def parse_clementi_mall_page(html: str, as_of: date) -> dict[str, dict[str, Any]]:
    text = _plain_text(html)
    _require_markers(
        text,
        "The Clementi Mall",
        ("parking charges", "all vehicles (except motorcycles)", "motorcycle"),
    )
    values = _amounts(
        _section(text, "all vehicles (except motorcycles)", "motorcycle"),
        2,
        "The Clementi Mall",
    )
    schedule = f"Daily: ${values[0]} first hour; ${values[1]} per 30 minutes; grace not published"
    return {
        CLEMENTI_MALL_ID: _rate_values(
            weekdays_rate_1=schedule,
            weekdays_rate_2=None,
            saturday_rate=schedule,
            sunday_ph_rate=schedule,
            rate_source=CLEMENTI_MALL_RATE_SOURCE,
            rate_source_url=CLEMENTI_MALL_URL,
            as_of=as_of,
        )
    }


def parse_three_two_one_clementi_page(html: str, as_of: date) -> dict[str, dict[str, Any]]:
    text = _plain_text(html)
    _require_markers(
        text,
        "321 Clementi",
        (
            "321 clementi",
            "carpark charges",
            "operates 24 hours (daily)",
            "10 mins grace period",
            "car parking rates",
            "motorcycle parking rates",
            "all charges are inclusive of gst",
        ),
    )
    values = _amounts(
        _section(text, "car parking rates", "motorcycle parking rates"),
        2,
        "321 Clementi",
    )
    schedule = (
        f"Daily: 10-min grace; ${values[0]} first hour; ${values[1]} per 30 minutes; "
        "rates incl. GST"
    )
    return {
        THREE_TWO_ONE_CLEMENTI_ID: _rate_values(
            weekdays_rate_1=schedule,
            weekdays_rate_2=None,
            saturday_rate=schedule,
            sunday_ph_rate=schedule,
            rate_source=THREE_TWO_ONE_CLEMENTI_RATE_SOURCE,
            rate_source_url=THREE_TWO_ONE_CLEMENTI_URL,
            as_of=as_of,
        )
    }


def parse_wisteria_mall_page(html: str, as_of: date) -> dict[str, dict[str, Any]]:
    text = _plain_text(html)
    _require_markers(
        text,
        "Wisteria Mall",
        (
            "wisteria mall",
            "parking rates",
            "mondays to fridays (cars)",
            "weekends / public holidays (cars)",
            "motorcycles",
            "grace period",
            "all rates are inclusive of gst",
        ),
    )
    weekday = _amounts(
        _section(text, "mondays to fridays (cars)", "weekends / public holidays (cars)"),
        2,
        "Wisteria Mall",
    )
    weekend = _amounts(
        _section(
            text,
            "weekends / public holidays (cars)",
            "mondays to fridays / weekends / public holidays (motorcycles)",
        ),
        2,
        "Wisteria Mall",
    )
    weekday_schedule = (
        f"Mon-Fri: ${weekday[0]} first hour; ${weekday[1]} per 30 minutes; "
        "10-min grace; rates incl. GST"
    )
    weekend_schedule = (
        f"Sat/Sun/PH: ${weekend[0]} first hour; ${weekend[1]} per 30 minutes; "
        "10-min grace; rates incl. GST"
    )
    return {
        WISTERIA_MALL_ID: _rate_values(
            weekdays_rate_1=weekday_schedule,
            weekdays_rate_2=None,
            saturday_rate=weekend_schedule,
            sunday_ph_rate=weekend_schedule,
            rate_source=WISTERIA_MALL_RATE_SOURCE,
            rate_source_url=WISTERIA_MALL_URL,
            as_of=as_of,
        )
    }


def parse_rochester_mall_page(html: str, as_of: date) -> dict[str, dict[str, Any]]:
    text = _plain_text(html)
    _require_markers(
        text,
        "Rochester Mall",
        (
            "rochester mall",
            "parking rates",
            "cars",
            "monday - sunday & public holiday",
            "car park grace period",
            "motorcycles",
            "same as weekdays",
        ),
    )
    values = _amounts(_section(text, "cars", "motorcycles"), 2, "Rochester Mall")
    schedule = f"Daily: ${values[0]} first hour; ${values[1]} per 30 minutes; 10-min grace"
    return {
        ROCHESTER_MALL_ID: _rate_values(
            weekdays_rate_1=schedule,
            weekdays_rate_2=None,
            saturday_rate=schedule,
            sunday_ph_rate=schedule,
            rate_source=ROCHESTER_MALL_RATE_SOURCE,
            rate_source_url=ROCHESTER_MALL_URL,
            as_of=as_of,
        )
    }


def parse_yewtee_point_page(html: str, as_of: date) -> dict[str, dict[str, Any]]:
    text = _plain_text(html)
    _require_markers(
        text,
        "YewTee Point",
        (
            "parking rates",
            "eps parking",
            "mon to fri",
            "sat/sun & ph",
            "grace period",
            "carpark operational hours",
            "daily: 24 hours",
        ),
    )
    weekday = _amounts(_section(text, "mon to fri", "sat/sun & ph"), 2, "YewTee Point")
    weekend = _amounts(_section(text, "sat/sun & ph", "grace period"), 2, "YewTee Point")
    weekday_schedule = (
        f"Mon-Fri: ${weekday[0]} first hour; ${weekday[1]} per 30 minutes; "
        "10-min grace; rates incl. GST"
    )
    weekend_schedule = (
        f"Sat/Sun/PH: ${weekend[0]} first hour; ${weekend[1]} per 30 minutes; "
        "10-min grace; rates incl. GST"
    )
    return {
        YEWTEE_POINT_ID: _rate_values(
            weekdays_rate_1=weekday_schedule,
            weekdays_rate_2=None,
            saturday_rate=weekend_schedule,
            sunday_ph_rate=weekend_schedule,
            rate_source=YEWTEE_POINT_RATE_SOURCE,
            rate_source_url=YEWTEE_POINT_URL,
            as_of=as_of,
        )
    }


def parse_alexandra_retail_centre_page(
    html: str, as_of: date
) -> dict[str, dict[str, Any]]:
    text = _plain_text(html)
    _require_markers(
        text,
        "Alexandra Retail Centre",
        (
            "alexandra retail centre",
            "parking rates",
            "monday to friday",
            "saturday / sunday / public holidays",
            "daily (drop off & pick up at arc/mtower)",
            "rates apply with effect from 1 jan 2026",
            "inclusive of prevailing gst",
        ),
    )
    weekday = _amounts(
        _section(text, "monday to friday", "saturday / sunday / public holidays"),
        2,
        "Alexandra Retail Centre",
    )
    weekend = _amounts(
        _section(
            text,
            "saturday / sunday / public holidays",
            "daily (drop off & pick up at arc/mtower)",
        ),
        1,
        "Alexandra Retail Centre",
    )
    drop_off = _amounts(
        _section(
            text,
            "daily (drop off & pick up at arc/mtower)",
            "rates apply with effect from 1 jan 2026",
        ),
        1,
        "Alexandra Retail Centre",
    )
    drop_off_text = f"drop-off first 10 mins free then ${drop_off[0]} per 15 minutes"
    weekday_schedule = (
        f"Mon-Fri 0700-1830: ${weekday[0]} per hour; 1830-2200: free; "
        f"2200-0700: ${weekday[1]} per hour; {drop_off_text}; "
        "rates incl. GST; effective 2026-01-01"
    )
    weekend_schedule = (
        f"Sat/Sun/PH 0700-2200: free; 2200-0700: ${weekend[0]} per hour; "
        f"{drop_off_text}; rates incl. GST; effective 2026-01-01"
    )
    return {
        ALEXANDRA_RETAIL_CENTRE_ID: _rate_values(
            weekdays_rate_1=weekday_schedule,
            weekdays_rate_2=None,
            saturday_rate=weekend_schedule,
            sunday_ph_rate=weekend_schedule,
            rate_source=ALEXANDRA_RETAIL_CENTRE_RATE_SOURCE,
            rate_source_url=ALEXANDRA_RETAIL_CENTRE_URL,
            as_of=as_of,
        )
    }


def build_official_mall_rates(
    pages: Mapping[str, str], as_of: date
) -> dict[str, dict[str, Any]]:
    """Parse all official mall pages into stable external-ID keyed overrides."""
    missing = sorted(set(_PAGE_KEYS) - set(pages))
    if missing:
        raise ValueError(f"missing official mall pages: {', '.join(missing)}")
    parsed_pages = (
        parse_plq_page(pages["plq"], as_of),
        parse_waterway_point_page(pages["waterway_point"], as_of),
        parse_nex_page(pages["nex"], as_of),
        parse_hillion_page(pages["hillion"], as_of),
        parse_seletar_mall_page(pages["seletar_mall"], as_of),
        parse_woodleigh_mall_page(pages["woodleigh_mall"], as_of),
        parse_kinex_page(pages["kinex"], as_of),
        parse_singpost_centre_page(pages["singpost_centre"], as_of),
        parse_thomson_plaza_page(pages["thomson_plaza"], as_of),
        parse_clementi_mall_page(pages["clementi_mall"], as_of),
        parse_three_two_one_clementi_page(pages["three_two_one_clementi"], as_of),
        parse_wisteria_mall_page(pages["wisteria_mall"], as_of),
        parse_rochester_mall_page(pages["rochester_mall"], as_of),
        parse_yewtee_point_page(pages["yewtee_point"], as_of),
        parse_alexandra_retail_centre_page(pages["alexandra_retail_centre"], as_of),
    )
    overrides: dict[str, dict[str, Any]] = {}
    for parsed in parsed_pages:
        overlap = set(overrides).intersection(parsed)
        if overlap:
            raise ValueError(f"duplicate official mall rate targets: {', '.join(sorted(overlap))}")
        overrides.update(parsed)
    return overrides


def apply_official_mall_rates(
    rows: list[Mapping[str, Any]],
    overrides: Mapping[str, Mapping[str, Any]],
    *,
    strict: bool = True,
) -> list[dict[str, Any]]:
    """Apply rates by stable external ID while preserving all locations."""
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
            "official mall targets are absent from the current catalogue: "
            + ", ".join(missing)
        )
    for external_id, values in overrides.items():
        row = by_external_id.get(external_id.strip().lower())
        if row is not None:
            row.update({field: values.get(field) for field in _RATE_FIELDS})
    return updated


def _decode_response(response: Any) -> str:
    encoding = response.apparent_encoding or response.encoding or "utf-8"
    return response.content.decode(encoding, errors="replace")


def _download_pages() -> dict[str, str]:
    import requests

    pages: dict[str, str] = {}
    for key, url in _PAGE_URLS.items():
        response = requests.get(url, timeout=45, headers={"User-Agent": "ParkCastSG-maintenance/1.0"})
        response.raise_for_status()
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
        return list(reader), list(reader.fieldnames or [])


def _write_rows(path: Path, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    output_fields = list(fieldnames)
    for field in _RATE_FIELDS:
        if field not in output_fields:
            output_fields.append(field)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=output_fields, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--fixture-dir", type=Path)
    parser.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    parser.add_argument("--input", type=Path, default=PARKING_KAKI_CSV)
    parser.add_argument("--output", type=Path, default=PARKING_KAKI_CSV)
    args = parser.parse_args()

    pages = _load_pages(args.fixture_dir)
    overrides = build_official_mall_rates(pages, args.as_of)
    rows, fieldnames = _read_rows(args.input)
    updated = apply_official_mall_rates(rows, overrides)
    _write_rows(args.output, updated, fieldnames)
    print(f"Applied {len(overrides)} official mall rate overrides -> {args.output}")


if __name__ == "__main__":
    main()
