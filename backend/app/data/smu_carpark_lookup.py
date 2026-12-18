"""Static lookup loaded from SMU's official visitor-page catalogue."""
from __future__ import annotations

from pathlib import Path

from app.data.static_lookup import load_static_lookup


SMU_CARPARK_LOOKUP = load_static_lookup(
    Path(__file__).parent / "smu_carparks.csv",
    "SMU_",
)
