from __future__ import annotations

import json
import unittest

import httpx

from app.carparks.sources.capitaland import (
    CAPITALAND_LIVE_CACHE_SECONDS,
    CapitalandSource,
)


LOOKUP = {
    "NEW": {
        "name": "New CapitaLand Site",
        "address": "1 Example Avenue Singapore",
        "operator_site_code": "NEW",
        "lat": 1.35,
        "lng": 103.90,
        "total_lots": 80,
        "is_sheltered": None,
        "night_parking": None,
        "free_parking": "NO",
        "short_term_parking": "WHOLE DAY",
        "car_park_type": "Commercial",
        "is_central": False,
        "is_peak": False,
        "weekdays_rate_1": "$2/hr",
        "rate_as_of": "2026-12-18",
        "rate_source": "operator",
    }
}


class CapitalandSourceTests(unittest.IsolatedAsyncioTestCase):
    async def test_public_justpark_availability_updates_static_record(self):
        requests = []

        async def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            if request.method == "GET":
                return httpx.Response(
                    200,
                    text='<input name="__RequestVerificationToken" type="hidden" value="token" />',
                )
            return httpx.Response(
                200,
                json={
                    "HasError": False,
                    "Result": json.dumps(
                        [{"SiteCode": "NEW", "LotBalance": "6", "LotTotal": "10"}]
                    ),
                },
            )

        source = CapitalandSource(
            LOOKUP,
            page_url="https://capitaland.test/page",
            post_url="https://capitaland.test/post",
            transport=httpx.MockTransport(handler),
        )

        result = (await source.list_nearby(1.35, 103.90, 100))[0]
        detail = await source.get_by_id("PK_CL_NEW", None, None)

        self.assertEqual(result.available_lots, 6)
        self.assertEqual(result.total_lots, 10)
        self.assertEqual(result.lot_types[0].lot_type, "C")
        self.assertEqual(result.lot_types[0].available_lots, 6)
        self.assertIsNotNone(result.availability_timestamp)
        self.assertEqual(detail.available_lots, 6)
        self.assertEqual(len(requests), 2)
        self.assertEqual(requests[1].headers["X-APIAction"], "SelectSiteNoAuth/OnSelectSite")
        self.assertEqual(requests[1].headers["x-ModID"], "FELotAvail")

    async def test_live_response_is_refreshed_after_short_cache_window(self):
        requests = []

        async def handler(request: httpx.Request) -> httpx.Response:
            requests.append(request)
            if request.method == "GET":
                return httpx.Response(
                    200,
                    text='<input name="__RequestVerificationToken" type="hidden" value="token" />',
                )
            return httpx.Response(
                200,
                json={
                    "Result": json.dumps(
                        [{"SiteCode": "NEW", "LotBalance": "4", "LotTotal": "10"}]
                    ),
                },
            )

        source = CapitalandSource(
            LOOKUP,
            page_url="https://capitaland.test/page",
            post_url="https://capitaland.test/post",
            transport=httpx.MockTransport(handler),
        )

        first = (await source.list_nearby(1.35, 103.90, 100))[0]
        source._live_fetched_at -= CAPITALAND_LIVE_CACHE_SECONDS
        second = (await source.list_nearby(1.35, 103.90, 100))[0]

        self.assertEqual(first.available_lots, 4)
        self.assertEqual(second.available_lots, 4)
        self.assertEqual(len(requests), 4)


if __name__ == "__main__":
    unittest.main()
