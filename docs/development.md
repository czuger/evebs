# Local development and tests

From the repository root, install the Python dependencies and initialize the test database.

```bash
python -m pip install -e ".[test]"
./docker/dev-environment/create_test_db.sh
EVEBS_CONFIG_FILE=docker/dev-environment/config.json python -m pytest tests/web/routes/test_items.py
```

The script starts PostgreSQL on `127.0.0.1:5436` and Redis on `127.0.0.1:6380`, waits for both
services, and applies the Alembic migrations to `evebs_test`. Run it again after adding
migrations. The data is stored in Docker volumes.

To initialize the separate `evebs` development database on the same PostgreSQL instance, run
`EVEBS_CONFIG_FILE=docker/dev-environment/config.json python scripts/create_user_and_db.py`
while the services are up and `EVEBS_TEST_DB` is unset. Pass the same config path when
starting the local app.

Run the two processes in two terminals:

```bash
export EVEBS_CONFIG_FILE=docker/dev-environment/config.json
flask --app evebs.web.wsgi run --debug
python -m evebs.daemon -n -v     # -n: serve requests only, no market schedule
```

Other daemon switches: `-o` runs what is due then exits, `-u market_refresh -r all` runs one
task now. Tests use Redis database 15, flushed before each test.

Stop the services with `docker compose -f docker/dev-environment/compose.yaml down`.
