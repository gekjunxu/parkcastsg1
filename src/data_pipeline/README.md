# Data maintenance tools

These scripts refresh or generate the static carpark catalogues used by the
FastAPI service. They are maintenance commands, not a scheduled ingestion or
database pipeline.

## Responsibilities

- `fetch_lta_carparks.py`: downloads LTA carpark metadata and writes the static
  LTA lookup CSV.
- `fetch_lta_rates.py`: discovers the seven maintained Singapore-only
  OneMotoring rate tables, records each page URL and refresh date, resolves
  specialist-page duplicates deterministically, and applies only the reviewed
  operator overrides in `fixtures/lta_rates/overrides.json`.
- `fetch_hdb_carpark_information.py`: downloads the maintained monthly HDB
  information catalogue, validates Singapore-only coordinates, and regenerates
  both the source snapshot and its WGS84 coordinate companion. It does not
  touch any rate file.
- `fetch_ura_carparks.py`: downloads URA parking-place capacity and writes new
  car-capable URA records not already present in the LTA lookup.
- `fetch_ura_parking_lots.py`: downloads the maintained quarterly URA parking-lot
  GeoJSON, aggregates car-lot polygons by `PP_CODE`, and writes only sites that
  are not already represented by the daily URA catalogue or another bundled
  Singapore source. The current snapshot intentionally produces an empty
  extension file because its uncovered-looking codes are spatial/name
  duplicates of existing locations.
- `fetch_nus_carparks.py`: downloads the structured NUS campus-map carpark
  endpoint, keeps `tbl=carpark` records inside Singapore, and parses the
  published weekday/Saturday per-minute rate windows.
- `fetch_official_campus_rates.py`: downloads maintained official rate pages
  for NTU, SUTD, LASALLE, NIE, NAFA, NYP, Republic Polytechnic, Sentosa,
  Changi Airport, Temasek Polytechnic, Singapore Polytechnic, Leisure Park
  Kallang, Marina Bay Sands, and Mandai Wildlife Reserve, then overlays rates onto matching Parking Kaki IDs without creating
  duplicate locations. It fails closed when a page or stable target changes.
- `fetch_official_venue_rates.py`: parses the maintained Gardens by the Bay
  parking page and The Kallang's current official getting-here guide, then
  overlays their rates onto existing Parking Kaki and OpenStreetMap records.
  The PDF guide is resolved from The Kallang's official page and parsed with
  `pypdf`; it never creates a venue from a name alone and fails closed when a
  stable target disappears.
- `fetch_jtc_carparks.py`: downloads the maintained [JTC Carpark Information
  catalogue](https://data.gov.sg/datasets/d_3b0c377cde41041c93f893d0a92e9fe7/view),
  converts SVY21 coordinates, and removes locations already covered by the
  bundled catalogues. It also parses the maintained [Punggol Digital District
  visitor page](https://www.punggoldigitaldistrict.sg/get-to-pdd) and adds its
  official tariff-bearing site when it is not already covered.
- `fetch_nparks_carparks.py`: downloads the maintained [NParks Park Facilities
  feed](https://data.gov.sg/datasets/d_14d807e20158338fd578c2913953516e/view),
  [Parks feed](https://data.gov.sg/datasets/d_0542d48f0991541706b58059381a6eca/view),
  and [Car Park Lots feed](https://data.gov.sg/datasets/d_d5594e4c43e838380155f05f53f58567/view).
  It keeps named facility sites canonical, clusters the lot polygons into
  fallback sites only when they are missing from every bundled catalogue, and
  removes locations already covered elsewhere.
- `fetch_smu_carparks.py`: parses the three public carparks and the dated
  tariff tables from SMU's [official visitor page](https://www.smu.edu.sg/campus-life/visiting-smu).
  It selects the tariff block active on refresh, so a future announced tariff
  is not applied early. The checked-in fixture under `fixtures/` is useful when
  SMU's bot protection blocks a maintenance machine; a normal refresh should
  fetch the official page directly.
- `fetch_ite_carparks.py`: downloads the maintained ITE College Central, East,
  and West locate-us pages, parses their current visitor tariffs, and writes
  three campus-level records using the official page map anchors.
- `fetch_suss_carparks.py`: downloads SUSS's maintained visitor-parking and
  campus-location pages, parses the Clementi Campus visitor tariff, and writes
  one campus-level record using the official embedded map anchor.
- `fetch_sim_carparks.py`: downloads SIM's maintained contact page, parses the
  Clementi Campus and Management House tariffs, and writes two campus-level
  records tied to the official address/map listings.
- `fetch_parking_kaki_carparks.py`: downloads the public
  [Parking Kaki inventory](https://parkingkaki.com/) and keeps only Singapore
  non-EV supplemental locations not already covered by HDB, LTA, URA, JTC,
  NParks, SMU, or the existing geocoded catalogue. It leaves maintained
  `cl:` CapitaLand rows to `fetch_capitaland_carparks.py`, retains recent
  operator rate text, and removes rates with no date or rates older than 60
  days.
- `fetch_capitaland_carparks.py`: joins the maintained Singapore `cl:` rows
  from the Parking Kaki feed to CapitaLand's public [JustPark lot directory](https://justpark.capitaland.com/Lot-Availability),
  keeps only operator sites not already covered by the bundled catalogues, and
  records the operator site code for live availability lookups. It does not
  guess coordinates when the maintained coordinate join is missing.
- `fetch_openstreetmap_carparks.py`: queries named off-street and explicitly
  accessible `amenity=parking` features from the maintained
  [OpenStreetMap](https://www.openstreetmap.org/) map through bounded
  Singapore-area Overpass queries. It excludes private/permit/resident,
  street-side, drop-off, and vehicle-only facilities, removes locations
  already covered by the other catalogues, and imports no rates or capacity.
  Reviewed operator tariffs for OSM IDs live in the separate
  `official_venue_rates.csv` sidecar so an OSM refresh cannot erase them; the
  backend can also enrich exact names from the current LTA rate table without
  changing the map catalogue.
- `geocode_rates_carparks.py`: geocodes current rate-catalogue entries that are
  not in any bundled Singapore catalogue, with a 40-metre duplicate guard.
- `generate_coords.py`: converts HDB SVY21 coordinates to WGS84.
- `fetch_hdb.py` and `fetch_weather.py`: small API inspection helpers.
- `spatial_mapping.py`: maps carparks to their nearest weather forecast area.
- `audit_rate_coverage.py`: reports matched and unmatched LTA rate coverage.
- `audit_rate_provenance.py`: checks every rate-bearing static catalogue for a
  direct source URL, refresh date, and current 60-day/valid-until window.

Install the maintenance-only dependencies with:

```sh
pip install -r requirements.txt
```

Copy `.env.example` to `.env` and use your own LTA DataMall key when running an
LTA refresh. Review generated diffs before copying CSV output into
`backend/app/data/`. Rate text should retain its source wording because the
frontend pricing parser supports time bands, per-entry charges, and free periods.

`CarparkRates.csv` can be refreshed from the maintained [LTA OneMotoring
parking-rate tables](https://onemotoring.lta.gov.sg/content/onemotoring/home/owning/ongoing-car-costs/parking/parking_rates.html):

```sh
python src/data_pipeline/fetch_lta_rates.py --as-of 2026-12-18
```

Every imported row records `rate_source`, `rate_source_url`, and
`rate_as_of`; a dated `rate_valid_until` is retained for promotions or closure
notices. The runtime hides rows with missing provenance, expired dates, or a
refresh older than 60 days. The small override file is a last-resort reviewed
source for operator rates that LTA does not publish, and its URL is shown to
users for verification.

The same provenance contract applies to every rate-bearing supplemental
catalogue: official campus and venue parsers (NUS, SMU, ITE, SUSS, SIM, JTC's
Punggol Digital District record, and the official Parking Kaki overlays) write
the exact maintained page or endpoint used for the tariff. A location can still
be bundled with no rate when its source publishes no tariff; the importer does
not copy a nearby or older rate just to make comparison possible.

The URA catalogue is a location/capacity snapshot from the official
[Capacity of URA Parking Places dataset](https://data.gov.sg/datasets/d_9bf8620ecfdc8a5f8f77e3f02160af5c/view).
It intentionally does not copy text from `CarparkRates.csv`, so adding URA
locations cannot silently attach an old rate. URA also provides a live
`Car_Park_Availability` API, which requires a URA access key and daily token.
When `URA_API_KEY` is configured, the runtime adapter uses that feed; otherwise
the application exposes these records with unknown availability. The same
daily token is used for URA's `Car_Park_Details` service; when it returns a
car-rate schedule, the UI labels it `URA Car Park Details API`, records the
fetch date, and links back to the URA API documentation. No URA rate text is
copied into the static catalogue.

## Maintained supplemental sources

The JTC and NParks feeds are Singapore-only government datasets under the Open
Data Licence. The normal JTC rows do not publish monetary tariffs, so they never
inherit text from `CarparkRates.csv`; the UI shows rate unavailable rather than
guessing an old rate. The maintained Punggol Digital District visitor page is
handled as a JTC exception: its one site is added with the published tariff,
direct source URL, and refresh date. JTC records have no published capacity.
NParks'
carpark points correspond to lot-level records, so the refresh script groups
nearby points into site-level records and retains the point count as indicative
capacity. The matching [NParks Car Park Lots dataset](https://data.gov.sg/datasets/d_d5594e4c43e838380155f05f53f58567/view)
is useful for source review but is not shipped as thousands of raw map markers.

DataHive's [Electronic Parking System (EPS) Carpark Records](https://docs-stg.external.datahive.gov.sg/faq/datasets/eps-carpark)
is another maintained daily source for public HDB, URA, SDC, JTC, and NParks
carparks; it includes operator, carpark code/name, and parking-charge records.
It is not a public unauthenticated inventory endpoint: access requires an
approved DataHive request and is provided through [download or API methods](https://docs-stg.external.datahive.gov.sg/documentation/data-requests/access-data).
The records also do not replace the coordinate-bearing agency catalogues, so
this source is documented as a future rate/cross-check input rather than
scraped or bundled without an approved export.

The [URA Parking Lot (GEOJSON) dataset](https://data.gov.sg/datasets/d_d959102fa76d58f2de276bfbb7e8f68e/view)
is maintained quarterly and provides lot polygons, `PP_CODE`, and parking-place
names. It is useful as a coverage audit and future fallback, but it is not
treated as a second marker for an existing site. On the 2026-12-18 snapshot,
all car-lot codes absent from the daily URA details export matched an existing
catalogue location, so `ura_lot_carparks.csv` is intentionally header-only.

CapitaLand's public [JustPark lot directory](https://justpark.capitaland.com/Lot-Availability)
publishes a current site list and lot totals for its Singapore properties. The
location join uses the maintained `cl:` records in Parking Kaki, and the
runtime `capitaland` adapter queries JustPark's public site-list request for
current car availability. If that request fails, the location remains visible
with unknown availability. The generated source is deliberately limited to
sites not already represented elsewhere, so an operator record does not create
a second marker for a mall already covered by LTA or Parking Kaki. Existing
`PK_CL_*` IDs are retained when rows move out of the Parking Kaki importer.
Any tariff inherited from that coordinate feed is labelled `Parking Kaki / ...`
to distinguish it from the operator's live lot count.

Refresh the catalogues from the repository root:

```sh
python src/data_pipeline/fetch_lta_rates.py
python src/data_pipeline/fetch_hdb_carpark_information.py
python src/data_pipeline/fetch_ura_carparks.py
python src/data_pipeline/fetch_ura_parking_lots.py
python src/data_pipeline/fetch_jtc_carparks.py
python src/data_pipeline/fetch_nparks_carparks.py
python src/data_pipeline/fetch_nus_carparks.py
python src/data_pipeline/fetch_smu_carparks.py
python src/data_pipeline/fetch_ite_carparks.py
python src/data_pipeline/fetch_suss_carparks.py
python src/data_pipeline/fetch_sim_carparks.py
python src/data_pipeline/fetch_parking_kaki_carparks.py
python src/data_pipeline/fetch_capitaland_carparks.py
python src/data_pipeline/fetch_official_campus_rates.py
python src/data_pipeline/fetch_openstreetmap_carparks.py
python src/data_pipeline/fetch_official_venue_rates.py
python src/data_pipeline/geocode_rates_carparks.py
```

Review the generated CSV diff and run the full backend/frontend checks before
committing. The refresh scripts use a 40-metre duplicate guard against the
existing HDB, LTA, URA, URA lot, supplemental, JTC, NParks, NUS, SMU, ITE, SUSS, SIM, Parking Kaki,
CapitaLand, and OpenStreetMap locations. Run the NUS refresh before the
Parking Kaki, CapitaLand, and
OpenStreetMap refreshes when all are being regenerated, so official rows
replace overlapping aggregator/map rows. Static rate-bearing sources also
carry `rate_source`, `rate_as_of`, and optional `rate_valid_until` metadata;
the runtime static adapter hides expired or older-than-60-day rates while
retaining the location. The detail view shows the source and checked date when
a tariff is available, and explicitly asks users to verify on-site when no
current dated rate is mapped. Third-party or manually collected tariffs remain
advisory and are labelled with their source and source URL. OneMap geocoding
requires an access token; set `ONEMAP_ACCESS_TOKEN` for the preferred
government geocoder. The reusable rate geocoder falls back to Singapore-scoped
OpenStreetMap Nominatim only when OneMap is unavailable, labels that source,
and reuses already-known coordinates when no token is configured or as a final
offline fallback when a fresh lookup fails.

The HDB information export is maintained separately from `CarparkRates.csv`.
Refreshing it may add, remove, or correct HDB locations and parking-window
fields, but it cannot silently replace a reviewed commercial rate. The
maintenance tests live under `src/data_pipeline/tests/` because the coordinate
converter is a pipeline-only dependency.

Parking Kaki is a maintained public aggregator rather than a Singapore
government dataset. Its location coverage is useful for private, mall,
campus, and operator sites, but its rates remain advisory and should be
checked against on-site signage. It does expose a separate live endpoint, but
this release intentionally imports its inventory as static records: the live
feed covers only a subset of the catalogue and does not make every private
location availability-capable. The [public Parking Kaki/SG Park Where feed](https://sgparkwhere-ingest.bluepills91.workers.dev/carparks)
was refreshed on 2026-12-18; the Singapore-only catalogue now contains 778
records. The importer keeps `rate_source` and `rate_as_of` when the feed
publishes a dated tariff, leaves rates unknown otherwise, and filters known
closed sites instead of resurrecting them from an older aggregator snapshot.

The official rate overlay is deliberately rate-only: the current
Parking Kaki feed already contains the matching NTU, SUTD, LASALLE, NIE, NAFA,
NYP, Republic Polytechnic, Singapore Polytechnic, Sentosa, Changi Airport,
Temasek Polytechnic, and Leisure Park Kallang
locations. NTU's [car park information page](https://www.ntu.edu.sg/about-us/visiting-ntu/carpark-information)
publishes public Zone 2A/2B rates and NTU@one-north rates; Zone 3 is marked for
residents only and remains rate-unknown. SUTD's [directions page](https://www.sutd.edu.sg/contact-us/directions-to-sutd/)
publishes a public motor-vehicle rate and a daily lunch-time free period.
LASALLE's [McNally Campus page](https://www.lasalle.edu.sg/campuses/mcnally-campus/)
publishes three car tariff bands. NIE's [car parks page](https://www.ntu.edu.sg/nie/about-us/campus-facilities/car-parks)
publishes public rates for its visitor carparks; the current catalogue has
four of the six named sites, while the two without stable coordinates remain
unadded. NAFA's [campus facilities page](https://www.nafa.edu.sg/campus-facilities)
publishes a daily tariff for the existing NAFA row. NYP's [visit page](https://www.nyp.edu.sg/visit)
publishes a visitor rate, Sunday/public-holiday free window, and no-overnight
rule for the existing Nanyang Polytechnic row. Republic Polytechnic's [getting-to-RP page](https://www.rp.edu.sg/student/campus/getting-to-rp/)
publishes the public $1.20/hour rate and day/night sessions for its existing
row. Sentosa's [getting-to-Sentosa page](https://www.sentosa.com.sg/en/getting-to-sentosa/)
publishes the shared visitor tariff for Beach Station, Imbiah, Tanjong, Palawan,
and Sentosa Cove Village; four of those sites have stable existing Parking Kaki
rows. Beach Station is already represented separately as the maintained OSM
`Beach Carpark` row, but has no Parking Kaki external ID for this rate overlay.
The separate island-admission fee is not included in the carpark rate. Changi Airport's [official parking page](https://www.changiairport.com/en/at-changi/facilities-and-services-directory/airport-parking.html)
publishes the T1/Jewel general and short-term rate bands and the shared
Terminal 2/3/4 rate for the existing catalogue rows; no airport entry fee is
mixed into the parking rate. The ambiguous South Carpark row is deliberately
left rate-unknown because the page does not identify which tariff it follows.
[SIT Punggol campus page](https://www.singaporetech.edu.sg/about/punggol-campus)
only says that nearby public parking is limited; it does not publish a campus
tariff or a dedicated public carpark, so SIT is not added speculatively.

Temasek Polytechnic's maintained [getting-to-TP page](https://www.tp.edu.sg/about-tp/getting-to-tp.html)
publishes a public motor-vehicle rate and confirms that motorists may use
available surface lots; `fetch_official_campus_rates.py` overlays that rate onto
the existing TP Parking Kaki record by stable external ID.
[Singapore Polytechnic's official graduation page](https://www.sp.edu.sg/student-life/annual-events/graduation/graduation-day)
publishes the current S$1.20/hour, per-minute-charged campus rate; the importer
overlays it onto the eight existing SP rows by stable Parking Kaki ID. The
published page does not state weekend or public-holiday variations, so those
fields remain unknown. Leisure Park Kallang's maintained [about-us page](https://leisurepark.com.sg/about-us/)
publishes weekday, weekend/public-holiday, overnight, and grace-period terms;
the importer maps those terms onto the existing `sgcm:528` row. SUSS's maintained
[student-resources page](https://www.suss.edu.sg/life-at-suss/onboarding/orientation/student-resources)
publishes the Clementi visitor tariff, operating hours, public-holiday closure,
and no-overnight rule. Its [campus-locations page](https://www.suss.edu.sg/about-suss/campus-locations)
supplies the address and official map anchor used by `fetch_suss_carparks.py`.
Marina Bay Sands' maintained [parking page](https://www.marinabaysands.com/company-information/parking-at-marina-bay-sands.html)
publishes the current self-parking hourly and 24-hour maximum charges; the
importer maps those terms onto the existing `sgcm:704` row and leaves valet and
member-only rates out of the public self-parking schedule.
Mandai Wildlife Reserve's maintained [getting-around page](https://www.mandai.com/en/plan-your-visit/getting-to-and-around/getting-around-mandai-wildlife-reserve.html)
publishes the shared WEST/EAST car tariff; the importer maps it onto the
existing `sgcm:1235` WEST and `sgcm:422` Singapore Zoo/Night Safari rows. The
nearby Mandai Orchid Garden row remains rate-unknown because the official page
does not identify it as one of those two carparks.
[Gardens by the Bay's maintained getting-here page](https://www.gardensbythebay.com.sg/en/plan-your-visit/getting-here.html)
publishes the shared Bay South car tariff and names the Bayfront Plaza and The
Meadow facilities. `fetch_official_venue_rates.py` maps that tariff only onto
the existing Bayfront Plaza Parking Kaki record and The Meadow OSM record;
other Gardens carparks remain unadded when no stable coordinate-bearing match
is available.

[The Kallang's maintained getting-here guide](https://www.thekallang.com.sg/en/plan-your-visit/get-to-the-kallang.html)
publishes the shared Sports Hub tariff: $0.65 per half hour, 10-minute grace,
and per-minute charging, daily from Monday to Sunday and public holidays. The
refresh resolves the current linked PDF and maps that tariff only onto the
existing Singapore Sports Hub and Sports Hub Carpark C records. Event-day
conditions can differ, so the guide URL is shown to users for verification.

ITE's maintained [College Central](https://www.ite.edu.sg/about-ite/colleges/college-central/locate-us/),
[College East](https://www.ite.edu.sg/about-ite/colleges/college-east/locate-us/),
and [College West](https://www.ite.edu.sg/about-ite/colleges/college-west/locate-us/)
pages publish visitor rates, free Sunday/public-holiday windows, and overnight
caps. `fetch_ite_carparks.py` keeps those three official campus records separate
from the Parking Kaki overlay so they remain independently refreshable.

SIM's maintained [contact page](https://www.sim.edu.sg/contact-us) publishes
parking charges, grace period, and operating hours for its Clementi Campus and
Management House. `fetch_sim_carparks.py` keeps those two official records
separate from the Parking Kaki overlay; the tariff is refreshed independently
and expires after 60 days at runtime.

Run `fetch_official_campus_rates.py` after a Parking Kaki refresh, then run
`fetch_official_venue_rates.py` after refreshing Parking Kaki or OSM. The parsers
use the official pages as the maintained source and record both the direct
source URL and refresh date;
the runtime adapter hides these rates after 60 days. For an offline review,
pass `--fixture-dir src/data_pipeline/fixtures/official_campus_rates` and an
explicit `--as-of` date. Website scraping remains a last-resort path: no
Cloudflare-protected third-party pages are bypassed or bundled.

OpenStreetMap is a community-maintained map released under the Open Data
Commons Open Database License. Its parking tags describe mapped facilities,
not an operator's current public-access policy. Named locations may have a
blank access tag; unnamed locations are imported only when OSM explicitly says
`yes`, `public`, `permissive`, `destination`, or `customers`. The UI
deliberately shows unknown availability and rate data; users should confirm
signage and access conditions on arrival. Exact Parking Kaki and OSM names plus
a short list of reviewed display-name aliases can receive a current LTA
rate-table match at runtime (for example, City Square Mall, Singapore Expo,
and Singapore Flyer Car Park), with the same source URL/date freshness guard;
unmatched names remain rate-unknown. This runtime enrichment does not copy LTA
text into the aggregator snapshots.
The Overpass servers are shared public services, so a refresh can require a
retry or a locally supplied JSON response.

## Verified rate corrections

The Downtown East and Harbourfront Centre rows were checked against their
official published tariffs on 2026-10-13. Downtown East uses the operator's
2026 chart: <https://www.downtowneast.com.sg/services/carpark-charges>.
Harbourfront Centre uses LTA's current parking-rate listing:
<https://onemotoring.lta.gov.sg/content/onemotoring/home/owning/ongoing-car-costs/parking/parking_rates.4.html>.
The IKEA Alexandra and IKEA Tampines rows were checked against IKEA's current
store pages on the same date:
<https://www.ikea.com/sg/en/stores/alexandra/> and
<https://www.ikea.com/sg/en/stores/tampines/>. The IKEA Alexandra map point was
corrected to the Alexandra store using its official address and a geotagged
2025 photo:
<https://commons.wikimedia.org/wiki/File:Ikea_Alexandra_Singapore_(2025)_-_img_02.jpg>.
These checks apply to these four records only; the rest of the catalogue still
needs periodic source-by-source review.

Pasir Ris Mall was added to the supplemental catalogue on 2026-10-28 using the
mall's published carpark tariff and OneMap address lookup. This refresh did not
bulk-update the other `CarparkRates.csv` rows: they remain a static snapshot and
must be checked against each operator's current tariff before being changed.

Pasir Ris Mall tariff: <https://pasirrismall.com.sg/explore-pasir-ris-mall/getting-here/>.
Pasir Ris Mall address lookup: OneMap, `7 Pasir Ris Central, Singapore 519612`.

Downtown East's pricing details also note that school holidays follow the
Fri–Sun tariff. School-holiday dates are not modeled by the app, so it cannot
automatically switch to that tariff on those dates. The operator's 9pm–5am
free-parking offer applies only to Begonia Open Air Carpark.

Run the coverage audit after changing rate or LTA data:

```sh
python src/data_pipeline/audit_rate_coverage.py
python src/data_pipeline/audit_rate_provenance.py --as-of 2026-12-18
```

The provenance audit is intended to run before a commit. It exits non-zero if
any published rate is missing its source metadata, older than the runtime's
60-day window, or past an explicit `rate_valid_until` date.
