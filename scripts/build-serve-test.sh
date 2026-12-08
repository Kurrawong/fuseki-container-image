#!/usr/bin/env bash
set -euo pipefail
: "${FUSEKI_TEST_IMAGE:?set to the image to verify}"
image=$FUSEKI_TEST_IMAGE
name="fuseki-build-serve-$$"
volume=$(docker volume create)
rdf=$(mktemp -d)
capture=$(mktemp -d)
cleanup() {
  docker logs "$name" 2>/dev/null || true
  docker rm -f "$name" >/dev/null 2>&1 || true
  docker volume rm "$volume" >/dev/null
  rm -rf "$rdf" "$capture"
}
trap cleanup EXIT
chmod 755 "$rdf"
cp testdata/data-geosparql.ttl "$rdf/"
gzip -c testdata/persisted.nq > "$rdf/persisted quads.nq.gz"
printf 'invalid but unsupported\n' > "$rdf/notes.txt"
store=/fuseki/databases/test-geosparql
mounts=(-v "$volume:/fuseki" -v "$PWD/testdata/config-geosparql.ttl:/fuseki/ci.ttl:ro" --workdir /fuseki -e ASSEMBLER=ci.ttl)
build() {
  local expected=$1 rc=0
  docker run --rm "${mounts[@]}" -v "$rdf:/rdf:ro" -e THREADS=2 -e GRAPH=urn:ci:triples -e USE_XLOADER "$image" build \
    >"$capture/events" 2>"$capture/diagnostics" || rc=$?
  # The container is gone. Verify externally captured stdout AND Docker's status.
  jq -es --arg expected "$expected" --argjson rc "$rc" '
    (map(.run_id) | unique | length == 1) and .[0].event == "run_started" and
    .[-1].event == "run_finished" and .[-1].exit_code == $rc and
    (if $expected == "success" then $rc == 0 and .[-1].outcome == "success"
     else $rc != 0 and .[-1].reason == $expected end)' "$capture/events" >/dev/null || {
    echo "Unexpected build outcome (docker status $rc)" >&2; tail -1 "$capture/events" >&2; return 1;
  }
}
if [[ -z ${USE_XLOADER:-} ]]; then
  for kind in malformed nul; do
    case $kind in
      malformed) printf '<urn:broken> [\n' > "$rdf/bad.ttl" ;;
      nul) printf '# comment with \0 byte\n' > "$rdf/bad.ttl" ;;
    esac
    if [[ $kind == nul ]]; then build nul_byte; else build riot_failed; fi
    docker run --rm "${mounts[@]}" --entrypoint sh "$image" -ec 'test -z "$(find /fuseki -type d -name "Data-*" -print -quit)"'
  done
  rm "$rdf/bad.ttl"
fi
build success
run_id=$(jq -sr '.[-1].run_id' "$capture/events")
# Verify provenance while the server has never touched the volume.
docker run --rm "${mounts[@]}" --entrypoint cat "$image" "$store/generation.json" |
  jq -e --arg run_id "$run_id" --arg sha "$(sha256sum testdata/config-geosparql.ttl | cut -d' ' -f1)" '
    .run_id == $run_id and (.jena | length > 0) and .assembler_sha256 == $sha and
    .receipt_version == 2 and .input_count == 2 and (has("inputs") | not) and
    .input_manifest == "generation-inputs.jsonl" and
    .total_decoded_bytes == ([.input_preview[].decoded_bytes] | add) and
    ([.input_preview[].source] == ["/rdf/data-geosparql.ttl", "/rdf/persisted quads.nq.gz"])
  '
docker run --rm "${mounts[@]}" --entrypoint cat "$image" "$store/generation-inputs.jsonl" |
  jq -se --arg ttl "$(sha256sum testdata/data-geosparql.ttl | cut -d' ' -f1)" \
         --arg nq "$(sha256sum testdata/persisted.nq | cut -d' ' -f1)" '
    map(.input_id) == [1, 2] and map(.sha256_decoded) == [$ttl, $nq]
  '
# An occupied destination must be refused without altering the stopped store.
victim=$(docker run --rm "${mounts[@]}" --entrypoint find "$image" "$store" -name nodes.dat -print -quit)
[[ -n $victim ]]
checksum() { docker run --rm "${mounts[@]}" --entrypoint sha256sum "$image" "$victim"; }
before=$(checksum)
if docker run --rm "${mounts[@]}" "$image" spatial-index --dataset "$store" --index "$victim" >"$capture/refusal" 2>&1; then
  echo 'spatial-index accepted an occupied path' >&2; exit 1
fi
grep -Fq 'Spatial index destination is occupied' "$capture/refusal"
[[ $(checksum) == "$before" ]]
# The ASK checks below also verify the store remains queryable after refusal.
# Check offline artifacts before Fuseki can create its own empty indexes.
docker run --rm "${mounts[@]}" --entrypoint sh "$image" -ec '
  test -s "$1/spatial.index"
  test -n "$(find "$1/text_index" -name "segments_*" -print -quit)"
' _ "$store"
docker run -d --name "$name" "${mounts[@]}" -e ADMIN_PASSWORD=ci-query-password "$image" serve >/dev/null
request() { docker exec "$name" curl -fsS --max-time 20 "$@"; }
for ((i=0;i<90;i++)); do
  if request 'http://localhost:3030/$/ping' >/dev/null 2>&1; then break; fi
  sleep 1
done
ask() {
  echo "Checking: $1"
  request --user admin:ci-query-password -G 'http://localhost:3030/test-geosparql/sparql' --data-urlencode "query=$1" \
    -H 'Accept: application/sparql-results+json' | jq -e '.boolean == true'
}
ask 'ASK { GRAPH <urn:ci:triples> { <https://example.org/australia> a <http://www.opengis.net/ont/geosparql#Feature> } }'
ask 'ASK { GRAPH <urn:ci:source> { <urn:ci:quad> <urn:ci:predicate> "preserved" } }'
ask 'PREFIX text: <http://jena.apache.org/text#> ASK { <https://linked.data.gov.au/dataset/qld-addr/address/2fd46078-88c0-5f30-b43e-d2908d9445b6> text:query "Emmanulla" }'
ask 'PREFIX spatial: <http://jena.apache.org/spatial#> ASK { GRAPH <urn:ci:triples> { ?s spatial:withinBox (-28 151 -27 152) FILTER (?s = <https://linked.data.gov.au/dataset/qld-addr/address/2fd46078-88c0-5f30-b43e-d2908d9445b6>) } }'
