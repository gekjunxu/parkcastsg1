from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import date
from typing import Any

from app.carparks.errors import CarparkNotFoundError
from app.carparks.helpers import haversine, rate_field
from app.carparks.models import CarparkAvailability


_RATE_FIELDS = (
    "weekdays_rate_1",
    "weekdays_rate_2",
    "saturday_rate",
    "sunday_ph_rate",
)


class StaticCarparkSource:
    """Serve a maintained, static carpark catalogue without inventing live data."""

    def __init__(
        self,
        source_name: str,
        id_prefix: str,
        lookup: Mapping[str, Mapping[str, Any]],
        rates: Callable[[str], Mapping[str, Any] | None] | None = None,
    ) -> None:
        self.source_name = source_name
        self.id_prefix = id_prefix
        self.lookup = lookup
        self.rates = rates

    def _provider_rate_values(self, name: str) -> dict[str, Any] | None:
        if self.rates is None:
            return None
        provider_values = self.rates(name) or {}
        if not provider_values:
            return None

        normalized_provider_values = dict(provider_values)
        for field in _RATE_FIELDS:
            normalized_provider_values[field] = rate_field(
                str(provider_values.get(field, "") or "")
            )
        return self._current_rate_values(normalized_provider_values)

    def _record(
        self,
        raw_id: str,
        info: Mapping[str, Any],
        query_lat: float | None,
        query_lng: float | None,
    ) -> CarparkAvailability:
        distance = 0.0
        if query_lat is not None and query_lng is not None:
            distance = haversine(query_lat, query_lng, info["lat"], info["lng"])

        total_lots = int(info.get("total_lots", 0) or 0)
        rate_values = self._current_rate_values(info)
        if not any(rate_values.get(field) for field in _RATE_FIELDS):
            rate_values = (
                self._provider_rate_values(str(info.get("name", ""))) or rate_values
            )
        return CarparkAvailability(
            id=f"{self.id_prefix}{raw_id}",
            name=str(info["name"]),
            address=str(info.get("address", info["name"])),
            lat=float(info["lat"]),
            lng=float(info["lng"]),
            available_lots=0,
            total_lots=total_lots,
            lot_types=[],
            crowd_level="unknown",
            is_sheltered=info.get("is_sheltered"),
            distance=round(distance),
            night_parking=info.get("night_parking"),
            car_park_type=str(info.get("car_park_type", "CAR PARK")),
            source=self.source_name,
            free_parking=str(info.get("free_parking", "NO")),
            short_term_parking=str(info.get("short_term_parking", "WHOLE DAY")),
            weekdays_rate_1=rate_values.get("weekdays_rate_1"),
            weekdays_rate_2=rate_values.get("weekdays_rate_2"),
            saturday_rate=rate_values.get("saturday_rate"),
            sunday_ph_rate=rate_values.get("sunday_ph_rate"),
            rate_source=rate_values.get("rate_source"),
            rate_source_url=rate_values.get("rate_source_url"),
            rate_as_of=rate_values.get("rate_as_of"),
            rate_valid_until=rate_values.get("rate_valid_until"),
            is_central=bool(info.get("is_central", False)),
            is_peak=bool(info.get("is_peak", False)),
        )

    @staticmethod
    def _current_rate_values(info: Mapping[str, Any]) -> dict[str, Any]:
        values = {field: info.get(field) for field in _RATE_FIELDS}
        if not any(values.values()):
            return {
                **values,
                "rate_source": None,
                "rate_source_url": None,
                "rate_as_of": None,
                "rate_valid_until": None,
            }

        try:
            as_of = date.fromisoformat(str(info.get("rate_as_of", ""))[:10])
            age = (date.today() - as_of).days
            valid_until_text = str(info.get("rate_valid_until", "") or "")
            valid_until = date.fromisoformat(valid_until_text[:10]) if valid_until_text else None
        except ValueError:
            return {
                **values,
                "rate_source": None,
                "rate_source_url": None,
                "rate_as_of": None,
                "rate_valid_until": None,
            }

        if age < 0 or age > 60 or (valid_until is not None and valid_until < date.today()):
            return {
                field: None
                for field in (
                    *_RATE_FIELDS,
                    "rate_source",
                    "rate_source_url",
                    "rate_as_of",
                    "rate_valid_until",
                )
            }
        return {
            **values,
            "rate_source": info.get("rate_source"),
            "rate_source_url": info.get("rate_source_url"),
            "rate_as_of": info.get("rate_as_of"),
            "rate_valid_until": info.get("rate_valid_until"),
        }

    async def list_nearby(self, lat: float, lng: float, radius: int) -> list[CarparkAvailability]:
        return [
            self._record(raw_id, info, lat, lng)
            for raw_id, info in self.lookup.items()
            if haversine(lat, lng, info["lat"], info["lng"]) <= radius
        ]

    async def get_by_id(
        self, carpark_id: str, lat: float | None, lng: float | None
    ) -> CarparkAvailability:
        normalized = carpark_id.upper()
        raw_id = normalized[len(self.id_prefix) :]
        info = self.lookup.get(raw_id)
        if info is None:
            raise CarparkNotFoundError(
                self.source_name,
                "get_by_id",
                carpark_id,
                f"{self.source_name.upper()} carpark '{carpark_id}' not found",
            )
        return self._record(raw_id, info, lat, lng)
