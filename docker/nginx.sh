#!/usr/bin/env bash
# Run on the server by "make nginx", sent over ssh on standard input (no script is left on the
# server):
#   ssh HOST bash -s -- BLOCK CONTAINER < docker/nginx.sh
# BLOCK: path of the evebs.conf included by the proxy's server{}; the new version waits next to
# it, in BLOCK.new. CONTAINER: the proxy's nginx container.
#
# Unchanged: only checked ("nginx -t"), nginx is not reloaded. Missing or different: installed,
# checked, then reloaded without downtime; if nginx rejects it, the old block is put back (or
# the new one removed) and nginx is not reloaded: it serves other sites too. Finally, "nginx -T"
# must show the block: "nginx -t" also passes when the folder is not included.
set -u  # no pipefail: "grep -q" cuts "nginx -T" short as soon as it finds the block

conf=$1
container=$2

fail() {
    echo "$1" >&2
    exit 1
}

if cmp -s "$conf.new" "$conf"; then
    rm -f "$conf.new"
    docker exec "$container" nginx -t \
        || fail "nginx rejects its configuration (the /eve block itself did not change)"
    echo "nginx: /eve block already up to date"
else
    if [ -e "$conf" ]; then cp "$conf" "$conf.old"; fi
    mv "$conf.new" "$conf"
    if docker exec "$container" nginx -t; then
        docker exec "$container" nginx -s reload || fail "nginx could not reload its configuration"
        rm -f "$conf.old"
        echo "nginx: /eve block installed and live"
    else
        if [ -e "$conf.old" ]; then mv "$conf.old" "$conf"; else rm -f "$conf"; fi
        fail "nginx rejects the block: nothing changed"
    fi
fi

if ! docker exec "$container" nginx -T 2> /dev/null | grep -qF "location /eve/"; then
    fail "nginx does not read the /eve block: is $(dirname "$conf") included by its server{}?"
fi
