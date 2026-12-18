from __future__ import annotations

from datetime import date
import unittest

from src.data_pipeline.audit_rate_provenance import audit_rows


class RateProvenanceAuditTests(unittest.TestCase):
    AS_OF = date(2026, 12, 18)

    def test_accepts_a_current_rate_with_direct_provenance(self):
        audit = audit_rows(
            [
                {
                    "weekdays_rate_1": "$1/hour",
                    "rate_source": "Official page",
                    "rate_source_url": "https://example.test/rates",
                    "rate_as_of": "2026-12-18",
                    "rate_valid_until": "",
                }
            ],
            filename="fixture.csv",
            as_of=self.AS_OF,
        )

        self.assertEqual(audit.rate_rows, 1)
        self.assertEqual(audit.issues, ())

    def test_reports_missing_provenance_stale_and_expired_rows(self):
        audit = audit_rows(
            [
                {
                    "weekdays_rate_1": "$1/hour",
                    "rate_source": "",
                    "rate_source_url": "",
                    "rate_as_of": "",
                },
                {
                    "weekdays_rate_1": "$2/hour",
                    "rate_source": "Official page",
                    "rate_source_url": "https://example.test/rates",
                    "rate_as_of": "2026-01-01",
                    "rate_valid_until": "2026-12-17",
                },
            ],
            filename="fixture.csv",
            as_of=self.AS_OF,
        )

        self.assertEqual(audit.rate_rows, 2)
        self.assertEqual(audit.missing_provenance, 1)
        self.assertEqual(audit.stale_rows, 1)
        self.assertEqual(audit.expired_rows, 1)
        self.assertEqual(len(audit.issues), 3)


if __name__ == "__main__":
    unittest.main()
