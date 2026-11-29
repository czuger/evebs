[![Build Status](https://travis-ci.org/czuger/evebs.svg?branch=master)](https://travis-ci.org/czuger/evebs)

# Eve industrial tool

A tool for industrials in Eve Online.

The interface is still in beta, but you can try it here: https://evebs.ieroe.com/

This tool contains:

* Comparison between selling and buying prices and costs (giving you the margin you can expect).
* Tools for handling your production list
* A tool for monitoring your sales orders

## Layout

The code is split in three layers under `evebs/`:

* `evebs/core/` — shared by both processes: config, database (`db`, `create_db_app`), models,
  ESI downloads, market calculations and the Redis job protocol (`evebs/core/jobs/`).
* `evebs/web/` — the Flask site (`evebs.web.wsgi:app`). It never runs background work itself:
  a sync button queues a request in Redis and the page shows its progress.
* `evebs/daemon/` — the background daemon (`python -m evebs.daemon`). It runs one task at a
  time: the players' requests first, then its schedule.

Daemon schedule (times in UTC):

| Task | When |
|---|---|
| Market refresh (public orders, Jita prices, blueprint costs, forecast views) | every 15 min; trade hubs only, all regions once an hour |
| Forge market histories | once a night after 03:00 |
| Prophet parameters | after the histories, once a week |
| Prophet forecasts | after the histories, every night |

Long jobs run in slices so a player's sync never waits more than a few minutes. Last run
times are stored in the `last_updates` table and shown on `/admin_tools`, where an admin
can also start any task at once.

## Docker

The stack is defined in [`docker/docker-compose.yml`](docker/docker-compose.yml): two
permanent containers from the same image, `app-eve` (web) and `app-eve-daemon`.
PostgreSQL and Redis are external. No cron is needed.

```bash
cd docker
docker compose up -d --build app-eve app-eve-daemon
docker compose logs -f app-eve-daemon
```

Stopping the daemon lets its current task finish (up to 10 minutes).

### Local development and tests

From the repository root, install the Python dependencies and initialize the test database.

```bash
python -m pip install -e ".[test]"
./docker/dev-environment/create_test_db.sh
EVEBS_CONFIG_FILE=docker/dev-environment/config.json python -m pytest tests/web/routes/test_items.py
```

The script starts PostgreSQL on `127.0.0.1:5436` and Redis on `127.0.0.1:6380`, waits for both services, and applies the Alembic migrations to `evebs_test`. Run it again after adding migrations. The data is stored in Docker volumes.

To initialize the separate `evebs` development database on the same PostgreSQL instance, run `EVEBS_CONFIG_FILE=docker/dev-environment/config.json python scripts/create_user_and_db.py` while the services are up and `EVEBS_TEST_DB` is unset. Pass the same config path when starting the local app.

Run the two processes in two terminals:

```bash
export EVEBS_CONFIG_FILE=docker/dev-environment/config.json
flask --app evebs.web.wsgi run --debug
python -m evebs.daemon -n -v     # -n: serve requests only, no market schedule
```

Other daemon switches: `-o` runs what is due then exits, `-u market_refresh -r all` runs one
task now. Tests use Redis database 15, flushed before each test.

Stop the services with `docker compose -f docker/dev-environment/compose.yaml down`.

## Market forecasting

Forecasting is a two-step pipeline, both reading The Forge (region 10000002) `market_histories`:

1. **Prophet parameters** (`evebs/core/market/compute_prophet_params.py`) analyses each item's
   price history (volatility, trend, outliers, data coverage, a 0-100 reliability score) and
   stores item-tuned Prophet hyper-parameters + a runtime config on
   `eve_items.prophet_parameters` (JSONB, GIN-indexed). Items with fewer than 30 days of
   history are marked `insufficient_data` and skipped.
2. **Prophet forecasts** (`evebs/core/market/market_forecast.py`) fits Prophet for every
   prophet-ready item using its stored params — applying a log transform when
   `runtime_config.log_transform` is set — and writes the 5-day forecast to
   `market_prophet_forecasts`.

The daemon runs both on its schedule. To run them by hand:

```bash
python scripts/compute_prophet_params.py     # refresh per-item Prophet params
python scripts/market_forecast.py -d         # download histories + recompute forecasts
```
