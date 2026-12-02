#!/usr/bin/env bash
# Run against a built image. No published ports; HTTP runs on container loopback.
set -euo pipefail
: "${FUSEKI_TEST_IMAGE:?set to the local image to verify}"
image=$FUSEKI_TEST_IMAGE
tmp=$(mktemp -d)
volume=$(docker volume create)
blank_volume=$(docker volume create)
name="fuseki-default-${tmp##*.}-$$"
export ADMIN_PASSWORD="Runtime-Test!$(basename "$tmp")-93"
cleanup() {
  docker rm -f "$name" >/dev/null 2>&1 || :
  docker volume rm "$volume" "$blank_volume" >/dev/null
  docker run --rm -u 0 -v "$tmp:/scratch" --entrypoint chown "$image" -R "$(id -u):$(id -g)" /scratch
  rm -rf "$tmp"
}
trap cleanup EXIT
mkdir "$tmp"/{bind,blank,conflict,custom,rdf,external}
chmod 777 "$tmp"/{bind,blank,conflict,custom}
printf '<urn:test:s> <urn:test:p> "default service found me" .\n' > "$tmp/rdf/known.nt"
# Runtime role is selected by the mode, never by caller-controlled env or argv.
common=(-e ADMIN_PASSWORD -e JAVA_OPTS=-Xmx256m -e FUSEKI_RUNTIME_ROLE=bogus)
docker run --rm --memory=512m --cpus=1 --entrypoint sh "$image" -eu -c '
    options=$FUSEKI_HOME/runtime-options.sh
    unset JAVA_OPTS JVM_ARGS
    (THREADS=2; FUSEKI_RUNTIME_ROLE=build; . "$options"; test "$JAVA_OPTS" = "-Xmx128m -XX:ActiveProcessorCount=1")
    (THREADS=256; FUSEKI_RUNTIME_ROLE=serve; . "$options"; test "$JAVA_OPTS" = "-Xmx256m -XX:ActiveProcessorCount=1")
    for n in 0 01 -1 257 18446744073709551617 bad; do
      if (THREADS=$n; FUSEKI_RUNTIME_ROLE=build; . "$options") 2>/dev/null; then exit 1; fi
      # Only the loader uses THREADS; a shared bad value must not stop serving.
      (THREADS=$n; FUSEKI_RUNTIME_ROLE=serve; . "$options"; test "$THREADS" = "$n")
    done
' runtime-options build
server_args=()
port=3030
serve() {
  docker run -d --name "$name" "${common[@]}" -v "$1:/fuseki" "${@:2}" "$image" "${server_args[@]}" >/dev/null
  for ((i=0;i<60;i++)); do
    if docker exec "$name" curl -fsS "localhost:$port/\$/ping" >/dev/null 2>&1; then return; fi
    sleep 1
  done
  docker logs "$name" >&2; return 1
}
stop() { docker rm -f "$name" >/dev/null; }
http() { docker exec "$name" curl -fsS --max-time 15 -u "admin:$ADMIN_PASSWORD" "$@"; }
registry() { http "localhost:$port/\$/datasets" | jq -c '[.datasets[]."ds.name"]'; }
build() {
  docker run --rm "${common[@]}" -e THREADS=1 -v "$1:/fuseki" -v "$tmp/rdf:/rdf:ro" "${@:2}" "$image" build > "$tmp/events"
}
question='ASK { <urn:test:s> <urn:test:p> "default service found me" }'
check_query() {
  http -H 'Accept: application/sparql-results+json' -G --data-urlencode "query=$question" "localhost:$port/$1/query" | jq -e '.boolean == true'
}
stock_timeout() {
  docker exec "$name" grep -q 'ja:cxtValue "30000"' /fuseki/config.ttl
  # Jena does not automatically parse this file just because it exists.
  docker exec "$name" sh -ec 'tr "\000" "\n" < /proc/1/cmdline | grep -qx -- "--config=/fuseki/config.ttl"'
}
# A fresh named volume starts as a server-only Admin UI, with image settings.
serve "$blank_volume"
[[ $(registry) == '[]' ]]
stock_timeout
stop
# Empty bind mounts get the same timeout without overwriting operator settings.
serve "$tmp/blank"
[[ $(registry) == '[]' ]]
stock_timeout
# Give this installation a custom timeout; a later startup must preserve it.
docker exec "$name" sh -ec 'sed -i s/30000/19000/g /fuseki/config.ttl'
# Creating an admin-managed service remains possible in discovery mode.
http -X POST --data 'dbName=managed&dbType=tdb2' 'localhost:3030/$/datasets' >/dev/null
[[ $(registry) == '["/managed"]' ]]
stop
serve "$tmp/blank"
[[ $(registry) == '["/managed"]' ]]
docker exec "$name" grep -q 'ja:cxtValue "19000"' /fuseki/config.ttl
stop
for base in "$volume" "$tmp/bind"; do
  build "$base"
  serve "$base"
  [[ $(registry) == '["/ds"]' ]]
  # A fallback build on a fresh base opts it into the image settings too.
  stock_timeout
  [[ $(docker exec "$name" curl -sS -o /dev/null -w '%{http_code}' -G --data-urlencode "query=$question" localhost:3030/ds/query) == 401 ]]
  check_query ds
  stop
done
# Maintenance and refused overwrite never regenerate or replace an operator edit.
docker run --rm -v "$tmp/bind:/fuseki" --entrypoint sh "$image" -ec 'echo "# operator note" >> /fuseki/configuration/ds.ttl'
checksum() { docker run --rm -v "$tmp/bind:/fuseki" --entrypoint sha256sum "$image" /fuseki/configuration/ds.ttl; }
original=$(checksum)
build "$tmp/bind" -e SKIP_LOAD=true
if build "$tmp/bind"; then exit 1; fi
[[ $(checksum) == "$original" ]]
# Both preflight failure and a colliding (even differently named) definition
# must leave no default config or database. External config is operator-owned.
printf 'not valid RDF .\n' > "$tmp/rdf/bad.ttl"
if build "$tmp/conflict"; then exit 1; fi
test ! -e "$tmp/conflict/configuration/ds.ttl"
test ! -e "$tmp/conflict/databases/ds"
rm "$tmp/rdf/bad.ttl"
mkdir "$tmp/conflict/configuration"
printf '# private operator config\n' > "$tmp/conflict/configuration/site.ttl"
if build "$tmp/conflict"; then exit 1; fi
jq -se 'last.reason == "default_service_conflict"' "$tmp/events"
test ! -e "$tmp/conflict/databases/ds"
if build "$tmp/conflict" -v "$tmp/external:/fuseki/configuration:ro"; then exit 1; fi
test ! -e "$tmp/external/ds.ttl"
test ! -e "$tmp/conflict/databases/ds"
# Explicit path overrides do not authorize the image to publish a service.
build "$tmp/custom" -e DATASET=/fuseki/custom-store
serve "$tmp/custom"
[[ $(registry) == '[]' ]]
stop
# Use the very same data under an explicitly selected service name. This file
# lives outside configuration/, so /site proves the override was honored.
cat > "$tmp/custom/site.ttl" <<'TTL'
PREFIX f: <http://jena.apache.org/fuseki#>
PREFIX t: <http://jena.apache.org/2016/tdb#>
[] a f:Service; f:name "site"; f:endpoint [ f:name "query"; f:operation f:query ];
   f:dataset [ a t:DatasetTDB2; t:location "/fuseki/custom-store" ] .
TTL
port=3031
server_args=(serve "--port=$port")
serve "$tmp/custom" -e ASSEMBLER=site.ttl
[[ $(registry) == '["/site"]' ]]
check_query site
stop
printf 'Default publication, automatic discovery, explicit assembler and auth checks passed.\n'
