import json
import unittest
from unittest.mock import patch

import requests

from src.data_pipeline.fetch_nparks_carparks import _download_geojson


def response(status: int, payload: dict, headers: dict[str, str] | None = None) -> requests.Response:
    result = requests.Response()
    result.status_code = status
    result._content = json.dumps(payload).encode("utf-8")
    result.headers.update(headers or {})
    return result


class NparksDownloadTests(unittest.TestCase):
    def test_download_retries_data_portal_rate_limit(self):
        with (
            patch(
                "requests.get",
                side_effect=[
                    response(429, {}, {"Retry-After": "1"}),
                    response(200, {"data": {"url": "https://example.test/parks.geojson"}}),
                    response(200, {"type": "FeatureCollection", "features": []}),
                ],
            ) as get,
            patch("src.data_pipeline.fetch_nparks_carparks.time.sleep") as sleep,
        ):
            result = _download_geojson("example")

        self.assertEqual(result["features"], [])
        self.assertEqual(get.call_count, 3)
        sleep.assert_called_once_with(1)


if __name__ == "__main__":
    unittest.main()
