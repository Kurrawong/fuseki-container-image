# Query the Queensland address sample

If you're writing a location search, use this [four-address fixture](../testdata/data-geosparql.ttl) to check your SPARQL against known answers. Start it once, then compare a polygon filter, a stored feature boundary and a label search. Skip this extra dataset for an ordinary [server quickstart](../README.md#run-the-server); to diagnose a stale index, use the [index-specific check](spatial-refresh.md) instead.

## Start the address sample

From the repository root, use Bash, Docker, OpenSSL, jq and curl. Mount the [address configuration](../testdata/config-geosparql.ttl) separately from the RDF input.

```bash
IMAGE=${IMAGE:-ghcr.io/kurrawong/fuseki:6.3.0-0}
ADMIN_PASSWORD=$(openssl rand -hex 24) && export ADMIN_PASSWORD
BASE=$(docker volume create)
site=(-v "$BASE:/fuseki" -v "$PWD/testdata/config-geosparql.ttl:/etc/site/addresses.ttl:ro" -e ASSEMBLER=/etc/site/addresses.ttl)
# This assembler queries the union of named graphs; put the Turtle triples in one.
docker run --rm --no-healthcheck "${site[@]}" -e GRAPH=https://example.org/addresses \
  -v "$PWD/testdata/data-geosparql.ttl:/rdf/addresses.ttl:ro" "$IMAGE" build &&
  SERVER=$(docker run -d --rm -p 127.0.0.1::3030 -e ADMIN_PASSWORD "${site[@]}" "$IMAGE" serve)
```

If the build fails, leave the server stopped and retry with a fresh volume. After success, look up the port and define this helper to print result rows as JSON:

```bash
set -o pipefail
URL=http://$(docker port "$SERVER" 3030/tcp)
curl -fsS --retry 60 --retry-delay 1 --retry-all-errors --retry-max-time 90 "$URL/\$/ping" >/dev/null
addresses() {
  curl -fsS -u "admin:$ADMIN_PASSWORD" -G "$URL/test-geosparql/sparql" \
    -H 'Accept: application/sparql-results+json' --data-urlencode "query=$1" | jq '.results.bindings'
}
```

## Check a user-supplied polygon

Use `geof:sfWithin` when you have the boundary as WKT rather than as a feature in the dataset. WKT here uses longitude followed by latitude. Expect two address IDs (Springwood and Moorooka):

```bash
addresses 'PREFIX geo: <http://www.opengis.net/ont/geosparql#>
PREFIX geof: <http://www.opengis.net/def/function/geosparql/>
SELECT DISTINCT ?address WHERE {
  ?address geo:hasGeometry/geo:asWKT ?point .
  FILTER(geof:sfWithin(?point, "POLYGON ((152.685242 -27.161808, 152.698975 -27.829361, 153.492737 -27.829361, 153.435059 -27.178912, 152.685242 -27.161808))"^^geo:wktLiteral))
}'
```

## Optional: search by feature or by label

<details><summary>Find the four addresses within the sample Australia bounding box</summary>

**Within a feature already in the dataset.** With query rewriting enabled in this assembler, use the relation between features. The fixture uses a bounding box, not a national boundary. It contains all four sample addresses:

```bash
addresses 'PREFIX addr: <https://linked.data.gov.au/def/addr/>
PREFIX geo: <http://www.opengis.net/ont/geosparql#>
SELECT DISTINCT ?address WHERE {
  ?address a addr:Address ; geo:sfWithin <https://example.org/australia> .
}'
```

</details>

<details><summary>Find the two Australian addresses matching “Drive”</summary>

**Search labels within that feature.** Lucene's `text:query` searches the configured label field; join on the address to apply the geographic condition. Two matching labels contain “Drive”:

```bash
addresses 'PREFIX text: <http://jena.apache.org/text#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX geo: <http://www.opengis.net/ont/geosparql#>
SELECT DISTINCT ?address ?label WHERE {
  (?address ?score ?label) text:query (rdfs:label "Drive") .
  ?address geo:sfWithin <https://example.org/australia> .
}'
```

See Jena's [GeoSPARQL](https://jena.apache.org/documentation/geosparql/) and [text query](https://jena.apache.org/documentation/query/text-query.html) guides for additional functions and result bindings. Query results alone don't establish which index a query plan used.

</details>

When finished, stop the example with `docker stop "$SERVER"`. To discard **only this sample database**, run `docker volume rm "$BASE"`.
