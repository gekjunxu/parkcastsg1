from __future__ import annotations

from datetime import date
from pathlib import Path
import unittest

from src.data_pipeline.fetch_ite_carparks import parse_ite_pages


FIXTURE_DIR = Path(__file__).parents[2] / "src" / "data_pipeline" / "fixtures" / "ite_carparks"


class IteDatasetTests(unittest.TestCase):
    AS_OF = date(2026, 12, 18)

    def _pages(self) -> dict[str, str]:
        return {
            key: (FIXTURE_DIR / f"{key}.html").read_text(encoding="utf-8")
            for key in ("central", "east", "west")
        }

    def test_parses_three_official_ite_colleges_and_current_car_rates(self):
        rows = parse_ite_pages(self._pages(), self.AS_OF)

        self.assertEqual([row["carpark_id"] for row in rows], ["ITE_CENTRAL", "ITE_EAST", "ITE_WEST"])
        self.assertEqual(rows[0]["lat"], 1.3777917)
        self.assertIn("Sheltered 0700-1800: $0.04/min", rows[0]["weekdays_rate_1"])
        self.assertIn("Free parking", rows[0]["sunday_ph_rate"])
        self.assertEqual(rows[1]["weekdays_rate_1"], "0700-2230: $1.20 per hour")
        self.assertIn("capped at $5 per night", rows[1]["weekdays_rate_2"])
        self.assertEqual(rows[2]["weekdays_rate_1"], "0700-2230: $0.60 per 30 mins")
        self.assertEqual(rows[2]["rate_source"], "ITE official locate us page")
        self.assertEqual(
            rows[0]["rate_source_url"],
            "https://www.ite.edu.sg/about-ite/colleges/college-central/locate-us/",
        )
        self.assertTrue(all(row["rate_as_of"] == "2026-12-18" for row in rows))

    def test_fails_closed_when_a_college_page_loses_a_rate_marker(self):
        pages = self._pages()
        pages["east"] = pages["east"].replace("$1.20 per hr", "$1.25 per hr")

        with self.assertRaisesRegex(ValueError, "College East"):
            parse_ite_pages(pages, self.AS_OF)

    def test_fails_closed_when_a_college_page_is_missing(self):
        with self.assertRaisesRegex(ValueError, "missing ITE pages"):
            parse_ite_pages({"central": self._pages()["central"]}, self.AS_OF)


if __name__ == "__main__":
    unittest.main()
