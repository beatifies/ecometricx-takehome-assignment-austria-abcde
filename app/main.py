from contextlib import asynccontextmanager
import datetime as dt
from decimal import Decimal
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from fastapi.staticfiles import StaticFiles

from app import db
from app.errors import register_exception_handlers


class HealthResponse(BaseModel):
    status: str
    db: str


class RunCustomer(BaseModel):
    customer_id: int
    status: Literal["succeeded", "failed"]
    last_error: str | None
    attempts: int
    missing_readings: int | None


class RunResponse(BaseModel):
    date: dt.date
    customers: list[RunCustomer]
    missing_readings_total: int


class HourlyUsage(BaseModel):
    hour_start: dt.datetime
    kwh: float
    missing_readings: int


class CustomerUsageResponse(BaseModel):
    customer_id: int
    date: dt.date
    hours: list[HourlyUsage]


LOCAL_TZ = ZoneInfo("America/Los_Angeles")
INTERVALS_PER_HOUR = 4


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init_schema()
    yield


app = FastAPI(title="Meter Data Service", lifespan=lifespan)
register_exception_handlers(app)


@app.get("/health")
def health() -> HealthResponse:
    return {"status": "ok", "db": "ok" if db.ping() else "unreachable"}


@app.get("/runs/{date}", response_model=RunResponse)
def get_run(date: dt.date) -> RunResponse:
    rows = db.run_status(date)
    if not rows:
        raise HTTPException(status_code=404, detail="No results found for this date")

    return RunResponse(
        date=date,
        customers=[
            RunCustomer(
                customer_id=row[0],
                status=row[1],
                last_error=row[2],
                attempts=row[3],
                missing_readings=row[4],
            )
            for row in rows
        ],
        missing_readings_total=rows[0][5],
    )


@app.get("/customers/{customer_id}/usage", response_model=CustomerUsageResponse)
def get_customer_usage(
    customer_id: int,
    date: dt.date,
) -> CustomerUsageResponse:
    readings = db.customer_readings_for_date(customer_id, date)
    if readings is None:
        raise HTTPException(
            status_code=404,
            detail="Customer or successful data not found for this date",
        )

    start = dt.datetime.combine(date, dt.time.min, tzinfo=LOCAL_TZ).astimezone(
        dt.timezone.utc
    )
    end = dt.datetime.combine(
        date + dt.timedelta(days=1), dt.time.min, tzinfo=LOCAL_TZ
    ).astimezone(dt.timezone.utc)
    hourly_totals: dict[dt.datetime, Decimal] = {}
    hourly_counts: dict[dt.datetime, int] = {}
    hour_start = start
    while hour_start < end:
        hourly_totals[hour_start] = Decimal("0")
        hourly_counts[hour_start] = 0
        hour_start += dt.timedelta(hours=1)

    for interval_start, kwh in readings:
        interval_start_utc = interval_start.astimezone(dt.timezone.utc)
        bucket = interval_start_utc.replace(minute=0, second=0, microsecond=0)
        if bucket in hourly_totals:
            hourly_totals[bucket] += kwh
            hourly_counts[bucket] += 1

    hours = [
        HourlyUsage(
            hour_start=bucket.astimezone(LOCAL_TZ),
            kwh=float(hourly_totals[bucket]),
            missing_readings=max(
                0, INTERVALS_PER_HOUR - hourly_counts[bucket]
            ),
        )
        for bucket in hourly_totals
    ]
    return CustomerUsageResponse(customer_id=customer_id, date=date, hours=hours)


app.mount(
    "/",
    StaticFiles(directory=Path(__file__).with_name("static"), html=True),
    name="dashboard",
)
