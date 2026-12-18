from __future__ import annotations

import json
from datetime import date
from pathlib import Path
import tempfile
import unittest

from src.data_pipeline.fetch_ura_parking_lots import (
    build_ura_lot_rows,
    write_rows,
)


FIXTURE = Path(__file__).parents[2] / "src" / "data_pipeline" / "fixtures" / "ura_parking_lots" / "parking_lots.geojson"


class UraParkingLotDatasetTests(unittest.TestCase):
    def test_geojson_aggregates_car_lots_and_filters_covered_or_non_car_features(self):
        with FIXTURE.open(encoding="utf-8") as handle:
            features = json.load(handle)["features"]

        rows = build_ura_lot_rows(
            features,
            existing_records=[(1.30005, 103.80005, "Aliwal Street")],
            existing_pp_codes={"A0004"},
            duplicate_radius=40,
        )

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["carpark_id"], "URA_LOT_U9999")
        self.assertEqual(rows[0]["external_id"], "U9999")
        self.assertEqual(rows[0]["name"], "Example New Road")
        self.assertEqual(rows[0]["total_lots"], 2)
        self.assertEqual(rows[0]["source_dataset"], "URA Parking Lot (GEOJSON)")

    def test_name_guard_handles_lot_centroids_offset_from_existing_site_point(self):
        features = [
            {
                "geometry": {"type": "Polygon", "coordinates": [[[103.8470, 1.3063], [103.8471, 1.3063], [103.8471, 1.3064], [103.8470, 1.3063]]]},
                "properties": {"TYPE": "Car Lots", "PP_CODE": "M0059", "PARKING_PL": "Mackenzie Road B Off Street"},
            }
        ]
        rows = build_ura_lot_rows(
            features,
            existing_records=[(1.30632, 103.84744, "Mackenzie Road")],
            existing_pp_codes=(),
        )

        self.assertEqual(rows, [])

    def test_writer_keeps_a_refreshable_header_when_no_new_sites_exist(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "ura_lot_carparks.csv"
            write_rows([], output)
            self.assertEqual(output.read_text(encoding="utf-8").splitlines(), [
                "carpark_id,external_id,name,address,lat,lng,total_lots,is_sheltered,night_parking,free_parking,short_term_parking,car_park_type,is_central,is_peak,source_dataset"
            ])


if __name__ == "__main__":
    unittest.main()
