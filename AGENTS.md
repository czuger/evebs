# Repository Guidelines

## Project Structure

Eve Industrial Tool is a Flask application for EVE Online market and industry workflows. `app.py` starts the app factory in `evebs/`. Flask blueprints live in `evebs/routes/`, SQLAlchemy models in `evebs/models/`, and Jinja templates and browser assets in `evebs/templates/` and `evebs/static/`. The `esi/` package handles EVE API requests. `process/` holds background jobs, `scripts/` holds database utilities, and `data/` holds the manufacturing-tree builder. Alembic revisions live in `migrations/versions/`.

## Build and Run Locally

- `python -m pip install -r requirements-test.txt` installs the application and test dependencies. The Docker image uses Python 3.13.
- Copy `config/dev_config.json.example` to `config/dev_config.json`, set the PostgreSQL and EVE SSO settings, and add a `redis_url` entry. Keep credentials in the local config.
- `python scripts/create_user_and_db.py` creates and migrates the local PostgreSQL database. Use `alembic upgrade head` to update an existing database. `python app.py` starts the Flask development server.
- `docker compose -f docker/docker-compose.yml build app-eve` builds the web image. See `README.md` for the Compose services and scheduled jobs.

## Coding Style and Naming

Follow PEP 8 with four-space indentation, `snake_case` for modules and functions, and `PascalCase` for classes. Keep imports at module scope and catch specific exceptions. Use timezone-aware `datetime.now(UTC)` for new timestamps. Generate migrations with `alembic revision -m "describe the change"`. Use a standalone SQLAlchemy session or `create_db_app()` for database access in job scripts.

## Testing

Place `test_*.py` files in the matching area under `tests/`. Reuse fixtures from `tests/conftest.py` and builders from `tests/factories.py`. Tests clear application tables between cases. Run `python scripts/create_user_and_db.py --test` to prepare the dedicated PostgreSQL test database, then run `pytest`. The test configuration uses `pytest-cov` to report coverage for `evebs`. Run a focused check with `pytest tests/routes/test_items.py`. For browser tests, run `playwright install` before `pytest tests/e2e/`.

## Commits and Pull Requests

Use an imperative commit subject that names the behavior changed, as in “Add a current-reaction-station selector.” In pull requests, summarize the user-visible change, list verification steps, link relevant issues, and include screenshots for UI changes.
