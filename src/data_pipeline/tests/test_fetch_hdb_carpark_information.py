import unittest

from src.data_pipeline.fetch_hdb_carpark_information import (
    build_hdb_rows,
    project_svy21,
)


class HdbRefreshTests(unittest.TestCase):
    def test_build_hdb_rows_keeps_source_fields_and_projects_coordinates(self):
        rows = build_hdb_rows(
            [
                {
                    "car_park_no": "A1",
                    "address": "1 EXAMPLE STREET",
                    "x_coord": "28000",
                    "y_coord": "33000",
                    "car_park_type": "SURFACE CAR PARK",
                    "type_of_parking_system": "COUPON PARKING",
                    "short_term_parking": "WHOLE DAY",
                    "free_parking": "NO",
                    "night_parking": "YES",
                    "car_park_decks": "0",
                    "gantry_height": "0",
                    "car_park_basement": "N",
                }
            ]
        )

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["car_park_no"], "A1")
        self.assertEqual(rows[0]["address"], "1 EXAMPLE STREET")
        self.assertEqual(rows[0]["_latitude"], project_svy21(28000, 33000)[1])
        self.assertEqual(rows[0]["_longitude"], project_svy21(28000, 33000)[0])

    def test_build_hdb_rows_rejects_malformed_and_non_singapore_points(self):
        rows = build_hdb_rows(
            [
                {"car_park_no": "MISSING", "address": "No coordinates"},
                {
                    "car_park_no": "OUTSIDE",
                    "address": "Outside",
                    "x_coord": "1000",
                    "y_coord": "1000",
                },
            ]
        )

        self.assertEqual(rows, [])

    def test_duplicate_carpark_numbers_keep_the_first_source_record(self):
        base = {
            "car_park_no": "A1",
            "address": "FIRST",
            "x_coord": "28000",
            "y_coord": "33000",
        }
        rows = build_hdb_rows([base, {**base, "address": "SECOND"}])

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["address"], "FIRST")


if __name__ == "__main__":
    unittest.main()
