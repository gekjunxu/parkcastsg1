from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timezone
import json
import logging
import re
import time
from typing import Any

import httpx

from app.carparks.helpers import crowd_level
from app.carparks.models import CarparkAvailability, LotTypeAvailability
from app.carparks.sources.static import StaticCarparkSource


CAPITALAND_PAGE_URL = "https://justpark.capitaland.com/Lot-Availability"
CAPITALAND_POST_URL = "https://justpark.capitaland.com/AjaxNoAuth/OnHttpPost"
CAPITALAND_LIVE_CACHE_SECONDS = 30.0
logger = logging.getLogger(__name__)


class CapitalandSource(StaticCarparkSource):
    """Serve uncovered CapitaLand sites with public JustPark availability."""

    def __init__(
        self,
        lookup: Mapping[str, dict],
        page_url: str = CAPITALAND_PAGE_URL,
        post_url: str = CAPITALAND_POST_URL,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        super().__init__("capitaland", "PK_CL_", lookup)
        self.page_url = page_url
        self.post_url = post_url
        self.transport = transport
        self._live: dict[str, tuple[int, int]] | None = None
        self._live_timestamp: str | None = None
        self._live_fetched_at: float | None = None

    def _warn(self, operation: str, detail: str) -> None:
        logger.warning(
            "carpark source=%s operation=%s carpark_id=- detail=%s",
            self.source_name,
            operation,
            detail,
        )

    async def _fetch_live(self, operation: str) -> tuple[dict[str, tuple[int, int]] | None, str | None]:
        client_kwargs: dict[str, Any] = {"timeout": 10.0}
        if self.transport is not None:
            client_kwargs["transport"] = self.transport
        try:
            async with httpx.AsyncClient(**client_kwargs) as client:
                page = await client.get(
                    self.page_url,
                    headers={"User-Agent": "ParkCastSG/1.0"},
                )
                page.raise_for_status()
                match = re.search(
                    r'name="__RequestVerificationToken"\s+type="hidden"\s+value="([^"]+)"',
                    page.text,
                    flags=re.IGNORECASE,
                )
                if match is None:
                    self._warn(operation, "JustPark page is missing its request token")
                    return None, None
                response = await client.post(
                    self.post_url,
                    data={"JData": json.dumps({"DisplayType": "LotAvail", "LotType": None})},
                    headers={
                        "__RequestVerificationToken": match.group(1),
                        "X-APIAction": "SelectSiteNoAuth/OnSelectSite",
                        "x-ModID": "FELotAvail",
                        "X-Requested-With": "XMLHttpRequest",
                        "User-Agent": "ParkCastSG/1.0",
                        "Referer": self.page_url,
                    },
                )
                response.raise_for_status()
                payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            self._warn(operation, f"JustPark request failed ({exc}); using static details")
            return None, None

        raw_result = payload.get("Result") if isinstance(payload, dict) else None
        if isinstance(raw_result, str):
            try:
                raw_result = json.loads(raw_result)
            except json.JSONDecodeError:
                raw_result = None
        if not isinstance(raw_result, list):
            self._warn(operation, "JustPark response did not contain a site list")
            return None, None

        result: dict[str, tuple[int, int]] = {}
        for site in raw_result:
            if not isinstance(site, dict):
                continue
            code = str(site.get("SiteCode", "")).strip().upper()
            try:
                available = int(str(site.get("LotBalance", "")).strip())
                total = int(str(site.get("LotTotal", "")).strip())
            except (TypeError, ValueError):
                continue
            if code and available >= 0 and total > 0:
                result[code] = (min(available, total), total)
        timestamp = datetime.now(timezone.utc).isoformat()
        return result, timestamp

    async def _live_values(self, operation: str) -> tuple[dict[str, tuple[int, int]] | None, str | None]:
        if (
            self._live is not None
            and self._live_timestamp is not None
            and self._live_fetched_at is not None
            and time.monotonic() - self._live_fetched_at < CAPITALAND_LIVE_CACHE_SECONDS
        ):
            return self._live, self._live_timestamp
        values, timestamp = await self._fetch_live(operation)
        if values is not None and timestamp is not None:
            self._live = values
            self._live_timestamp = timestamp
            self._live_fetched_at = time.monotonic()
        return values, timestamp

    def _record_with_live(
        self,
        raw_id: str,
        info: Mapping[str, Any],
        query_lat: float | None,
        query_lng: float | None,
        live: Mapping[str, tuple[int, int]] | None,
        timestamp: str | None,
    ) -> CarparkAvailability:
        result = super()._record(raw_id, info, query_lat, query_lng)
        operator_code = str(info.get("operator_site_code", raw_id)).strip().upper()
        live_value = live.get(operator_code) if live is not None else None
        if live_value is None or timestamp is None:
            return result
        available, total = live_value
        return result.model_copy(
            update={
                "available_lots": available,
                "total_lots": total,
                "lot_types": [
                    LotTypeAvailability(
                        lot_type="C",
                        available_lots=available,
                        total_lots=total,
                    )
                ],
                "crowd_level": crowd_level(available, total),
                "availability_timestamp": timestamp,
            }
        )

    async def list_nearby(self, lat: float, lng: float, radius: int) -> list[CarparkAvailability]:
        nearby = [
            (raw_id, info)
            for raw_id, info in self.lookup.items()
            if self._distance(info, lat, lng) <= radius
        ]
        if not nearby:
            return []
        live, timestamp = await self._live_values("list_nearby")
        return [
            self._record_with_live(raw_id, info, lat, lng, live, timestamp)
            for raw_id, info in nearby
        ]

    @staticmethod
    def _distance(info: Mapping[str, Any], lat: float, lng: float) -> float:
        from app.carparks.helpers import haversine

        return haversine(lat, lng, info["lat"], info["lng"])

    async def get_by_id(
        self, carpark_id: str, lat: float | None, lng: float | None
    ) -> CarparkAvailability:
        normalized = carpark_id.upper()
        raw_id = normalized[len(self.id_prefix) :]
        info = self.lookup.get(raw_id)
        if info is None:
            return await super().get_by_id(normalized, lat, lng)
        live, timestamp = await self._live_values("get_by_id")
        return self._record_with_live(raw_id, info, lat, lng, live, timestamp)
