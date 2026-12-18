from __future__ import annotations

import json
from datetime import date
from pathlib import Path
import tempfile
import unittest

from src.data_pipeline.fetch_capitaland_carparks import build_capitaland_rows, write_rows


FIXTURE_DIR = Path(__file__).parents[2] / "src" / "data_pipeline" / "fixtures" / "capitaland_carparks"


class CapitalandDatasetTests(unittest.TestCase):
    def _fixture(self, name: str) -> list[dict]:
        with (FIXTURE_DIR / name).open(encoding="utf-8") as handle:
            return json.load(handle)

    def test_join_keeps_operator_code_and_filters_uncovered_only(self):
        rows = build_capitaland_rows(
            self._fixture("sites.json"),
            self._fixture("locations.json"),
            existing_points=[(1.2997, 103.8541)],
            today=date(2026, 12, 18),
        )

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["carpark_id"], "PK_CL_NEW")
        self.assertEqual(rows[0]["external_id"], "cl:NEW")
        self.assertEqual(rows[0]["operator_site_code"], "NEW")
        self.assertEqual(rows[0]["total_lots"], 80)
        self.assertEqual(rows[0]["weekdays_rate_1"], "$2/hr")
        self.assertEqual(rows[0]["rate_source"], "Parking Kaki / operator")
        self.assertEqual(rows[0]["rate_as_of"], "2026-12-18")

    def test_writer_keeps_refreshable_schema_when_no_sites_are_uncovered(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "capitaland_carparks.csv"
            write_rows([], output)
            header = output.read_text(encoding="utf-8").splitlines()[0]

        self.assertIn("operator_site_code", header)
        self.assertIn("rate_as_of", header)


if __name__ == "__main__":
    unittest.main()
