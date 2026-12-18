"""Static lookup loaded from ITE's official college parking pages."""
from __future__ import annotations

from pathlib import Path

from app.data.static_lookup import load_static_lookup


ITE_CARPARK_LOOKUP = load_static_lookup(
    Path(__file__).parent / "ite_carparks.csv",
    "ITE_",
)
