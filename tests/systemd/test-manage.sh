#!/usr/bin/env bash
# Linux, rootful local Docker, UID 1000 (or root). No host unit is invoked.
set -euo pipefail
: "${FUSEKI_TEST_IMAGE:?select an already-built local image}"
export IMAGE=$FUSEKI_TEST_IMAGE ADMIN_PASSWORD=systemd-test-password
repo=$(cd "$(dirname "$0")/../.." && pwd)
export manage=$repo/examples/systemd/manage
[[ $(id -u) == 0 || $(id -u) == 1000 ]] || { echo 'requires UID 1000 or root' >&2; exit 1; }
docker image inspect "$IMAGE" >/dev/null
root=$(mktemp -d)
export FUSEKI_RELEASE_ROOT=$root FUSEKI_PORT
export FUSEKI_SITE=$root/site FUSEKI_CONTAINER="fuseki-qa-${root##*/}"
FUSEKI_PORT=$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])')
cleanup() {
  rc=$?
  if ((rc)); then tail -40 "$root"/*.log >&2 || true; fi
  docker rm -f "$FUSEKI_CONTAINER" >/dev/null 2>&1 || true
  rm -rf "$root"
}
if docker inspect "$FUSEKI_CONTAINER" >/dev/null 2>&1; then
  rmdir "$root"; echo 'test container name already in use' >&2; exit 1
fi
trap cleanup EXIT
mkdir -p "$root"/{releases,bin,inputs/{one,two,bad},site}
cp "$repo"/examples/{config.ttl,shiro.ini} "$FUSEKI_SITE/"
for batch in one two bad; do
  cp "$repo"/examples/rdf/* "$root/inputs/$batch/"
  printf '<https://example.org/batch> <https://example.org/id> "%s" .\n' "$batch" > "$root/inputs/$batch/id.ttl"
done
printf '<broken> [\n' > "$root/inputs/bad/broken.ttl"
# Only the service manager is simulated. Its start invokes the real foreground
# helper as an independent service (not inheriting the reload's lock FD).
cat > "$root/bin/systemctl" <<'MOCK'
#!/usr/bin/env bash
set -eu
[[ $2 == fuseki-serve.service ]]
echo "$1" >> "$FUSEKI_RELEASE_ROOT/events"
case $1 in
  start) "$manage" serve 9>&- </dev/null >>"$FUSEKI_RELEASE_ROOT/server.log" 2>&1 & ;;
  stop) if docker inspect "$FUSEKI_CONTAINER" >/dev/null 2>&1; then
          "$manage" stop
          docker wait "$FUSEKI_CONTAINER" >/dev/null 2>&1 || true
        fi ;;
  *) exit 2 ;;
esac
MOCK
# Shorten only the helper polling delay, not the number of readiness checks.
printf '#!/bin/sh\nexec /bin/sleep 0.2\n' > "$root/bin/sleep"
chmod +x "$root/bin/"*
export PATH="$root/bin:$PATH"
snapshot() { ln -sfnT "$1" "$root/inputs/current"; }
query() {
  curl -fsS --max-time 3 -u "admin:$ADMIN_PASSWORD" -G "http://127.0.0.1:$FUSEKI_PORT/ds/query" \
    -H 'Accept: application/sparql-results+json' --data-urlencode "query=ASK { <https://example.org/batch> <https://example.org/id> \"$1\" }" | jq -e '.boolean == true' >/dev/null
}
wait_query() { for ((i=0;i<120;i++)); do if query "$1" 2>/dev/null; then return; fi; /bin/sleep .25; done; return 1; }
reject() { if "$@"; then echo 'unexpected success' >&2; exit 1; fi; }
snapshot one
"$manage" reload > "$root/one.log" 2>&1
first=$(readlink -e "$root/current")
[[ -f $first/complete && -s $first/base/databases/ds/generation.json ]]
query one
live=$(docker inspect -f '{{.Id}}' "$FUSEKI_CONTAINER")
snapshot bad
reject "$manage" reload > "$root/bad.log" 2>&1
[[ $(readlink -e "$root/current") == "$first" && $(docker inspect -f '{{.Id}}' "$FUSEKI_CONTAINER") == "$live" ]]
[[ $(find "$root/releases" -mindepth 1 -maxdepth 1 -type d | wc -l) == 2 && $(find "$root/releases" -name complete | wc -l) == 1 ]]
query one
snapshot two
"$manage" reload > "$root/two.log" 2>&1 & loader=$!
# Query the old server while the replacement is being built in isolation.
for ((i=0;i<100;i++)); do [[ $(find "$root/releases" -mindepth 1 -maxdepth 1 -type d | wc -l) == 3 ]] && break; /bin/sleep .1; done
[[ $(find "$root/releases" -mindepth 1 -maxdepth 1 -type d | wc -l) == 3 ]]
query one
wait "$loader"
second=$(readlink -e "$root/current")
[[ $first != "$second" && -f $second/complete ]]
query two
# Missing probe credentials must fail without even requesting a stop.
events=$(wc -l < "$root/events")
reject env -u ADMIN_PASSWORD "$manage" rollback "${first##*/}"
[[ $(readlink -e "$root/current") == "$second" && $(wc -l < "$root/events") == "$events" ]]
# Valid offline build, but its server does not expose the required /ds/query.
sed -i 's/fuseki:name "ds"/fuseki:name "other"/' "$FUSEKI_SITE/config.ttl"
reject "$manage" reload > "$root/candidate.log" 2>&1
grep -Fq 'New service did not answer' "$root/candidate.log"
[[ $(readlink -e "$root/current") == "$second" ]]
wait_query two
"$manage" rollback "${first##*/}" > "$root/rollback.log" 2>&1
[[ $(readlink -e "$root/current") == "$first" ]]
query one
echo 'Systemd helper: staging, promotion, failed build/readiness, automatic and manual rollback passed.'
