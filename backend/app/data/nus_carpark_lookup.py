"""Static lookup loaded from the maintained NUS campus-map catalogue."""
from __future__ import annotations

from pathlib import Path

from app.data.static_lookup import load_static_lookup


NUS_CARPARK_LOOKUP = load_static_lookup(
    Path(__file__).parent / "nus_carparks.csv",
    "NUS_",
)
