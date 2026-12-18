"""Static lookup loaded from SIM's official campus parking page."""
from __future__ import annotations

from pathlib import Path

from app.data.static_lookup import load_static_lookup


SIM_CARPARK_LOOKUP = load_static_lookup(
    Path(__file__).parent / "sim_carparks.csv",
    "SIM_",
)
