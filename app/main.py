from fastapi import FastAPI

from app import db

app = FastAPI(title="Meter Data Service")


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "db": "ok" if db.ping() else "unreachable"}


# TODO: GET /runs/{date}
# TODO: GET /customers/{id}/usage?date=YYYY-MM-DD
# TODO: the dashboard (served from here or as its own service, your choice)
