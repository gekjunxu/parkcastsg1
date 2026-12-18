# Data maintenance tools

These scripts refresh or generate the static carpark catalogues used by the
FastAPI service. They are maintenance commands, not a scheduled ingestion or
database pipeline.

## Responsibilities

- `fetch_lta_carparks.py`: downloads LTA carpark metadata and writes the static
  LTA lookup CSV.
- `fetch_ura_carparks.py`: downloads URA parking-place capacity and writes new
  car-capable URA records not already present in the LTA lookup.
- `fetch_jtc_carparks.py`: downloads the maintained [JTC Carpark Information
  catalogue](https://data.gov.sg/datasets/d_3b0c377cde41041c93f893d0a92e9fe7/view),
  converts SVY21 coordinates, and removes locations already covered by the
  bundled catalogues.
- `fetch_nparks_carparks.py`: downloads the maintained [NParks Park Facilities
  feed](https://data.gov.sg/datasets/d_14d807e20158338fd578c2913953516e/view)
  and [Parks feed](https://data.gov.sg/datasets/d_0542d48f0991541706b58059381a6eca/view),
  clusters lot-level carpark points into site-level records, and removes
  locations already covered by the bundled catalogues.
- `geocode_rates_carparks.py`: geocodes rate-catalogue entries that are not in
  the HDB or LTA datasets.
- `generate_coords.py`: converts HDB SVY21 coordinates to WGS84.
- `fetch_hdb.py` and `fetch_weather.py`: small API inspection helpers.
- `spatial_mapping.py`: maps carparks to their nearest weather forecast area.
- `audit_rate_coverage.py`: reports matched and unmatched LTA rate coverage.

Install the maintenance-only dependencies with:

```sh
pip install -r requirements.txt
```

Copy `.env.example` to `.env` and use your own LTA DataMall key when running an
LTA refresh. Review generated diffs before copying CSV output into
`backend/app/data/`. Rate text should retain its source wording because the
frontend pricing parser supports time bands, per-entry charges, and free periods.

There is currently no automatic updater for `CarparkRates.csv`. Each public
release should record where and when its rate catalogue was obtained.

The URA catalogue is a location/capacity snapshot from the official
[Capacity of URA Parking Places dataset](https://data.gov.sg/datasets/d_9bf8620ecfdc8a5f8f77e3f02160af5c/view).
It intentionally does not copy text from `CarparkRates.csv`, so adding URA
locations cannot silently attach an old rate. URA also provides a live
`Car_Park_Availability` API, which requires a URA access key and daily token.
When `URA_API_KEY` is configured, the runtime adapter uses that feed; otherwise
the application exposes these records with unknown availability.

## Maintained supplemental sources

The JTC and NParks feeds are Singapore-only government datasets under the Open
Data Licence. They do not publish monetary tariffs, so their generated records
never inherit text from `CarparkRates.csv`; the UI shows rate unavailable rather
than guessing an old rate. JTC records have no published capacity. NParks'
carpark points correspond to lot-level records, so the refresh script groups
nearby points into site-level records and retains the point count as indicative
capacity. The matching [NParks Car Park Lots dataset](https://data.gov.sg/datasets/d_d5594e4c43e838380155f05f53f58567/view)
is useful for source review but is not shipped as thousands of raw map markers.

Refresh both catalogues from the repository root:

```sh
python src/data_pipeline/fetch_jtc_carparks.py
python src/data_pipeline/fetch_nparks_carparks.py
```

Review the generated CSV diff and run the full backend/frontend checks before
committing. The refresh scripts use a 40-metre duplicate guard against the
existing HDB, LTA, URA, supplemental, and (for NParks) JTC locations.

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
```
