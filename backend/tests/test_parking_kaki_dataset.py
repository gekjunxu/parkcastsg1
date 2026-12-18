from __future__ import annotations

from datetime import date
import unittest

from src.data_pipeline.fetch_parking_kaki_carparks import build_parking_kaki_rows


def record(**overrides):
    value = {
        "id": "sgcm:SMU-ADMIN",
        "name": "SMU Administration Building",
        "address": "81 Victoria Street, Singapore 188065",
        "lat": 1.296561,
        "lng": 103.852127,
        "total_lots": 200,
        "source": "sgcm",
        "agency": "Private",
        "rate": "$2.90/hr",
        "rate_source": "operator_site",
        "rate_as_of": "2026-12-01",
        "rates": [
            {"label": "Daily", "rate": "$2.90/hr"},
            {"label": "Other times", "rate": "$3.40/entry"},
            {"label": "Saturday", "rate": "$2.90/hr"},
            {"label": "Sunday/PH", "rate": "$2.90/hr"},
        ],
    }
    value.update(overrides)
    return value


class ParkingKakiDatasetTests(unittest.TestCase):
    def test_keeps_singapore_private_records_and_normalizes_rate_bands(self):
        rows = build_parking_kaki_rows(
            [record()],
            today=date(2026, 12, 18),
        )

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["carpark_id"], "PK_SGCM_SMU_ADMIN")
        self.assertEqual(rows[0]["name"], "SMU Administration Building")
        self.assertEqual(rows[0]["weekdays_rate_1"], "$2.90/hr")
        self.assertEqual(rows[0]["weekdays_rate_2"], "$3.40/entry")
        self.assertEqual(rows[0]["saturday_rate"], "$2.90/hr")
        self.assertEqual(rows[0]["sunday_ph_rate"], "$2.90/hr")
        self.assertEqual(rows[0]["rate_source"], "operator_site")
        self.assertEqual(rows[0]["rate_as_of"], "2026-12-01")

    def test_suppresses_stale_rates_but_keeps_the_location(self):
        rows = build_parking_kaki_rows(
            [record(rate_as_of="2026-01-01")],
            today=date(2026, 12, 18),
            max_rate_age_days=60,
        )

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["name"], "SMU Administration Building")
        self.assertNotIn("weekdays_rate_1", rows[0])
        self.assertNotIn("weekdays_rate_2", rows[0])
        self.assertNotIn("saturday_rate", rows[0])
        self.assertNotIn("sunday_ph_rate", rows[0])
        self.assertNotIn("rate_source", rows[0])
        self.assertNotIn("rate_as_of", rows[0])

    def test_excludes_ev_outside_singapore_and_catalogue_duplicates(self):
        rows = build_parking_kaki_rows(
            [
                record(id="ev:SMU-CHARGER", source="ev", name="SMU EV Charger"),
                record(id="sgcm:OUTSIDE", lat=2.0, lng=103.8, name="Outside Singapore"),
                record(id="sgcm:DUPLICATE", lat=1.2967, lng=103.8521, name="Existing Site"),
                record(id="sgcm:KEEP", lat=1.31, lng=103.86, name="Keep Site"),
            ],
            existing_points=[(1.2967, 103.8521)],
            today=date(2026, 12, 18),
        )

        self.assertEqual([row["name"] for row in rows], ["Keep Site"])

    def test_ignores_cap_only_rate_rows_and_keeps_stable_ids(self):
        rows = build_parking_kaki_rows(
            [
                record(
                    id="mot:cap-only",
                    rates=[
                        {"label": "Daily", "rate": "$18 max"},
                        {"label": "Other times", "rate": "$3.00/hr"},
                    ],
                ),
                record(
                    id="mot:same-id",
                    name="Second Location",
                    lat=1.31,
                    lng=103.86,
                    rates=[],
                ),
            ],
            today=date(2026, 12, 18),
        )

        self.assertEqual([row["carpark_id"] for row in rows], ["PK_MOT_CAP_ONLY", "PK_MOT_SAME_ID"])
        self.assertEqual(rows[0]["weekdays_rate_1"], "$3.00/hr")
        self.assertNotIn("$18 max", rows[0]["weekdays_rate_1"])

    def test_excludes_known_closed_sites_after_their_published_closure_dates(self):
        rows = build_parking_kaki_rows(
            [
                record(id="sgcm:jcube", name="JCube"),
                record(
                    id="sgcm:stc",
                    name="Singapore Turf Club (STC)",
                    address="Turf Club Avenue, Singapore",
                ),
                record(id="sgcm:open", name="Open Site", lat=1.31, lng=103.86),
            ],
            today=date(2026, 12, 18),
        )

        self.assertEqual([row["name"] for row in rows], ["Open Site"])


if __name__ == "__main__":
    unittest.main()
