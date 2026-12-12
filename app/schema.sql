CREATE TABLE IF NOT EXISTS customers (
    id integer PRIMARY KEY,
    meter_id text NOT NULL UNIQUE,
    city text NOT NULL
);

CREATE TABLE IF NOT EXISTS readings (
    meter_id text NOT NULL REFERENCES customers (meter_id),
    interval_start timestamptz NOT NULL, 
    kwh numeric(12, 3) NOT NULL,
    revision smallint NOT NULL CHECK (revision >= 1),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (meter_id, interval_start)
);

CREATE TABLE IF NOT EXISTS fetch_status (
    customer_id integer NOT NULL REFERENCES customers (id),
    local_date date NOT NULL,
    status text NOT NULL CHECK (status IN ('succeeded', 'failed')),
    attempts integer NOT NULL CHECK (attempts >= 1),
    last_error text,
    last_attempt_at timestamptz NOT NULL,
    last_success_at timestamptz,
    readings_count integer CHECK (readings_count IS NULL OR readings_count >= 0),
    missing_readings integer CHECK (
        missing_readings IS NULL OR missing_readings >= 0
    ),
    PRIMARY KEY (customer_id, local_date)
);
