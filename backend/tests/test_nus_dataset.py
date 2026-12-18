from __future__ import annotations

from datetime import date
import unittest

from src.data_pipeline.fetch_nus_carparks import build_nus_rows


def record(**overrides):
    value = {
        "id": "13",
        "tbl": "carpark",
        "place_name": "Carpark 1 (College of Design and Engineering)",
        "street_name": "Architecture Drive Singapore",
        "postal": "117566",
        "lat": "1.297370261",
        "long": "103.7701702",
        "description": (
            "Operating Hours: 8.30am to 7.30pm (Weekdays) "
            "8.30am to 5pm (Saturdays) Parking Rates: "
            "$0.0214 per minute upon exit during operating hours (including Saturdays)"
        ),
        "remark": "maximum charge of $2.568",
    }
    value.update(overrides)
    return value


class NusDatasetTests(unittest.TestCase):
    def test_normalizes_official_carparks_and_projects_the_published_rate_windows(self):
        rows = build_nus_rows([record()], today=date(2026, 12, 18))

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["carpark_id"], "NUS_13")
        self.assertEqual(rows[0]["name"], "Carpark 1 (College of Design and Engineering)")
        self.assertEqual(rows[0]["address"], "Architecture Drive Singapore S117566")
        self.assertEqual(rows[0]["weekdays_rate_1"], "8.30am-7.30pm: $0.0214 per minute")
        self.assertEqual(rows[0]["saturday_rate"], "8.30am-5pm: $0.0214 per minute")
        self.assertEqual(rows[0]["rate_source"], "NUS official campus map")
        self.assertEqual(
            rows[0]["rate_source_url"],
            "https://map.nus.edu.sg/search/ajax_auto?maxrows=100&qword=carpark",
        )
        self.assertEqual(rows[0]["rate_as_of"], "2026-12-18")

    def test_excludes_non_carpark_rows_outside_singapore_and_catalogue_duplicates(self):
        rows = build_nus_rows(
            [
                record(tbl="faculty", id="faculty-1"),
                record(id="outside", lat="2.0", long="103.8"),
                record(id="duplicate", lat="1.29737", long="103.77017"),
                record(id="no-rate", lat="1.31", long="103.86", description="Carpark with no published tariff"),
            ],
            existing_points=[(1.29737, 103.77017)],
            today=date(2026, 12, 18),
        )

        self.assertEqual([row["carpark_id"] for row in rows], ["NUS_NO_RATE"])
        self.assertNotIn("weekdays_rate_1", rows[0])


if __name__ == "__main__":
    unittest.main()
