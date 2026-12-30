#!/usr/bin/env bash
#
# Replace the data in a running Fuseki server, with only a few seconds offline.
#
# The slow part, loading the files, happens in a separate copy while the old
# server keeps answering queries. The new copy is tested before it takes over.
# If anything goes wrong, the old server stays, or comes back.
#
# This is a starting point. Copy it, then change the settings to suit you.

# Stop at the first error, instead of carrying on with a half-finished reload.
set -euo pipefail

# ---------------------------------------------------------------- Settings ---

# The folder with your RDF files. Every reload loads everything in it.
FILES=${FILES:-/srv/fuseki/files}

# A question that's only true if your data loaded properly. This one just checks
# that there is some data. A better one looks for something you know should be there.
CHECK=${CHECK:-'ASK { { ?s ?p ?o } UNION { GRAPH ?g { ?s ?p ?o } } }'}

# The admin password. Set it before running the script, rather than writing it here.
export ADMIN_PASSWORD=${ADMIN_PASSWORD:-admin}

IMAGE=${IMAGE:-ghcr.io/kurrawong/fuseki:6.4.0-0}
NAME=${NAME:-fuseki}            # the server's container name
PORT=${PORT:-3030}              # the port people use
TEST_PORT=${TEST_PORT:-3031}    # a spare port, for testing the new data
DATASET=${DATASET:-ds}          # the dataset's name in its web address

# Extra Docker options for both loading and serving. To use your own assembler
# file, remove the # from the next line and change the path.
OPTIONS=()
# OPTIONS=(-v /srv/fuseki/config.ttl:/config.ttl:ro -e ASSEMBLER=/config.ttl)

# ------------------------------------------------------------ Small helpers ---

# Start a server. Give it a container name, a port and the volume with its data.
# The 9<&- stops it holding on to the lock (see below), which matters with Podman.
start_server() {
  docker run -d --name "$1" -p "127.0.0.1:$2:3030" -v "$3:/fuseki" \
    --restart unless-stopped -e ADMIN_PASSWORD "${OPTIONS[@]}" "$IMAGE" >/dev/null 9<&-
}

# Ask the server on this port the CHECK question. Servers take a few seconds to
# start, so keep trying for about a minute.
check_server() {
  for _ in {1..60}; do
    if curl -fs --max-time 10 -u "admin:$ADMIN_PASSWORD" \
      -H 'Accept: application/sparql-results+json' \
      --data-urlencode "query=$CHECK" "http://127.0.0.1:$1/$DATASET/query" |
      grep -Eq '"boolean" *: *true'; then return 0; fi
    sleep 1
  done
  echo "The check question wasn't true on port $1" >&2
  return 1
}

container_exists() { docker container inspect "$1" >/dev/null 2>&1; }

# Remove a container and its data. Only deletes volumes that this script made, so
# it never touches one you created yourself.
remove_server() {
  local volume
  container_exists "$1" || return 0
  volume=$(docker container inspect "$1" --format \
    '{{range .Mounts}}{{if eq .Destination "/fuseki"}}{{.Name}}{{end}}{{end}}')
  docker rm -f "$1" >/dev/null
  if [[ $volume == "$NAME-reload-"* ]]; then docker volume rm "$volume" >/dev/null; fi
}

# This runs whenever the script ends, whether it worked or not.
finished=no
switching=no
tidy_up() {
  docker rm -f "$NAME-loading" "$NAME-test" >/dev/null 2>&1 || true
  if [[ $finished == yes ]]; then return; fi
  echo "The reload failed." >&2
  if [[ $switching == yes ]]; then
    # We'd already stopped the old server, so bring it back.
    docker rm -f "$NAME" >/dev/null 2>&1 || true
    if container_exists "$NAME-previous"; then
      docker rename "$NAME-previous" "$NAME"
      docker start "$NAME" >/dev/null 9<&-
      echo "The old server is back." >&2
    fi
  fi
  docker volume rm "$new_volume" >/dev/null 2>&1 || true
}

# ------------------------------------------------------------- The reload ---

# Only run one reload at a time. If another is running, wait for it to finish.
# This locks the script itself, so it works whoever runs it.
exec 9<"$(realpath "$0")"
flock 9

# Clear up anything left behind by a reload that was cut short, such as by a power
# cut, or by going back to the previous version. "Dangling" volumes are ones that
# no container uses, so the live version and the previous one are safe.
docker rm -f "$NAME-loading" "$NAME-test" >/dev/null 2>&1 || true
for volume in $(docker volume ls -q --filter dangling=true); do
  # Only delete volumes that this script made.
  if [[ $volume == "$NAME-reload-"* ]]; then
    echo "Deleting an unused volume from an earlier reload: $volume"
    docker volume rm "$volume" >/dev/null || echo "Couldn't delete $volume" >&2
  fi
done

# Each reload gets its own volume, named after the time, so it can't affect the
# data that's being served now.
new_volume=$NAME-reload-$(date +%Y%m%d-%H%M%S)-$$
trap tidy_up EXIT
trap 'exit 1' INT TERM

echo "1. Loading the files. The old server is still running."
docker run --rm --name "$NAME-loading" -v "$new_volume:/fuseki" -v "$FILES:/rdf:ro" \
  "${OPTIONS[@]}" "$IMAGE" build

echo "2. Testing the new data on a spare port."
start_server "$NAME-test" "$TEST_PORT" "$new_volume"
check_server "$TEST_PORT"
# Two servers can't share a volume, so stop the test one before going live.
docker stop "$NAME-test" >/dev/null
docker rm "$NAME-test" >/dev/null

echo "3. Switching over. This is the only time the server is offline."
if container_exists "$NAME"; then
  # Make room by deleting the version before last.
  remove_server "$NAME-previous"
  switching=yes
  # Keep the old server, stopped, in case we need to go back to it.
  docker stop "$NAME" >/dev/null
  docker rename "$NAME" "$NAME-previous"
fi
switching=yes
start_server "$NAME" "$PORT" "$new_volume"
check_server "$PORT"

finished=yes
echo "Done. The new data is live."
