"""Static lookup for uncovered CapitaLand JustPark locations."""
from __future__ import annotations

from pathlib import Path

from app.data.static_lookup import load_static_lookup


CAPITALAND_CARPARK_LOOKUP = load_static_lookup(
    Path(__file__).parent / "capitaland_carparks.csv",
    "PK_CL_",
)
