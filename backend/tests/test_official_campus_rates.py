from __future__ import annotations

from datetime import date
import csv
from pathlib import Path
import unittest

from src.data_pipeline.fetch_official_campus_rates import (
    apply_official_campus_rates,
    build_official_campus_rates,
    parse_changi_airport_page,
    parse_leisure_park_page,
    parse_marina_bay_sands_page,
    parse_mandai_page,
    parse_lasalle_page,
    parse_nafa_page,
    parse_nie_page,
    parse_nyp_page,
    parse_ntu_page,
    parse_rp_page,
    parse_sentosa_page,
    parse_sp_page,
    parse_sutd_page,
    parse_tp_page,
    _decode_response,
)


NTU_PAGE = """
<h1>Car Park Information</h1>
<p>Carparks in NTU are grouped into five zones.</p>
<table>
  <tr><th>Zone</th><th>Mon-Sat day</th><th>Mon-Sat night</th><th>Sun &amp; Public Holidays</th></tr>
  <tr><td><img alt="ZONE1"></td><td>$0.0408</td><td>$0.0204</td><td>Free</td><td>$91.68</td></tr>
  <tr><td><img alt="ZONE2A"></td><td>$0.025</td><td>$0.013</td><td>^</td><td>$66.22</td></tr>
  <tr><td><img alt="ZONE2B"></td><td>$0.020</td><td>$0.010 (cap at $5)</td><td>^</td><td>$40.74</td></tr>
</table>
<p>Zone 1: A, B, Nanyang Auditorium, SBS, RTP</p>
<p>Zone 2a: C, G, P, Q, S, H (old Hall 7), SPMS, ABS, Valley Block</p>
<p>Zone 2b: D, D (multi-storey), E, F, ADM</p>
<h2>NTU@one-north</h2>
<table>
  <tr><td>0600 - 1759H</td><td>$2.45/hr</td></tr>
  <tr><td>1800 - 2359H</td><td>$2.45/hr capped at $5.90</td></tr>
  <tr><td>0000-0559H</td><td>$5.90/entry</td></tr>
  <tr><td>Sun &amp; Public Holidays 0600 - 2359H</td><td>$2.45/hr</td></tr>
</table>
"""

SUTD_PAGE = """
<h1>Contact SUTD</h1>
<p>Parking Charges</p>
<p>Motor Vehicles | $ 0.02 per minute, excluding gst</p>
<p>There is a 10 minutes grace period for all vehicles.</p>
<p>Free 1-hour parking for motor vehicles only, during lunchtime, from 12pm to 2pm daily.</p>
"""

LASALLE_PAGE = """
<h1>McNally Campus</h1>
<p>1 McNally Street, Singapore 187940</p>
<p>The entrance to LASALLE's basement carpark is located along McNally Street.</p>
<p>Parking rates</p>
<p>Cars:</p>
<p>7:00am–5:00pm: $1.50 for first 1/2 hr, $0.05 per subsequent minute</p>
<p>5:00pm–11:00pm: $3 per entry</p>
<p>11:00pm–7:00am: $1.50 for first 1/2 hr, $0.05 per subsequent minute</p>
"""

NIE_PAGE = """
<h1>Car Parks</h1>
<p>There are 6 car parks on campus which are open to staff, students and visitors.</p>
<p>Parking is free only on Sundays and public holidays.</p>
<p>Parking Charges (w.e.f 1 January 2026)</p>
<table>
  <tr><th>Car park</th><th>Mon-Sat</th><th>Night</th></tr>
  <tr><td>Car Park 1</td><td>$0.0408 per min $2.448 per hr</td><td>$0.0204 per min $1.224 per hr</td></tr>
  <tr><td>Car Park 2 Car Park 3 NIE Carpark 4 Car Park 5 Car Park 7</td><td>$0.020 per min $1.20 per hr</td><td>$0.010 per min $0.60 per hr (Cap at $5)</td></tr>
</table>
"""

NAFA_PAGE = """
<h1>Campus Facilities</h1>
<p>Car Parking Rates</p>
<p>Monday to Sunday including Public Holidays</p>
<p>Time: 7am to 4.59pm Rate: S$0.042 per minute</p>
<p>Time: 5pm to 9.59pm Rate: S$0.04 per minute (Capped at S$4.80)</p>
<p>Time: 10pm to 6.59am (next day) Rate: S$2.40 per entry</p>
"""

NYP_PAGE = """
<h1>Visit Nanyang Polytechnic</h1>
<p>Visitors are recommended to park at Carpark 5.</p>
<h2>Carpark Charges</h2>
<p>Cars: $0.60 per half hour.</p>
<p>A grace period of 15 minutes is given.</p>
<p>Charges apply through Mondays to Saturdays.</p>
<p>On Sundays and public holidays, parking is free between 7 am and 10.30pm.</p>
<p>No overnight parking is allowed.</p>
"""

RP_PAGE = """
<h1>Getting to RP</h1>
<p>Parking information</p>
<p>Students and members of the public can park at Carpark P1, P3, or P4.</p>
<p>Parking rates:</p>
<p>Cars: $1.20 per hour, charged by per minute (no daily cap)</p>
<p>Day Session: 7:00am – 10:30pm | Night Session: 10:30pm – 7:00am</p>
"""

SENTOSA_PAGE = """
<h1>How to get to Sentosa</h1>
<p>Parking lots can be found at Beach Station, Imbiah, Tanjong Beach,
Palawan Beach, and Sentosa Cove Village Car Parks.</p>
<h2>Car Park Charges</h2>
<p>7am - 5pm: $2.20 per hour based on per-15 minute charging or part thereof.</p>
<p>5.01pm - 6.59am: $4.00 per entry.</p>
<p>Fees will be capped at $10.00 per day.</p>
"""

CHANGI_AIRPORT_PAGE = """
<h1>Changi Airport Parking</h1>
<h2>Normal Parking Rates</h2>
<table>
  <tr><th>Car Park</th><th>Charges</th></tr>
  <tr><td>Terminal 1 / Jewel Car Park</td><td>
    Short-term Parking (B2M and B2): First 90 mins S$0.65/15 mins block;
    Subsequent 30 mins or part thereof S$5/30 mins.
    General Parking (B3 to B5): S$0.65/15 mins block
  </td></tr>
</table>
"""

CHANGI_AIRPORT_CURRENT_PAGE = """
<h1>Changi Airport Parking</h1>
<h2>Normal Parking Rates</h2>
<p>Terminal 1 / Jewel Car Park</p>
<p>Short-term Parking (B2M and B2): First 90 mins S$0.65/15 mins block;
   Subsequent 30 mins or part thereof S$5/30 mins.
   General Parking (B3 to B5): S$0.65/15 mins block</p>
"""

TP_PAGE = """
<h1>Getting to TP</h1>
<h2>Parking Charges</h2>
<table>
  <tr><td>Motor Vehicles</td><td>$0.02/min</td></tr>
</table>
<p>All motorists can park on any available surface parking lots on a first-come-first-served basis.</p>
"""

SP_PAGE = """
<h1>Singapore Polytechnic</h1>
<h2>How to get there and parking facilities</h2>
<p>As parking facilities in the SP campus are limited and chargeable.</p>
<p>Note: Parking is chargeable at S$1.20 per hour (per minute charging).</p>
"""

LEISURE_PARK_PAGE = """
<h1>About Leisure Park Kallang</h1>
<h2>Car Park Rates</h2>
<p>Mon to Fri (7am to 1800): S$0.80 / 30 minutes</p>
<p>Mon to Fri (1800 to 0200am - Next Day): S$0.90 / 30 minutes</p>
<p>Sat/Sun and Eve of PHs and PHs: S$0.90 / 30 minutes</p>
<p>Overnight Charge: $30.00</p>
<p>Grace Period: 10 minutes</p>
"""

MARINA_BAY_SANDS_PAGE = """
<h1>Parking at Marina Bay Sands</h1>
<h2>Parking Rates at Marina Bay Sands</h2>
<h3>Self-Parking Rates</h3>
<table>
  <tr><td>Hourly rate</td><td>S$14.00 for first hour and S$1.50 for every subsequent half an hour</td></tr>
  <tr><td>Max charge</td><td>S$32.00 per 24 hours</td></tr>
</table>
"""

MANDAI_PAGE = """
<h1>Getting Around Mandai Wildlife Reserve</h1>
<h2>Mandai Wildlife WEST Carpark</h2>
<p>For guest visiting Bird Paradise and Rainforest Wild Adventure WEST.</p>
<h2>Mandai Wildlife EAST Carpark</h2>
<p>For guest visiting Singapore Zoo, River Wonders and Night Safari.</p>
<h2>View parking rates at WEST and EAST Carpark</h2>
<p>Parking Rates for Cars &amp; Goods/Service Vehicles</p>
<ul>
  <li>S$3 for first hour (inclusive of 20-minute grace period)</li>
  <li>S$2/hour for every additional hour or part thereof</li>
  <li>S$10/entry for maximum parking charge</li>
</ul>
<h2>View parking rates at Mandai Rainforest Resort</h2>
<p>S$5 for first hour and S$2.50/hour thereafter.</p>
"""


class OfficialCampusRateTests(unittest.TestCase):
    AS_OF = date(2026, 12, 18)

    def test_bundled_catalogue_contains_only_reviewed_campus_rate_targets(self):
        data_path = Path(__file__).parents[1] / "app" / "data" / "parking_kaki_carparks.csv"
        with data_path.open(encoding="utf-8", newline="") as handle:
            rows = {row["external_id"]: row for row in csv.DictReader(handle)}

        expected = {
            "gp:6",
            "gp:8",
            "gp:9",
            "gp:10",
            "gp:408",
            "gp:51",
            "gp:11",
            "gp:12",
            "gp:13",
            "sgcm:723",
            "sgcm:1232",
            "sgcm:1006",
            "sgcm:646",
            "gp:43",
            "gp:44",
            "gp:45",
            "gp:47",
            "mot:nanyang-academy-of-fine-arts-nafa",
            "gp:279",
            "sgcm:642",
            "sgcm:556",
            "sgcm:558",
            "sgcm:560",
            "sgcm:682",
            "yt:ZB5FKfbm-RQ",
            "sgcm:436",
            "sgcm:922",
            "sgcm:528",
            "sgcm:704",
            "sgcm:1235",
            "sgcm:422",
            "gp:ChIJifceZ2o92jERFludLtKdChc",
            "gp:ChIJ2XjOMQAb2jERR95I51eb1Sw",
            "gp:ChIJ9zuSNAAb2jERxYbERD1shyQ",
            "gp:ChIJDZQa5x8b2jERSPzwH_xaiO0",
            "gp:ChIJkzLxoR0b2jERaec64FEBG9g",
            "gp:ChIJl_qS5f0b2jER_74MuVKlP1w",
            "gp:ChIJN8RvEQAb2jERil0N60sRdi0",
            "gp:ChIJWRtSFrkb2jERFgB89b7l71A",
            "gp:ChIJW-HQQwAb2jERZ7ZMQvdI2sE",
        }
        self.assertTrue(expected <= rows.keys())
        self.assertTrue(all(rows[external_id]["rate_source"] for external_id in expected))
        self.assertTrue(all(rows[external_id]["rate_as_of"] == "2026-12-18" for external_id in expected))
        self.assertEqual(rows["gp:18"]["weekdays_rate_1"], "")
        self.assertEqual(
            rows["sgcm:528"]["rate_source_url"],
            "https://leisurepark.com.sg/about-us/",
        )
        self.assertEqual(
            rows["sgcm:704"]["rate_source_url"],
            "https://www.marinabaysands.com/company-information/parking-at-marina-bay-sands.html",
        )
        self.assertEqual(
            rows["sgcm:1235"]["rate_source_url"],
            "https://www.mandai.com/en/plan-your-visit/getting-to-and-around/getting-around-mandai-wildlife-reserve.html",
        )

    def test_ntu_parser_maps_public_zones_and_one_north(self):
        overrides = parse_ntu_page(NTU_PAGE, self.AS_OF)

        self.assertEqual(
            overrides["gp:6"]["weekdays_rate_1"],
            "Mon-Sat 0700-2229: $0.025 per minute",
        )
        self.assertIn("$0.013 per minute", overrides["gp:6"]["weekdays_rate_2"])
        self.assertIn("2230-2359", overrides["gp:6"]["weekdays_rate_2"])
        self.assertIn("capped at $5", overrides["gp:11"]["weekdays_rate_2"])
        self.assertEqual(
            overrides["gp:6"]["sunday_ph_rate"],
            "Not published for public (resident zone only)",
        )
        self.assertEqual(
            overrides["sgcm:1232"]["weekdays_rate_1"],
            "Mon-Sat 0600-1759: $2.45/hr",
        )
        self.assertIn("$5.90/entry", overrides["sgcm:1232"]["weekdays_rate_2"])
        self.assertIn("Sun/PH 0600-2359", overrides["sgcm:1232"]["sunday_ph_rate"])
        self.assertNotIn("gp:18", overrides)

    def test_sutd_parser_preserves_public_access_and_lunch_free_window(self):
        overrides = parse_sutd_page(SUTD_PAGE, self.AS_OF)

        self.assertEqual(
            overrides["sgcm:1006"]["weekdays_rate_1"],
            "Daily 0000-2359: $0.02 per minute; 1200-1400: Free parking",
        )
        self.assertEqual(overrides["sgcm:1006"]["saturday_rate"], overrides["sgcm:1006"]["weekdays_rate_1"])
        self.assertEqual(overrides["sgcm:1006"]["rate_as_of"], "2026-12-18")

    def test_lasalle_parser_keeps_three_time_bands(self):
        overrides = parse_lasalle_page(LASALLE_PAGE, self.AS_OF)
        schedule = overrides["sgcm:646"]["weekdays_rate_1"]

        self.assertIn("0700-1700: $1.50 first 30 mins, then $0.05 per minute", schedule)
        self.assertIn("1700-2300: $3 per entry", schedule)
        self.assertIn("2300-0700: $1.50 first 30 mins, then $0.05 per minute", schedule)
        self.assertEqual(overrides["sgcm:646"]["sunday_ph_rate"], schedule)

    def test_nie_parser_maps_public_rates_to_existing_carparks(self):
        overrides = parse_nie_page(NIE_PAGE, self.AS_OF)

        self.assertEqual(
            overrides["gp:43"]["weekdays_rate_1"],
            "Mon-Sat 0700-2229: $0.0408 per minute",
        )
        self.assertIn("Sat 2230-2359", overrides["gp:43"]["weekdays_rate_2"])
        self.assertIn("capped at $5", overrides["gp:44"]["weekdays_rate_2"])
        self.assertEqual(overrides["gp:47"]["sunday_ph_rate"], "0000-2359: Free parking")
        self.assertNotIn("gp:46", overrides)

    def test_nafa_parser_maps_daily_rate_bands(self):
        overrides = parse_nafa_page(NAFA_PAGE, self.AS_OF)
        schedule = overrides["mot:nanyang-academy-of-fine-arts-nafa"]["weekdays_rate_1"]

        self.assertIn("0700-1659: $0.042 per minute", schedule)
        self.assertIn("1700-2159: $0.04 per minute capped at $4.80", schedule)
        self.assertIn("2200-0659: $2.40 per entry", schedule)
        self.assertEqual(overrides["mot:nanyang-academy-of-fine-arts-nafa"]["sunday_ph_rate"], schedule)

    def test_nyp_parser_maps_weekday_and_sunday_rates(self):
        overrides = parse_nyp_page(NYP_PAGE, self.AS_OF)

        self.assertEqual(
            overrides["gp:279"]["weekdays_rate_1"],
            "Mon-Sat 0700-2230: $0.60 per 30 mins",
        )
        self.assertEqual(overrides["gp:279"]["sunday_ph_rate"], "0700-2230: Free parking")
        self.assertEqual(overrides["gp:279"]["rate_source"], "NYP official visit page")
        self.assertEqual(overrides["gp:279"]["rate_as_of"], "2026-12-18")

    def test_rp_parser_maps_public_rate_and_day_night_sessions(self):
        overrides = parse_rp_page(RP_PAGE, self.AS_OF)
        schedule = overrides["sgcm:642"]["weekdays_rate_1"]

        self.assertEqual(
            schedule,
            "Daily 0700-2230: $1.20 per hour; Daily 2230-0700: $1.20 per hour",
        )
        self.assertEqual(overrides["sgcm:642"]["saturday_rate"], schedule)
        self.assertEqual(overrides["sgcm:642"]["sunday_ph_rate"], schedule)
        self.assertEqual(overrides["sgcm:642"]["rate_source"], "Republic Polytechnic official getting-to-RP page")

    def test_sentosa_parser_maps_shared_public_carpark_tariff(self):
        overrides = parse_sentosa_page(SENTOSA_PAGE, self.AS_OF)
        schedule = overrides["sgcm:556"]["weekdays_rate_1"]

        self.assertEqual(schedule, "Daily 0700-1700: $2.20 per hour")
        self.assertEqual(
            overrides["sgcm:556"]["weekdays_rate_2"],
            "Daily 1700-0659: $4.00 per entry; Daily cap $10.00",
        )
        self.assertEqual(overrides["sgcm:682"]["sunday_ph_rate"], schedule + "\nDaily 1700-0659: $4.00 per entry; Daily cap $10.00")
        self.assertEqual(overrides["sgcm:560"]["rate_source"], "Sentosa official getting-to-Sentosa page")

    def test_changi_parser_preserves_general_and_short_term_t1_rates(self):
        overrides = parse_changi_airport_page(CHANGI_AIRPORT_PAGE, self.AS_OF)
        rate = overrides["yt:ZB5FKfbm-RQ"]["weekdays_rate_1"]

        self.assertEqual(
            rate,
            "General parking (B3-B5): $0.65 per 15 mins; "
            "Short-term parking (B2M, B2): first 90 mins $0.65 per 15 mins, "
            "then $5 per 30 mins",
        )
        self.assertEqual(overrides["yt:ZB5FKfbm-RQ"]["saturday_rate"], rate)
        self.assertEqual(overrides["yt:ZB5FKfbm-RQ"]["sunday_ph_rate"], rate)
        self.assertEqual(overrides["yt:ZB5FKfbm-RQ"]["rate_source"], "Changi Airport official parking page")
        self.assertEqual(
            overrides["sgcm:436"]["weekdays_rate_1"],
            "Terminal 2/3/4: $0.65 per 15 mins block",
        )
        self.assertEqual(
            overrides["sgcm:922"]["sunday_ph_rate"],
            "Terminal 2/3/4: $0.65 per 15 mins block",
        )

    def test_changi_parser_accepts_current_page_without_colons_after_rate_labels(self):
        overrides = parse_changi_airport_page(CHANGI_AIRPORT_CURRENT_PAGE, self.AS_OF)

        self.assertEqual(
            overrides["yt:ZB5FKfbm-RQ"]["weekdays_rate_1"],
            "General parking (B3-B5): $0.65 per 15 mins; "
            "Short-term parking (B2M, B2): first 90 mins $0.65 per 15 mins, "
            "then $5 per 30 mins",
        )

    def test_response_decoder_prefers_detected_encoding(self):
        class ResponseStub:
            content = "Day Session: 7:00am – 10:30pm".encode("utf-8")
            apparent_encoding = "utf-8"
            encoding = "iso-8859-1"

        self.assertIn("–", _decode_response(ResponseStub()))

    def test_tp_parser_maps_the_public_motor_vehicle_rate(self):
        overrides = parse_tp_page(TP_PAGE, self.AS_OF)

        self.assertEqual(
            overrides["gp:ChIJifceZ2o92jERFludLtKdChc"]["weekdays_rate_1"],
            "$0.02 per minute",
        )
        self.assertEqual(
            overrides["gp:ChIJifceZ2o92jERFludLtKdChc"]["sunday_ph_rate"],
            "Not published for Sundays/public holidays",
        )
        self.assertEqual(
            overrides["gp:ChIJifceZ2o92jERFludLtKdChc"]["rate_source"],
            "Temasek Polytechnic official getting-to-TP page",
        )

    def test_sp_parser_maps_existing_campus_rows_to_published_rate(self):
        overrides = parse_sp_page(SP_PAGE, self.AS_OF)

        self.assertEqual(len(overrides), 8)
        self.assertEqual(
            overrides["gp:ChIJ2XjOMQAb2jERR95I51eb1Sw"]["weekdays_rate_1"],
            "$1.20 per hour (per-minute charging)",
        )
        self.assertIsNone(overrides["gp:ChIJ2XjOMQAb2jERR95I51eb1Sw"]["saturday_rate"])
        self.assertEqual(
            overrides["gp:ChIJ2XjOMQAb2jERR95I51eb1Sw"]["rate_source"],
            "Singapore Polytechnic official graduation page",
        )

    def test_leisure_park_parser_maps_weekday_and_weekend_rates(self):
        overrides = parse_leisure_park_page(LEISURE_PARK_PAGE, self.AS_OF)

        self.assertEqual(
            overrides["sgcm:528"]["weekdays_rate_1"],
            "10-min grace; Mon-Fri 0700-1800: $0.80 per 30 minutes",
        )
        self.assertIn("Overnight charge: $30.00", overrides["sgcm:528"]["weekdays_rate_2"])
        self.assertEqual(
            overrides["sgcm:528"]["sunday_ph_rate"],
            "Sat/Sun/Eve of PH/PH: $0.90 per 30 minutes",
        )

    def test_marina_bay_sands_parser_maps_self_parking_rates(self):
        overrides = parse_marina_bay_sands_page(MARINA_BAY_SANDS_PAGE, self.AS_OF)
        schedule = overrides["sgcm:704"]["weekdays_rate_1"]

        self.assertEqual(
            schedule,
            "Daily 0000-2359: $14.00 for first hour; $1.50 per 30 minutes; max charge $32.00 per 24 hours",
        )
        self.assertEqual(overrides["sgcm:704"]["saturday_rate"], schedule)
        self.assertEqual(
            overrides["sgcm:704"]["rate_source"],
            "Marina Bay Sands official parking page",
        )

    def test_mandai_parser_maps_shared_west_east_tariff(self):
        overrides = parse_mandai_page(MANDAI_PAGE, self.AS_OF)
        schedule = overrides["sgcm:1235"]["weekdays_rate_1"]

        self.assertEqual(
            schedule,
            "Daily 0000-2359: 20-min grace; $3 first hour; $2 per additional hour; max $10 per entry",
        )
        self.assertEqual(overrides["sgcm:422"]["sunday_ph_rate"], schedule)
        self.assertEqual(overrides["sgcm:422"]["rate_source"], "Mandai Wildlife Reserve official getting-around page")

    def test_build_and_apply_overrides_match_stable_external_ids(self):
        overrides = build_official_campus_rates(
            {
                "ntu": NTU_PAGE,
                "sutd": SUTD_PAGE,
                "lasalle": LASALLE_PAGE,
                "nie": NIE_PAGE,
                "nafa": NAFA_PAGE,
                "nyp": NYP_PAGE,
                "rp": RP_PAGE,
                "sentosa": SENTOSA_PAGE,
                "changi_airport": CHANGI_AIRPORT_PAGE,
                "tp": TP_PAGE,
                "sp": SP_PAGE,
                "leisure_park": LEISURE_PARK_PAGE,
                "marina_bay_sands": MARINA_BAY_SANDS_PAGE,
                "mandai": MANDAI_PAGE,
            },
            self.AS_OF,
        )
        rows = [
            {"external_id": "gp:6", "name": "NTU Car Park C", "lat": "1.3"},
            {"external_id": "sgcm:1006", "name": "SUTD", "lat": "1.3"},
            {"external_id": "other:1", "name": "Unrelated", "lat": "1.3"},
        ]

        updated = apply_official_campus_rates(
            rows,
            {key: overrides[key] for key in ("gp:6", "sgcm:1006")},
        )

        self.assertEqual(updated[0]["name"], "NTU Car Park C")
        self.assertEqual(updated[0]["rate_source"], "NTU official car park information")
        self.assertEqual(updated[1]["rate_source"], "SUTD official directions and parking charges")
        self.assertEqual(updated[2]["name"], "Unrelated")

    def test_apply_fails_closed_when_a_published_target_disappears(self):
        with self.assertRaises(ValueError):
            apply_official_campus_rates(
                [{"external_id": "other:1", "name": "Unrelated"}],
                {"gp:6": {"weekdays_rate_1": "$1"}},
            )


if __name__ == "__main__":
    unittest.main()
