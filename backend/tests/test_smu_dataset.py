from __future__ import annotations

from datetime import date
from pathlib import Path
import unittest

from src.data_pipeline.fetch_smu_carparks import parse_smu_page


SMU_HTML = """
<html>
  <body>
    <h2>Carpark information</h2>
    <p>Parking rates effective from 01 Jan 2026</p>
    <table>
      <tr><td>0600 - 1759</td><td>$2.90 per hour</td></tr>
      <tr><td>1800 - 2359</td><td>$3.40 per entry</td></tr>
      <tr><td>0000 - 0559</td><td>$3.40 per hour</td></tr>
    </table>
    <p>SMU Administration Building, 81 Victoria Street S188065</p>
    <p>SMU Lee Kong Chian School of Business, 50 Stamford Road S178899</p>
    <p>SMU Yong Pung How School of Law, 55 Armenian Street S179943</p>
  </body>
</html>
"""


class SmuDatasetTests(unittest.TestCase):
    def test_parses_the_three_public_smu_carparks_and_effective_rates(self):
        rows = parse_smu_page(SMU_HTML, as_of=date(2026, 12, 18))

        self.assertEqual([row["carpark_id"] for row in rows], [
            "SMU_ADMINISTRATION",
            "SMU_LKCSB",
            "SMU_YPHSL",
        ])
        self.assertEqual(rows[0]["address"], "81 Victoria Street S188065")
        self.assertEqual(rows[0]["weekdays_rate_1"], "0600-1759: $2.90 per hour")
        self.assertEqual(
            rows[0]["weekdays_rate_2"],
            "1800-2359: $3.40 per entry\n0000-0559: $3.40 per hour",
        )
        self.assertEqual(rows[0]["rate_as_of"], "2026-01-01")
        self.assertIsNone(rows[0].get("rate_valid_until"))
        self.assertEqual(rows[0]["rate_source"], "SMU official visitor page")
        self.assertEqual(rows[0]["rate_source_url"], "https://www.smu.edu.sg/campus-life/visiting-smu")
        self.assertEqual(rows[0]["short_term_parking"], "0600-2359")

    def test_rejects_a_page_without_the_current_smu_location_markers(self):
        with self.assertRaisesRegex(ValueError, "SMU carpark markers"):
            parse_smu_page("<html><body>Rates effective from 01 Jan 2026</body></html>")

    def test_future_effective_rates_are_not_attached_before_their_start_date(self):
        future_page = SMU_HTML.replace("01 Jan 2026", "01 Jan 2027")
        rows = parse_smu_page(future_page, as_of=date(2026, 12, 18))

        self.assertEqual(len(rows), 3)
        self.assertNotIn("weekdays_rate_1", rows[0])
        self.assertNotIn("weekdays_rate_2", rows[0])
        self.assertEqual(rows[0]["name"], "SMU Administration Building")

    def test_selects_the_current_block_when_the_page_publishes_future_and_current_tariffs(self):
        fixture = Path(__file__).parents[2] / "src" / "data_pipeline" / "fixtures" / "smu_visitor_page.html"
        html = fixture.read_text(encoding="utf-8")

        current = parse_smu_page(html, as_of=date(2026, 12, 18))[0]
        future = parse_smu_page(html, as_of=date(2027, 1, 2))[0]

        self.assertIn("$2.90 per hour", current["weekdays_rate_1"])
        self.assertEqual(current["rate_valid_until"], "2026-12-31")
        self.assertIn("$3.10 per hour", future["weekdays_rate_1"])


if __name__ == "__main__":
    unittest.main()
