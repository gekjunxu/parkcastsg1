import unittest
from unittest.mock import Mock, patch

from src.data_pipeline.fetch_openstreetmap_carparks import _download_tile


class OpenStreetMapDownloadTests(unittest.TestCase):
    def test_download_tile_posts_area_bounded_query(self):
        response = Mock()
        response.json.return_value = {"elements": [{"type": "node", "id": 1}]}

        with patch("requests.post", return_value=response) as post:
            result = _download_tile((1.20, 103.70, 1.21, 103.71))

        response.raise_for_status.assert_called_once_with()
        self.assertEqual(result, [{"type": "node", "id": 1}])
        _, kwargs = post.call_args
        query = kwargs["data"]["data"]
        self.assertIn("area:3600536780", query)
        self.assertIn("(1.2,103.7,1.21,103.71)", query)


if __name__ == "__main__":
    unittest.main()
