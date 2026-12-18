import unittest

from fastapi.testclient import TestClient

from app.data.jtc_carpark_lookup import JTC_CARPARK_LOOKUP
from app.data.nparks_carpark_lookup import NPARKS_CARPARK_LOOKUP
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

    def test_maintained_static_sources_are_available_without_live_credentials(self):
        jtc_id = next(iter(JTC_CARPARK_LOOKUP))
        nparks_id = next(iter(NPARKS_CARPARK_LOOKUP))

        with TestClient(app) as client:
            jtc_response = client.get(f"/api/v1/carparks/JTC_{jtc_id}")
            nparks_response = client.get(f"/api/v1/carparks/NPARKS_{nparks_id}")

        self.assertEqual(jtc_response.status_code, 200)
        self.assertEqual(nparks_response.status_code, 200)
        self.assertEqual(jtc_response.json()["source"], "jtc")
        self.assertEqual(nparks_response.json()["source"], "nparks")
        self.assertEqual(jtc_response.json()["crowd_level"], "unknown")
        self.assertEqual(nparks_response.json()["crowd_level"], "unknown")
        self.assertIsNone(jtc_response.json()["availability_timestamp"])
        self.assertIsNone(nparks_response.json()["availability_timestamp"])


if __name__ == "__main__":
    unittest.main()
