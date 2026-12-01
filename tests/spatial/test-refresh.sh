#!/usr/bin/env bash
# Destructive fixture, NEVER points at a supplied dataset/server. Docker chooses a loopback port.
set -euo pipefail
: "${FUSEKI_TEST_IMAGE:?select the local 6.3.0 image}"
repo=$(cd "$(dirname "$0")/../.." && pwd)
image=$FUSEKI_TEST_IMAGE
version=$(docker run --rm --entrypoint riot "$image" --version 2>&1)
[[ $version == *6.3.0* ]] || { echo "expected Jena 6.3.0: $version" >&2; exit 1; }
work=$(mktemp -d); blue=$(docker volume create); green=$(docker volume create); vol=$blue; server=''; blue_server=''
cleanup() {
  if [[ -n $server ]]; then docker logs --tail 50 "$server" >&2; docker rm -f "$server" >/dev/null; fi
  if [[ -n $blue_server ]]; then docker rm -f "$blue_server" >/dev/null; fi
  docker volume rm "$blue" "$green" >/dev/null; rm -rf "$work"
}
trap cleanup EXIT
chmod 755 "$work"
export ADMIN_PASSWORD=$(openssl rand -hex 24) NETRC=$work/credentials
(umask 077; printf 'machine 127.0.0.1 login admin password %s\n' "$ADMIN_PASSWORD" > "$NETRC")
# Same dataset/indices as the query-only worked example; isolated explicit admin and update endpoints.
cp "$repo/examples/config.ttl" "$work/config.ttl"
printf '\n<#service> fuseki:endpoint [ fuseki:name "update" ; fuseki:operation fuseki:update ], [ fuseki:name "reindex" ; fuseki:operation fuseki:spatial-indexer ] .\n' >> "$work/config.ttl"
common=(-v "$work/config.ttl:/etc/site/config.ttl:ro" -e ASSEMBLER=/etc/site/config.ttl)
run() { docker run --rm -v "$vol:/fuseki" "${common[@]}" "$@"; }
inspect() { docker run --rm -v "$vol:/fuseki:ro" --entrypoint sh "$image" -ec "$1"; }
req() { curl --netrc-file "$NETRC" -fsS --max-time 10 "$@"; }
start() {
  server=$(docker run -d -v "$vol:/fuseki" "${common[@]}" -p 127.0.0.1::3030 -e ADMIN_PASSWORD "$image")
  url=http://$(docker port "$server" 3030/tcp)/ds
  for ((i=0;i<90;i++)); do if req -G "$url/query" --data-urlencode 'query=ASK {}' >/dev/null 2>&1; then return; fi; sleep 1; done; return 1
}
stop() { docker stop -t 30 "$server" >/dev/null; docker rm "$server" >/dev/null; server=''; }
select_ids() {
  req -G "$url/query" -H 'Accept: application/sparql-results+json' --data-urlencode "query=SELECT DISTINCT ?s WHERE { $1 } ORDER BY ?s" | jq -er '[.results.bindings[].s.value | split("/")[-1]] | join(",")'
}
check() {
  local rdf box
  rdf=$(select_ids '?s <http://www.opengis.net/ont/geosparql#hasGeometry>/<http://www.opengis.net/ont/geosparql#asWKT> ?w')
  box=$(select_ids '?s <http://jena.apache.org/spatial#withinBox> (-28 152 -26 154)')
  echo "$1: RDF=$rdf box=$box"
  [[ $rdf == "$2" && $box == "$3" ]]
}
insert() {
  req "$url/update" --data-urlencode "update=PREFIX geo: <http://www.opengis.net/ont/geosparql#> INSERT DATA { <https://example.org/$1> a geo:Feature ; geo:hasGeometry <https://example.org/$1-geom> . <https://example.org/$1-geom> a geo:Geometry ; geo:asWKT \"POINT(153 -27)\"^^geo:wktLiteral }"
}
run -v "$repo/examples/rdf:/rdf:ro" "$image" build
receipt=$(inspect 'sha256sum /fuseki/databases/ds/generation.json')
start
check initial park park
insert added
check insert added,park park
stop; start
check restart-saved added,park park
[[ $(curl -sS -o /dev/null -w '%{http_code}' "$url/reindex?command=status") == 401 ]]
"$repo/scripts/spatial-refresh.sh" "$url/reindex"
check online added,park added,park
stop; start
check restart-refreshed added,park added,park
insert later
check insert-again added,later,park added,park
stop
# Cold, whole-base copy; no serving process and no second writer of either store.
docker run --rm --network none --read-only --user 0 --entrypoint cp -v "$blue:/source:ro" \
  --mount "type=volume,src=$green,dst=/candidate,volume-nocopy" "$image" -a /source/. /candidate/
maint=(-e SKIP_LOAD=true -e SPATIAL=true -e TEXT=false -e STATS=false -e COMPRESS=false)
vol=$green
if run "${maint[@]}" -e SPATIAL_INDEX_FILE=/fuseki/databases/ds "$image" build; then echo 'unsafe target accepted' >&2; exit 1; fi
# Exercise the fallback: restart the untouched source, whose index is still stale.
vol=$blue; start; check restored-source added,later,park added,park
blue_server=$server; blue_url=$url; server=''; vol=$green
run "${maint[@]}" "$image" build
[[ $(inspect 'sha256sum /fuseki/databases/ds/generation.json') == "$receipt" ]]
inspect 'jq -e ".skip_load and (.text_enabled == false) and (.spatial_index == \"/fuseki/spatial.index\") and (.stats == false) and (.compressed_export == false)" /fuseki/databases/ds/maintenance-*.json'
start
check offline added,later,park added,later,park
# Both servers are warm, on private ports, no shared writable volume. Probe both.
green_url=$url; url=$blue_url; check still-blue added,later,park added,park; url=$green_url
check selected-green added,later,park added,later,park
docker stop -t 30 "$blue_server" >/dev/null; docker rm "$blue_server" >/dev/null; blue_server=''
stop
# No configured file: the same dataset is used to build an in-memory index at each startup.
sed -i 's@geo:spatialIndexFile "/fuseki/spatial.index" ; @@' "$work/config.ttl"
start; insert memory
check memory-live added,later,memory,park added,later,park
stop; start
check memory-restart added,later,memory,park added,later,memory,park
# This operator/assembler still returned the deleted link's feature before refresh.
req "$url/update" --data-urlencode 'update=DELETE WHERE { <https://example.org/memory> <http://www.opengis.net/ont/geosparql#hasGeometry> ?g }' >/dev/null
check memory-delete added,later,park added,later,memory,park
"$repo/scripts/spatial-refresh.sh" "$url/reindex"
check memory-delete-refreshed added,later,park added,later,park
stop
