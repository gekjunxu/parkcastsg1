"""Static lookup loaded from SUSS's official campus parking pages."""
from __future__ import annotations

from pathlib import Path

from app.data.static_lookup import load_static_lookup


SUSS_CARPARK_LOOKUP = load_static_lookup(
    Path(__file__).parent / "suss_carparks.csv",
    "SUSS_",
)
