from contextlib import asynccontextmanager

from fastapi import FastAPI
from pydantic import BaseModel

from app import db
from app.errors import register_exception_handlers


class HealthResponse(BaseModel):
    status: str
    db: str


@asynccontextmanager
async def lifespan(_: FastAPI):
    db.init_schema()
    yield


app = FastAPI(title="Meter Data Service", lifespan=lifespan)
register_exception_handlers(app)


@app.get("/health")
def health() -> HealthResponse:
    return {"status": "ok", "db": "ok" if db.ping() else "unreachable"}


# TODO: GET /runs/{date}
# TODO: GET /customers/{id}/usage?date=YYYY-MM-DD
# TODO: the dashboard (served from here or as its own service, your choice)
