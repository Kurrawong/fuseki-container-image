# Query the Queensland address sample

These examples use the repository's [address data](../testdata/data-geosparql.ttl) and [address assembler](../testdata/config-geosparql.ttl), not the small park catalogue. Run the [shared setup](local-quickstarts.md#shared-setup) from the repository root, stop any example using port 3030, and use a new volume. Mount just the data file under `/rdf` so the assembler isn't loaded as input.

```bash
BASE=$(docker volume create)
site=(-v "$BASE:/fuseki" -v "$PWD/testdata/config-geosparql.ttl:/etc/site/addresses.ttl:ro" -e ASSEMBLER=/etc/site/addresses.ttl)
# This assembler queries the union of named graphs; put the Turtle triples in one.
docker run --rm --no-healthcheck "${site[@]}" -e GRAPH=https://example.org/addresses \
  -v "$PWD/testdata/data-geosparql.ttl:/rdf/addresses.ttl:ro" "$IMAGE" build &&
  SERVER=$(docker run -d --rm -p 127.0.0.1:3030:3030 -e ADMIN_PASSWORD "${site[@]}" "$IMAGE" serve)
```

After success, define this helper. It authenticates each query and prints the rows as JSON:

```bash
wait_for_server
addresses() {
  curl -fsS -u "admin:$ADMIN_PASSWORD" -G "$URL/test-geosparql/sparql" \
    -H 'Accept: application/sparql-results+json' --data-urlencode "query=$1" | jq '.results.bindings'
}
```

**Within a user-supplied polygon.** `geof:sfWithin` compares geometry literals. WKT here uses longitude followed by latitude. This polygon selects two addresses:

```bash
addresses 'PREFIX geo: <http://www.opengis.net/ont/geosparql#>
PREFIX geof: <http://www.opengis.net/def/function/geosparql/>
SELECT DISTINCT ?address WHERE {
  ?address geo:hasGeometry/geo:asWKT ?point .
  FILTER(geof:sfWithin(?point, "POLYGON ((152.685242 -27.161808, 152.698975 -27.829361, 153.492737 -27.829361, 153.435059 -27.178912, 152.685242 -27.161808))"^^geo:wktLiteral))
}'
```

**Within a feature already in the dataset.** With query rewriting enabled in this assembler, use the relation between features. The example Australia polygon contains four sample addresses:

```bash
addresses 'PREFIX addr: <https://linked.data.gov.au/def/addr/>
PREFIX geo: <http://www.opengis.net/ont/geosparql#>
SELECT DISTINCT ?address WHERE {
  ?address a addr:Address ; geo:sfWithin <https://example.org/australia> .
}'
```

**Search labels within that feature.** Lucene's `text:query` searches the configured label field; join on the address to apply the geographic condition. Two matching labels contain “Drive”:

```bash
addresses 'PREFIX text: <http://jena.apache.org/text#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX geo: <http://www.opengis.net/ont/geosparql#>
SELECT DISTINCT ?address ?label WHERE {
  (?address ?score ?label) text:query (rdfs:label "Drive") .
  ?address geo:sfWithin <https://example.org/australia> .
}'
docker stop "$SERVER" && docker volume rm "$BASE"
```

See Jena's [GeoSPARQL](https://jena.apache.org/documentation/geosparql/) and [text query](https://jena.apache.org/documentation/query/text-query.html) guides for additional functions and result bindings. Query results alone don't establish which index a query plan used.
