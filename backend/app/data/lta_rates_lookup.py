"""
LTA / URA carpark rates lookup table.

Loads CarparkRates.csv at import time and exposes ``LTA_RATES_LOOKUP``,
a dict keyed by normalised carpark name for fast O(1) matching against
LTA DataMall ``Development`` strings.

Matching strategy
-----------------
Both keys are lower-cased and have internal whitespace collapsed.  A
secondary "stripped" index is also built that removes parenthetical
suffixes (e.g. "(Multi-Storey Car Park)") so that the CSV entry
"Bukit Timah Plaza (Multi-Storey Car Park)" also matches a shorter
Development name "Bukit Timah Plaza".
"""
from __future__ import annotations

import csv
from datetime import date
import re
from pathlib import Path

from app.carparks.helpers import canonicalise_name

_DATA_DIR = Path(__file__).parent
_RATES_CSV = _DATA_DIR / "CarparkRates.csv"

# Rate record shape (all strings — raw free-text from the CSV)
RateRecord = dict[str, str]
MAX_RATE_AGE_DAYS = 60

# Reviewed display-name variants from coordinate-bearing sources. Keep this
# list explicit: broad fuzzy matching can attach a mall tariff to a nearby,
# separately operated carpark. These aliases are only for the maintained LTA
# location catalogue and do not change the source/provenance of the rate row.
_RATE_NAME_ALIASES = {
    "singapore flyer car park": "singapore flyer",
    "hilton orchard": "hilton singapore orchard",
    "centrepoint": "the centrepoint",
    "esplanade": "the esplanade",
    "millenia singapore": "millenia singapore (basement car park)",
}


def _normalise(name: str) -> str:
    """Collapse whitespace and lower-case a carpark name."""
    return re.sub(r"\s+", " ", name.lower().strip())


def _strip_parens(name: str) -> str:
    """Remove trailing parenthetical content, e.g. ' (Multi-Storey Car Park)'."""
    return re.sub(r"\s*\(.*\)\s*$", "", name).strip()


def rate_is_current(record: RateRecord, today: date | None = None) -> bool:
    """Return whether a dated rate is safe to show to a user today.

    A refresh date is required.  This deliberately fails closed for legacy
    rows without provenance, future-dated rows, rows older than the normal
    60-day maintenance interval, and explicitly expired promotions.
    """
    current_date = today or date.today()
    if not record.get("rate_source") or not record.get("rate_source_url"):
        return False
    as_of_text = (record.get("rate_as_of") or "")[:10]
    if not as_of_text:
        return False
    try:
        as_of = date.fromisoformat(as_of_text)
        valid_until_text = (record.get("rate_valid_until") or "")[:10]
        valid_until = date.fromisoformat(valid_until_text) if valid_until_text else None
    except ValueError:
        return False
    age = (current_date - as_of).days
    return (
        0 <= age <= MAX_RATE_AGE_DAYS
        and (valid_until is None or valid_until >= current_date)
    )


def _load() -> tuple[
    dict[str, RateRecord],
    dict[str, RateRecord],
    dict[str, RateRecord],
]:
    """Return exact, parenthesis-stripped, and canonical indexes.

    primary_index  — keyed by full normalised CSV carpark name
    stripped_index — keyed by normalised name with parens removed;
                     only populated when the stripped key differs from
                     the full key to avoid shadowing the primary index.
    """
    primary: dict[str, RateRecord] = {}
    stripped: dict[str, RateRecord] = {}
    canonical_candidates: dict[str, list[RateRecord]] = {}

    if not _RATES_CSV.exists():
        return primary, stripped, {}

    with open(_RATES_CSV, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            name = row.get("carpark", "").strip()
            if not name:
                continue

            record: RateRecord = {
                "weekdays_rate_1": row.get("weekdays_rate_1", "").strip(),
                "weekdays_rate_2": row.get("weekdays_rate_2", "").strip(),
                "saturday_rate": row.get("saturday_rate", "").strip(),
                "sunday_ph_rate": row.get("sunday_publicholiday_rate", "").strip(),
                "rate_source": row.get("rate_source", "").strip(),
                "rate_source_url": row.get("rate_source_url", "").strip(),
                "rate_as_of": row.get("rate_as_of", "").strip(),
                "rate_valid_until": row.get("rate_valid_until", "").strip(),
            }

            full_key = _normalise(name)
            primary[full_key] = record

            stripped_key = _normalise(_strip_parens(name))
            if stripped_key != full_key:
                # Only add if not already covered by a shorter CSV entry
                stripped.setdefault(stripped_key, record)

            canonical_key = canonicalise_name(name)
            if canonical_key:
                canonical_candidates.setdefault(canonical_key, []).append(record)

    # Only keep unambiguous canonical keys. If two rate rows collapse to the
    # same key, exact/stripped matching remains available but canonical matching
    # refuses to guess.
    canonical = {
        key: records[0]
        for key, records in canonical_candidates.items()
        if len(records) == 1
    }
    return primary, stripped, canonical


_PRIMARY, _STRIPPED, _CANONICAL = _load()


def lookup_rate(development: str) -> RateRecord | None:
    """Return the rate record for a development name, or None if not found.

    ``development`` is the raw value from the LTA DataMall API; it is
    normalised internally before matching.  Raw "-" / empty values in the
    returned dict are left as-is; callers should use ``_rate_field()`` to
    convert them to ``None`` before storing.
    """
    key = _normalise(development)
    candidate_names = (key, _RATE_NAME_ALIASES.get(key, ""))
    for candidate_name in candidate_names:
        if not candidate_name:
            continue
        for candidate in (
            _PRIMARY.get(candidate_name),
            _STRIPPED.get(candidate_name),
            _CANONICAL.get(canonicalise_name(candidate_name)),
        ):
            if candidate is not None and rate_is_current(candidate):
                return candidate
    return None


# Convenience export expected by carparks.py
LTA_RATES_LOOKUP = _PRIMARY  # exposed for tests / debug; prefer lookup_rate() at call sites
