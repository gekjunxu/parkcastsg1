"""Load the OSM catalogue and reviewed official venue-rate sidecars."""
import csv
from pathlib import Path

from app.data.static_lookup import load_static_lookup


_CSV = Path(__file__).parent / "openstreetmap_carparks.csv"
OPENSTREETMAP_CARPARK_LOOKUP = load_static_lookup(_CSV, "OSM_")


def _apply_official_rate_overrides() -> None:
    """Merge reviewed operator tariffs without modifying the OSM snapshot."""
    overlay = Path(__file__).parent / "official_venue_rates.csv"
    if not overlay.exists():
        return
    with overlay.open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle):
            carpark_id = row.get("carpark_id", "").strip().upper()
            raw_id = carpark_id.removeprefix("OSM_")
            info = OPENSTREETMAP_CARPARK_LOOKUP.get(raw_id)
            if info is None:
                continue
            for field in (
                "weekdays_rate_1",
                "weekdays_rate_2",
                "saturday_rate",
                "sunday_ph_rate",
                "rate_source",
                "rate_source_url",
                "rate_as_of",
                "rate_valid_until",
            ):
                info[field] = row.get(field, "").strip() or None


_apply_official_rate_overrides()
