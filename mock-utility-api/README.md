# Mock utility API

Provided by EcoMetricx. A small fake of a utility's meter-data API. It is unreliable on purpose, and the top of `mock/app.py` lists exactly how.

Please don't change this folder. Build your service so it copes with the mock as it is. We run your code against the default settings.

`docker compose up --build` builds and starts it for you. API docs: http://localhost:8080/docs

You may change these settings in `.env` while you build and test. After a change, run `docker compose up -d mock-utility-api`:

| Setting | Default | What it does |
| --- | --- | --- |
| `FAIL_503_RATE` | `0.10` | Share of requests that fail with 503 |
| `DUPLICATE_RATE` | `0.01` | Share of reads sent twice in one response |
| `CORRECTIONS_ENABLED` | `true` | Send corrected reads (revision 2) from the second fetch on |

`docker compose restart mock-utility-api` resets the mock's memory of earlier fetches, but does not apply `.env` changes. Applying a `.env` change with `docker compose up -d mock-utility-api` also resets it, because the container is created again.
