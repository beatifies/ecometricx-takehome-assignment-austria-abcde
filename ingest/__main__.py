"""Ingestion command.

    python -m ingest --date 2026-11-01

Inside Docker:

    docker compose run --rm app python -m ingest --date 2026-11-01
"""

import argparse
import datetime as dt
import sys

import psycopg

from app import db
from app.config import UTILITY_API_BASE_URL
from ingest.client import FetchError, UtilityApiClient
from ingest.storage import expected_readings, store_failure, store_success


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="ingest", description="Ingest one day of meter reads.")
    parser.add_argument("--date", required=True, type=dt.date.fromisoformat, help="Local date, YYYY-MM-DD")
    parser.add_argument(
        "--all",
        action="store_true",
        help="Fetch every customer, including those that already succeeded",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> None:
    args = parse_args(argv)
    try:
        db.init_schema()
    except psycopg.Error as exc:
        print(f"ERROR: could not initialize database: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc

    try:
        with UtilityApiClient(UTILITY_API_BASE_URL) as client:
            try:
                customers = client.get_customers()
            except FetchError as exc:
                print(
                    f"ERROR: could not fetch customer list: {exc}. Nothing was written.",
                    file=sys.stderr,
                )
                raise SystemExit(1) from exc

            try:
                customer_rows = [
                    (customer.id, customer.meter_id, customer.city)
                    for customer in customers
                ]
                db.upsert_customers(customer_rows)
            except psycopg.Error as exc:
                print(f"ERROR: could not save customer list: {exc}", file=sys.stderr)
                raise SystemExit(1) from exc

            fetch_ids = set(db.customer_ids_to_fetch(args.date, args.all))
            to_fetch = [customer for customer in customers if customer.id in fetch_ids]
            skipped = len(customers) - len(to_fetch)
            succeeded = 0
            failed = 0
            print(
                f"Ingest {args.date}: expected "
                f"{expected_readings(args.date)} readings per customer"
            )
            print(
                f"Customers: {len(customers)} total, "
                f"{len(to_fetch)} to fetch, {skipped} skipped"
            )
            for customer in to_fetch:
                try:
                    result = client.get_reads(customer.id, args.date)
                except FetchError as exc:
                    failed += 1
                    store_failure(
                        customer.id,
                        args.date,
                        exc.attempts,
                        exc.message,
                    )
                    print(f"FAILED customer {customer.id}: {exc}", file=sys.stderr)
                else:
                    readings_count, missing_readings = store_success(
                        customer.id,
                        customer.meter_id,
                        args.date,
                        result.attempts,
                        result.reads,
                    )
                    succeeded += 1
                    print(
                        f"Fetched customer {customer.id}: "
                        f"{readings_count} unique readings, "
                        f"{missing_readings} missing"
                    )

    except psycopg.Error as exc:
        print(f"ERROR: database operation failed: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc

    print(f"Result: {succeeded} succeeded, {failed} failed")
    print(
        "Missing readings (customers with data): "
        f"{db.missing_readings_total(args.date)}"
    )


if __name__ == "__main__":
    main()
