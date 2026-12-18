import unittest

from fastapi.testclient import TestClient

from app.data.jtc_carpark_lookup import JTC_CARPARK_LOOKUP
from app.data.nparks_carpark_lookup import NPARKS_CARPARK_LOOKUP
from app.data.nus_carpark_lookup import NUS_CARPARK_LOOKUP
from app.data.openstreetmap_carpark_lookup import OPENSTREETMAP_CARPARK_LOOKUP
from app.data.parking_kaki_carpark_lookup import PARKING_KAKI_CARPARK_LOOKUP
from app.data.smu_carpark_lookup import SMU_CARPARK_LOOKUP
from app.data.suss_carpark_lookup import SUSS_CARPARK_LOOKUP
from app.data.sim_carpark_lookup import SIM_CARPARK_LOOKUP
from app.data.supplemental_carpark_lookup import SUPPLEMENTAL_CARPARK_LOOKUP
from app.data.ura_carpark_lookup import URA_CARPARK_LOOKUP
from app.main import app


class CarparkEndToEndTests(unittest.TestCase):
    def test_ura_detail_uses_the_real_app_route_and_source(self):
        code, info = next(iter(URA_CARPARK_LOOKUP.items()))

        with TestClient(app) as client:
            response = client.get(f"/api/v1/carparks/URA_{code}")

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["id"], f"URA_{code}")
        self.assertEqual(body["source"], "ura")
        self.assertEqual(body["total_lots"], info["total_lots"])
        self.assertEqual(body["crowd_level"], "unknown")
        self.assertEqual(body["rate_schedules"], [])
        self.assertIsNone(body["availability_timestamp"])

    def test_unknown_ura_detail_returns_not_found(self):
        with TestClient(app) as client:
            response = client.get("/api/v1/carparks/URA_DOES_NOT_EXIST")

        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.json()["detail"], "URA carpark 'URA_DOES_NOT_EXIST' not found")

    def test_official_mall_rate_overlays_are_available_from_static_api(self):
        expected = {
            "PK_LL_PLQ": ("Paya Lebar Quarter official getting-here page", "$2.34"),
            "PK_GP_CHIJK8YTCI8V2JERKDFLTBRI27Y": (
                "Waterway Point official visit page",
                "$1.50",
            ),
            "PK_SGCM_712": ("NEX official parking page", "$1.50"),
            "PK_SGCM_925": ("Hillion Mall official parking information page", "$1.48"),
            "PK_SGCM_851": ("The Seletar Mall official getting-here page", "$1.50"),
            "PK_SGCM_1184": ("The Woodleigh Mall official visit page", "$1.55"),
            "PK_SGCM_852": ("KINEX official getting-here page", "$1.80"),
            "PK_SGCM_259": ("SingPost Centre official amenities page", "$1.90"),
            "PK_SGCM_302": ("Thomson Plaza official amenities page", "$1.40"),
            "PK_SGCM_728": ("The Clementi Mall official visit page", "$1.70"),
            "PK_SGCM_1186": ("321 Clementi official location page", "$1.50"),
            "PK_SGCM_984": ("Wisteria Mall official getting-here page", "$1.40"),
            "PK_YT_KLUBT31FZWI": ("Rochester Mall official getting-here page", "$1.70"),
            "PK_SGCM_815": ("YewTee Point official getting-here page", "$1.53"),
            "PK_SGCM_855": ("Alexandra Retail Centre official getting-to-ARC page", "$2.50"),
        }

        with TestClient(app) as client:
            responses = {
                carpark_id: client.get(f"/api/v1/carparks/{carpark_id}")
                for carpark_id in expected
            }

        for carpark_id, (source, amount) in expected.items():
            self.assertEqual(responses[carpark_id].status_code, 200, carpark_id)
            body = responses[carpark_id].json()
            self.assertEqual(body["source"], "parkingkaki")
            self.assertEqual(body["rate_source"], source)
            self.assertIn(amount, body["weekdays_rate_1"])
            self.assertTrue(body["rate_source_url"].startswith("https://"))

    def test_pasir_ris_mall_supplemental_detail_is_available_with_published_rate(self):
        self.assertIn("pasir ris mall", SUPPLEMENTAL_CARPARK_LOOKUP)

        with TestClient(app) as client:
            response = client.get("/api/v1/carparks/SUPP_PASIR_RIS_MALL")

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertEqual(body["id"], "SUPP_PASIR_RIS_MALL")
        self.assertEqual(body["name"], "Pasir Ris Mall")
        self.assertEqual(body["source"], "supplemental")
        self.assertAlmostEqual(body["lat"], 1.373824377794677)
        self.assertAlmostEqual(body["lng"], 103.9487488736156)
        self.assertIn("$1.36", body["weekdays_rate_1"])
        self.assertEqual(
            body["rate_source_url"],
            "https://pasirrismall.com.sg/explore-pasir-ris-mall/getting-here/",
        )

    def test_maintained_static_sources_are_available_without_live_credentials(self):
        jtc_id = next(iter(JTC_CARPARK_LOOKUP))
        nparks_id = next(iter(NPARKS_CARPARK_LOOKUP))
        smu_id = next(iter(SMU_CARPARK_LOOKUP))
        nus_id = next(iter(NUS_CARPARK_LOOKUP))
        parking_kaki_id = next(iter(PARKING_KAKI_CARPARK_LOOKUP))
        osm_id = next(iter(OPENSTREETMAP_CARPARK_LOOKUP))
        suss_id = next(iter(SUSS_CARPARK_LOOKUP))
        sim_id = next(iter(SIM_CARPARK_LOOKUP))

        with TestClient(app) as client:
            jtc_response = client.get(f"/api/v1/carparks/JTC_{jtc_id}")
            pdd_response = client.get("/api/v1/carparks/JTC_PDD")
            nparks_response = client.get(f"/api/v1/carparks/NPARKS_{nparks_id}")
            smu_response = client.get(f"/api/v1/carparks/SMU_{smu_id}")
            nus_response = client.get(f"/api/v1/carparks/NUS_{nus_id}")
            parking_kaki_response = client.get(f"/api/v1/carparks/PK_{parking_kaki_id}")
            mandai_response = client.get("/api/v1/carparks/PK_SGCM_1235")
            sports_hub_response = client.get("/api/v1/carparks/PK_SGCM_673")
            sports_hub_c_response = client.get("/api/v1/carparks/PK_GP_CHIJ8YLWRKKY2JERJJRKJZWH7NQ")
            lta_enriched_response = client.get("/api/v1/carparks/PK_SGCM_688")
            funan_response = client.get("/api/v1/carparks/LTA_66")
            vivocity_response = client.get("/api/v1/carparks/LTA_16")
            paragon_response = client.get("/api/v1/carparks/LTA_55")
            raffles_city_response = client.get("/api/v1/carparks/LTA_3")
            clarke_quay_response = client.get("/api/v1/carparks/LTA_59")
            cineleisure_response = client.get("/api/v1/carparks/LTA_11")
            resorts_world_response = client.get("/api/v1/carparks/LTA_26")
            osm_response = client.get(f"/api/v1/carparks/OSM_{osm_id}")
            expo_response = client.get("/api/v1/carparks/OSM_WAY_171494334")
            flyer_response = client.get("/api/v1/carparks/OSM_WAY_172474137")
            suss_response = client.get(f"/api/v1/carparks/SUSS_{suss_id}")
            sim_response = client.get(f"/api/v1/carparks/SIM_{sim_id}")

        self.assertEqual(jtc_response.status_code, 200)
        self.assertEqual(pdd_response.status_code, 200)
        self.assertEqual(nparks_response.status_code, 200)
        self.assertEqual(smu_response.status_code, 200)
        self.assertEqual(nus_response.status_code, 200)
        self.assertEqual(parking_kaki_response.status_code, 200)
        self.assertEqual(mandai_response.status_code, 200)
        self.assertEqual(sports_hub_response.status_code, 200)
        self.assertEqual(sports_hub_c_response.status_code, 200)
        self.assertEqual(lta_enriched_response.status_code, 200)
        self.assertEqual(funan_response.status_code, 200)
        self.assertEqual(vivocity_response.status_code, 200)
        self.assertEqual(paragon_response.status_code, 200)
        self.assertEqual(raffles_city_response.status_code, 200)
        self.assertEqual(clarke_quay_response.status_code, 200)
        self.assertEqual(cineleisure_response.status_code, 200)
        self.assertEqual(resorts_world_response.status_code, 200)
        self.assertEqual(osm_response.status_code, 200)
        self.assertEqual(expo_response.status_code, 200)
        self.assertEqual(flyer_response.status_code, 200)
        self.assertEqual(suss_response.status_code, 200)
        self.assertEqual(sim_response.status_code, 200)
        self.assertEqual(jtc_response.json()["source"], "jtc")
        self.assertEqual(pdd_response.json()["source"], "jtc")
        self.assertEqual(
            pdd_response.json()["rate_source"],
            "Punggol Digital District official getting-here page",
        )
        self.assertEqual(nparks_response.json()["source"], "nparks")
        self.assertEqual(smu_response.json()["source"], "smu")
        self.assertEqual(nus_response.json()["source"], "nus")
        self.assertEqual(parking_kaki_response.json()["source"], "parkingkaki")
        self.assertEqual(mandai_response.json()["source"], "parkingkaki")
        self.assertEqual(
            mandai_response.json()["rate_source"],
            "Mandai Wildlife Reserve official getting-around page",
        )
        self.assertIn("$3 first hour", mandai_response.json()["weekdays_rate_1"])
        self.assertEqual(
            sports_hub_response.json()["rate_source"],
            "The Kallang official getting-here guide",
        )
        self.assertIn("$0.65 per 30 minutes", sports_hub_response.json()["weekdays_rate_1"])
        self.assertEqual(
            sports_hub_c_response.json()["rate_source"],
            "The Kallang official getting-here guide",
        )
        self.assertEqual(lta_enriched_response.json()["name"], "City Square Mall")
        self.assertEqual(
            lta_enriched_response.json()["rate_source"],
            "LTA OneMotoring parking rates",
        )
        self.assertIn("$2.18", lta_enriched_response.json()["weekdays_rate_1"])
        self.assertEqual(funan_response.json()["rate_source"], "Funan official concierge page")
        self.assertIn("$2.40", funan_response.json()["weekdays_rate_1"])
        self.assertEqual(vivocity_response.json()["rate_source"], "VivoCity official about-us page")
        self.assertIn("$1.60", vivocity_response.json()["weekdays_rate_1"])
        self.assertEqual(paragon_response.json()["rate_source"], "Paragon official getting-here page")
        self.assertIn("$3.00", paragon_response.json()["weekdays_rate_1"])
        self.assertEqual(
            raffles_city_response.json()["rate_source"],
            "Raffles City official concierge page",
        )
        self.assertIn("$2.60", raffles_city_response.json()["weekdays_rate_1"])
        self.assertEqual(
            clarke_quay_response.json()["rate_source"],
            "CQ @ Clarke Quay official concierge page",
        )
        self.assertIn("$3.00", clarke_quay_response.json()["sunday_ph_rate"])
        self.assertEqual(
            cineleisure_response.json()["rate_source"],
            "Cineleisure official parking page",
        )
        self.assertIn("$0.04", cineleisure_response.json()["weekdays_rate_2"])
        self.assertEqual(
            resorts_world_response.json()["rate_source"],
            "Resorts World Sentosa official getting-here page",
        )
        self.assertIn("$13.10/day", resorts_world_response.json()["weekdays_rate_1"])
        self.assertEqual(osm_response.json()["source"], "osm")
        self.assertEqual(expo_response.json()["source"], "osm")
        self.assertEqual(
            expo_response.json()["rate_source"],
            "LTA OneMotoring parking rates",
        )
        self.assertIn("$1.80", expo_response.json()["weekdays_rate_1"])
        self.assertEqual(flyer_response.json()["source"], "osm")
        self.assertEqual(
            flyer_response.json()["rate_source"],
            "LTA OneMotoring parking rates",
        )
        self.assertIn("$2.50", flyer_response.json()["weekdays_rate_1"])
        self.assertEqual(suss_response.json()["source"], "suss")
        self.assertEqual(sim_response.json()["source"], "sim")
        self.assertEqual(jtc_response.json()["crowd_level"], "unknown")
        self.assertEqual(nparks_response.json()["crowd_level"], "unknown")
        self.assertEqual(smu_response.json()["rate_source"], "SMU official visitor page")
        self.assertEqual(nus_response.json()["rate_source"], "NUS official campus map")
        self.assertIsNone(jtc_response.json()["availability_timestamp"])
        self.assertIsNone(nparks_response.json()["availability_timestamp"])
        self.assertIsNone(smu_response.json()["availability_timestamp"])
        self.assertIsNone(parking_kaki_response.json()["availability_timestamp"])
        self.assertIsNone(osm_response.json()["availability_timestamp"])
        self.assertEqual(suss_response.json()["rate_source"], "SUSS official student-resources page")
        self.assertEqual(sim_response.json()["rate_source"], "SIM official contact page")
        self.assertIsNone(suss_response.json()["availability_timestamp"])
        self.assertIsNone(sim_response.json()["availability_timestamp"])


if __name__ == "__main__":
    unittest.main()
