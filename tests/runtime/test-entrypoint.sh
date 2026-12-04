#!/usr/bin/env bash
# Entrypoint compatibility checks for 6.2 deployments. Run against a built
# image; no published ports, HTTP runs on container loopback.
set -euo pipefail
: "${FUSEKI_TEST_IMAGE:?set to the local image to verify}"
image=$FUSEKI_TEST_IMAGE
tmp=$(mktemp -d)
name="fuseki-entrypoint-${tmp##*.}-$$"
volume=$(docker volume create)
baked="fuseki-entrypoint-baked:${tmp##*.}-$$"
export ADMIN_PASSWORD="Entrypoint-Test!$(basename "$tmp")-41"
cleanup() {
  docker rm -f "$name" >/dev/null 2>&1 || :
  docker volume rm "$volume" >/dev/null 2>&1 || :
  docker image rm "$baked" >/dev/null 2>&1 || :
  # Container-written files belong to the image user, not necessarily the caller
  # (CI runners are not UID 1000). Hand them back so the host can delete them.
  docker run --rm -u 0 -v "$tmp:/scratch" --entrypoint chown "$image" -R "$(id -u):$(id -g)" /scratch || :
  rm -rf "$tmp"
}
trap cleanup EXIT
# Read or edit what the server wrote as the image's own user, at the same path,
# so the host's UID never matters and file ownership stays as in production.
# Only the scratch root is opened up (mktemp -d is 0700) so that user can reach
# the bind-mounted bases inside it.
chmod 755 "$tmp"
as_owner() { # as_owner SCRIPT [ARG...]
  docker run --rm -v "$tmp:$tmp" -w "$tmp" --entrypoint sh "$image" -ec "$1" as_owner "${@:2}"
}
fail() { echo "FAIL: $*" >&2; docker logs "$name" >&2 2>&1 || :; exit 1; }
mkdir "$tmp"/{legacy,fresh,formatted,cwd,ro,bundled,templates,thread}
chmod 777 "$tmp"/{legacy,fresh,cwd,ro,thread}
# THREADS is a loader setting; a bad shared value must not break the server.
common=(-e ADMIN_PASSWORD -e JAVA_OPTS=-Xmx256m -e THREADS=auto)
port=3030
serve() { # serve BASE [docker options...] -- [command...]
  local base=$1; shift
  local opts=()
  while [[ $# -gt 0 && $1 != -- ]]; do opts+=("$1"); shift; done
  [[ $# -gt 0 ]] && shift
  docker run -d --name "$name" "${common[@]}" -v "$base:/fuseki" "${opts[@]}" "$image" "$@" >/dev/null
  for ((i=0;i<60;i++)); do
    if docker exec "$name" curl -fsS "localhost:$port/\$/ping" >/dev/null 2>&1; then return; fi
    sleep 1
  done
  fail "server did not start"
}
stop() { docker rm -f "$name" >/dev/null; }
cmdline() { docker exec "$name" sh -c 'tr "\000" "\n" < /proc/1/cmdline'; }
# Drain producer output: grep -q can close the pipe early, making Docker fail
# with a broken pipe under pipefail even though the expected line was present.
has_config() { cmdline | grep -Fx -- "--config=$1" >/dev/null; }
log_contains() { docker logs "$name" 2>&1 | grep -F -- "$1" >/dev/null; }
http() { docker exec "$name" curl -sS -u "admin:$ADMIN_PASSWORD" "$@"; }
# A 4-way cross join over 300 triples runs for minutes unless a timeout fires.
heavy_query() {
  http -XPOST --data 'dbName=m&dbType=mem' "localhost:$port/\$/datasets" -o /dev/null
  http -XPOST --data-urlencode "update=INSERT DATA { $(for i in $(seq 300); do printf '<urn:s%d> <urn:p> %d . ' "$i" "$i"; done) }" "localhost:$port/m/update" -o /dev/null
  http --max-time 6 -o /dev/null -w '%{http_code}' -G \
    --data-urlencode 'query=SELECT (COUNT(*) AS ?n) { ?a ?p ?b . ?c ?q ?d . ?e ?r ?f . ?g ?s ?h }' "localhost:$port/m/query" 2>/dev/null || :
}

## Command dispatch
[[ $(docker run --rm "$image" echo dispatched) == dispatched ]] || fail "arbitrary command"
docker run --rm "$image" riot --version | grep -F 'RIOT' >/dev/null || fail "Jena CLI tool"
[[ $(docker run --rm -e THREADS=bogus "$image" sh -c 'echo "$PWD ${JVM_ARGS%% *}"') == '/ -Xmx'* ]] ||
  fail "commands get single-JVM defaults and keep the image working directory despite THREADS"
# Legacy `command: /opt/fuseki/entrypoint.sh` and repeated self references must
# not recurse; whatever follows them is dispatched normally.
[[ $(docker run --rm "$image" /opt/fuseki/entrypoint.sh entrypoint.sh echo once) == once ]] || fail "self reference"
if docker run --rm "$image" no-such-command 2>/dev/null; then fail "unknown command succeeded"; fi
# Build still validates THREADS (and fails before touching the base).
if docker run --rm -e THREADS=0 -v "$tmp/thread:/fuseki" "$image" build >/dev/null 2>&1; then fail "THREADS=0 build"; fi
test -z "$(as_owner 'ls -A thread' | grep -vx .apply-config-ttl)" || fail "invalid build wrote to base"

## Legacy 6.2 base: config.ttl exists alongside Fuseki's directories. 6.2 never
## applied it, so neither the stock nor an edited copy may suddenly time out.
docker run --rm -v "$tmp/legacy:/fuseki" --entrypoint sh "$image" -ec '
  cp "$FUSEKI_HOME/defaults/config.ttl" /fuseki/config.ttl
  mkdir /fuseki/configuration /fuseki/databases /fuseki/system_files /fuseki/templates'
serve "$tmp/legacy" -- /opt/fuseki/entrypoint.sh   # the 6.2 CMD
! has_config /fuseki/config.ttl || fail "legacy stock config.ttl applied"
log_contains 'not applying /fuseki/config.ttl' || fail "missing legacy notice"
[[ $(docker exec "$name" readlink /proc/1/cwd) == / ]] || fail "server cwd changed"
stop
as_owner 'sed -i "s/\"30000\"/\"500\"/" legacy/config.ttl'
serve "$tmp/legacy"
! has_config /fuseki/config.ttl || fail "legacy edited config.ttl applied"
[[ $(heavy_query) == 000 ]] || fail "legacy base gained a query timeout"
stop
as_owner 'test ! -e legacy/.apply-config-ttl' || fail "legacy base was marked"
# Explicit selection still works on a legacy base, either per run or persistently.
serve "$tmp/legacy" -- serve --config=/fuseki/config.ttl
has_config /fuseki/config.ttl || fail "explicit --config dropped"
code=$(heavy_query); [[ $code =~ ^[45] ]] || fail "explicit config timeout not applied ($code)"
stop
as_owner 'touch legacy/.apply-config-ttl'
serve "$tmp/legacy"
has_config /fuseki/config.ttl || fail "opt-in marker ignored"
stop

## Fresh bases get the intended timeout, also after the operator edits it.
serve "$volume"
has_config /fuseki/config.ttl || fail "fresh named volume"
docker exec "$name" test -f /fuseki/.apply-config-ttl || fail "fresh volume not marked"
stop
serve "$tmp/fresh" -e FUSEKI_DATASET_INFO=false
has_config /fuseki/config.ttl || fail "fresh bind mount"
plugin_page() { http -f "localhost:$port/index.html" > "$tmp/home.html" && grep -Fq 'href="./$/dataset-info"' "$tmp/home.html"; }
http -f "localhost:$port/index.html" >/dev/null || fail "stock UI unavailable"
if plugin_page; then fail "optional module active without plugin"; fi
stop
# Exercise lib/* discovery, not the optional JAR switch. Use a different filename
# so this also catches a classpath that hardcodes the bundled module's name.
docker run --rm --entrypoint cat "$image" /opt/fuseki/optional/dataset-info.jar > "$tmp/site-plugin.jar"
serve "$tmp/fresh" -e FUSEKI_DATASET_INFO=false -v "$tmp/site-plugin.jar:/opt/fuseki/lib/site-plugin.jar:ro"
plugin_page || fail "lib/* plugin did not add its navigation link"
stop
as_owner 'sed -i "s/\"30000\"/\"500\"/" fresh/config.ttl'
serve "$tmp/fresh"
has_config /fuseki/config.ttl || fail "edited config on 6.3 base"
code=$(heavy_query); [[ $code =~ ^[45] ]] || fail "edited timeout not applied ($code)"
stop
# Leading options go to the default server; forwarded options disable the implicit config.
port=3031
serve "$tmp/fresh" -- --port=3031
! has_config /fuseki/config.ttl || fail "implicit config added to forwarded options"
stop
port=3030

## A freshly formatted volume's lost+found does not make the base look legacy.
mkdir -p "$tmp/formatted/lost+found"
chmod 777 "$tmp/formatted"
serve "$tmp/formatted"
has_config /fuseki/config.ttl || fail "lost+found base not treated as fresh"
stop
as_owner 'cmp -s /opt/fuseki/defaults/config.ttl formatted/config.ttl' || fail "lost+found base not seeded with the image settings"

## Discovery mode keeps the caller's working directory, as 6.2 did.
serve "$tmp/fresh" -w /tmp
[[ $(docker exec "$name" readlink /proc/1/cwd) == /tmp ]] || fail "discovery mode ignored docker run -w"
stop

## Explicit ASSEMBLER: build and serve both run from the assembler's directory,
## so a relative store path names the same files in both modes, whatever -w says.
mkdir -p "$tmp/cwd/site" "$tmp/rdf"
chmod 777 "$tmp/cwd/site"
cat > "$tmp/cwd/site/site.ttl" <<'TTL'
PREFIX f: <http://jena.apache.org/fuseki#>
PREFIX t: <http://jena.apache.org/2016/tdb#>
[] a f:Service; f:name "rel"; f:endpoint [ f:name "query"; f:operation f:query ];
   f:dataset [ a t:DatasetTDB2; t:location "databases/rel" ] .
TTL
printf '<urn:rel:s> <urn:rel:p> "built" .\n' > "$tmp/rdf/data.nt"
chmod -R a+rX "$tmp/rdf"
docker run --rm -v "$tmp/cwd:/fuseki" -v "$tmp/rdf:/rdf:ro" -w /tmp -e ASSEMBLER=site/site.ttl "$image" build >/dev/null ||
  fail "relative ASSEMBLER build"
as_owner 'test -d cwd/site/databases/rel' || fail "build did not resolve the store from the assembler directory"
serve "$tmp/cwd" -w /tmp -e ASSEMBLER=site/site.ttl
has_config /fuseki/site/site.ttl || fail "relative ASSEMBLER"
[[ $(docker exec "$name" readlink /proc/1/cwd) == /fuseki/site ]] || fail "server not in the assembler directory"
http -G --data-urlencode 'query=ASK { <urn:rel:s> <urn:rel:p> "built" }' -H 'Accept: application/sparql-results+json' \
  "localhost:$port/rel/query" | jq -e '.boolean == true' >/dev/null || fail "server did not open the built store"
stop
as_owner 'test ! -e cwd/databases/rel' || fail "relative location resolved outside the assembler directory"

## Bundled configuration/templates from a derived image: copied when possible,
## a read-only destination only warns.
cat > "$tmp/bundled/extra.ttl" <<'TTL'
PREFIX f: <http://jena.apache.org/fuseki#>
PREFIX ja: <http://jena.hpl.hp.com/2005/11/Assembler#>
[] a f:Service; f:name "bundled"; f:endpoint [ f:name "query"; f:operation f:query ];
   f:dataset [ a ja:MemoryDataset ] .
TTL
printf '# bundled template\n' > "$tmp/templates/config-site"
bundles=(-v "$tmp/bundled:/opt/fuseki/configuration:ro" -v "$tmp/templates:/opt/fuseki/templates:ro")
serve "$tmp/fresh" "${bundles[@]}"
docker exec "$name" test -f /fuseki/configuration/extra.ttl || fail "bundled configuration not copied"
http "localhost:$port/\$/datasets" | jq -e '[.datasets[]."ds.name"] | index("/bundled")' >/dev/null || fail "bundled service not served"
docker exec "$name" test -f /fuseki/templates/config-site || fail "bundled templates not copied"
stop
# An operator's read-only file in configuration/ wins over the bundle. (Fuseki
# itself requires the configuration/ directory to be writable.)
mkdir -m 777 "$tmp/ro/configuration"
sed 's/"bundled"/"operator"/' "$tmp/bundled/extra.ttl" > "$tmp/operator.ttl"
chmod -R a+rX "$tmp"/{bundled,templates,operator.ttl}
serve "$tmp/ro" "${bundles[@]}" -v "$tmp/operator.ttl:/fuseki/configuration/extra.ttl:ro"
log_contains 'bundled /opt/fuseki/configuration was not copied' || fail "no read-only warning"
http "localhost:$port/\$/datasets" | jq -e '[.datasets[]."ds.name"] == ["/operator"]' >/dev/null || fail "operator file replaced"
docker exec "$name" test -f /fuseki/templates/config-site || fail "templates skipped after configuration warning"
stop

## docker build --build-arg JAVA_OPTS: the final stage must declare it (empty by
## default), and a baked value takes the same precedence as -e JAVA_OPTS. A
## committed layer stands in for a rebuild: same ENV, no builder or registry.
docker image inspect -f '{{json .Config.Env}}' "$image" | jq -e 'index("JAVA_OPTS=")' >/dev/null ||
  fail "image does not declare an empty JAVA_OPTS default"
docker create --name "$name" "$image" >/dev/null
docker commit --change 'ENV JAVA_OPTS=-Xmx77m' "$name" "$baked" >/dev/null
docker rm "$name" >/dev/null
opts() { docker run --rm "$@" sh -c 'echo "$JAVA_OPTS|$JVM_ARGS"'; }
[[ $(opts "$baked") == '-Xmx77m|-Xmx77m' ]] || fail "baked JAVA_OPTS not the default for both"
[[ $(opts -e JVM_ARGS=-Xmx55m "$baked") == '-Xmx77m|-Xmx55m' ]] || fail "JVM_ARGS changed baked server options"
[[ $(opts -e JAVA_OPTS=-Xmx66m "$baked") == '-Xmx66m|-Xmx66m' ]] || fail "runtime JAVA_OPTS did not replace baked value"
[[ $(opts -e JAVA_OPTS= "$baked") == '-Xmx'*' -XX:ActiveProcessorCount='*'|-Xmx'* ]] || fail "empty JAVA_OPTS did not restore automatic sizing"
[[ $(opts -e JAVA_OPTS= -e JVM_ARGS=-Xmx55m "$baked") == '-Xmx55m|-Xmx55m' ]] || fail "empty JAVA_OPTS ignored JVM_ARGS"
docker run -d --name "$name" -e ADMIN_PASSWORD "$baked" >/dev/null
for ((i=0;i<60;i++)); do
  if docker exec "$name" curl -fsS "localhost:3030/\$/ping" >/dev/null 2>&1; then break; fi
  sleep 1
done
cmdline | grep -Fx -- -Xmx77m >/dev/null || fail "server did not use baked JAVA_OPTS"
! cmdline | grep -F -- '-XX:ActiveProcessorCount' >/dev/null || fail "server added automatic flags to baked JAVA_OPTS"
stop
printf 'Entrypoint dispatch, legacy/fresh timeout, working directory, relative assembler, bundle and baked JAVA_OPTS checks passed.\n'
