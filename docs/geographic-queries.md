# Query the Queensland address sample

Use the [Queensland address sample](../testdata/data-geosparql.ttl) to try location and text searches. Start the sample once, then run the queries you want in the same shell.

<details><summary>Start the address sample (required)</summary>

From the repository root, use Bash, Docker, OpenSSL, jq, curl and a free port 3030. Mount the [address configuration](../testdata/config-geosparql.ttl) separately from the RDF input.

```bash
IMAGE=${IMAGE:-ghcr.io/kurrawong/fuseki:6.3.0-0}
export ADMIN_PASSWORD=$(openssl rand -hex 24)
URL=http://127.0.0.1:3030
BASE=$(docker volume create)
site=(-v "$BASE:/fuseki" -v "$PWD/testdata/config-geosparql.ttl:/etc/site/addresses.ttl:ro" -e ASSEMBLER=/etc/site/addresses.ttl)
# This assembler queries the union of named graphs; put the Turtle triples in one.
docker run --rm --no-healthcheck "${site[@]}" -e GRAPH=https://example.org/addresses \
  -v "$PWD/testdata/data-geosparql.ttl:/rdf/addresses.ttl:ro" "$IMAGE" build &&
  SERVER=$(docker run -d --rm -p 127.0.0.1:3030:3030 -e ADMIN_PASSWORD "${site[@]}" "$IMAGE" serve)
```

After success, define this helper. It authenticates each query and prints the rows as JSON:

```bash
curl -fsS --retry 60 --retry-delay 1 --retry-all-errors --retry-max-time 90 "$URL/\$/ping" >/dev/null
addresses() {
  curl -fsS -u "admin:$ADMIN_PASSWORD" -G "$URL/test-geosparql/sparql" \
    -H 'Accept: application/sparql-results+json' --data-urlencode "query=$1" | jq '.results.bindings'
}
```

If the build fails, leave the server stopped and retry with a fresh volume.

</details>

<details><summary>Find the two addresses inside a polygon</summary>

**Within a user-supplied polygon.** `geof:sfWithin` compares geometry literals. WKT here uses longitude followed by latitude. This polygon selects two addresses:

```bash
addresses 'PREFIX geo: <http://www.opengis.net/ont/geosparql#>
PREFIX geof: <http://www.opengis.net/def/function/geosparql/>
SELECT DISTINCT ?address WHERE {
  ?address geo:hasGeometry/geo:asWKT ?point .
  FILTER(geof:sfWithin(?point, "POLYGON ((152.685242 -27.161808, 152.698975 -27.829361, 153.492737 -27.829361, 153.435059 -27.178912, 152.685242 -27.161808))"^^geo:wktLiteral))
}'
```

</details>

<details><summary>Find the four addresses within Australia</summary>

**Within a feature already in the dataset.** With query rewriting enabled in this assembler, use the relation between features. The example Australia polygon contains four sample addresses:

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
