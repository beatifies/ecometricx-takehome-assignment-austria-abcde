"""Ingestion command.

    python -m ingest --date 2026-11-01

Inside Docker:

    docker compose run --rm app python -m ingest --date 2026-11-01
"""

import argparse
import datetime as dt

from app import db


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="ingest", description="Ingest one day of meter reads.")
    parser.add_argument("--date", required=True, type=dt.date.fromisoformat, help="Local date, YYYY-MM-DD")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    db.init_schema()
    print(f"TODO: ingest reads for {args.date}")


if __name__ == "__main__":
    main()
