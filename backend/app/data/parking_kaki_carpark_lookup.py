"""Static lookup loaded from the refreshed Parking Kaki supplemental catalogue."""
from __future__ import annotations

from pathlib import Path

from app.data.static_lookup import load_static_lookup


PARKING_KAKI_CARPARK_LOOKUP = load_static_lookup(
    Path(__file__).parent / "parking_kaki_carparks.csv",
    "PK_",
)
