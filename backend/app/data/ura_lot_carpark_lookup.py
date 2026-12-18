"""Static lookup for future uncovered URA quarterly lot sites."""
from __future__ import annotations

from pathlib import Path

from app.data.static_lookup import load_static_lookup


URA_LOT_CARPARK_LOOKUP = load_static_lookup(
    Path(__file__).parent / "ura_lot_carparks.csv",
    "URA_LOT_",
)
