from __future__ import annotations

import csv
from pathlib import Path
import unittest

from src.data_pipeline.fetch_jtc_carparks import build_jtc_rows
from src.data_pipeline.fetch_nparks_carparks import build_nparks_rows


DATA_DIR = Path(__file__).parents[1] / "app" / "data"


class StaticDatasetTests(unittest.TestCase):
    def test_maintained_jtc_and_nparks_catalogues_are_bundled(self):
        for filename in ("jtc_carparks.csv", "nparks_carparks.csv"):
            path = DATA_DIR / filename
            self.assertTrue(path.exists(), filename)
            with path.open(encoding="utf-8", newline="") as handle:
                rows = list(csv.DictReader(handle))
            self.assertGreater(len(rows), 0, filename)
            self.assertEqual(len({row["carpark_id"] for row in rows}), len(rows), filename)
            self.assertTrue(
                all(
                    1.15 <= float(row["lat"]) <= 1.50
                    and 103.55 <= float(row["lng"]) <= 104.10
                    for row in rows
                ),
                filename,
            )
            self.assertNotIn("weekdays_rate_1", rows[0], filename)

        with (DATA_DIR / "jtc_carparks.csv").open(encoding="utf-8", newline="") as handle:
            jtc_rows = list(csv.DictReader(handle))
        with (DATA_DIR / "nparks_carparks.csv").open(encoding="utf-8", newline="") as handle:
            nparks_rows = list(csv.DictReader(handle))
        self.assertGreaterEqual(len(jtc_rows), 1)
        self.assertTrue(all(row["total_lots"] == "0" for row in jtc_rows))
        self.assertTrue(all(int(row["total_lots"]) > 0 for row in nparks_rows))

    def test_jtc_rows_transform_coordinates_and_remove_existing_locations(self):
        records = [
            {
                "car_park_no": "A1000",
                "address": "JTC Example",
                "x_coord": "10",
                "y_coord": "20",
                "car_park_type": "SURFACE CAR PARK",
                "short_term_parking": "WHOLE DAY",
                "free_parking": "NO",
                "night_parking": "YES",
            },
            {
                "car_park_no": "A1000",
                "address": "Duplicate",
                "x_coord": "10",
                "y_coord": "20",
            },
        ]

        rows = build_jtc_rows(
            records,
            existing_points=[(1.30001, 103.80001)],
            coordinate_converter=lambda x, y: (103.8 + x * 0.000001, 1.3 + y * 0.000001),
            duplicate_radius=50,
        )

        self.assertEqual(rows, [])

    def test_nparks_rows_cluster_lots_keep_park_name_and_stay_in_singapore(self):
        features = [
            {
                "properties": {"UNIQUEID": "B", "CLASS": "CARPARK"},
                "geometry": {"type": "Point", "coordinates": [103.8000, 1.3000]},
            },
            {
                "properties": {"UNIQUEID": "A", "CLASS": "CARPARK"},
                "geometry": {"type": "Point", "coordinates": [103.8002, 1.3000]},
            },
            {
                "properties": {"UNIQUEID": "C", "CLASS": "CARPARK"},
                "geometry": {"type": "Point", "coordinates": [103.8100, 1.3000]},
            },
            {
                "properties": {"UNIQUEID": "OUTSIDE", "CLASS": "CARPARK"},
                "geometry": {"type": "Point", "coordinates": [2.0, 103.0]},
            },
        ]
        parks = [
            {
                "properties": {"NAME": "EXAMPLE PARK"},
                "geometry": {"type": "Point", "coordinates": [103.8001, 1.3000]},
            }
        ]

        rows = build_nparks_rows(features, parks, cluster_radius=50)

        self.assertEqual(len(rows), 2)
        first = next(row for row in rows if row["total_lots"] == 2)
        self.assertEqual(first["name"], "NParks Example Park Carpark")
        self.assertTrue(first["carpark_id"].startswith("NPARKS_"))


if __name__ == "__main__":
    unittest.main()
