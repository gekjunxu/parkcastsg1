from __future__ import annotations

import unittest

from src.data_pipeline.fetch_openstreetmap_carparks import build_openstreetmap_rows


class OpenStreetMapDatasetTests(unittest.TestCase):
    def test_build_rows_keeps_named_public_offstreet_facilities_and_deduplicates(self):
        records = [
            {
                "type": "node",
                "id": 101,
                "lat": 1.3000,
                "lon": 103.8000,
                "tags": {
                    "amenity": "parking",
                    "name": "Public Surface Carpark",
                    "parking": "surface",
                },
            },
            {
                "type": "way",
                "id": 202,
                "center": {"lat": 1.3010, "lon": 103.8010},
                "tags": {
                    "amenity": "parking",
                    "name:en": "Mall Basement",
                    "parking": "underground",
                    "access": "customers",
                    "addr:housenumber": "10",
                    "addr:street": "Example Road",
                },
            },
            {
                "type": "node",
                "id": 303,
                "lat": 1.3020,
                "lon": 103.8020,
                "tags": {
                    "amenity": "parking",
                    "name": "Private Residence Parking",
                    "parking": "surface",
                    "access": "private",
                },
            },
            {
                "type": "node",
                "id": 404,
                "lat": 1.3030,
                "lon": 103.8030,
                "tags": {
                    "amenity": "parking",
                    "name": "Street Side Parking",
                    "parking": "street_side",
                },
            },
            {
                "type": "node",
                "id": 505,
                "lat": 1.3040,
                "lon": 103.8040,
                "tags": {"amenity": "parking", "parking": "surface"},
            },
            {
                "type": "node",
                "id": 606,
                "lat": 1.3050,
                "lon": 103.8050,
                "tags": {
                    "amenity": "parking",
                    "name": "Drop Off Zone",
                    "parking": "surface",
                },
            },
            {
                "type": "node",
                "id": 707,
                "lat": 2.0000,
                "lon": 103.8050,
                "tags": {
                    "amenity": "parking",
                    "name": "Outside Singapore",
                    "parking": "surface",
                },
            },
            {
                "type": "node",
                "id": 808,
                "lat": 1.3001,
                "lon": 103.8001,
                "tags": {
                    "amenity": "parking",
                    "name": "Already Covered",
                    "parking": "surface",
                },
            },
            {
                "type": "node",
                "id": 909,
                "lat": 1.3000,
                "lon": 103.8000,
                "tags": {
                    "amenity": "school",
                    "name": "Not A Carpark",
                    "parking": "surface",
                },
            },
        ]

        rows = build_openstreetmap_rows(
            records,
            existing_points=[(1.3001, 103.8001)],
            duplicate_radius=40,
        )

        self.assertEqual([row["name"] for row in rows], ["Mall Basement"])
        self.assertEqual(rows[0]["carpark_id"], "OSM_WAY_202")
        self.assertEqual(rows[0]["external_id"], "way/202")
        self.assertEqual(rows[0]["address"], "10 Example Road")
        self.assertEqual(rows[0]["car_park_type"], "BASEMENT CAR PARK")
        self.assertEqual(rows[0]["is_sheltered"], "YES")
        self.assertNotIn("weekdays_rate_1", rows[0])

    def test_build_rows_rejects_duplicate_osm_ids_and_restricted_access(self):
        records = [
            {
                "type": "node",
                "id": 42,
                "lat": 1.32,
                "lon": 103.82,
                "tags": {
                    "amenity": "parking",
                    "name": "Permissive Carpark",
                    "parking": "multi-storey",
                    "access": "permissive",
                },
            },
            {
                "type": "node",
                "id": 42,
                "lat": 1.32,
                "lon": 103.82,
                "tags": {
                    "amenity": "parking",
                    "name": "Duplicate ID",
                    "parking": "surface",
                },
            },
            {
                "type": "relation",
                "id": 43,
                "center": {"lat": 1.321, "lon": 103.821},
                "tags": {
                    "amenity": "parking",
                    "name": "Permitted Carpark",
                    "parking": "multi-storey",
                    "access": "permit",
                },
            },
            {
                "type": "node",
                "id": 44,
                "lat": 1.322,
                "lon": 103.822,
                "tags": {
                    "amenity": "parking",
                    "name": "Staff Carpark S6",
                    "parking": "surface",
                },
            },
            {
                "type": "node",
                "id": 45,
                "lat": 1.323,
                "lon": 103.823,
                "tags": {
                    "amenity": "parking",
                    "name": "Hotel Guest Parking",
                    "parking": "surface",
                },
            },
            {
                "type": "node",
                "id": 46,
                "lat": 1.324,
                "lon": 103.824,
                "tags": {
                    "amenity": "parking",
                    "name": "Coach Park",
                    "parking": "surface",
                },
            },
        ]

        rows = build_openstreetmap_rows(records)

        self.assertEqual([row["name"] for row in rows], ["Permissive Carpark"])
        self.assertEqual(rows[0]["carpark_id"], "OSM_NODE_42")
        self.assertEqual(rows[0]["car_park_type"], "MULTI-STOREY CAR PARK")

    def test_keeps_unnamed_features_only_when_access_is_explicitly_public(self):
        rows = build_openstreetmap_rows(
            [
                {
                    "type": "node",
                    "id": 99,
                    "lat": 1.32,
                    "lon": 103.82,
                    "tags": {
                        "amenity": "parking",
                        "access": "yes",
                        "parking": "surface",
                        "addr:street": "Example Road",
                    },
                },
                {
                    "type": "node",
                    "id": 100,
                    "lat": 1.321,
                    "lon": 103.821,
                    "tags": {"amenity": "parking", "parking": "surface"},
                },
            ]
        )

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["name"], "Mapped carpark — Example Road")
        self.assertEqual(rows[0]["address"], "Example Road")
        self.assertEqual(rows[0]["car_park_type"], "SURFACE CAR PARK")


if __name__ == "__main__":
    unittest.main()
