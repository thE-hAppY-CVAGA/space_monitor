import asyncio
import json
from datetime import date, datetime, timedelta
from typing import Any, Optional

import httpx

from .cache import SQLiteCache
from .config import settings
from .models import CloseApproach, PeriodResponse, PeriodSummary, SolarEvent

LD_KM = 384_400.0
AU_KM = 149_597_870.7
CAD_URL = "https://ssd-api.jpl.nasa.gov/cad.api"
FLR_URL = "https://ccmc.gsfc.nasa.gov/DONKI-API/get/FLR"
GST_URL = "https://ccmc.gsfc.nasa.gov/DONKI-API/get/GST"
DONKI_MAX_WINDOW_DAYS = 60


def validate_period(start: str, end: str) -> tuple[str, str]:
    start_date = date.fromisoformat(start)
    end_date = date.fromisoformat(end)
    if start_date > end_date:
        raise ValueError("start must be on or before end")
    if (end_date - start_date).days > 365:
        raise ValueError("date range must not exceed 365 days")
    return start, end


def date_windows(start: str, end: str) -> list[tuple[str, str]]:
    windows = []
    current = date.fromisoformat(start)
    last = date.fromisoformat(end)
    while current <= last:
        window_end = min(current + timedelta(days=DONKI_MAX_WINDOW_DAYS - 1), last)
        windows.append((current.isoformat(), window_end.isoformat()))
        current = window_end + timedelta(days=1)
    return windows


def normalize_date(value: Any) -> str:
    raw = str(value or "").strip()
    if not raw:
        return ""
    date_part = raw[:10] if "T" in raw else raw.split(" ", 1)[0]
    try:
        return date.fromisoformat(date_part).isoformat()
    except ValueError:
        return datetime.strptime(date_part, "%Y-%b-%d").date().isoformat()


def calculate_level(
    close_approach_count: int,
    minimum_distance_km: Optional[float],
    flare_m_count: int,
    flare_x_count: int,
    geomagnetic_storm_count: int,
) -> float:
    asteroid_component = min(close_approach_count / 20.0, 1.0) * settings.asteroid_weight
    flare_component = min((flare_m_count + 2 * flare_x_count) / 10.0, 1.0) * settings.flare_weight
    storm_component = min(geomagnetic_storm_count / 5.0, 1.0) * settings.geomagnetic_weight
    if minimum_distance_km is None:
        distance_component = 0.0
    else:
        distance_ratio = minimum_distance_km / LD_KM
        distance_component = (1.0 - min(distance_ratio / 10.0, 1.0)) * settings.distance_weight

    maximum = settings.asteroid_weight + settings.flare_weight + settings.geomagnetic_weight + settings.distance_weight
    level = 10.0 * (asteroid_component + flare_component + storm_component + distance_component) / maximum
    return round(max(0.0, min(10.0, level)), 2)


def normalize_cad(payload: dict[str, Any]) -> list[CloseApproach]:
    fields = payload.get("fields", [])
    data = payload.get("data", [])
    result: list[CloseApproach] = []
    for row in data:
        values = dict(zip(fields, row))
        distance_km = float(values.get("dist", 0)) * AU_KM
        result.append(
            CloseApproach(
                id=str(values.get("des", "")),
                name=str(values.get("fullname") or values.get("des") or "Unknown"),
                date=normalize_date(values.get("cd")),
                distance_km=distance_km,
                distance_ld=round(distance_km / LD_KM, 4),
                velocity_km_s=float(values["v_rel"]) if values.get("v_rel") not in (None, "") else None,
            )
        )
    return sorted(result, key=lambda item: (item.date, item.distance_km))


def normalize_solar(flares: list[dict[str, Any]], storms: list[dict[str, Any]]) -> tuple[list[SolarEvent], int, int, int]:
    events: list[SolarEvent] = []
    m_count = 0
    x_count = 0
    for flare in flares:
        class_type = str(flare.get("classType") or "")
        if class_type.startswith("M"):
            m_count += 1
        elif class_type.startswith("X"):
            x_count += 1
        events.append(
            SolarEvent(
                id=str(flare.get("flrID", "")),
                type="flare",
                date=normalize_date(flare.get("beginTime") or flare.get("peakTime")),
                title=f"Solar flare {class_type or 'unknown'}",
                severity=class_type or "unknown",
                details=flare.get("sourceLocation"),
            )
        )

    storm_count = 0
    for storm in storms:
        kp_values = storm.get("allKpIndex") or []
        kp_max = max((float(item.get("kpIndex", 0)) for item in kp_values), default=0.0)
        if kp_max >= 5:
            storm_count += 1
        events.append(
            SolarEvent(
                id=str(storm.get("gstID", "")),
                type="geomagnetic",
                date=normalize_date(storm.get("startTime")),
                title=f"Geomagnetic storm (Kp {kp_max:g})",
                severity=f"Kp {kp_max:g}",
                details=storm.get("link"),
            )
        )
    events.sort(key=lambda item: item.date)
    return events, m_count, x_count, storm_count


class SpaceMonitorService:
    def __init__(self, client: Optional[httpx.AsyncClient] = None, cache: Optional[SQLiteCache] = None):
        self.client = client
        self.cache = cache or SQLiteCache(settings.cache_path, settings.cache_ttl_seconds)

    async def _get_cached_json(self, key: str) -> Optional[dict[str, Any]]:
        value = self.cache.get(key)
        return json.loads(value) if value else None

    @staticmethod
    def _response_records(
        response: Any,
        source: str,
        incomplete: list[str],
        expected_type: type,
    ) -> Any:
        if isinstance(response, BaseException):
            incomplete.append(f"{source} ({type(response).__name__})")
            return []
        if not isinstance(response, httpx.Response):
            incomplete.append(f"{source} (no response)")
            return []
        if response.status_code != 200:
            incomplete.append(f"{source} (HTTP {response.status_code})")
            return []
        try:
            payload = response.json()
        except ValueError:
            incomplete.append(f"{source} (invalid JSON)")
            return []
        if not isinstance(payload, expected_type):
            incomplete.append(f"{source} (unexpected response)")
            return {} if expected_type is dict else []
        return payload

    async def fetch_period(self, start: str, end: str) -> PeriodResponse:
        start, end = validate_period(start, end)
        cache_key = f"period:v3:{start}:{end}"
        cached = await self._get_cached_json(cache_key)
        if cached:
            response = PeriodResponse.model_validate(cached)
            response.cached = True
            return response

        owns_client = self.client is None
        client = self.client or httpx.AsyncClient(timeout=8.0)
        try:
            cad_task = client.get(
                CAD_URL,
                params={
                    "date-min": start,
                    "date-max": end,
                    "dist-max": "0.05",
                    "fullname": "true",
                },
            )
            windows = date_windows(start, end)
            flr_tasks = [
                client.get(FLR_URL, params={"startDate": window_start, "endDate": window_end})
                for window_start, window_end in windows
            ]
            gst_tasks = [
                client.get(GST_URL, params={"startDate": window_start, "endDate": window_end})
                for window_start, window_end in windows
            ]
            responses = await asyncio.gather(
                cad_task, *flr_tasks, *gst_tasks, return_exceptions=True
            )
            cad_response = responses[0]
            flr_responses = responses[1 : 1 + len(windows)]
            gst_responses = responses[1 + len(windows) :]

            incomplete: list[str] = []
            close_approaches: list[CloseApproach] = []
            solar_events: list[SolarEvent] = []
            m_count = x_count = storm_count = 0

            cad_records = self._response_records(cad_response, "asteroids", incomplete, dict)
            flare_records = [
                record
                for response in flr_responses
                for record in self._response_records(response, "solar flares", incomplete, list)
            ]
            storm_records = [
                record
                for response in gst_responses
                for record in self._response_records(
                    response, "geomagnetic storms", incomplete, list
                )
            ]
            close_approaches = normalize_cad(cad_records)
            solar_events, m_count, x_count, storm_count = normalize_solar(
                flare_records, storm_records
            )

            minimum = min((item.distance_km for item in close_approaches), default=None)
            level = calculate_level(
                len(close_approaches),
                minimum,
                m_count,
                x_count,
                storm_count,
            )
            response = PeriodResponse(
                start=start,
                end=end,
                summary=PeriodSummary(
                    close_approach_count=len(close_approaches),
                    minimum_distance_km=minimum,
                    minimum_distance_ld=round(minimum / LD_KM, 4) if minimum is not None else None,
                    flare_m_count=m_count,
                    flare_x_count=x_count,
                    geomagnetic_storm_count=storm_count,
                    level=level,
                ),
                close_approaches=close_approaches,
                solar_events=solar_events,
                incomplete=incomplete,
                cached=False,
            )
            self.cache.set(cache_key, response.model_dump_json())
            return response
        finally:
            if owns_client:
                await client.aclose()
