# ParkCastSG

ParkCastSG helps drivers find nearby Singapore carparks and compare the price
they are likely to pay now. It combines live public availability with a local
rate catalogue and runs without a database or machine-learning service.

## What it does

- Searches Singapore destinations and postal codes with OneMap.
- Shows nearby HDB, LTA DataMall, URA, NUS, SMU, ITE, SUSS, JTC, NParks, Parking Kaki,
  OpenStreetMap, and supplemental carparks.
- Displays live availability where an upstream source provides it.
- Calculates current HDB pricing and shows published commercial rates.
- Sorts by cheapest, closest, most available, or available nearby. Available nearby prioritises live availability, then walking time; Most Available uses the reported free-lot count.
- Shows rain conditions, shelter information, favourites, and navigation links.

## Architecture

```text
Browser
  |-- same-origin web app
  `-- /api/v1/*
          |
          `-- FastAPI
                |-- data.gov.sg (HDB availability)
                |-- LTA DataMall (optional live availability)
                |-- bundled URA capacity catalogue
                |-- bundled NUS official campus-map catalogue
                |-- bundled SMU official visitor-page catalogue
                |-- bundled ITE official college-page catalogue
                |-- bundled SUSS official campus-page catalogue
                |-- bundled JTC parking catalogue
                |-- bundled NParks site-level parking catalogue
                |-- bundled Parking Kaki private/operator catalogue
                |-- bundled OpenStreetMap mapped-parking catalogue
                |-- data.gov.sg weather forecast
                `-- bundled CSV rate and location catalogues
```

There is no PostgreSQL/RDS dependency and no prediction inference. Static CSV
files load into memory when FastAPI starts. The production container builds the
React app and serves it from FastAPI, so only one process and port are needed.

## Quick start with Docker

1. Copy `.env.example` to `.env`.
2. Add your own LTA DataMall key if you want live LTA availability, and your
   URA access key if you want live URA availability.
3. Start the app:

```sh
docker compose up --build -d
```

Open `http://localhost:8080`. Health and API documentation are available at
`/health` and `/docs`.

The LTA and URA keys are optional. Without them, HDB live availability, static
LTA/URA locations, and the supplemental rate catalogue continue to work; LTA
and URA entries show an explicit unavailable-live-data state until a key is
configured.

## Local development

Backend:

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Frontend, in another terminal:

```powershell
cd frontend
npm ci
npm run dev
```

The frontend defaults to `http://localhost:8000` during development. Override it
with `VITE_API_BASE_URL` when the API is elsewhere.

## Tests

Backend coverage and frontend unit/component coverage are enforced in CI. From
the repository root, run the same checks locally with:

```powershell
cd backend
pip install -r requirements-dev.txt
$env:PYTHONPATH = ".."
python -m coverage run --branch --source=app -m unittest discover -s tests -v
python -m coverage report --fail-under=80

cd ..\frontend
npm ci
npm run typecheck
npm run test:coverage
npm run test:component:coverage
npm run build
npm run test:e2e
```

The Playwright test mocks public API responses so it covers the home → results
→ carpark detail flow without depending on live services.

## Self-hosting on OpenWrt

The single-container layout is suitable for a small Linux server, NAS, Raspberry
Pi, or container-capable router. Many consumer OpenWrt routers do not ship with
Docker and may not have enough writable storage or RAM for Python containers.

For branch-isolated deployments to the Tailnet host `prodesk`, see
`deploy/README.md`. The GitHub Actions workflow can run `main` and multiple
feature branches concurrently as separate Compose projects.

Before targeting a router, check its exact model and:

```sh
uname -m
free -h
df -h
```

The router must also be able to make outbound HTTPS requests to the Singapore
government APIs. If the Orbi cannot comfortably run containers, run ParkCastSG
on another always-on LAN device and access it through the router. Do not expose
the service directly to the internet without HTTPS and an access-control layer.

## Rate data

The bundled catalogues live in `backend/app/data/`:

- `HDBCarparkInformation.csv`: HDB properties and parking rules from the
  maintained monthly HDB export. Refresh it, together with
  `hdb_clean_coords.csv`, using `python src/data_pipeline/fetch_hdb_carpark_information.py`.
- `CarparkRates.csv`: commercial and public carpark rate descriptions.
- `lta_carparks.csv`: LTA carpark locations.
- `ura_carparks.csv`: URA car-capable parking places not already in the LTA
  location snapshot; includes static capacity, not live availability or rates.
- `nus_carparks.csv`: 30 carpark records from NUS's structured campus-map
  endpoint, including the official campus operating windows and per-minute
  tariff text; it is not a live-lot feed.
- `jtc_carparks.csv`: JTC industrial-estate carparks from the maintained JTC
  open-data catalogue; includes parking-window metadata, not live availability
  or monetary rates.
- `nparks_carparks.csv`: NParks carpark sites aggregated from the maintained
  Park Facilities and Car Park Lots feeds; lot counts are indicative and
  availability/rates are not published by those datasets.
- `smu_carparks.csv`: the three public SMU carparks and the dated tariff table
  from SMU's official visitor page. Runtime expiry hides the tariff after its
  published validity date or after 60 days without a refresh.
- `ite_carparks.csv`: ITE College Central, East, and West campus-level records
  and current visitor tariffs from ITE's official locate-us pages. Runtime
  expiry hides the tariff after 60 days without a refresh.
- `suss_carparks.csv`: the SUSS Clementi Campus visitor carpark and current
  visitor tariff from SUSS's official student-resources and campus-location
  pages. Runtime expiry hides the tariff after 60 days without a refresh.
- `sim_carparks.csv`: SIM's Clementi Campus and Management House carparks,
  with current tariffs from SIM's official contact page. Runtime expiry hides
  the tariff after 60 days without a refresh.
- `parking_kaki_carparks.csv`: Singapore-only private, mall, campus, and
  operator locations from the public Parking Kaki/SG Park Where inventory,
  excluding HDB/LTA/EV-only rows and coordinates already covered by the other
  catalogues. Its rate fields are optional and expire after 60 days.
- `openstreetmap_carparks.csv`: named plus explicitly accessible unnamed,
  off-street Singapore parking features from OpenStreetMap, filtered through
  the Singapore administrative boundary and deduplicated against the
  maintained catalogues. It is location-only: capacity, live availability,
  public access, and rates remain unknown unless another source publishes them.
- `supplemental_carparks.csv`: rate-only carparks not covered by live sources.

Rate completeness and freshness are more important than prediction accuracy for
this project. See `src/data_pipeline/README.md` for the manual refresh tools.
Never commit an LTA API key or another credential to these files.

## API

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/health` | Service health |
| `GET` | `/api/v1/carparks/all` | All known carparks |
| `GET` | `/api/v1/carparks/nearby` | Carparks near a latitude/longitude |
| `GET` | `/api/v1/carparks/{id}` | One carpark with current details |
| `GET` | `/api/v1/weather` | Nearest two-hour weather forecast |

## Public release checklist

- Rotate any credential that was previously committed.
- Keep `.env` untracked and use GitHub/container secrets for deployments.
- Review the source and update date of each rate catalogue.
- Run the automated checks before merging.
- Add a licence before accepting outside contributions.
