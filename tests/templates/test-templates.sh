#!/usr/bin/env bash
# Build, serve and query every template, then start each on an empty base.
# Run from the repository root. Templates are checked concurrently.
set -euo pipefail
: "${FUSEKI_TEST_IMAGE:?set to the image to verify}"
image=$FUSEKI_TEST_IMAGE
work=$(mktemp -d); chmod 755 "$work"
run="fuseki-templates-$$"
cleanup() {
  jobs -p | xargs -r kill 2>/dev/null || true
  wait || true
  docker ps -aq --filter "label=$run" | xargs -r docker rm -f >/dev/null || true
  docker volume ls -q --filter "label=$run" | xargs -r docker volume rm >/dev/null || true
  rm -rf "$work"
}
trap cleanup EXIT
mkdir "$work/rdf"; cp testdata/data-geosparql.ttl "$work/rdf/"; chmod -R a+rX "$work/rdf"

check() (
  set -euo pipefail
  template=$1 file=$PWD/templates/$1.ttl
  fail() { echo "$template: $*" >&2; exit 1; }
  start() {  # container, volume
    docker run -d --name "$1" --label "$run" -v "$2:/fuseki" -v "$file:/etc/site/config.ttl:ro" \
      -e ASSEMBLER=/etc/site/config.ttl -e ADMIN_PASSWORD=ci-templates -e JAVA_OPTS=-Xmx384m "$image" serve >/dev/null
    wait_ready "$1"
  }
  wait_ready() {
    for ((i=0; i<90; i++)); do
      ! docker exec "$1" curl -fsS --max-time 5 'http://localhost:3030/$/ping' >/dev/null 2>&1 || return 0
      sleep 1
    done
    docker logs "$1" >&2; fail "server did not start"
  }
  request() { docker exec "$1" curl -fsS --max-time 20 -u admin:ci-templates "${@:2}"; }
  ask() {  # container, query, expected
    local got
    got=$(request "$1" -G http://localhost:3030/myds/query --data-urlencode "query=$2" \
      -H 'Accept: application/sparql-results+json' | jq .boolean)
    [[ $got == "$3" ]] || { docker logs "$1" >&2; fail "expected $3, got '$got': $2"; }
  }
  text='PREFIX text: <http://jena.apache.org/text#> PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#> PREFIX ex: <https://example.com/>'
  update() {  # container: add a label in a named graph through the live service
    request "$1" http://localhost:3030/myds/update --data-urlencode \
      'update=INSERT DATA { GRAPH <urn:ci:live> { <urn:ci:new> <http://www.w3.org/2000/01/rdf-schema#label> "quokka" } }' >/dev/null
    check_label "$1"
  }
  check_label() {
    ask "$1" 'ASK { <urn:ci:new> <http://www.w3.org/2000/01/rdf-schema#label> "quokka" }' true
    [[ $template != *full-text* ]] || ask "$1" "$text ASK { <urn:ci:new> text:query 'quokka' }" true
  }

  built=$(docker volume create --label "$run")
  docker run --rm --label "$run" --no-healthcheck -v "$built:/fuseki" -v "$file:/etc/site/config.ttl:ro" \
    -v "$work/rdf:/rdf:ro" -e ASSEMBLER=/etc/site/config.ttl -e GRAPH=urn:ci:addresses -e THREADS=1 -e JVM_ARGS=-Xmx384m \
    "$image" build >"$work/$template.log" 2>&1 || { cat "$work/$template.log" >&2; fail "build failed"; }
  start "$run-$template" "$built"
  address=https://linked.data.gov.au/dataset/qld-addr/address/2fd46078-88c0-5f30-b43e-d2908d9445b6
  ask "$run-$template" "ASK { <$address> a ?type }" true
  if [[ $template == *full-text* ]]; then
    ask "$run-$template" "$text ASK { <$address> text:query 'Emmanulla' }" true
    ask "$run-$template" "$text ASK { <$address> text:query (ex:allFtsFields 'Emmanulla') }" true
    ask "$run-$template" "$text ASK { <$address> text:query 'Moorooka' }" false
  fi
  if [[ $template == *geosparql* ]]; then
    box='PREFIX spatial: <http://jena.apache.org/spatial#>'
    ask "$run-$template" "$box ASK { ?s spatial:withinBox (-28 151 -27 152) FILTER(?s = <$address>) }" true
    ask "$run-$template" "$box ASK { ?s spatial:withinBox (-20 151 -19 152) FILTER(?s = <$address>) }" false
  fi
  update "$run-$template"
  docker rm -f "$run-$template" >/dev/null

  empty="$run-$template-empty"
  start "$empty" "$(docker volume create --label "$run")"
  update "$empty"
  docker restart "$empty" >/dev/null
  wait_ready "$empty"
  check_label "$empty"
  # GeoSPARQL inference must not populate the user's graph with schema triples.
  ask "$empty" 'ASK { GRAPH <urn:ci:live> { ?s ?p ?o } } HAVING (COUNT(*) = 1)' true
  docker rm -f "$empty" >/dev/null
  echo "Template $template passed."
)

pids=()
for path in templates/*.ttl; do
  name=${path##*/}
  check "${name%.ttl}" & pids+=("$!")
done
failed=0
for pid in "${pids[@]}"; do wait "$pid" || failed=1; done
exit "$failed"
