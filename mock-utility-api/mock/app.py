"""Mock utility interval-data API for the EcoMetricx take-home.

It is unreliable on purpose. Read this file if you like: nothing here is a
secret, and your service should cope with everything it does.

What it does wrong, at the default settings:

- About 10% of requests fail with HTTP 503 (FAIL_503_RATE).
- About 1% of reads come back twice in the same response (DUPLICATE_RATE).
- Some customer-days are corrected later: from the second time you fetch the
  same customer and date, a few reads come back with a new value and
  revision 2. The mock counts fetches in memory; restarting it resets them.
- Some customer-days have missing intervals (gaps). They are missing on every
  fetch: they are real gaps, not errors.

Data is the same on every start (fixed seed). Only the 503s and duplicates are
random per request.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import os
import random
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

LOCAL_TZ = ZoneInfo("America/Los_Angeles")
UTC = dt.timezone.utc

NUM_CUSTOMERS = int(os.getenv("NUM_CUSTOMERS", "100"))
DATA_START = dt.date(2026, 10, 28)
DATA_END = dt.date(2026, 11, 4)
SEED = 20261210

FAIL_503_RATE = float(os.getenv("FAIL_503_RATE", "0.10"))
DUPLICATE_RATE = float(os.getenv("DUPLICATE_RATE", "0.01"))
CORRECTIONS_ENABLED = os.getenv("CORRECTIONS_ENABLED", "true").lower() == "true"

_fault_rng = random.Random(int(os.environ["FAULT_SEED"])) if os.getenv("FAULT_SEED") else random.Random()

# How many times each (customer_id, date) was fetched. Corrections start at 2.
fetch_counts: dict[tuple[int, str], int] = {}

CITIES = ["San Jose", "Sunnyvale", "Palo Alto", "Gilroy", "Morgan Hill"]


# --------------------------------------------------------------------------
# Deterministic data
# --------------------------------------------------------------------------


def _rng(*parts: object) -> random.Random:
    key = ":".join(str(p) for p in (SEED, *parts)).encode()
    return random.Random(int.from_bytes(hashlib.sha256(key).digest()[:8], "big"))


def customer(cid: int) -> dict:
    r = _rng("customer", cid)
    return {"id": cid, "meter_id": f"MTR-{100000 + cid * 37:06d}", "city": CITIES[r.randrange(len(CITIES))]}


def local_day_bounds_utc(day: dt.date) -> tuple[dt.datetime, dt.datetime]:
    start = dt.datetime(day.year, day.month, day.day, tzinfo=LOCAL_TZ)
    nxt = day + dt.timedelta(days=1)
    end = dt.datetime(nxt.year, nxt.month, nxt.day, tzinfo=LOCAL_TZ)
    return start.astimezone(UTC), end.astimezone(UTC)


def _shape(local_hour: float) -> float:
    # Residential profile: low at night, morning bump, evening peak.
    if 6 <= local_hour < 9:
        return 0.9
    if 9 <= local_hour < 16:
        return 0.6
    if 16 <= local_hour < 21:
        return 1.4
    if 21 <= local_hour < 23:
        return 0.8
    return 0.35


def base_reads(cid: int, day: dt.date) -> list[dict]:
    """Reads before duplicates and corrections. Same result on every call."""
    r = _rng("reads", cid, day.isoformat())
    scale = _rng("scale", cid).uniform(0.08, 0.35)
    start, end = local_day_bounds_utc(day)
    reads, t = [], start
    while t < end:
        local = t.astimezone(LOCAL_TZ)
        kwh = scale * _shape(local.hour + local.minute / 60) * r.uniform(0.75, 1.25)
        reads.append({"interval_start": t, "kwh": round(kwh, 3), "revision": 1})
        t += dt.timedelta(minutes=15)

    g = _rng("gaps", cid, day.isoformat())
    if g.random() < 0.10:  # drop 1 to 4 intervals
        for idx in sorted(g.sample(range(len(reads)), g.randint(1, 4)), reverse=True):
            reads.pop(idx)
    return reads


def apply_corrections(cid: int, day: dt.date, reads: list[dict]) -> list[dict]:
    c = _rng("correction", cid, day.isoformat())
    if c.random() >= 0.10:
        return reads
    out = [dict(x) for x in reads]
    for i in c.sample(range(len(out)), min(len(out), c.randint(1, 3))):
        factor = c.uniform(0.5, 0.8) if c.random() < 0.5 else c.uniform(1.2, 1.5)
        out[i]["kwh"] = round(out[i]["kwh"] * factor, 3)
        out[i]["revision"] = 2
    return out


# --------------------------------------------------------------------------
# API
# --------------------------------------------------------------------------


class ErrorDetail(BaseModel):
    detail: str


class Customer(BaseModel):
    id: int
    meter_id: str
    city: str


class Read(BaseModel):
    interval_start: str = Field(description="Start of the 15-minute interval, UTC, ISO 8601 with Z")
    kwh: float = Field(description="Energy used in the interval, kWh")
    revision: int = Field(description="1 = original; 2 = corrected value for the same interval")


class ReadsResponse(BaseModel):
    customer_id: int
    meter_id: str
    date: str = Field(description="Local California date (America/Los_Angeles)")
    interval_minutes: int
    unit: str
    reads: list[Read]


app = FastAPI(
    title="Mock Utility Interval Data API",
    version="2.0.0",
    description=(
        "Fake utility API for the EcoMetricx take-home. Unreliable on purpose: some requests "
        "fail with 503, some reads are duplicated, and some days are corrected on a later fetch "
        "(revision 2). `date` is a local California date; `interval_start` is always UTC."
    ),
)

UNAVAILABLE = {503: {"model": ErrorDetail, "description": "Temporarily unavailable. Try again."}}


@app.middleware("http")
async def random_503(request: Request, call_next):
    if request.url.path.startswith("/customers") and _fault_rng.random() < FAIL_503_RATE:
        return JSONResponse(status_code=503, content={"detail": "Service Unavailable"})
    return await call_next(request)


@app.get("/health", tags=["meta"])
def health() -> dict:
    return {"status": "ok"}


@app.get("/customers", response_model=list[Customer], tags=["customers"], responses=UNAVAILABLE)
def list_customers() -> list[dict]:
    return [customer(i) for i in range(1, NUM_CUSTOMERS + 1)]


@app.get(
    "/customers/{customer_id}/reads",
    response_model=ReadsResponse,
    tags=["reads"],
    responses={404: {"model": ErrorDetail, "description": "Unknown customer or date"}, **UNAVAILABLE},
)
def get_reads(customer_id: int, date: dt.date = Query(..., description="Local date, YYYY-MM-DD")) -> dict:
    if not 1 <= customer_id <= NUM_CUSTOMERS:
        raise HTTPException(status_code=404, detail="Customer not found")
    if not DATA_START <= date <= DATA_END:
        raise HTTPException(status_code=404, detail=f"No data for {date}. Available: {DATA_START} to {DATA_END}")

    key = (customer_id, date.isoformat())
    fetch_counts[key] = fetch_counts.get(key, 0) + 1
    reads = base_reads(customer_id, date)
    if CORRECTIONS_ENABLED and fetch_counts[key] >= 2:
        reads = apply_corrections(customer_id, date, reads)

    out = []
    for x in reads:
        item = {"interval_start": x["interval_start"].strftime("%Y-%m-%dT%H:%M:%SZ"), "kwh": x["kwh"], "revision": x["revision"]}
        out.append(item)
        if _fault_rng.random() < DUPLICATE_RATE:
            out.append(dict(item))
    return {
        "customer_id": customer_id,
        "meter_id": customer(customer_id)["meter_id"],
        "date": date.isoformat(),
        "interval_minutes": 15,
        "unit": "kWh",
        "reads": out,
    }
