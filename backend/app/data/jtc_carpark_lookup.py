"""Static lookup loaded from the maintained JTC catalogue and PDD rate page."""
from __future__ import annotations

from pathlib import Path

from app.data.static_lookup import load_static_lookup


JTC_CARPARK_LOOKUP = load_static_lookup(
    Path(__file__).parent / "jtc_carparks.csv",
    "JTC_",
)
