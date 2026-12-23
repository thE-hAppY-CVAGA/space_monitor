from typing import Optional
from pydantic import BaseModel


class CloseApproach(BaseModel):
    id: str
    name: str
    date: str
    distance_km: float
    distance_ld: float
    velocity_km_s: Optional[float] = None
    diameter_m: Optional[float] = None
    hazardous: bool = False


class SolarEvent(BaseModel):
    id: str
    type: str
    date: str
    title: str
    severity: str
    details: Optional[str] = None


class PeriodSummary(BaseModel):
    close_approach_count: int
    minimum_distance_km: Optional[float]
    minimum_distance_ld: Optional[float]
    flare_m_count: int
    flare_x_count: int
    geomagnetic_storm_count: int
    level: float


class PeriodResponse(BaseModel):
    start: str
    end: str
    summary: PeriodSummary
    close_approaches: list[CloseApproach]
    solar_events: list[SolarEvent]
    incomplete: list[str]
    cached: bool = False
