import pytest
import respx
from httpx import AsyncClient, Response

from app.cache import SQLiteCache
from app.services import (
    CAD_URL,
    FLR_URL,
    GST_URL,
    SpaceMonitorService,
    calculate_level,
    normalize_cad,
)


@pytest.fixture
def cache(tmp_path):
    return SQLiteCache(str(tmp_path / "cache.db"), 3600)


def test_calculate_level_is_bounded():
    level = calculate_level(100, 100_000, 4, 2, 6)
    assert 0 <= level <= 10
    assert isinstance(level, float)


def test_normalize_cad_preserves_full_day_number():
    approaches = normalize_cad(
        {
            "fields": ["des", "cd", "dist"],
            "data": [["asteroid", "2026-Oct-20 20:00", "0.001"]],
        }
    )

    assert approaches[0].date == "2026-10-20"


@pytest.mark.asyncio
@respx.mock
async def test_fetch_period_normalizes_sources_and_cache(cache):
    cad_payload = {
        "fields": ["des", "cd", "dist", "v_rel", "fullname"],
        "data": [["2024-YK", "2025-01-02 10:00", "0.001", "12.5", "(2024 YK)"]],
    }
    flr_payload = [{
        "flrID": "flr-1",
        "classType": "M5.2",
        "beginTime": "2025-01-03T10:00Z",
        "sourceLocation": "N10E20",
    }]
    gst_payload = [{
        "gstID": "gst-1",
        "startTime": "2025-01-04T00:00Z",
        "allKpIndex": [{"kpIndex": 6}],
    }]

    respx.get(CAD_URL).mock(return_value=Response(200, json=cad_payload))
    respx.get(FLR_URL).mock(return_value=Response(200, json=flr_payload))
    respx.get(GST_URL).mock(return_value=Response(200, json=gst_payload))

    async with AsyncClient() as client:
        service = SpaceMonitorService(client=client, cache=cache)
        first = await service.fetch_period("2025-01-01", "2025-01-10")
        second = await service.fetch_period("2025-01-01", "2025-01-10")

    assert first.summary.close_approach_count == 1
    assert first.summary.minimum_distance_ld is not None
    assert first.summary.flare_m_count == 1
    assert first.summary.geomagnetic_storm_count == 1
    assert first.close_approaches[0].distance_km > 100_000
    assert second.cached is True


@pytest.mark.asyncio
@respx.mock
async def test_source_failure_keeps_partial_data(cache):
    respx.get(CAD_URL).mock(return_value=Response(200, json={"fields": [], "data": []}))
    respx.get(FLR_URL).mock(return_value=Response(404))
    respx.get(GST_URL).mock(
        return_value=Response(
            200,
            json=[
                {
                    "gstID": "gst-2",
                    "startTime": "2025-02-04T00:00Z",
                    "allKpIndex": [{"kpIndex": 6}],
                }
            ],
        )
    )

    async with AsyncClient() as client:
        service = SpaceMonitorService(client=client, cache=cache)
        data = await service.fetch_period("2025-02-01", "2025-02-10")

    assert "solar flares (HTTP 404)" in data.incomplete
    assert data.summary.geomagnetic_storm_count == 1
    assert len(data.solar_events) == 1


@pytest.mark.asyncio
@respx.mock
async def test_donki_requests_are_split_into_60_day_windows_without_api_key(cache):
    cad_route = respx.get(CAD_URL).mock(
        return_value=Response(200, json={"fields": [], "data": []})
    )
    flr_route = respx.get(FLR_URL).mock(return_value=Response(200, json=[]))
    gst_route = respx.get(GST_URL).mock(return_value=Response(200, json=[]))

    async with AsyncClient() as client:
        service = SpaceMonitorService(client=client, cache=cache)
        await service.fetch_period("2025-01-01", "2025-03-15")

    assert cad_route.call_count == 1
    expected_windows = [
        ("2025-01-01", "2025-03-01"),
        ("2025-03-02", "2025-03-15"),
    ]
    assert [
        (call.request.url.params["startDate"], call.request.url.params["endDate"])
        for call in flr_route.calls
    ] == expected_windows
    assert [
        (call.request.url.params["startDate"], call.request.url.params["endDate"])
        for call in gst_route.calls
    ] == expected_windows
    assert all("api_key" not in call.request.url.params for call in flr_route.calls)
    assert all("api_key" not in call.request.url.params for call in gst_route.calls)
