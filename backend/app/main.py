import csv
import io
from datetime import date

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from .config import settings
from .services import SpaceMonitorService

app = FastAPI(title="Space Monitor API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[item.strip() for item in settings.cors_origins.split(",")],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
service = SpaceMonitorService()


@app.get("/api/health")
async def health():
    return {"status": "ok"}


@app.get("/api/period")
async def period(
    start: str = Query(..., description="Start date YYYY-MM-DD"),
    end: str = Query(..., description="End date YYYY-MM-DD"),
):
    try:
        return await service.fetch_period(start, end)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.get("/api/export.csv")
async def export_csv(
    start: str = Query(...),
    end: str = Query(...),
):
    try:
        data = await service.fetch_period(start, end)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["date", "event_type", "name", "distance_km", "distance_ld", "velocity_km_s", "severity"])
    for approach in data.close_approaches:
        writer.writerow([
            approach.date,
            "asteroid",
            approach.name,
            approach.distance_km,
            approach.distance_ld,
            approach.velocity_km_s,
            "hazardous" if approach.hazardous else "",
        ])
    for event in data.solar_events:
        writer.writerow([event.date, event.type, event.title, "", "", "", event.severity])
    output.seek(0)
    return StreamingResponse(
        iter([output.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=space-monitor-{start}-{end}.csv"},
    )
