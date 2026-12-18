from __future__ import annotations

from datetime import date
import csv
from pathlib import Path
import unittest

try:
    from src.data_pipeline.fetch_official_mall_rates import (
        HILLION_ID,
        KINEX_ID,
        NEX_ID,
        PLQ_IDS,
        SELETAR_MALL_ID,
        SINGPOST_CENTRE_ID,
        THOMSON_PLAZA_ID,
        CLEMENTI_MALL_ID,
        THREE_TWO_ONE_CLEMENTI_ID,
        WISTERIA_MALL_ID,
        ROCHESTER_MALL_ID,
        YEWTEE_POINT_ID,
        ALEXANDRA_RETAIL_CENTRE_ID,
        WATERWAY_POINT_ID,
        WOODLEIGH_MALL_ID,
        apply_official_mall_rates,
        build_official_mall_rates,
        parse_hillion_page,
        parse_kinex_page,
        parse_nex_page,
        parse_plq_page,
        parse_singpost_centre_page,
        parse_thomson_plaza_page,
        parse_clementi_mall_page,
        parse_three_two_one_clementi_page,
        parse_wisteria_mall_page,
        parse_rochester_mall_page,
        parse_yewtee_point_page,
        parse_alexandra_retail_centre_page,
        parse_seletar_mall_page,
        parse_waterway_point_page,
        parse_woodleigh_mall_page,
    )
    _IMPORT_ERROR = None
except ImportError as exc:  # TDD red phase: the adapter is not present yet.
    _IMPORT_ERROR = exc


AS_OF = date(2026, 12, 18)

PLQ_PAGE = """
<h1>Getting to Paya Lebar Quarter</h1>
<p>Parking Rates across all PLQ Carparks (Rates are inclusive of 9% GST charges)</p>
<p>First 10 mins: Grace Period</p>
<table>
  <tr><th>Hourly Parking Rate for Motor Vehicle</th><th>Mon-Sun &amp; Public Holidays</th>
      <th>06:00 AM – 05:59 PM</th><th>06:00 PM – 05:59 AM</th></tr>
  <tr><td>Rates</td><td>All days</td><td>$2.34 / hr (or part thereof)</td><td>$3.06 / entry</td></tr>
</table>
<p>Hourly Parking Rate for Motorcycle</p>
<p>PLQ 1, PLQ 2, PLQ 3, PLQ Mall</p>
"""

WATERWAY_POINT_PAGE = """
<h1>Waterway Point - Visit</h1>
<h2>Parking Rates</h2>
<p>Monday to Friday</p>
<p>1st hour entry (6am to 5.59am): $1.50 for first hour</p>
<p>Every subsequent half hour or part thereof: $0.80</p>
<p>Saturday, Sunday &amp; Public Holidays</p>
<p>1st hour entry (6am to 5.59am): $1.60 for first hour</p>
<p>Every subsequent half hour or part thereof: $0.80</p>
<p>Motorcycle $1.50 per entry</p>
<p>Grace Period Cars: 10mins Motorcycles: 30mins</p>
"""

WATERWAY_POINT_METADATA_PAGE = r'''
<div
  data-gettinghere-parkingRateTitle="Parking Rates"
  data-gettinghere-parkingItems="[{&#34;columnLeft&#34;:&#34;Monday to Friday&#34;,&#34;columnRight&#34;:&#34;1st hour entry (6am to 5.59am) : $1.50 for first hour\u003cbr /\u003eEvery subsequent half hour or part thereof: $0.80&#34;},{&#34;columnLeft&#34;:&#34;Saturday, Sunday \u0026 Public Holidays&#34;,&#34;columnRight&#34;:&#34;1st hour entry (6am to 5.59am) : $1.60 for first hour\u003cbr /\u003eEvery subsequent half hour or part thereof: $0.80&#34;},{&#34;columnLeft&#34;:&#34;Motorcycle&#34;,&#34;columnRight&#34;:&#34;$1.50 per entry&#34;}]"
  data-gettinghere-notes="Grace Period Cars: 10mins Motorcycles: 30mins">
</div>
<p>Waterway Point</p>
'''

NEX_PAGE = """
<h1>Location &amp; Parking</h1>
<h3>Car</h3>
<p>Monday - Friday</p>
<p>10 minutes grace period</p>
<p>S$1.50 for the first hour or part thereof</p>
<p>S$0.75 for every subsequent half hour or part thereof</p>
<p>Saturday, Sunday &amp; Public Holidays</p>
<p>10 minutes grace period</p>
<p>S$1.60 for the first hour or part thereof</p>
<p>S$0.80 for every subsequent half hour or part thereof</p>
<h3>Motorcycle</h3>
"""

HILLION_PAGE = """
<h1>Parking Information</h1>
<h2>Car</h2>
<p>Monday to Friday</p>
<p>(12:00 am- 5:59 pm)</p>
<p>First hour $1.48</p>
<p>Next subsequent 15 mins or part thereof $0.48</p>
<p>(6:00 pm – 11:00 pm)</p>
<p>Per entry $2.85</p>
<p>(11:01 pm- 11:59 pm)</p>
<p>First hour $1.48</p>
<p>Next subsequent 15 mins or part thereof $0.48</p>
<p>7:00 am – 10:00 am: Grace period of 30 minutes</p>
<p>10:01 am – 6:59 am: Grace period of 10 minutes</p>
<p>Saturday, Sunday and Public Holidays</p>
<p>(12:00 am- 5:59 pm)</p>
<p>First 2 hours $2.85</p>
<p>Next subsequent 15 mins or part thereof $0.48</p>
<p>(6:00 pm – 11:00 pm)</p>
<p>Per entry $2.85</p>
<p>(11:01 pm- 11:59 pm)</p>
<p>First 2 hours $2.85</p>
<p>Next subsequent 15 mins or part thereof $0.48</p>
<p>Grace Period of 10 minutes</p>
<h2>Motorcycle</h2>
"""

SELETAR_MALL_PAGE = """
<h1>Getting Here</h1>
<h2>The Seletar Mall</h2>
<h3>Carpark Rates</h3>
<p>Weekday (Mon – Thu)</p>
<p>1st Hour: $1.50</p>
<p>Subsequent ½ hour or part thereof: $0.80</p>
<p>Weekend (Fri – Sun)</p>
<p>1st Hour: $1.60</p>
<p>Subsequent ½ hour or part thereof: $0.90</p>
<p>15 minutes grace period.</p>
<h3>Motorcycle Rates</h3>
"""

WOODLEIGH_MALL_PAGE = """
<h1>Getting Here</h1>
<h2>The Woodleigh Mall</h2>
<h3>Parking</h3>
<p>With effect from 1 January 2024</p>
<p>Car</p>
<p>Grace period: 15 minutes</p>
<p>First hour: $1.55</p>
<p>Subsequent ½ hour or part thereof: $0.80</p>
<p>Same rate applies for loading bay parking.</p>
<p>Motorcycle</p>
"""

KINEX_PAGE = """
<h1>getting here</h1>
<h2>KINEX Shopping Mall</h2>
<h3>PARKING CHARGES</h3>
<p>From 2AM – 6PM</p>
<p>First hour: $1.80</p>
<p>Subsequent 15 mins: $0.50</p>
<p>From 6PM – 2AM</p>
<p>$2.40 per entry</p>
<p>Grace Period: 10 mins</p>
<p>EV Charging Stations</p>
"""

SINGPOST_CENTRE_PAGE = """
<h1>Amenities</h1>
<h2>Carpark rates</h2>
<p>Mon - Fri:</p>
<p>6.00am to 5.59pm: $1.90 for first hour;</p>
<p>$1.00 for subsequent half hour or part thereof</p>
<p>6.00pm to 5.59am (the next day): $3.00 per entry</p>
<p>Sat :</p>
<p>6.00am to 12.59pm: $1.90 for first hour;</p>
<p>$1.00 for subsequent half hour or part thereof</p>
<p>1.00pm to 5.59am (the next day): $3.00 per entry</p>
<p>Sun &amp; Public Holidays:</p>
<p>6.00am to 5.59am (the next day): $3.00 per entry</p>
<p>Motorcycle: $1.40 per entry all day</p>
<p>Grace Period: 10 minutes for all vehicles</p>
"""

THOMSON_PLAZA_PAGE = """
<h1>Thomson Plaza</h1>
<h2>Carpark Charges</h2>
<p>For Cars</p>
<p>Hourly Parking - 10 Minutes Grace Period</p>
<p>Monday to Friday</p>
<p>7.00 am - 11.59 pm</p>
<p>$1.40 for 1st hour (excl. GST)</p>
<p>$0.70 for subsequent 1/2 hour (excl. GST)</p>
<p>Saturday, Sunday &amp; Public Holiday</p>
<p>7.00 am - 11.59 pm</p>
<p>$1.50 for 1st hour (excl. GST)</p>
<p>$0.75 for subsequent 1/2 hour (excl. GST)</p>
<p>Monday to Sunday &amp; PH</p>
<p>12.00 am - 6.59 am</p>
<p>$5.00 per entry (excl. GST)</p>
<p>For Motorcycle</p>
"""

CLEMENTI_MALL_PAGE = """
<h1>Visit Us - The Clementi Mall</h1>
<h2>Parking Charges</h2>
<p>All vehicles (except motorcycles)</p>
<p>1st hour or part thereof: $1.70</p>
<p>Every subsequent 1/2 hr or part thereof: $0.85</p>
<p>Motorcycle</p>
<p>Per entry: $1.70</p>
"""

THREE_TWO_ONE_CLEMENTI_PAGE = """
<h1>321 Clementi</h1>
<h2>Directions &amp; Parking</h2>
<h3>CARPARK CHARGES</h3>
<p>Operates 24 hours (daily)</p>
<p>10 Mins GRACE PERIOD</p>
<p>Car Parking Rates</p>
<p>1st hour $1.50</p>
<p>Every half hour $0.80</p>
<p>Motorcycle Parking Rates</p>
<p>1st hour $1.00</p>
<p>Every half hour $0.50</p>
<p>(All charges are inclusive of GST)</p>
"""

WISTERIA_MALL_PAGE = """
<h1>Getting Here - Wisteria Mall</h1>
<h2>Parking Rates</h2>
<p>Standard Rates:</p>
<p>Mondays to Fridays (Cars):</p>
<p>First Hour: $1.40 or part thereof</p>
<p>Every subsequent half hour: $0.80 or part thereof</p>
<p>Weekends / Public Holidays (Cars)</p>
<p>First Hour: $1.50 or part thereof</p>
<p>Every subsequent half hour: $0.80 or part thereof</p>
<p>Mondays to Fridays / Weekends / Public Holidays (Motorcycles): Free Parking</p>
<p>Grace Period: 10 minutes</p>
<p>All rates are inclusive of GST.</p>
"""

ROCHESTER_MALL_PAGE = """
<h1>Rochester Mall</h1>
<h2>Parking rates</h2>
<h3>Cars</h3>
<p>Monday - Sunday &amp; Public Holiday</p>
<p>1st Hour - $1.70</p>
<p>Subsequent 30 mins or part thereof: S$0.85</p>
<p>Car Park Grace Period: 10 mins</p>
<h3>Motorcycles</h3>
<p>$2.00 per entry</p>
<p>Saturday, Sunday &amp; Public Holidays</p>
<p>Same as weekdays</p>
"""

YEWTEE_POINT_PAGE = """
<h1>Getting Here - YewTee Point</h1>
<h2>PARKING RATES</h2>
<p>EPS Parking, hourly parking (inclusive of GST)</p>
<p>Mon to Fri:</p>
<p>First Hour - $1.53</p>
<p>Subsequent 1/2 Hour part thereof: $0.98</p>
<p>Sat/Sun &amp; PH:</p>
<p>First Hour - $1.61</p>
<p>Subsequent 1/2 Hour part thereof: $0.98</p>
<p>Grace Period: 10-mins</p>
<h2>CARPARK OPERATIONAL HOURS</h2>
<p>Daily: 24 hours</p>
"""

ALEXANDRA_RETAIL_CENTRE_PAGE = """
<h1>Getting to ARC</h1>
<h2>Alexandra Retail Centre</h2>
<h3>Parking Rates</h3>
<p>Monday to Friday | 7:00am to 6:30pm $2.50 per hour or part thereof</p>
<p>6:30pm to 10:00pm Free parking</p>
<p>10:00pm to 7:00am $2.70 per hour or part thereof</p>
<p>Saturday / Sunday / Public Holidays | 7:00am to 10:00pm Free parking</p>
<p>10:00pm to 7:00am $2.70 per hour or part thereof</p>
<p>Daily (Drop Off &amp; Pick up at ARC/mTower) | First 10 mins - No Charges
Subsequent 15 mins - $1.50 per 15 mins or part thereof</p>
<p>Rates apply with effect from 1 Jan 2026. All charges are inclusive of prevailing GST.</p>
"""


class OfficialMallRateTests(unittest.TestCase):
    def setUp(self):
        if _IMPORT_ERROR is not None:
            self.fail(f"official mall rate adapter is missing: {_IMPORT_ERROR}")

    def test_parsers_keep_each_official_mall_schedule_and_date(self):
        plq = parse_plq_page(PLQ_PAGE, AS_OF)
        self.assertEqual(
            plq["sgcm:1047"]["weekdays_rate_1"],
            "Mon-Sun/PH 0600-1759: $2.34 per hour; 1800-0559: $3.06 per entry; 10-min grace",
        )
        self.assertEqual(plq["ll:PLQ"]["sunday_ph_rate"], plq["sgcm:1049"]["weekdays_rate_1"])

        waterway = parse_waterway_point_page(WATERWAY_POINT_PAGE, AS_OF)[WATERWAY_POINT_ID]
        self.assertEqual(
            waterway["weekdays_rate_1"],
            "Mon-Fri 0600-0559: $1.50 first hour; $0.80 per 30 minutes; 10-min grace",
        )
        self.assertIn("$1.60", waterway["saturday_rate"])
        self.assertEqual(waterway["rate_as_of"], "2026-12-18")

        nex = parse_nex_page(NEX_PAGE, AS_OF)[NEX_ID]
        self.assertIn("$1.50 first hour", nex["weekdays_rate_1"])
        self.assertIn("$0.80 per 30 minutes", nex["sunday_ph_rate"])
        self.assertIn("10-min grace", nex["weekdays_rate_1"])

        hillion = parse_hillion_page(HILLION_PAGE, AS_OF)[HILLION_ID]
        self.assertIn("$1.48 first hour", hillion["weekdays_rate_1"])
        self.assertIn("$2.85 per entry", hillion["weekdays_rate_1"])
        self.assertEqual(
            hillion["saturday_rate"],
            "Sat/Sun/PH 0000-1759: $2.85 first 2 hours; $0.48 per 15 mins; "
            "1800-2300: $2.85 per entry; 2301-2359: $2.85 first 2 hours; "
            "$0.48 per 15 mins; 10-min grace",
        )

        seletar = parse_seletar_mall_page(SELETAR_MALL_PAGE, AS_OF)[SELETAR_MALL_ID]
        self.assertEqual(
            seletar["weekdays_rate_1"],
            "Mon-Thu: $1.50 first hour; $0.80 per 30 minutes; 15-min grace",
        )
        self.assertIn("Public holidays: not published", seletar["sunday_ph_rate"])

        woodleigh = parse_woodleigh_mall_page(WOODLEIGH_MALL_PAGE, AS_OF)[WOODLEIGH_MALL_ID]
        self.assertEqual(
            woodleigh["weekdays_rate_1"],
            "Daily: $1.55 first hour; $0.80 per 30 minutes; 15-min grace",
        )
        self.assertEqual(woodleigh["saturday_rate"], woodleigh["weekdays_rate_1"])

        kinex = parse_kinex_page(KINEX_PAGE, AS_OF)[KINEX_ID]
        self.assertEqual(
            kinex["weekdays_rate_1"],
            "Daily 0200-1800: $1.80 first hour; $0.50 per 15 minutes; 1800-0200: $2.40 per entry; 10-min grace",
        )
        self.assertEqual(kinex["sunday_ph_rate"], kinex["weekdays_rate_1"])

        singpost = parse_singpost_centre_page(SINGPOST_CENTRE_PAGE, AS_OF)[SINGPOST_CENTRE_ID]
        self.assertEqual(
            singpost["weekdays_rate_1"],
            "Mon-Fri 0600-1759: $1.90 first hour; $1.00 per 30 minutes; 1800-0559: $3.00 per entry; 10-min grace",
        )
        self.assertIn("Sat 0600-1259", singpost["saturday_rate"])
        self.assertEqual(singpost["sunday_ph_rate"], "Sun/PH 0600-0559: $3.00 per entry; 10-min grace")

        thomson = parse_thomson_plaza_page(THOMSON_PLAZA_PAGE, AS_OF)[THOMSON_PLAZA_ID]
        self.assertIn("$1.40 first hour", thomson["weekdays_rate_1"])
        self.assertIn("$5.00 per entry", thomson["weekdays_rate_1"])
        self.assertIn("excl. GST", thomson["saturday_rate"])

        clementi = parse_clementi_mall_page(CLEMENTI_MALL_PAGE, AS_OF)[CLEMENTI_MALL_ID]
        self.assertEqual(
            clementi["weekdays_rate_1"],
            "Daily: $1.70 first hour; $0.85 per 30 minutes; grace not published",
        )
        self.assertEqual(clementi["saturday_rate"], clementi["weekdays_rate_1"])

        three_two_one = parse_three_two_one_clementi_page(
            THREE_TWO_ONE_CLEMENTI_PAGE, AS_OF
        )[THREE_TWO_ONE_CLEMENTI_ID]
        self.assertEqual(
            three_two_one["weekdays_rate_1"],
            "Daily: 10-min grace; $1.50 first hour; $0.80 per 30 minutes; rates incl. GST",
        )
        self.assertEqual(three_two_one["saturday_rate"], three_two_one["weekdays_rate_1"])
        self.assertEqual(three_two_one["sunday_ph_rate"], three_two_one["weekdays_rate_1"])

        wisteria = parse_wisteria_mall_page(WISTERIA_MALL_PAGE, AS_OF)[WISTERIA_MALL_ID]
        self.assertEqual(
            wisteria["weekdays_rate_1"],
            "Mon-Fri: $1.40 first hour; $0.80 per 30 minutes; 10-min grace; rates incl. GST",
        )
        self.assertEqual(
            wisteria["sunday_ph_rate"],
            "Sat/Sun/PH: $1.50 first hour; $0.80 per 30 minutes; 10-min grace; rates incl. GST",
        )

        rochester = parse_rochester_mall_page(ROCHESTER_MALL_PAGE, AS_OF)[ROCHESTER_MALL_ID]
        self.assertEqual(
            rochester["weekdays_rate_1"],
            "Daily: $1.70 first hour; $0.85 per 30 minutes; 10-min grace",
        )
        self.assertEqual(rochester["saturday_rate"], rochester["weekdays_rate_1"])

        yewtee = parse_yewtee_point_page(YEWTEE_POINT_PAGE, AS_OF)[YEWTEE_POINT_ID]
        self.assertEqual(
            yewtee["weekdays_rate_1"],
            "Mon-Fri: $1.53 first hour; $0.98 per 30 minutes; 10-min grace; rates incl. GST",
        )
        self.assertEqual(
            yewtee["sunday_ph_rate"],
            "Sat/Sun/PH: $1.61 first hour; $0.98 per 30 minutes; 10-min grace; rates incl. GST",
        )

        arc = parse_alexandra_retail_centre_page(
            ALEXANDRA_RETAIL_CENTRE_PAGE, AS_OF
        )[ALEXANDRA_RETAIL_CENTRE_ID]
        self.assertEqual(
            arc["weekdays_rate_1"],
            "Mon-Fri 0700-1830: $2.50 per hour; 1830-2200: free; 2200-0700: "
            "$2.70 per hour; drop-off first 10 mins free then $1.50 per 15 minutes; "
            "rates incl. GST; effective 2026-01-01",
        )
        self.assertIn("0700-2200: free", arc["saturday_rate"])

    def test_waterway_parser_reads_official_client_rendered_rate_metadata(self):
        waterway = parse_waterway_point_page(WATERWAY_POINT_METADATA_PAGE, AS_OF)[WATERWAY_POINT_ID]

        self.assertEqual(
            waterway["weekdays_rate_1"],
            "Mon-Fri 0600-0559: $1.50 first hour; $0.80 per 30 minutes; 10-min grace",
        )
        self.assertIn("$1.60", waterway["sunday_ph_rate"])

    def test_build_adds_source_urls_for_all_stable_targets(self):
        overrides = build_official_mall_rates(
            {
                "plq": PLQ_PAGE,
                "waterway_point": WATERWAY_POINT_PAGE,
                "nex": NEX_PAGE,
                "hillion": HILLION_PAGE,
                "seletar_mall": SELETAR_MALL_PAGE,
                "woodleigh_mall": WOODLEIGH_MALL_PAGE,
                "kinex": KINEX_PAGE,
                "singpost_centre": SINGPOST_CENTRE_PAGE,
                "thomson_plaza": THOMSON_PLAZA_PAGE,
                "clementi_mall": CLEMENTI_MALL_PAGE,
                "three_two_one_clementi": THREE_TWO_ONE_CLEMENTI_PAGE,
                "wisteria_mall": WISTERIA_MALL_PAGE,
                "rochester_mall": ROCHESTER_MALL_PAGE,
                "yewtee_point": YEWTEE_POINT_PAGE,
                "alexandra_retail_centre": ALEXANDRA_RETAIL_CENTRE_PAGE,
            },
            AS_OF,
        )

        self.assertEqual(
            set(overrides),
            PLQ_IDS | {
                WATERWAY_POINT_ID,
                NEX_ID,
                HILLION_ID,
                SELETAR_MALL_ID,
                WOODLEIGH_MALL_ID,
                KINEX_ID,
                SINGPOST_CENTRE_ID,
                THOMSON_PLAZA_ID,
                CLEMENTI_MALL_ID,
                THREE_TWO_ONE_CLEMENTI_ID,
                WISTERIA_MALL_ID,
                ROCHESTER_MALL_ID,
                YEWTEE_POINT_ID,
                ALEXANDRA_RETAIL_CENTRE_ID,
            },
        )
        self.assertTrue(all(values["rate_source_url"].startswith("https://") for values in overrides.values()))
        self.assertTrue(all(values["rate_as_of"] == "2026-12-18" for values in overrides.values()))

    def test_apply_joins_by_external_id_and_fails_closed(self):
        overrides = {
            WATERWAY_POINT_ID: parse_waterway_point_page(WATERWAY_POINT_PAGE, AS_OF)[WATERWAY_POINT_ID]
        }
        rows = [
            {"external_id": WATERWAY_POINT_ID, "name": "Waterway Point"},
            {"external_id": "other:1", "name": "Unrelated"},
        ]

        updated = apply_official_mall_rates(rows, overrides)
        self.assertEqual(updated[0]["name"], "Waterway Point")
        self.assertEqual(updated[0]["rate_source"], "Waterway Point official visit page")
        self.assertEqual(updated[1]["name"], "Unrelated")

        with self.assertRaises(ValueError):
            apply_official_mall_rates(
                [{"external_id": "other:1", "name": "Unrelated"}],
                overrides,
            )

    def test_bundled_catalogue_has_current_official_rates_for_targets(self):
        data_path = Path(__file__).parents[1] / "app" / "data" / "parking_kaki_carparks.csv"
        with data_path.open(encoding="utf-8", newline="") as handle:
            rows = {row["external_id"]: row for row in csv.DictReader(handle)}

        expected = PLQ_IDS | {
            WATERWAY_POINT_ID,
            NEX_ID,
            HILLION_ID,
            SELETAR_MALL_ID,
            WOODLEIGH_MALL_ID,
            KINEX_ID,
            THREE_TWO_ONE_CLEMENTI_ID,
            WISTERIA_MALL_ID,
            ROCHESTER_MALL_ID,
            YEWTEE_POINT_ID,
            ALEXANDRA_RETAIL_CENTRE_ID,
        }
        self.assertTrue(expected <= rows.keys())
        self.assertTrue(all(rows[external_id]["rate_source"] for external_id in expected))
        self.assertTrue(all(rows[external_id]["rate_as_of"] == "2026-12-18" for external_id in expected))
        self.assertEqual(
            rows[WATERWAY_POINT_ID]["rate_source_url"],
            "https://www.waterwaypoint.com.sg/visit",
        )
        self.assertEqual(
            rows[SINGPOST_CENTRE_ID]["rate_source_url"],
            "https://www.singpostcentre.com/amenities/",
        )
        self.assertEqual(
            rows[THREE_TWO_ONE_CLEMENTI_ID]["rate_source_url"],
            "https://321clementi.com.sg/mobile/location.aspx",
        )
        self.assertEqual(
            rows[WISTERIA_MALL_ID]["rate_source_url"],
            "https://www.wisteriamall.com.sg/getting-here/",
        )
        self.assertEqual(
            rows[ROCHESTER_MALL_ID]["rate_source_url"],
            "https://www.rochestermall.com.sg/getting-here/",
        )
        self.assertEqual(
            rows[YEWTEE_POINT_ID]["rate_source_url"],
            "https://yewteepoint.com.sg/getting/",
        )
        self.assertEqual(
            rows[ALEXANDRA_RETAIL_CENTRE_ID]["rate_source_url"],
            "https://www.arc4u.com.sg/getting-to-arc/",
        )


if __name__ == "__main__":
    unittest.main()
