from __future__ import annotations

from datetime import date
from pathlib import Path
import tempfile
import unittest

from src.data_pipeline.fetch_lta_rates import (
    drop_expired_rate_rows,
    merge_rate_rows,
    parse_page_options,
    parse_rate_table,
    write_rates,
)
from src.data_pipeline.fetch_official_lta_rates import (
    _PAGES,
    build_operator_overrides,
)


LANDING = """
<select>
  <option value="/parking_rates.1.html">Orchard</option>
  <option value="/parking_rates.2.html">Central, North &amp; North East</option>
  <option value="/parking_rates.3.html">East</option>
  <option value="/parking_rates.4.html">South &amp; CBD</option>
  <option value="/parking_rates.5.html">West</option>
  <option value="/parking_rates.6.html">Hotels</option>
  <option value="/parking_rates.8.html">Singapore Attractions</option>
</select>
"""

TABLE = """
<table class="parking_rate">
  <thead><tr><th>Car Park</th><th>Weekdays</th><th>Evening</th><th>Saturday</th><th>Sunday</th></tr></thead>
  <tbody>
    <tr><td data-label="Car Park">Example Mall</td><td>7am-5pm: $1/hr</td><td>5pm-7am: $2 per entry</td><td>Same as weekdays</td><td>Same as weekdays</td></tr>
    <tr><td>Promo Mall</td><td>All day: $1/hr (Promotional Rate till 31 December 2026)</td><td>-</td><td>-</td><td>-</td></tr>
  </tbody>
</table>
"""

CLOSING_TABLE = """
<table class="parking_rate">
  <tr><th>Car Park</th><th>Weekdays</th><th>Evening</th><th>Saturday</th><th>Sunday</th></tr>
  <tr><td>Closing Site (Carpark will close on 1 Sep 2026)</td><td>$3 per entry</td><td>-</td><td>-</td><td>-</td></tr>
</table>
"""


class LtaRatesDatasetTests(unittest.TestCase):
    def test_discovers_all_expected_maintained_pages(self):
        pages = parse_page_options(LANDING, "https://example.test/parking_rates.html")
        self.assertEqual(len(pages), 7)
        self.assertEqual(
            pages["Singapore Attractions"],
            "https://example.test/parking_rates.8.html",
        )

    def test_parses_rate_table_and_promotion_end_date(self):
        rows = parse_rate_table(
            TABLE,
            "East",
            "https://example.test/parking_rates.3.html",
            date(2026, 12, 18),
        )
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["carpark"], "Example Mall")
        self.assertEqual(rows[0]["rate_source"], "LTA OneMotoring parking rates")
        self.assertEqual(rows[1]["rate_valid_until"], "2026-12-31")

    def test_parses_closure_date_from_carpark_name(self):
        rows = parse_rate_table(
            CLOSING_TABLE,
            "Singapore Attractions",
            "https://example.test/attractions",
            date(2026, 12, 18),
        )
        self.assertEqual(rows[0]["rate_valid_until"], "2026-09-01")

    def test_refresh_drops_a_rate_after_its_published_closure_date(self):
        rows = parse_rate_table(
            CLOSING_TABLE,
            "Singapore Attractions",
            "https://example.test/attractions",
            date(2026, 12, 18),
        )

        self.assertEqual(drop_expired_rate_rows(rows, date(2026, 12, 18)), [])

    def test_conflicting_duplicate_rate_rows_fail_closed(self):
        first = {"carpark": "Same Mall", "category": "East", "weekdays_rate_1": "$1/hr", "rate_source": "one", "rate_source_url": "one", "rate_as_of": "2026-12-18"}
        second = {**first, "weekdays_rate_1": "$2/hr", "rate_source_url": "two"}
        with self.assertRaisesRegex(ValueError, "conflicting LTA rate rows"):
            merge_rate_rows([first, second])

    def test_specialized_category_wins_when_a_name_is_repeated(self):
        regional = {
            "carpark": "Example Hotel",
            "category": "East",
            "weekdays_rate_1": "$1/hr",
            "rate_source": "LTA OneMotoring parking rates",
            "rate_source_url": "https://example.test/east",
            "rate_as_of": "2026-12-18",
        }
        hotel = {**regional, "category": "Hotels", "weekdays_rate_1": "$2/hr", "rate_source_url": "https://example.test/hotels"}
        rows = merge_rate_rows([regional, hotel])
        self.assertEqual(rows[0]["category"], "Hotels")
        self.assertEqual(rows[0]["weekdays_rate_1"], "$2/hr")

    def test_reviewed_operator_override_replaces_same_name_lta_row(self):
        lta_row = {
            "carpark": "IKEA (Alexandra)",
            "category": "West",
            "weekdays_rate_1": "$0.06/min",
            "rate_source": "LTA OneMotoring parking rates",
            "rate_source_url": "https://example.test/lta",
            "rate_as_of": "2026-12-18",
        }
        override = {
            **lta_row,
            "weekdays_rate_1": "$0.06/min; 3 hours free with receipt",
            "rate_source": "IKEA official store page",
            "rate_source_url": "https://example.test/ikea",
        }
        rows = merge_rate_rows([lta_row], [override])
        self.assertEqual(rows[0]["rate_source"], "IKEA official store page")
        self.assertIn("3 hours free", rows[0]["weekdays_rate_1"])

    def test_writer_emits_provenance_columns(self):
        row = {
            "carpark": "Example Mall",
            "category": "East",
            "weekdays_rate_1": "$1/hr",
            "rate_source": "LTA OneMotoring parking rates",
            "rate_source_url": "https://example.test/rates",
            "rate_as_of": "2026-12-18",
        }
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "CarparkRates.csv"
            write_rates([row], output)
            header = output.read_text(encoding="utf-8").splitlines()[0]
        self.assertIn("rate_source_url", header)
        self.assertIn("rate_as_of", header)

    def test_official_operator_pages_produce_only_existing_lta_targets(self):
        fixture_dir = Path(__file__).parents[2] / "src" / "data_pipeline" / "fixtures" / "lta_rates"
        pages = {
            key: (fixture_dir / f"{key}.html").read_text(encoding="utf-8")
            for key in _PAGES
        }

        rows = build_operator_overrides(pages, date(2026, 12, 18))

        self.assertEqual(
            {row["carpark"] for row in rows},
            {
                "Funan Mall",
                "VivoCity P2",
                "VivoCity P3",
                "Paragon",
                "Raffles City",
                "CQ @ Clarke Quay",
                "Cineleisure",
                "Resorts World",
            },
        )
        self.assertEqual(
            next(row for row in rows if row["carpark"] == "Funan Mall")["rate_source"],
            "Funan official concierge page",
        )
        self.assertIn(
            "$2.20",
            next(row for row in rows if row["carpark"] == "VivoCity P2")["saturday_rate"],
        )
        self.assertIn(
            "+$2.10",
            next(row for row in rows if row["carpark"] == "Paragon")["weekdays_rate_1"],
        )
        self.assertEqual(
            next(row for row in rows if row["carpark"] == "Raffles City")["rate_source_url"],
            "https://www.capitaland.com/sg/malls/rafflescity/en/concierge.html",
        )
        self.assertIn(
            "$16.30/day",
            next(row for row in rows if row["carpark"] == "Resorts World")["saturday_rate"],
        )


if __name__ == "__main__":
    unittest.main()
