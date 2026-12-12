from contextlib import asynccontextmanager
import datetime as dt
from typing import Literal

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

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


# TODO: GET /customers/{id}/usage?date=YYYY-MM-DD
# TODO: the dashboard (served from here or as its own service, your choice)
