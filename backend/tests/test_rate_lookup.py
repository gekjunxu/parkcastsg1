import unittest
from datetime import date

from app.carparks.sources.lta import LtaSource
from app.data.lta_carpark_lookup import LTA_CARPARK_LOOKUP
from app.data.lta_rates_lookup import canonicalise_name, lookup_rate, rate_is_current
from app.data.supplemental_carpark_lookup import SUPPLEMENTAL_CARPARK_LOOKUP


class RateLookupTests(unittest.TestCase):
    def test_canonicalises_formatting_and_common_bukit_abbreviation(self):
        self.assertEqual(
            canonicalise_name("Bt Panjang Plaza"),
            canonicalise_name("Bukit Panjang Plaza"),
        )
        self.assertEqual(
            canonicalise_name("Orchard Gateway"),
            canonicalise_name("orchardgateway"),
        )
        self.assertEqual(
            canonicalise_name("Kampong Kapor Road Off Street"),
            canonicalise_name("Kampong Kapor Road Off-Street"),
        )

    def test_matches_known_formatting_variants(self):
        self.assertIsNotNone(lookup_rate("Orchard Gateway"))
        self.assertIsNotNone(lookup_rate("Bt Panjang Plaza"))
        self.assertIsNotNone(lookup_rate("The Atrium@Orchard"))
        self.assertIsNotNone(lookup_rate("Hilton Orchard"))
        self.assertIsNotNone(lookup_rate("Centrepoint"))
        self.assertIsNotNone(lookup_rate("Esplanade"))
        self.assertIsNotNone(lookup_rate("Millenia Singapore"))

    def test_lta_rate_coverage_does_not_regress(self):
        matched = sum(
            lookup_rate(info["development"]) is not None
            for info in LTA_CARPARK_LOOKUP.values()
        )
        self.assertGreaterEqual(matched, 41)

    def test_downtown_east_uses_the_published_2026_rates(self):
        rates = lookup_rate("Downtown East")

        self.assertIsNotNone(rates)
        assert rates is not None
        self.assertIn("$0.028/min", rates["weekdays_rate_1"])
        self.assertIn("$2.45 per entry", rates["weekdays_rate_2"])
        self.assertIn("$0.030 per min", rates["saturday_rate"])
        self.assertIn("$3.40 per entry", rates["weekdays_rate_2"])
        self.assertIn("Max/day:$16", rates["weekdays_rate_2"])
        self.assertIn("Max/day: $20", rates["saturday_rate"])

    def test_harbourfront_uses_current_lta_rates(self):
        rates = lookup_rate("Harbourfront Centre")

        self.assertIsNotNone(rates)
        assert rates is not None
        self.assertIn("$1.60 for 1st hr", rates["weekdays_rate_1"])
        self.assertIn("$3.20 per entry", rates["weekdays_rate_2"])
        self.assertIn("$1.80 for 1st hr", rates["saturday_rate"])
        self.assertIn("$3.50 per entry", rates["saturday_rate"])

    def test_singapore_flyer_carpark_alias_uses_current_lta_rates(self):
        rates = lookup_rate("Singapore Flyer Car Park")

        self.assertIsNotNone(rates)
        assert rates is not None
        self.assertIn("$2.50 per hour", rates["weekdays_rate_1"])
        self.assertTrue(rates["rate_source_url"].endswith("parking_rates.8.html"))

    def test_ikea_alexandra_uses_current_published_parking_rate(self):
        rates = lookup_rate("IKEA (Alexandra)")

        self.assertIsNotNone(rates)
        assert rates is not None
        self.assertIn("$0.06 per min", rates["weekdays_rate_1"])
        self.assertIn("3 hours free", rates["weekdays_rate_1"])

    def test_ikea_tampines_rate_matches_current_published_parking(self):
        rates = lookup_rate("IKEA (Tampines)")

        self.assertIsNotNone(rates)
        assert rates is not None
        self.assertIn("free", rates["weekdays_rate_1"].lower())

    def test_pasir_ris_mall_uses_published_tariff_and_location(self):
        rates = lookup_rate("Pasir Ris Mall")
        location = SUPPLEMENTAL_CARPARK_LOOKUP["pasir ris mall"]

        self.assertIsNotNone(rates)
        assert rates is not None
        self.assertIn("$1.36", rates["weekdays_rate_1"])
        self.assertIn("$1.52", rates["saturday_rate"])
        self.assertEqual(
            rates["rate_source_url"],
            "https://pasirrismall.com.sg/explore-pasir-ris-mall/getting-here/",
        )
        self.assertAlmostEqual(location["lat"], 1.373824377794677)
        self.assertAlmostEqual(location["lng"], 103.9487488736156)

    def test_official_operator_pages_supply_current_lta_mall_rates(self):
        funan = lookup_rate("Funan Mall")
        vivocity = lookup_rate("VivoCity P2")
        paragon = lookup_rate("Paragon")
        raffles = lookup_rate("Raffles City")
        clarke_quay = lookup_rate("CQ @ Clarke Quay")
        cineleisure = lookup_rate("Cineleisure")
        resorts_world = lookup_rate("Resorts World")

        self.assertIsNotNone(funan)
        self.assertIsNotNone(vivocity)
        self.assertIsNotNone(paragon)
        self.assertIsNotNone(raffles)
        self.assertIsNotNone(clarke_quay)
        self.assertIsNotNone(cineleisure)
        self.assertIsNotNone(resorts_world)
        assert (
            funan is not None
            and vivocity is not None
            and paragon is not None
            and raffles is not None
            and clarke_quay is not None
            and cineleisure is not None
            and resorts_world is not None
        )
        self.assertEqual(funan["rate_source"], "Funan official concierge page")
        self.assertIn("$2.20", vivocity["saturday_rate"])
        self.assertIn("+$2.10", paragon["weekdays_rate_1"])
        self.assertEqual(raffles["rate_source"], "Raffles City official concierge page")
        self.assertIn("$1.60", clarke_quay["weekdays_rate_1"])
        self.assertIn("$0.04", cineleisure["weekdays_rate_2"])
        self.assertIn("$13.10/day", resorts_world["weekdays_rate_1"])

    def test_rate_freshness_fails_closed(self):
        current = {
            "rate_source": "test",
            "rate_source_url": "https://example.test/rates",
            "rate_as_of": "2026-12-18",
        }
        self.assertTrue(rate_is_current(current, date(2026, 12, 18)))
        self.assertFalse(rate_is_current({**current, "rate_as_of": "2026-10-01"}, date(2026, 12, 18)))
        self.assertFalse(
            rate_is_current(
                {**current, "rate_valid_until": "2026-12-17"},
                date(2026, 12, 18),
            )
        )


class StaticLtaFallbackTests(unittest.IsolatedAsyncioTestCase):
    async def test_static_lta_locations_are_returned_without_api_key(self):
        source = LtaSource(LTA_CARPARK_LOOKUP, lookup_rate, "")
        results = await source.list_nearby(1.352524, 103.9447, 100)

        tampines_mall = next(
            (carpark for carpark in results if carpark.id == "LTA_63"),
            None,
        )
        self.assertIsNotNone(tampines_mall)
        assert tampines_mall is not None
        self.assertEqual(tampines_mall.name, "Tampines Mall")
        self.assertEqual(tampines_mall.crowd_level, "unknown")
        self.assertIsNotNone(tampines_mall.weekdays_rate_1)
        self.assertTrue(tampines_mall.rate_source_url.startswith("https://onemotoring.lta.gov.sg/"))

    async def test_harbourfront_detail_is_available_without_lta_api_key(self):
        source = LtaSource(LTA_CARPARK_LOOKUP, lookup_rate, "")
        harbourfront = await source.get_by_id("LTA_19", None, None)

        self.assertEqual(harbourfront.name, "Harbourfront Centre")
        self.assertEqual(harbourfront.crowd_level, "unknown")
        self.assertIsNone(harbourfront.availability_timestamp)
        self.assertIn("$1.60 for 1st hr", harbourfront.weekdays_rate_1)
        self.assertTrue(harbourfront.rate_source_url.startswith("https://onemotoring.lta.gov.sg/"))


class SupplementalLocationTests(unittest.TestCase):
    def test_ikea_alexandra_is_not_geocoded_to_ikea_tampines(self):
        alexandra = SUPPLEMENTAL_CARPARK_LOOKUP["ikea (alexandra)"]
        tampines = SUPPLEMENTAL_CARPARK_LOOKUP["ikea (tampines)"]

        self.assertAlmostEqual(alexandra["lat"], 1.288183, places=4)
        self.assertAlmostEqual(alexandra["lng"], 103.805664, places=4)
        self.assertGreater(abs(alexandra["lat"] - tampines["lat"]), 0.05)


if __name__ == "__main__":
    unittest.main()
