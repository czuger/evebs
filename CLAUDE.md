# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Development rules

- Do not commit unless asked for.
- All imports must be at the top of the file. Never import inside functions, methods, or conditional blocks.
- Avoid local imports. Follow PEP 8 (four-space indentation, `snake_case` modules/functions, `PascalCase` classes).
- Keep credentials in the local config files only.
- NO MONKEYPATCHING EVER
- No broad exception handling — never `except Exception` (or bare `except`). Catch specific exception types (e.g. `EsiError`, `ValueError`).
- Never use `datetime.utcnow()` (deprecated). Use timezone-aware `datetime.now(UTC)` (`from datetime import UTC, datetime`); for column defaults use `default=lambda: datetime.now(UTC)`.
- Standalone scripts (`scripts/`) and the daemon must NOT build the web app (`evebs.web.app.create_app()`). That imports every blueprint, some of which open web log files at import time (e.g. `logs/timings.log`) and fail under a script's user/permissions in production. Instead use `from evebs.core.db import create_db_app` and `with create_db_app().app_context(): ...` for DB access, and do not call `setup_logging()` (it also opens `logs/timings.log`); use `setup_process_logging('<script>')` (writes `logs/<script>.log` + stdout).
- Respect the layers (enforced by `tests/test_layers.py`): `evebs/core` imports neither `evebs.web` nor `evebs.daemon` (Flask only in `core/db.py`, `flask_login` only for `UserMixin`); `evebs/web` never imports `evebs.daemon`, prophet or pandas; `evebs/daemon` never imports `evebs.web` or Flask; prophet/pandas only in the three `core/market` forecast modules; no `subprocess` anywhere in `evebs/`.
- The web app never runs slow or background work inline (no ESI calls in a request, no subprocess): it queues a request with `evebs.web.daemon_view.request_sync(kind)` and the daemon carries it out.
- When using argparse always add shortcuts for switches (e.g. `--tests` / `-t`).
- Avoid environment variables for runtime config; use script switches instead.
- Always use `alembic revision -m "..."` to generate a new migration.
- Refresh materialized views with plain `REFRESH MATERIALIZED VIEW <name>` — never `CONCURRENTLY`. It briefly takes an ACCESS EXCLUSIVE lock but needs no unique index and runs inside the normal session transaction (`db.session.execute(...)` + `commit()`), with no AUTOCOMMIT connection.

## Overview

Eve Industrial Tool — a Flask web app for Eve Online players to track market margins, manage production lists, and monitor sales orders, plus a background daemon. The two run side by side as permanent processes and talk only through Redis.

- **Language**: Python 3 (the Docker image uses Python 3.13)
- **Framework**: Flask with SQLAlchemy, PostgreSQL only (dev, test and prod; JSONB and materialized views are required)
- **Auth**: Eve Online SSO (OAuth 2.0 via Eve ESI)
- **Templates**: Jinja2 HTML (Bootstrap 5.3 via CDN)
- **Redis** is required: the request queue and daemon state between web and daemon; configured via `redis_url` in the config JSON. Tests always use Redis database 15.

## Common Commands

Local setup: copy `config/dev_config.json.example` to `config/dev_config.json` and set the PostgreSQL, EVE SSO and `redis_url` entries.

```bash
# Install dependencies (app + test)
pip install -e ".[test]"

# Create and migrate the local database (-t/--test: the *_test database, run before pytest)
python scripts/create_user_and_db.py
python scripts/create_user_and_db.py --test

# Build the Docker image (web `app-eve` + daemon `app-eve-daemon`) for the server, and deploy it
make image                          # make deploy: build, ship over ssh, nginx, migrate, restart; make help

# Run the development server and the daemon (two terminals)
flask --app evebs.web.wsgi run --debug
python -m evebs.daemon -n -v        # -n/--no-schedule: requests only; -o/--once: run what is due then exit
python -m evebs.daemon -u market_refresh -r all   # run one scheduled task now and exit

# Local PostgreSQL + Redis in Docker: prefix commands with
#   EVEBS_CONFIG_FILE=docker/dev-environment/config.json

# Run all tests
pytest

# Run a single test file
pytest tests/web/routes/test_items.py

# Run a single test
pytest tests/web/routes/test_items.py::TestItemShow::test_200_for_existing_slug

# Run e2e tests (requires `playwright install` first)
pytest tests/e2e/

# Generate a new migration
alembic revision -m "describe the change"

# Apply migrations
alembic upgrade head

# Utility scripts
python scripts/seed_static_data.py           # --all also prunes eve_items (see below)
```

`seed_static_data.py --all` (or `--prune-items`) prunes `eve_items` down to items that are
blueprints, manufacturable, reaction-involved, or input materials of those blueprints
(keep-set computed from `blueprints.jsonl`); everything else and its FK-dependent rows
(public_trade_orders, sales_finals, user_assets, production/sale lists, etc.) are deleted.

## Architecture

Three layers under `evebs/`, two processes:

### Core (`evebs/core/`) — shared by web and daemon

- **`config.py`**: reads `config/dev_config.json` (development) or `config/production_config.json` (production, `FLASK_ENV=production`); `EVEBS_CONFIG_FILE` points to another file. `database.host` is required (PostgreSQL only). `EVEBS_TEST_DB=1` appends `_test` to the DB name and switches Redis to database 15 (handled by `tests/conftest.py`). `BASE_DIR` is the repo root, `DATA_DIR` its `data/`.
  - Logging: `setup_logging()` (web) writes JSON to `logs/evebs.log` + stdout; `setup_process_logging(name)` (daemon, scripts) writes `logs/<name>.log` + stdout; `set_logger(name)` an isolated named logger.
- **`db.py`**: the SQLAlchemy `db` singleton and `create_db_app()` — a minimal config+DB Flask app for the daemon and scripts (no blueprints).
- **`redis_client.py`**: `connect()` — the only place a Redis client is created.
- **`models/`**: `tables/` (one file per model), `views/` (read-only SQL views: `UserSaleOrderDetail`, `UserIndustryCost`, `JitaPriceSpread`), `materialized_views/` (`JitaMinPrice`, `JitaPriceForecastLinearRegression`, `JitaVolumeForecastLinearRegression`). Views are defined in migrations, never migrated from the model; they carry `__table_args__ = {'info': {'is_view': True}}`.
- **`esi/`**: `client.py` — `EsiClient` with pagination (`get_all_pages()`), retry on transient errors, OAuth token refresh; all calls hit `https://esi.evetech.net/latest/`. Downloaders: `download_public_orders/` (all regions or trade hubs), `download_market_histories.py` (per region/type into `market_histories`), `download_universe_stations.py`, `download_universe_structures.py`, and the per-character `download_my_orders.py`, `download_my_assets.py`, `download_my_industry_jobs.py`, `location.py` (`sync_location`).
- **`market/`**: market calculations — `update_blueprints.py` (blueprints from `data/manufacturing_tree.json` + `manufacturing_cost`), `update_jita_min_prices.py` (refreshes `jita_min_prices`), `update_price_forecasts.py` (`jita_price_forecasts` table + the linear-regression MVs), `update_prophet_forecasts.py` (≥90-day Prophet tier of that table), `compute_prophet_params.py` (per-item Prophet params on `eve_items.prophet_parameters`), `market_forecast.py` (Prophet 5-day forecasts into `market_prophet_forecasts`). The two Prophet jobs also expose `*_slice(after_id, size)` so the daemon can run them in slices.
- **`jobs/`**: the Redis protocol between web and daemon (keys prefixed `evebs:`):
  - `requests.py` — a request is a hash `req:{id}` (`waiting` → `running` → `done`/`failed`, expires 24 h after it ends). `submit()` never queues a duplicate: one open request per (kind, character). Finished requests are pushed to `notify:{user}`; the web flashes their message once. `recover_running()` requeues a request left running by a crash once, then fails it. Submitting rings `daemon:wake`, which the idle daemon BLPOPs.
  - `kinds.py` — user kinds (`assets_sync`, `orders_sync`, `industry_jobs_sync`, `location_sync`) and scheduled kinds (`market_refresh`, `market_histories`, `prophet_params`, `market_forecast`) with their French labels.
  - `state.py` — `daemon:lock` (one daemon at a time, 60 s TTL renewed every 15 s by a heartbeat thread) and the `daemon:state` hash shown on the admin page; `journal.py` — last 200 tasks; `control.py` — admin "run now" flags (`daemon:force:{kind}`), the 5-min pause after a scheduled task fails (`daemon:backoff:{kind}`), and slice cursors (`daemon:campaign:{kind}`).

### Web (`evebs/web/`) — `evebs.web.wsgi:app` (gunicorn)

- **`app.py`**: `create_app()` — config, `db`, `login_manager` (with the user loader), Jinja helpers, daemon view, blueprints, error pages, `ProxyFix` + `APPLICATION_ROOT` prefix stripping.
- **`blueprints.py`**: registers every route group; **`routes/`**: one Blueprint per resource group; **`templates/`** (shared partials in `shared/`); **`static/`**.
- **`daemon_view.py`**: the web side of the daemon — `request_sync(kind)` (queue + flash), Jinja globals `daemon_running()` (drives the "daemon down" banner) and `open_request(kind)`, and `overview()` / `force()` for `/admin_tools`.
- **`routes/daemon_requests.py`**: `GET /requests/<id>` (JSON status, owner or admin only) polled by `static/js/request_status.js` through the `shared/_request_status.html` macro (reloads the page when done), and the hook that flashes finished requests.
- **`helpers.py`**: Jinja globals (`print_isk`, `print_pcent`, `print_volume`…); **`utils.py`** / **`simple_pagination.py`**: `SimplePagination`; **`extensions.py`**: `login_manager`.

### Daemon (`evebs/daemon/`) — `python -m evebs.daemon`

One thread, one task at a time, modelled on `~/python/perso/bourso`:
- **`daemon.py`**: the loop (`run`, `step`, `wait`, `run_until_idle`). Each turn runs the most urgent unit, records it (request status, journal, `LastUpdate`), and when idle waits for the next due task or a request (at most 5 min). Expected failures (`EsiError`, `RequestException`, `SQLAlchemyError`, `ValueError`, `KeyError`, `RuntimeError`, `OSError`) fail the unit and the loop goes on; anything else crashes the process and Docker restarts it. Survives Redis outages with a growing retry delay.
- **`planner.py`**: players' requests first (oldest first), then due scheduled tasks.
- **`schedule.py`** (pure): `market_refresh` every 15 min (all regions once an hour, trade hubs otherwise); `market_histories` once a night after `forecast_hour` (03:00 UTC); then `prophet_params` if ≥ 7 days old; then `market_forecast`. Last runs live in the `last_updates` table, so the schedule survives a Redis flush. A task paused after a failure is skipped unless an admin forces it.
- **`units.py`**: what each kind does (`DEFAULT_UNITS`); the two Prophet jobs run in slices (500 / 200 items) with a Redis cursor so a player's sync never waits long.
- **`cli.py`**: switches `-o/--once`, `-q/--requests-only`, `-n/--no-schedule`, `-u/--unit`, `-r/--regions`, `-i/--market-interval`, `-F/--forecast-hour`, `-v/--verbose`. Takes the lock (exits 1 if another daemon holds it) and starts the heartbeat. The first SIGTERM finishes the current task, the second exits at once.

### Scripts (`scripts/`)

Manual entry points for core jobs (each with `create_db_app()` and `setup_process_logging`): `update_blueprints.py`, `update_jita_min_prices.py`, `update_price_forecasts.py`, `update_prophet_forecasts.py`, `compute_prophet_params.py`, `market_forecast.py`, `download_public_orders.py`, `download_market_histories.py`, `download_universe_stations.py`, `download_universe_structures.py`, plus `create_user_and_db.py` and `seed_static_data.py`.

### Other

- **`migrations/versions/`**: Alembic revisions.
- Config files (not in git): `config/dev_config.json` and `config/production_config.json`, copied from the `.example` files.

### Data Pipeline (`data/`)

`data/build_manufacturing_tree.py` reads raw EVE SDE files from `data/eve_static_data/` and produces `data/manufacturing_tree.json` — a recursive bill-of-materials tree for all manufacturing and reaction blueprints. `evebs/core/market/update_blueprints.py` consumes this file to populate the DB.

### Authentication

Eve SSO OAuth flow in `evebs/web/routes/auth.py`. Credentials from config JSON under `esi.client_id` / `esi.secret_key`.

## Key Data Model

- **`EveItem`**: An in-game item. `slug` is used for URL-friendly IDs. `base_item=True` marks raw materials. After seeding, `eve_items` is pruned (by `seed_static_data.py`) to only blueprints, manufacturable/reaction products, and their input materials.
- **`Blueprint`**: Crafting recipe. Key fields: `produced_type_id`, `nb_runs`, `prod_qtt`, `activity_type` (`manufacturing`/`reaction`/etc.), `manufacturing_cost`, and `manufacturing_tree` (JSON — recursive BOM, top-level keys are direct materials used in cost calculation; nested `chain` is for display only).
- **`BlueprintModification`**: Per-user ME/TE bonuses on a blueprint.
- **`UniverseSystem`**: Solar system. `trade_hub=True` marks market hubs; Jita is system ID `30000142`.
- **`UniverseRegion` / `UniverseConstellation` / `UniverseSystem` / `UniverseStation` / `UniverseStructure` / `UnknownStructure`**: Full universe hierarchy.
- **`User`**: Eve character. JSON columns: `buy_order_filtering`, `sell_orders_filtering`, `industry_modifications` (per-activity SCI/SCC/structure tax rates in plain %, plus `current_industry_station`: the default location for Components-to-buy stock deduction), `sales_taxes` (broker fee, sales tax, safety margin). Many-to-many with `EveItem` (watched items), `UniverseSystem` (trade hubs), `Blueprint` (owned blueprints).
- **`PublicTradeOrder`**: Live market orders downloaded from ESI.
- **`SalesFinal`**: Historical completed sales at Jita.
- **`UserSaleOrder`**: User's own active sell orders.
- **`BpcAsset` / `BpcAssetsStation`**: Blueprint copy assets per user/station.
- **`ProductionList` / `InventionList` / `CopyList`**: User production planning lists.
- **`IndustryJob`**: Active industry jobs downloaded from ESI.
- **`JitaMinPrice`**: Postgres **materialized view** `jita_min_prices` — one row per item type with `min_sell_price` (P10 Jita ask over `public_trade_orders`). Refreshed by `evebs/core/market/update_jita_min_prices.py`. View-backed model under `evebs/core/models/materialized_views/`.
- **`JitaPriceForecast`**: Regular table `jita_price_forecasts` — one row per item type with `price_forecast_3d` (3-day Jita price forecast) and `method` (`prophet`/`linear`/`min_price`). Built by `evebs/core/market/update_price_forecasts.py` (SQL) and upgraded for the ≥90-day tier by `evebs/core/market/update_prophet_forecasts.py` (Prophet).
- **`JitaPriceForecastLinearRegression`** / **`JitaVolumeForecastLinearRegression`**: Postgres **materialized views** `jita_price_forecast_linear_regression` / `jita_volume_forecast_linear_regression` — one row per (item, forecast_date) for the next 3 days. Each item is fitted with **two** linear regressions (`regr_*`) over Jita `sales_finals`: a **7-day** and a **30-day** training window (the price MV regresses the volume-weighted daily price `SUM(volume*price)/SUM(volume)`, the volume MV the daily `SUM(volume)`). Columns `forecast_7d`/`forecast_30d` (each window's daily forecast), `spread` (`|forecast_30d − forecast_7d|`) / `spread_percent` (rel. to 30d, abs), and per-window `slope_*`/`intercept_*`/`r2_*`/`n_*`/`confidence_*` (`confidence_7d`: high r²≥0.85 & n≥5 / medium r²≥0.60 & n≥3; `confidence_30d`: high n≥20 / medium n≥10). Refreshed by `evebs/core/market/update_price_forecasts.py`. Both shown on the `/price_forecasts` screen — list at the +3d horizon (both windows + spread + confidences), per-item detail with dual-window charts.
- **`JitaPriceSpread`**: Read-only SQL view `jita_price_spreads` joining `jita_min_prices` + `jita_price_forecasts` + `eve_items` — `spread`/`spread_pcent` (forecast vs current), `direction` (`up`/`down`/`flat`, ±2% band) and `is_hard` (|spread| ≥ 10%). Shown on the `/price_spreads` page.
- **`BuyOrdersAnalytic`**: Per-item/hub computed buy-order analytics.
- **`EveItemsSavedList`**: User-saved item ID lists (JSON column).
- **`LastUpdate`**: Last completion time of each scheduled daemon task (`market_refresh`, `market_refresh_all`, `market_histories`, `prophet_params`, `market_forecast`); drives the daemon schedule and the admin page.
- **SQL views** (`UserSaleOrderDetail`, `UserIndustryCost`, `JitaPriceSpread`) and the **materialized view** `jita_min_prices` (`JitaMinPrice`): defined in migrations, never migrated directly.

## Tests

Tests live under `tests/` mirroring the source layout: `tests/core/` (`esi/`, `market/`, `jobs/`), `tests/web/` (`routes/`, `templates/`), `tests/daemon/`, `tests/e2e/`, `tests/scripts/`, and `tests/test_layers.py` (import rules between layers). Name files `test_*.py` and place them in the matching area. `pytest-cov` reports coverage for `evebs`.

`tests/conftest.py` sets `EVEBS_TEST_DB=1` before any import, creates a session-scoped app, truncates all non-view tables before each test via `_truncate` (autouse) and flushes Redis database 15 (autouse `redis` fixture). Key fixtures: `db`, `redis`, `client`, `user`, `admin_user`, `auth_client`, `admin_client`. With the local Docker services, run `EVEBS_CONFIG_FILE=docker/dev-environment/config.json pytest`.

Daemon tests (`tests/daemon/`) use `fakes.py` (`FakeClock`, a `Recorder` of fake units) passed into `Daemon(...)` — no monkeypatching; they run against the real test Redis and PostgreSQL.

`tests/factories.py` contains simple factory helpers (`make_item`, `make_blueprint`, `make_universe_system`, `make_trade_hub`, etc.) that take a live `db` and return flushed (not committed) objects.

E2E tests (`tests/e2e/`) use Playwright with a live Werkzeug server on port 5099. The `auth_page` fixture injects a session cookie to bypass SSO. Install Playwright browsers once with `playwright install`.

## Commits and Pull Requests

- Commit subjects are imperative and name the behavior changed (e.g. "Add a current-reaction-station selector.").
- PR descriptions summarize the user-visible change, list verification steps, link relevant issues, and include screenshots for UI changes.
