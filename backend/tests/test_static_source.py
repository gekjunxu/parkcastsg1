from __future__ import annotations

import unittest
from datetime import date
from unittest.mock import AsyncMock, patch

from app.carparks.errors import CarparkNotFoundError
from app.carparks.service import build_default_service
from app.carparks.sources.static import StaticCarparkSource
from app.data.ite_carpark_lookup import ITE_CARPARK_LOOKUP
from app.data.capitaland_carpark_lookup import CAPITALAND_CARPARK_LOOKUP
from app.data.nparks_carpark_lookup import NPARKS_CARPARK_LOOKUP
from app.data.suss_carpark_lookup import SUSS_CARPARK_LOOKUP
from app.data.sim_carpark_lookup import SIM_CARPARK_LOOKUP


LOOKUP = {
    "A1000": {
        "name": "JTC Example Carpark",
        "address": "1 Example Road",
        "lat": 1.30,
        "lng": 103.80,
        "total_lots": 0,
        "is_sheltered": False,
        "night_parking": True,
        "free_parking": "SUN & PH FR 7AM-10.30PM",
        "short_term_parking": "WHOLE DAY",
        "car_park_type": "SURFACE CAR PARK",
        "rate_source": "test operator",
        "rate_source_url": "https://example.test/rates",
        "rate_as_of": "2026-12-01",
        "rate_valid_until": "2026-12-31",
        "weekdays_rate_1": "$2.00/hr",
        "is_central": True,
    }
}


class StaticCarparkSourceTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.source = StaticCarparkSource("jtc", "JTC_", LOOKUP)

    async def test_nearby_and_detail_keep_static_metadata_without_fake_availability(self):
        nearby = await self.source.list_nearby(1.30, 103.80, 100)
        detail = await self.source.get_by_id("jtc_a1000", None, None)

        self.assertEqual([item.id for item in nearby], ["JTC_A1000"])
        self.assertEqual(detail.name, "JTC Example Carpark")
        self.assertEqual(detail.address, "1 Example Road")
        self.assertEqual(detail.source, "jtc")
        self.assertEqual(detail.total_lots, 0)
        self.assertEqual(detail.available_lots, 0)
        self.assertEqual(detail.crowd_level, "unknown")
        self.assertEqual(detail.lot_types, [])
        self.assertIsNone(detail.availability_timestamp)
        self.assertEqual(detail.night_parking, True)
        self.assertEqual(detail.free_parking, "SUN & PH FR 7AM-10.30PM")
        self.assertEqual(detail.weekdays_rate_1, "$2.00/hr")
        self.assertEqual(detail.rate_source, "test operator")
        self.assertEqual(detail.rate_source_url, "https://example.test/rates")
        self.assertEqual(detail.rate_as_of, "2026-12-01")
        self.assertEqual(detail.rate_valid_until, "2026-12-31")
        self.assertTrue(detail.is_central)

    async def test_expired_static_rates_are_hidden_without_removing_the_location(self):
        source = StaticCarparkSource(
            "parkingkaki",
            "PK_",
            {
                "STALE": {
                    **LOOKUP["A1000"],
                    "rate_as_of": "2000-01-01",
                    "rate_valid_until": "2000-01-31",
                }
            },
        )

        detail = await source.get_by_id("PK_STALE", None, None)

        self.assertEqual(detail.name, "JTC Example Carpark")
        self.assertIsNone(detail.weekdays_rate_1)
        self.assertIsNone(detail.rate_source)
        self.assertIsNone(detail.rate_source_url)
        self.assertIsNone(detail.rate_as_of)
        self.assertIsNone(detail.rate_valid_until)

    async def test_optional_rate_provider_adds_current_rates_to_location_only_catalogues(self):
        source = StaticCarparkSource(
            "osm",
            "OSM_",
            {
                "EXPO": {
                    **LOOKUP["A1000"],
                    "name": "Singapore Expo",
                    "weekdays_rate_1": None,
                    "rate_source": None,
                    "rate_source_url": None,
                    "rate_as_of": None,
                    "rate_valid_until": None,
                }
            },
            lambda name: {
                "weekdays_rate_1": "Daily: $1.80 per hour",
                "rate_source": "Maintained rate table",
                "rate_source_url": "https://example.test/rates",
                "rate_as_of": date.today().isoformat(),
            }
            if name == "Singapore Expo"
            else None,
        )

        detail = await source.get_by_id("OSM_EXPO", None, None)

        self.assertEqual(detail.weekdays_rate_1, "Daily: $1.80 per hour")
        self.assertEqual(detail.rate_source, "Maintained rate table")
        self.assertEqual(detail.rate_source_url, "https://example.test/rates")

    async def test_optional_rate_provider_does_not_expose_stale_rates(self):
        source = StaticCarparkSource(
            "osm",
            "OSM_",
            {"EXPO": {**LOOKUP["A1000"], "name": "Singapore Expo", "weekdays_rate_1": None}},
            lambda name: {
                "weekdays_rate_1": "$1.80/hour",
                "rate_source": "Old source",
                "rate_source_url": "https://example.test/rates",
                "rate_as_of": "2000-01-01",
            },
        )

        detail = await source.get_by_id("OSM_EXPO", None, None)

        self.assertIsNone(detail.weekdays_rate_1)
        self.assertIsNone(detail.rate_source)

    async def test_unknown_id_uses_source_specific_not_found_error(self):
        with self.assertRaisesRegex(CarparkNotFoundError, "JTC carpark 'JTC_MISSING' not found"):
            await self.source.get_by_id("JTC_MISSING", None, None)

    async def test_nparks_catalogue_keys_are_raw_under_the_prefixed_route(self):
        raw_id = next(iter(NPARKS_CARPARK_LOOKUP))
        source = next(source for source in build_default_service().sources if source.source_name == "nparks")

        result = await source.get_by_id(f"NPARKS_{raw_id}", None, None)

        self.assertEqual(result.id, f"NPARKS_{raw_id}")
        self.assertEqual(result.source, "nparks")

    async def test_ite_catalogue_keys_are_raw_under_the_prefixed_route(self):
        raw_id = next(iter(ITE_CARPARK_LOOKUP))
        source = next(source for source in build_default_service().sources if source.source_name == "ite")

        result = await source.get_by_id(f"ITE_{raw_id}", None, None)

        self.assertEqual(result.id, f"ITE_{raw_id}")
        self.assertEqual(result.source, "ite")
        self.assertIn("ITE College", result.name)

    async def test_suss_catalogue_keys_are_raw_under_the_prefixed_route(self):
        raw_id = next(iter(SUSS_CARPARK_LOOKUP))
        source = next(source for source in build_default_service().sources if source.source_name == "suss")

        result = await source.get_by_id(f"SUSS_{raw_id}", None, None)

        self.assertEqual(result.id, f"SUSS_{raw_id}")
        self.assertEqual(result.source, "suss")
        self.assertEqual(result.name, "SUSS Clementi Campus")
        self.assertEqual(result.night_parking, False)

    async def test_sim_catalogue_keys_are_raw_under_the_prefixed_route(self):
        raw_id = next(iter(SIM_CARPARK_LOOKUP))
        source = next(source for source in build_default_service().sources if source.source_name == "sim")

        result = await source.get_by_id(f"SIM_{raw_id}", None, None)

        self.assertEqual(result.id, f"SIM_{raw_id}")
        self.assertEqual(result.source, "sim")
        self.assertIn("SIM", result.name)
        self.assertEqual(result.rate_source, "SIM official contact page")

    async def test_capitaland_catalogue_keys_are_raw_under_the_operator_route(self):
        if not CAPITALAND_CARPARK_LOOKUP:
            self.skipTest("no uncovered CapitaLand rows in the current snapshot")
        raw_id = next(iter(CAPITALAND_CARPARK_LOOKUP))
        source = next(source for source in build_default_service().sources if source.source_name == "capitaland")

        with patch.object(source, "_fetch_live", new=AsyncMock(return_value=(None, None))):
            result = await source.get_by_id(f"PK_CL_{raw_id}", None, None)

        self.assertEqual(result.id, f"PK_CL_{raw_id}")
        self.assertEqual(result.source, "capitaland")


if __name__ == "__main__":
    unittest.main()
