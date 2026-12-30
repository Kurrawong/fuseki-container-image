#!/usr/bin/env bash
# Run the reload examples against disposable containers, volumes and ports.
set -euo pipefail
export IMAGE=${IMAGE:?Set IMAGE to a local image}
examples=$(cd "$(dirname "$0")/../../examples/reload" && pwd)
tmp=$(mktemp -d)
export NAME=reloadtest$$ ADMIN_PASSWORD=reload-test FILES=$tmp/files MEMORY=$tmp/memory TMPDIR=$tmp
free_port() { python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])'; }
PORT=$(free_port) TEST_PORT=$(free_port) WEBHOOK_PORT=$(free_port)
export PORT TEST_PORT WEBHOOK_PORT
hook='' poller=''
cleanup() {
  touch "$tmp/stop"
  for pid in $hook $poller; do kill "$pid" 2>/dev/null || true; wait "$pid" 2>/dev/null || true; done
  docker ps -aq --filter "name=^/$NAME" | xargs -r docker rm -f >/dev/null
  docker volume ls -q --filter "name=^$NAME" | xargs -r docker volume rm >/dev/null
  docker volume rm "x$NAME-reload-other" >/dev/null 2>&1 || true
  rm -rf "$tmp"
}
trap cleanup EXIT
fail() { echo "reload test: $1" >&2; tail -20 "$tmp/log" >&2; exit 1; }
write() { printf '<https://example.org/a> <https://example.org/version> "%s" .\n' "$1" > "$FILES/data.ttl"; chmod 644 "$FILES/data.ttl"; }
serves() {
  curl -fs --max-time 5 -u "admin:$ADMIN_PASSWORD" -H 'Accept: application/sparql-results+json' \
    --data-urlencode "query=ASK { ?s <https://example.org/version> \"$1\" }" "http://127.0.0.1:$PORT/ds/query" | grep -Eq '"boolean" *: *true'
}
volumes() { docker volume ls -q --filter "name=^$NAME" | wc -l; }
reload() { "$examples/reload.sh" > "$tmp/log" 2>&1; }
mkdir -m 755 "$FILES"; chmod 755 "$tmp"

# A server someone started by hand, with their own volume, is replaced safely.
docker volume create "$NAME-mine" >/dev/null
docker run -d --name "$NAME" -p "127.0.0.1:$PORT:3030" -v "$NAME-mine:/fuseki" -e ADMIN_PASSWORD "$IMAGE" >/dev/null
write one; reload || fail 'first reload failed'; serves one || fail 'version one not served'

# Time how long queries fail during a reload.
(while [[ ! -e $tmp/stop ]]; do serves one || serves two || echo x; sleep 0.1; done > "$tmp/offline") & poller=$!
write two; reload || fail 'second reload failed'; serves two || fail 'version two not served'
touch "$tmp/stop"; wait "$poller"; poller=''
echo "offline for about $(($(wc -l < "$tmp/offline") / 10))+ seconds of failed checks"
docker volume inspect "$NAME-mine" >/dev/null || fail "deleted the user's own volume"
write three; reload || fail 'third reload failed'
[[ $(volumes) == 3 ]] || fail 'expected two versions and the original volume'

# Broken files and a failed check question must both leave the old server alone.
before=$(docker inspect -f '{{.Id}} {{.State.StartedAt}}' "$NAME")
echo 'not turtle' > "$FILES/bad.ttl"; chmod 644 "$FILES/bad.ttl"
if reload; then fail 'accepted a broken file'; fi
rm "$FILES/bad.ttl"
# Shorten the wait for a check that can never pass.
mkdir "$tmp/fast"; sed 's/{1\.\.60}/{1..12}/' "$examples/reload.sh" > "$tmp/fast/reload.sh"; chmod +x "$tmp/fast/reload.sh"
if CHECK='ASK { <urn:no> <urn:no> <urn:no> }' "$tmp/fast/reload.sh" > "$tmp/log" 2>&1; then fail 'ignored a failed check'; fi
[[ $(docker inspect -f '{{.Id}} {{.State.StartedAt}}' "$NAME") == "$before" ]] || fail 'a failed load disturbed the server'
[[ $(volumes) == 3 ]] || fail 'left a failed volume behind'

# If the new server fails after the old one stopped, the old one comes back.
sed '/^start_server "\$NAME" "\$PORT"/s/.*/false/' "$examples/reload.sh" > "$tmp/fast/reload.sh"
write four
if "$tmp/fast/reload.sh" > "$tmp/log" 2>&1; then fail 'ignored a failed switch'; fi
for _ in {1..30}; do if serves three; then break; fi; sleep 1; done
serves three || fail 'the old server did not come back'

# Going back to the previous version, as documented.
reload || fail 'fourth reload failed'; serves four || fail 'version four not served'
docker rm -f "$NAME" >/dev/null; docker rename "$NAME-previous" "$NAME"; docker start "$NAME" >/dev/null
for _ in {1..30}; do if serves three; then break; fi; sleep 1; done
serves three || fail 'could not go back'

# Going back stranded version four. A script killed while loading strands a volume
# and a container. The next reload clears both, but nothing it didn't make.
stranded=$NAME-reload-20200101-000000-1
docker run -d --name "$NAME-loading" -v "$stranded:/fuseki" --entrypoint sleep "$IMAGE" 600 >/dev/null
docker volume create "x$NAME-reload-other" >/dev/null
[[ $(volumes) == 4 ]] || fail 'expected live, stranded, killed and original volumes'
reload || fail 'reload after a killed one failed'; serves four || fail 'wrong data after clearing up'
[[ $(volumes) == 3 ]] || fail 'left unused volumes behind'
if docker volume inspect "$stranded" >/dev/null 2>&1; then fail 'kept the stranded volume'; fi
docker volume inspect "$NAME-mine" "x$NAME-reload-other" >/dev/null || fail "deleted a volume it didn't make"
docker volume rm "x$NAME-reload-other" >/dev/null
docker container inspect "$NAME-previous" >/dev/null || fail 'lost the previous version'

# File changes: look once, look again, reload, then do nothing.
poll() { "$examples/reload-if-changed.sh" > "$tmp/log" 2>&1; }
write five; poll; serves four || fail 'loaded files that may still be copying'
poll || fail 'polling reload failed'; serves five || fail 'did not notice a change'
before=$(docker inspect -f '{{.Id}}' "$NAME"); poll; poll
[[ $(docker inspect -f '{{.Id}}' "$NAME") == "$before" ]] || fail 'reloaded unchanged files'

# Webhook: refuse a wrong token or address, then reload.
RELOAD_TOKEN=secret python3 "$examples/webhook.py" > "$tmp/log" 2>&1 & hook=$!
call() { curl -s --retry 10 --retry-connrefused -o /dev/null -w '%{http_code}' -X POST -H "Authorization: Bearer $1" "http://127.0.0.1:$WEBHOOK_PORT$2"; }
write six
[[ $(call wrong /reload) == 401 && $(call secret /other) == 404 ]] || fail 'webhook accepted a bad request'
[[ $(call secret /reload) == 202 ]] || fail 'webhook refused a good request'
for _ in {1..60}; do if grep -q 'Reload finished' "$tmp/log"; then break; fi; sleep 1; done
serves six || fail 'webhook did not reload'
echo 'Reload examples passed.'
