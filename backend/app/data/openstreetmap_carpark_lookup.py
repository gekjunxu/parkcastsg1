"""Static lookup loaded from the refreshed OpenStreetMap parking catalogue."""
from pathlib import Path

from app.data.static_lookup import load_static_lookup


_CSV = Path(__file__).parent / "openstreetmap_carparks.csv"
OPENSTREETMAP_CARPARK_LOOKUP = load_static_lookup(_CSV, "OSM_")
