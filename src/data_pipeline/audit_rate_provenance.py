"""Fail a refresh when a published static rate cannot be verified or is stale.

This audit covers the rate-bearing CSV catalogues, including the separate LTA
rate table used to enrich supplemental locations and official venue sidecars.
A location may still exist without a rate; only rows that publish at least one
rate field are checked.

Usage::

    python src/data_pipeline/audit_rate_provenance.py --as-of 2026-12-18
"""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Iterable, Mapping


REPO_ROOT = Path(__file__).resolve().parents[2]
DATA_DIR = REPO_ROOT / "backend" / "app" / "data"
DEFAULT_MAX_AGE_DAYS = 60
RATE_FIELDS = (
    "weekdays_rate_1",
    "weekdays_rate_2",
    "saturday_rate",
    "sunday_ph_rate",
    "sunday_publicholiday_rate",
)
RATE_CATALOGUES = (
    "CarparkRates.csv",
    "capitaland_carparks.csv",
    "ite_carparks.csv",
    "jtc_carparks.csv",
    "nus_carparks.csv",
    "parking_kaki_carparks.csv",
    "official_venue_rates.csv",
    "sim_carparks.csv",
    "smu_carparks.csv",
    "suss_carparks.csv",
    "ura_carparks.csv",
)


@dataclass(frozen=True)
class RateAudit:
    filename: str
    rate_rows: int
    missing_provenance: int
    stale_rows: int
    expired_rows: int
    issues: tuple[str, ...]


def _has_rate(row: Mapping[str, str]) -> bool:
    return any(str(row.get(field, "") or "").strip() for field in RATE_FIELDS)


def audit_rows(
    rows: Iterable[Mapping[str, str]],
    *,
    filename: str,
    as_of: date,
    max_age_days: int = DEFAULT_MAX_AGE_DAYS,
) -> RateAudit:
    """Audit rate-bearing rows from one CSV and return actionable issues."""
    rate_rows = 0
    missing_provenance = 0
    stale_rows = 0
    expired_rows = 0
    issues: list[str] = []

    for row_number, row in enumerate(rows, start=2):
        if not _has_rate(row):
            continue
        rate_rows += 1
        missing = [
            field
            for field in ("rate_source", "rate_source_url", "rate_as_of")
            if not str(row.get(field, "") or "").strip()
        ]
        if missing:
            missing_provenance += 1
            issues.append(f"{filename}:{row_number}: missing {', '.join(missing)}")
            continue

        as_of_text = str(row.get("rate_as_of", "")).strip()[:10]
        try:
            rate_date = date.fromisoformat(as_of_text)
        except ValueError:
            missing_provenance += 1
            issues.append(f"{filename}:{row_number}: invalid rate_as_of {as_of_text!r}")
            continue

        age = (as_of - rate_date).days
        if age < 0 or age > max_age_days:
            stale_rows += 1
            issues.append(
                f"{filename}:{row_number}: rate_as_of {rate_date.isoformat()} "
                f"is outside the {max_age_days}-day window"
            )

        valid_until_text = str(row.get("rate_valid_until", "") or "").strip()[:10]
        if valid_until_text:
            try:
                valid_until = date.fromisoformat(valid_until_text)
            except ValueError:
                expired_rows += 1
                issues.append(f"{filename}:{row_number}: invalid rate_valid_until {valid_until_text!r}")
            else:
                if valid_until < as_of:
                    expired_rows += 1
                    issues.append(
                        f"{filename}:{row_number}: rate_valid_until {valid_until.isoformat()} "
                        f"is before {as_of.isoformat()}"
                    )

    return RateAudit(
        filename=filename,
        rate_rows=rate_rows,
        missing_provenance=missing_provenance,
        stale_rows=stale_rows,
        expired_rows=expired_rows,
        issues=tuple(issues),
    )


def audit_file(
    path: Path,
    *,
    as_of: date,
    max_age_days: int = DEFAULT_MAX_AGE_DAYS,
) -> RateAudit:
    with path.open(encoding="utf-8", newline="") as handle:
        return audit_rows(
            csv.DictReader(handle),
            filename=path.name,
            as_of=as_of,
            max_age_days=max_age_days,
        )


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    parser.add_argument("--max-age-days", type=int, default=DEFAULT_MAX_AGE_DAYS)
    args = parser.parse_args()
    if args.max_age_days < 0:
        parser.error("--max-age-days must be non-negative")

    audits: list[RateAudit] = []
    for filename in RATE_CATALOGUES:
        path = DATA_DIR / filename
        if not path.exists():
            continue
        audit = audit_file(path, as_of=args.as_of, max_age_days=args.max_age_days)
        audits.append(audit)
        print(
            f"{audit.filename}: rate_rows={audit.rate_rows} "
            f"missing_provenance={audit.missing_provenance} "
            f"stale={audit.stale_rows} expired={audit.expired_rows}"
        )
        for issue in audit.issues:
            print(f"  - {issue}")

    totals = {
        field: sum(getattr(audit, field) for audit in audits)
        for field in ("rate_rows", "missing_provenance", "stale_rows", "expired_rows")
    }
    print(
        "TOTAL: "
        + " ".join(f"{field}={value}" for field, value in totals.items())
    )
    return 1 if any(totals[field] for field in ("missing_provenance", "stale_rows", "expired_rows")) else 0


if __name__ == "__main__":
    raise SystemExit(main())
