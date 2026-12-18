from __future__ import annotations

from datetime import date
from pathlib import Path
import unittest

from src.data_pipeline.fetch_suss_carparks import parse_suss_pages


FIXTURE_DIR = Path(__file__).parents[2] / "src" / "data_pipeline" / "fixtures" / "suss_carparks"


class SussDatasetTests(unittest.TestCase):
    AS_OF = date(2026, 12, 18)

    def _pages(self) -> dict[str, str]:
        return {
            key: (FIXTURE_DIR / f"{key}.html").read_text(encoding="utf-8")
            for key in ("parking", "location")
        }

    def test_parses_official_clementi_campus_rate_and_map_anchor(self):
        rows = parse_suss_pages(self._pages(), self.AS_OF)

        self.assertEqual([row["carpark_id"] for row in rows], ["SUSS_CLEMENTI"])
        self.assertEqual(rows[0]["lat"], 1.3290863616407644)
        self.assertEqual(rows[0]["lng"], 103.77362177567913)
        self.assertEqual(rows[0]["weekdays_rate_1"], "0600-2359: $1.32 per hour (30-min block)")
        self.assertIn("Public holidays: closed", rows[0]["sunday_ph_rate"])
        self.assertEqual(rows[0]["night_parking"], "NO")
        self.assertEqual(rows[0]["rate_source"], "SUSS official student-resources page")
        self.assertEqual(
            rows[0]["rate_source_url"],
            "https://www.suss.edu.sg/life-at-suss/onboarding/orientation/student-resources",
        )
        self.assertEqual(rows[0]["rate_as_of"], "2026-12-18")

    def test_fails_closed_when_the_visitor_rate_disappears(self):
        pages = self._pages()
        pages["parking"] = pages["parking"].replace("$1.32 per hour", "$1.50 per hour")

        with self.assertRaisesRegex(ValueError, "parking page is missing marker"):
            parse_suss_pages(pages, self.AS_OF)

    def test_fails_closed_when_the_campus_page_is_missing(self):
        with self.assertRaisesRegex(ValueError, "missing SUSS pages"):
            parse_suss_pages({"parking": self._pages()["parking"]}, self.AS_OF)


if __name__ == "__main__":
    unittest.main()
