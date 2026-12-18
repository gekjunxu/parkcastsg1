from __future__ import annotations

import csv
from datetime import date
from pathlib import Path
import unittest

from src.data_pipeline.fetch_jtc_carparks import build_jtc_rows, build_pdd_rows, parse_pdd_page
from src.data_pipeline.fetch_nparks_carparks import (
    build_nparks_lot_rows,
    build_nparks_rows,
)
from src.data_pipeline.fetch_openstreetmap_carparks import build_openstreetmap_rows
from src.data_pipeline.fetch_parking_kaki_carparks import build_parking_kaki_rows
from src.data_pipeline.fetch_smu_carparks import parse_smu_page


DATA_DIR = Path(__file__).parents[1] / "app" / "data"


class StaticDatasetTests(unittest.TestCase):
    def test_maintained_jtc_and_nparks_catalogues_are_bundled(self):
        for filename in (
            "jtc_carparks.csv",
            "nparks_carparks.csv",
            "smu_carparks.csv",
            "ite_carparks.csv",
            "suss_carparks.csv",
            "sim_carparks.csv",
            "nus_carparks.csv",
            "parking_kaki_carparks.csv",
            "capitaland_carparks.csv",
            "openstreetmap_carparks.csv",
            "ura_lot_carparks.csv",
        ):
            path = DATA_DIR / filename
            self.assertTrue(path.exists(), filename)
            with path.open(encoding="utf-8", newline="") as handle:
                rows = list(csv.DictReader(handle))
            if filename != "ura_lot_carparks.csv":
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
            if filename == "nparks_carparks.csv":
                self.assertNotIn("weekdays_rate_1", rows[0], filename)

        with (DATA_DIR / "jtc_carparks.csv").open(encoding="utf-8", newline="") as handle:
            jtc_rows = list(csv.DictReader(handle))
        with (DATA_DIR / "nparks_carparks.csv").open(encoding="utf-8", newline="") as handle:
            nparks_rows = list(csv.DictReader(handle))
        self.assertGreaterEqual(len(jtc_rows), 1)
        self.assertTrue(all(row["total_lots"] == "0" for row in jtc_rows))
        pdd_row = next(row for row in jtc_rows if row["carpark_id"] == "PDD")
        self.assertEqual(
            pdd_row["rate_source"],
            "Punggol Digital District official getting-here page",
        )
        self.assertEqual(
            pdd_row["rate_source_url"],
            "https://www.punggoldigitaldistrict.sg/get-to-pdd",
        )
        self.assertTrue(all(int(row["total_lots"]) > 0 for row in nparks_rows))

        with (DATA_DIR / "smu_carparks.csv").open(encoding="utf-8", newline="") as handle:
            smu_rows = list(csv.DictReader(handle))
        self.assertEqual({row["carpark_id"] for row in smu_rows}, {
            "SMU_ADMINISTRATION",
            "SMU_LKCSB",
            "SMU_YPHSL",
        })
        self.assertTrue(all(row["rate_source"] == "SMU official visitor page" for row in smu_rows))
        self.assertTrue(all(row["rate_source_url"] for row in smu_rows))

        with (DATA_DIR / "ite_carparks.csv").open(encoding="utf-8", newline="") as handle:
            ite_rows = list(csv.DictReader(handle))
        self.assertEqual(
            {row["carpark_id"] for row in ite_rows},
            {"ITE_CENTRAL", "ITE_EAST", "ITE_WEST"},
        )
        self.assertTrue(all(row["rate_source"] == "ITE official locate us page" for row in ite_rows))
        self.assertTrue(all(row["rate_source_url"] for row in ite_rows))
        self.assertTrue(any("Free parking" in row["sunday_ph_rate"] for row in ite_rows))

        with (DATA_DIR / "suss_carparks.csv").open(encoding="utf-8", newline="") as handle:
            suss_rows = list(csv.DictReader(handle))
        self.assertEqual({row["carpark_id"] for row in suss_rows}, {"SUSS_CLEMENTI"})
        self.assertEqual(suss_rows[0]["rate_source"], "SUSS official student-resources page")
        self.assertTrue(suss_rows[0]["rate_source_url"])
        self.assertIn("Public holidays: closed", suss_rows[0]["sunday_ph_rate"])

        with (DATA_DIR / "sim_carparks.csv").open(encoding="utf-8", newline="") as handle:
            sim_rows = list(csv.DictReader(handle))
        self.assertEqual(
            {row["carpark_id"] for row in sim_rows},
            {"SIM_CLEMENTI", "SIM_MANAGEMENT_HOUSE"},
        )
        self.assertTrue(all(row["rate_source"] == "SIM official contact page" for row in sim_rows))
        self.assertTrue(all(row["rate_source_url"] for row in sim_rows))
        self.assertIn("$2.50 per entry", sim_rows[1]["saturday_rate"])

        with (DATA_DIR / "nus_carparks.csv").open(encoding="utf-8", newline="") as handle:
            nus_rows = list(csv.DictReader(handle))
        self.assertEqual(len(nus_rows), 30)
        self.assertTrue(all(row["external_id"].isdigit() for row in nus_rows))
        self.assertTrue(any(row["name"].startswith("Carpark 1") for row in nus_rows))
        nus_rate_rows = [
            row
            for row in nus_rows
            if any(row.get(field) for field in ("weekdays_rate_1", "weekdays_rate_2", "saturday_rate", "sunday_ph_rate"))
        ]
        self.assertTrue(nus_rate_rows)
        self.assertTrue(all(row["rate_source"] and row["rate_source_url"] for row in nus_rate_rows))

        with (DATA_DIR / "parking_kaki_carparks.csv").open(encoding="utf-8", newline="") as handle:
            parking_kaki_rows = list(csv.DictReader(handle))
        with (DATA_DIR / "capitaland_carparks.csv").open(encoding="utf-8", newline="") as handle:
            capitaland_rows = list(csv.DictReader(handle))
        self.assertGreaterEqual(len(parking_kaki_rows) + len(capitaland_rows), 800)
        self.assertGreater(len(capitaland_rows), 0)
        rate_rows = [
            row
            for row in parking_kaki_rows
            if any(row.get(field) for field in ("weekdays_rate_1", "weekdays_rate_2", "saturday_rate", "sunday_ph_rate"))
        ]
        self.assertTrue(rate_rows)
        self.assertTrue(all(row["rate_source"] and row["rate_source_url"] for row in rate_rows))
        capitaland_rate_rows = [
            row
            for row in capitaland_rows
            if any(row.get(field) for field in ("weekdays_rate_1", "weekdays_rate_2", "saturday_rate", "sunday_ph_rate"))
        ]
        self.assertTrue(all(row["rate_source"] and row["rate_source_url"] for row in capitaland_rate_rows))
        self.assertTrue(all(not row["external_id"].startswith(("hdb:", "lta:", "ev:", "cl:")) for row in parking_kaki_rows))
        self.assertTrue(all(row["external_id"].startswith("cl:") for row in capitaland_rows))
        self.assertTrue(
            any(row["name"] == "Sengkang Grand Mall" for row in [*parking_kaki_rows, *capitaland_rows])
        )

        with (DATA_DIR / "openstreetmap_carparks.csv").open(encoding="utf-8", newline="") as handle:
            osm_rows = list(csv.DictReader(handle))
        self.assertTrue(all(row["external_id"].count("/") == 1 for row in osm_rows))
        self.assertGreaterEqual(len(osm_rows), 300)
        self.assertTrue(any(row["name"].startswith("Mapped carpark") for row in osm_rows))
        self.assertNotIn("weekdays_rate_1", osm_rows[0])

        with (DATA_DIR / "official_venue_rates.csv").open(encoding="utf-8", newline="") as handle:
            venue_rate_rows = list(csv.DictReader(handle))
        meadow = next(row for row in venue_rate_rows if row["external_id"] == "way/171981662")
        self.assertEqual(
            meadow["rate_source"],
            "Gardens by the Bay official getting-here page",
        )
        self.assertTrue(meadow["rate_source_url"])

        with (DATA_DIR / "parking_kaki_carparks.csv").open(encoding="utf-8", newline="") as handle:
            parking_kaki_by_external_id = {
                row["external_id"]: row for row in csv.DictReader(handle)
            }
        sports_hub = parking_kaki_by_external_id["sgcm:673"]
        self.assertEqual(sports_hub["rate_source"], "The Kallang official getting-here guide")
        self.assertIn("$0.65 per 30 minutes", sports_hub["weekdays_rate_1"])
        self.assertTrue(sports_hub["rate_source_url"].endswith(".pdf"))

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

    def test_pdd_parser_maps_the_published_public_tariff(self):
        fixture = (
            Path(__file__).parents[2]
            / "src"
            / "data_pipeline"
            / "fixtures"
            / "jtc_carparks"
            / "punggol_digital_district.html"
        )
        html = fixture.read_text(encoding="utf-8")
        row = parse_pdd_page(html, date(2026, 12, 18))

        self.assertEqual(row["carpark_id"], "PDD")
        self.assertEqual(row["name"], "Punggol Digital District")
        self.assertEqual(row["weekdays_rate_1"], "15-min grace; Mon-Fri 0600-1759: $1.09 per 30 minutes")
        self.assertIn("$2.73 per entry", row["weekdays_rate_2"])
        self.assertEqual(row["rate_as_of"], "2026-12-18")

        self.assertEqual(build_pdd_rows(html, date(2026, 12, 18), [(row["lat"], row["lng"])]), [])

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

    def test_nparks_carpark_lot_polygons_add_only_sites_missing_from_facilities(self):
        def square(lng, lat):
            return [
                [
                    [lng, lat],
                    [lng + 0.00005, lat],
                    [lng + 0.00005, lat + 0.00005],
                    [lng, lat + 0.00005],
                    [lng, lat],
                ]
            ]

        features = [
            {
                "properties": {"GLOBALID": "covered-a"},
                "geometry": {"type": "Polygon", "coordinates": square(103.8, 1.3)},
            },
            {
                "properties": {"GLOBALID": "covered-b"},
                "geometry": {"type": "Polygon", "coordinates": square(103.8001, 1.3001)},
            },
            {
                "properties": {"GLOBALID": "new-lot"},
                "geometry": {"type": "Polygon", "coordinates": square(103.81, 1.31)},
            },
        ]
        parks = [
            {
                "properties": {"NAME": "NEW PARK"},
                "geometry": {"type": "Point", "coordinates": [103.81, 1.31]},
            }
        ]

        rows = build_nparks_lot_rows(
            features,
            parks,
            covered_site_points=[(1.3000, 103.8000)],
        )

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["carpark_id"], "NPARKS_LOT_NEW_LOT")
        self.assertEqual(rows[0]["total_lots"], 1)
        self.assertEqual(rows[0]["name"], "NParks New Park Carpark")


if __name__ == "__main__":
    unittest.main()
