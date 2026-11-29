# Architecture

The code is split in three layers under `evebs/`:

* `evebs/core/` — shared by both processes: config, database (`db`, `create_db_app`), models,
  ESI downloads, market calculations and the Redis job protocol (`evebs/core/jobs/`).
* `evebs/web/` — the Flask site (`evebs.web.wsgi:app`). It never runs background work itself:
  a sync button queues a request in Redis and the page shows its progress.
* `evebs/daemon/` — the background daemon (`python -m evebs.daemon`). It runs one task at a
  time: the players' requests first, then its schedule.

## Daemon schedule

Times in UTC:

| Task | When |
|---|---|
| Market refresh (public orders, Jita prices, blueprint costs, forecast views) | every 15 min; trade hubs only, all regions once an hour |
| Forge market histories | once a night after 03:00 |
| Prophet parameters | after the histories, once a week |
| Prophet forecasts | after the histories, every night |

Long jobs run in slices so a player's sync never waits more than a few minutes. Last run
times are stored in the `last_updates` table and shown on `/admin_tools`, where an admin
can also start any task at once.
