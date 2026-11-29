#!/usr/bin/env bash
# Run on the server by "make restart", sent over ssh on standard input (no script is left on
# the server):
#   ssh HOST bash -s -- FOLDER IMAGE [SERVICE…] < docker/restart.sh
# FOLDER: the one holding docker-compose.yml; IMAGE: the image name (evebs); SERVICE: the
# services to restart (app-eve, app-eve-daemon), all of them if none.
#
# Restarts the services on the server's IMAGE:latest and waits until the web answers (its
# healthcheck). Then only the 3 newest dated versions are kept, for "make rollback"; an image
# still used by a container (the daemon, after a web-only restart) is kept.
set -euo pipefail

remote=$1
image=$2
shift 2

cd "$remote"

if [ $# -eq 0 ] || [[ " $* " == *" app-eve-daemon "* ]]; then
    echo "the daemon first finishes its current task, this can take a few minutes…"
fi
# --no-deps: restarting the web leaves the daemon alone (and the other way round).
# --remove-orphans: drops containers of services no longer in docker-compose.yml.
docker compose up -d --wait --no-deps --remove-orphans "$@"
docker compose ps

docker image ls "$image" --format "{{.Tag}}" | { grep -E "^[0-9]{8}-[0-9]{6}$" || true; } | sort -r | tail -n +4 \
    | while read -r version; do
        if docker image rm "$image:$version" > /dev/null 2>&1; then
            echo "image $version removed"
        else
            echo "image $version kept: a container still uses it"
        fi
    done
