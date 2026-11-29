# Deployment to nuc150 (Intel, Debian): the Docker image is built here for linux/amd64, then sent
# alone over ssh (docker save | docker load), with no code and no registry. The server folder
# $(REMOTE) only holds docker-compose.yml, config/production_config.json, logs/ and data/.
# The containers are then restarted over ssh with "docker compose": see "make help".

HOST     ?= nuc150
REMOTE   ?= /home/ced/python/evebs
IMAGE    := evebs
PLATFORM := linux/amd64
NETWORK  := app-eve
VERSION  := $(shell date -u +%Y%m%d-%H%M%S)
# Server's nginx proxy: folder of the sockets, mounted in its container as /sockets, and folder of
# the "location" blocks included by its server{}.
SOCKETS         ?= $(or $(DEPLOY_SOCKET_DIR),/home/ced/services/nginx_proxy/sockets)
NGINX_CONF_DIR  ?= $(or $(DEPLOY_NGINX_CONF_DIR),/home/ced/services/nginx_proxy/sites/apps)
NGINX_CONTAINER ?= $(or $(DEPLOY_NGINX_CONTAINER),nginx-proxy)
NGINX_CONF      := $(NGINX_CONF_DIR)/evebs.conf
# Newest dated tag of the local image (the one from "make image")
LAST_VERSION     = $(shell docker image ls $(IMAGE) --format '{{.Tag}}' | grep -E '^[0-9]{8}-[0-9]{6}$$' | sort -r | head -1)

.DEFAULT_GOAL := deploy
.PHONY: deploy web image push migrate restart rollback data nginx help
# Services restarted by "make restart": empty, all of them; "make web" only puts the web there.
SERVICES ?=

deploy: image push nginx migrate restart

# Like "make deploy", but only the web moves to the new image and no migration runs: the daemon
# goes on with its current task on the old one. Only if the database schema does not change
# (otherwise the old daemon would run on a newer schema): "make deploy" in that case.
web: SERVICES = app-eve
web: image push nginx restart

# Built for the server's processor, not the Mac's (arm64), and checked afterwards: a builder with
# no emulator would silently produce the local architecture.
image:
	docker build --pull --platform $(PLATFORM) -f docker/Dockerfile -t $(IMAGE):latest -t $(IMAGE):$(VERSION) .
	@arch=$$(docker image inspect --format '{{.Architecture}}' $(IMAGE):$(VERSION)); \
	if [ "$$arch" != "$(lastword $(subst /, ,$(PLATFORM)))" ]; then \
		echo "image built for $$arch, the server expects $(PLATFORM)" >&2; exit 1; \
	fi; \
	echo "image $(IMAGE):$(VERSION) ready ($$arch)"

# The image, compressed on the way, then docker/docker-compose.yml, put at the root of $(REMOTE).
# Also creates what the containers need and Docker would otherwise create as root: logs/, the
# socket folder, and the app-eve network. Nothing is restarted: the containers keep the old image
# until "make restart".
push:
	@test -n "$(LAST_VERSION)" || { echo "no dated $(IMAGE) image here: make image" >&2; exit 1; }
	@echo "sending $(IMAGE):$(LAST_VERSION) to $(HOST)…"
	docker save $(IMAGE):latest $(IMAGE):$(LAST_VERSION) | gzip -1 | ssh $(HOST) 'gunzip | docker load'
	ssh $(HOST) mkdir -p $(REMOTE)/logs $(SOCKETS)/evebs
	ssh $(HOST) 'docker network inspect $(NETWORK) > /dev/null 2>&1 || docker network create $(NETWORK)'
	rsync -av docker/docker-compose.yml $(HOST):$(REMOTE)/
	@echo "Image $(LAST_VERSION) loaded on $(HOST), not started yet (make restart)"

# Applies the Alembic migrations with the server's new image, in a one-off container, while the
# old containers keep running.
migrate:
	ssh $(HOST) 'cd $(REMOTE) && docker compose run --rm --no-deps app-eve alembic upgrade head'

# Restarts $(SERVICES) (all if empty) on the server's evebs:latest: docker/restart.sh, sent over
# ssh, no script is left on the server.
restart:
	@echo "restarting on $(HOST): $(or $(SERVICES),all services)…"
	ssh $(HOST) bash -s -- '$(REMOTE)' '$(IMAGE)' $(SERVICES) < docker/restart.sh

# Goes back to a previous version already on the server; without VERSION, lists those there.
rollback:
ifeq ($(origin VERSION),command line)
	ssh $(HOST) docker tag $(IMAGE):$(VERSION) $(IMAGE):latest
	@$(MAKE) --no-print-directory restart
else
	@echo "versions on $(HOST) (make rollback VERSION=…):"
	@ssh $(HOST) 'docker image ls $(IMAGE) --format "{{.Tag}}  {{.CreatedSince}}"' | grep -v '^latest '
endif

# The static data (EVE SDE files and the manufacturing tree built here by
# data/build_manufacturing_tree.py) to $(REMOTE)/data/, mounted read-only: rsync only sends
# what changed and never deletes anything there.
data:
	ssh $(HOST) mkdir -p $(REMOTE)/data
	rsync -av --progress data/manufacturing_tree.json data/eve_static_data $(HOST):$(REMOTE)/data/

# On each "make deploy": the proxy's /eve block is installed if missing or changed, and always
# checked, by docker/nginx.sh, sent over ssh.
nginx:
	rsync -a docker/nginx-evebs.conf $(HOST):$(NGINX_CONF).new
	ssh $(HOST) bash -s -- '$(NGINX_CONF)' '$(NGINX_CONTAINER)' < docker/nginx.sh

help:
	@echo "make [deploy]    builds the image here (linux/amd64), sends it to $(HOST) with docker-compose.yml,"
	@echo "                 installs or checks the /eve nginx block (make nginx), migrates the database"
	@echo "                 (make migrate), then restarts (make restart)"
	@echo "make web         same, but only restarts the web and does not migrate: the daemon keeps the old"
	@echo "                 image; only if the database schema does not change"
	@echo "make image       only builds the image"
	@echo "make push        sends the newest built image, without restarting"
	@echo "make migrate     alembic upgrade head on the server, with its newest image"
	@echo "make restart     restarts the daemon and the web on the server's image and waits for the web"
	@echo "                 (the daemon first finishes its current task); SERVICES=app-eve: the web only"
	@echo "make rollback [VERSION=…]  goes back to a previous version; without VERSION, lists them"
	@echo "make data        sends data/manufacturing_tree.json and data/eve_static_data/ (only what changed)"
	@echo "make nginx       only the /eve proxy block: installed if missing or changed, always checked"
	@echo
	@echo "On the server, in $(REMOTE):"
	@echo "  docker compose logs -f app-eve-daemon                                     logs"
	@echo "  docker compose run --rm app-eve python scripts/seed_static_data.py --all  a script"
	@echo
	@echo "First install (server folder with config/production_config.json filled in, from"
	@echo "config/production_config.json.example; PostgreSQL and Redis reachable on the $(NETWORK) network):"
	@echo "  1. here: make image push data"
	@echo "  2. on $(HOST), in $(REMOTE): create the database, then seed it"
	@echo "       docker compose run --rm app-eve python scripts/create_user_and_db.py"
	@echo "       docker compose run --rm app-eve python scripts/seed_static_data.py --all"
	@echo "  3. here: make deploy"
	@echo "  4. https://apps.ieroe.com/eve/"
	@echo "Leaving the old setup (code rsynced to $(REMOTE), image built there): make deploy replaces"
	@echo "the containers in place; the old code there is no longer used, and the old image can go:"
	@echo "  docker image rm app-eve-app-eve"
