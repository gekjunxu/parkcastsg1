from __future__ import annotations

import asyncio
import os
from collections.abc import Sequence
from math import ceil, isfinite

from app.carparks.helpers import canonicalise_name, haversine
from app.carparks.models import CarparkAvailability
from app.carparks.sources.base import CarparkSource
from app.carparks.sources.capitaland import CapitalandSource
from app.carparks.sources.hdb import HdbSource
from app.carparks.sources.lta import LtaSource
from app.carparks.sources.static import StaticCarparkSource
from app.carparks.sources.supplemental import SupplementalSource
from app.carparks.sources.ura import UraSource
from app.data.carpark_lookup import CARPARK_LOOKUP
from app.data.capitaland_carpark_lookup import CAPITALAND_CARPARK_LOOKUP
from app.data.lta_carpark_lookup import LTA_CARPARK_LOOKUP
from app.data.lta_rates_lookup import lookup_rate
from app.data.jtc_carpark_lookup import JTC_CARPARK_LOOKUP
from app.data.nparks_carpark_lookup import NPARKS_CARPARK_LOOKUP
from app.data.nus_carpark_lookup import NUS_CARPARK_LOOKUP
from app.data.openstreetmap_carpark_lookup import OPENSTREETMAP_CARPARK_LOOKUP
from app.data.parking_kaki_carpark_lookup import PARKING_KAKI_CARPARK_LOOKUP
from app.data.smu_carpark_lookup import SMU_CARPARK_LOOKUP
from app.data.ite_carpark_lookup import ITE_CARPARK_LOOKUP
from app.data.suss_carpark_lookup import SUSS_CARPARK_LOOKUP
from app.data.sim_carpark_lookup import SIM_CARPARK_LOOKUP
from app.data.supplemental_carpark_lookup import SUPPLEMENTAL_CARPARK_LOOKUP, SUPPLEMENTAL_ID_LOOKUP
from app.data.ura_carpark_lookup import URA_CARPARK_LOOKUP
from app.data.ura_lot_carpark_lookup import URA_LOT_CARPARK_LOOKUP


_SOURCE_PRIORITY = {
    "hdb": 0,
    "lta": 1,
    "ura": 2,
    "ura_lot": 3,
    "nus": 4,
    "smu": 5,
    "ite": 6,
    "suss": 7,
    "sim": 8,
    "jtc": 9,
    "nparks": 10,
    "capitaland": 11,
    "parkingkaki": 12,
    "osm": 13,
    "supplemental": 14,
}


class CarparkService:
    def __init__(self, sources: Sequence[CarparkSource]) -> None:
        self.sources = tuple(
            sorted(sources, key=lambda source: _SOURCE_PRIORITY.get(source.source_name, 99))
        )
        routes = [(source.id_prefix.upper(), source) for source in self.sources if source.id_prefix]
        fallback_sources = [source for source in self.sources if source.id_prefix is None]
        if len(fallback_sources) != 1:
            raise ValueError("CarparkService requires exactly one unprefixed fallback source")
        if len({prefix for prefix, _ in routes}) != len(routes):
            raise ValueError("CarparkService source ID prefixes must be unique")
        self._id_routes = tuple(sorted(routes, key=lambda route: len(route[0]), reverse=True))
        self._fallback_source = fallback_sources[0]

    async def nearby(self, lat: float, lng: float, radius: int) -> list[CarparkAvailability]:
        source_results = await asyncio.gather(
            *(source.list_nearby(lat, lng, radius) for source in self.sources)
        )
        lta_names = {
            canonicalise_name(result.name)
            for source, results in zip(self.sources, source_results)
            if source.source_name == "lta"
            for result in results
        }

        seen: dict[str, CarparkAvailability] = {}
        for source, results in zip(self.sources, source_results):
            for result in results:
                if source.source_name == "supplemental" and canonicalise_name(result.name) in lta_names:
                    continue
                if result.id not in seen:
                    seen[result.id] = result
        return sorted(seen.values(), key=lambda result: result.distance)

    async def all(self) -> list[CarparkAvailability]:
        results = await self.nearby(1.3521, 103.8198, 100_000)
        return sorted(results, key=lambda result: result.id)

    async def area(
        self, north: float, south: float, east: float, west: float
    ) -> list[CarparkAvailability]:
        if not all(isfinite(value) for value in (north, south, east, west)) or not (
            -90 <= south < north <= 90 and -180 <= west < east <= 180
        ):
            raise ValueError("Invalid map bounds")
        if north - south > 0.12 or east - west > 0.12:
            raise ValueError("Zoom in to search this area")
        lat, lng = (north + south) / 2, (east + west) / 2
        radius = ceil(max(haversine(lat, lng, y, x) for y in (north, south) for x in (east, west)))
        candidates = await self.nearby(lat, lng, radius)
        return [
            result
            for result in candidates
            if south <= result.lat <= north and west <= result.lng <= east
        ]

    async def get_by_id(
        self, carpark_id: str, lat: float | None, lng: float | None
    ) -> CarparkAvailability:
        normalized = carpark_id.upper()
        source = next(
            (source for prefix, source in self._id_routes if normalized.startswith(prefix)),
            self._fallback_source,
        )
        return await source.get_by_id(normalized, lat, lng)


def build_default_service() -> CarparkService:
    return CarparkService(
        [
            HdbSource(CARPARK_LOOKUP),
            LtaSource(LTA_CARPARK_LOOKUP, lookup_rate, os.getenv("LTA_API_KEY") or ""),
            UraSource(URA_CARPARK_LOOKUP, os.getenv("URA_API_KEY") or ""),
            StaticCarparkSource("ura_lot", "URA_LOT_", URA_LOT_CARPARK_LOOKUP),
            StaticCarparkSource("nus", "NUS_", NUS_CARPARK_LOOKUP),
            StaticCarparkSource("smu", "SMU_", SMU_CARPARK_LOOKUP),
            StaticCarparkSource("ite", "ITE_", ITE_CARPARK_LOOKUP),
            StaticCarparkSource("suss", "SUSS_", SUSS_CARPARK_LOOKUP),
            StaticCarparkSource("sim", "SIM_", SIM_CARPARK_LOOKUP),
            StaticCarparkSource("jtc", "JTC_", JTC_CARPARK_LOOKUP),
            StaticCarparkSource("nparks", "NPARKS_", NPARKS_CARPARK_LOOKUP),
            CapitalandSource(CAPITALAND_CARPARK_LOOKUP),
            StaticCarparkSource(
                "parkingkaki", "PK_", PARKING_KAKI_CARPARK_LOOKUP, lookup_rate
            ),
            StaticCarparkSource("osm", "OSM_", OPENSTREETMAP_CARPARK_LOOKUP, lookup_rate),
            SupplementalSource(SUPPLEMENTAL_CARPARK_LOOKUP, SUPPLEMENTAL_ID_LOOKUP, lookup_rate),
        ]
    )
