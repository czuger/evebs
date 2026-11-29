# Eve industrial tool

A tool for industrials in Eve Online: https://evebs.ieroe.com/

* Comparison between selling and buying prices and costs (giving you the margin you can expect).
* Tools for handling your production list
* A tool for monitoring your sales orders

## Deploy

The stack is defined in [`docker/docker-compose.yml`](docker/docker-compose.yml): two permanent
containers from the same image, `app-eve` (web) and `app-eve-daemon` (background tasks, no
cron needed). PostgreSQL and Redis are external.

The web opens no network port: gunicorn listens on a Unix socket,
`~/services/nginx_proxy/sockets/evebs/evebs.sock` on the host, served by the `nginx-proxy`
container under `/eve/`.

Deployment is driven from the Mac by the [`Makefile`](Makefile): the image (code included) is
built for linux/amd64, sent to the server over ssh (`docker save | docker load`, no registry),
then the containers are restarted. The server folder `/home/ced/python/evebs` only holds
`docker-compose.yml`, `config/production_config.json`, `logs/` and `data/`, mounted into `/app`.

```bash
make deploy        # build, send, install/check the nginx block, migrate, restart
make web           # same, web only and no migration (when the schema does not change)
make rollback      # list the versions on the server; make rollback VERSION=… goes back to one
make data          # send data/manufacturing_tree.json and data/eve_static_data/
make help          # every target, the first install steps and the server-side commands
```

First install: fill in `config/production_config.json` on the server (from
`config/production_config.json.example`: database, `redis_url`, ESI SSO credentials,
`secret_key`, `server_name` / `application_root` / `preferred_url_scheme`), make PostgreSQL and
Redis reachable on the `app-eve` Docker network, then `make image push data`, create and seed
the database on the server (`docker compose run --rm app-eve python
scripts/create_user_and_db.py`, then `scripts/seed_static_data.py --all`), and `make deploy`.

Stopping the daemon lets its current task finish (up to 10 minutes).

## More documentation

* [Architecture and daemon schedule](docs/architecture.md)
* [Local development and tests](docs/development.md)
* [Market forecasting](docs/forecasting.md)
