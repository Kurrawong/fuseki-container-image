# Search by location or words

This guide shows how to find things inside an area, near a point or by the words in their names. The first part works with your own data. The second part is a [small sample](#try-it-on-sample-data) where the right answers are already known.

If searches are missing recent changes, see [Refresh the spatial index](spatial-refresh.md).

## What your data and settings need

| To search by | Your data needs | Your [settings file](../examples/README.md#change-the-settings) needs |
| --- | --- | --- |
| Location | Places linked to a shape with `geo:hasGeometry`, and the shape's position in `geo:asWKT` | A `geosparqlDataset` |
| Words | Text in a property such as `rdfs:label` | A `text:TextDataset` that lists that property |

A database loaded with the [basic guide](loader.md) has neither. Use the [Compose guide](../examples/README.md) or a [dataset template](../templates/README.md) to add them.

In Turtle, a place with a location looks like this:

```turtle
@prefix geo:  <http://www.opengis.net/ont/geosparql#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .

<https://example.org/park> rdfs:label "Riverside park" ;
    geo:hasGeometry <https://example.org/park-location> .
<https://example.org/park-location> geo:asWKT "POINT(153.0 -27.5)"^^geo:wktLiteral .
```

## Queries you can adapt

Change the coordinates and words to your own.

**Watch the order of coordinates.** Shapes written as text (WKT), as here, use **longitude then latitude**. `spatial:` searches use **latitude then longitude**. Mixing them up is an easy way to get no results.

If your data is in a named graph and your settings don't include `tdb2:unionDefaultGraph true`, put the search inside `GRAPH <https://your.graph/name> { … }`.

**Inside an area you draw.** List the corners in order, and finish on the one you started with:

```sparql
PREFIX geo:  <http://www.opengis.net/ont/geosparql#>
PREFIX geof: <http://www.opengis.net/def/function/geosparql/>
SELECT DISTINCT ?place WHERE {
  ?place geo:hasGeometry/geo:asWKT ?location .
  FILTER(geof:sfWithin(?location, "POLYGON((152 -28, 154 -28, 154 -26, 152 -26, 152 -28))"^^geo:wktLiteral))
}
```

**Near a point.** The numbers are latitude, longitude and distance in kilometres:

```sparql
PREFIX spatial: <http://jena.apache.org/spatial#>
SELECT DISTINCT ?place WHERE { ?place spatial:nearby (-27.5 153.0 20) }
```

The results can include larger areas that cover the point, not just single places.

**Inside another place in your data.** Use this when the area, such as a suburb, is in your data with its own shape:

```sparql
PREFIX geo: <http://www.opengis.net/ont/geosparql#>
SELECT DISTINCT ?place WHERE { ?place geo:sfWithin <https://your.data/area> }
```

**By words.** The property must be one your settings make searchable:

```sparql
PREFIX text: <http://jena.apache.org/text#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT ?thing WHERE { ?thing text:query (rdfs:label "river") }
```

To combine searches, put both conditions in one query and use the same variable, as in the [last example below](#words-and-location-together).

## Try it on sample data

This loads four [Queensland addresses](../testdata/data-geosparql.ttl), plus a rough rectangle around Australia (not its real border). You need Bash, Docker, OpenSSL, jq and curl. Run everything from the top folder of this repository, in one terminal.

**1. Load the addresses and start the server.** This sample has [its own settings file](../testdata/config-geosparql.ttl).

```bash
IMAGE=${IMAGE:-ghcr.io/kurrawong/fuseki:6.4.0-0}
ADMIN_PASSWORD=$(openssl rand -hex 24) && export ADMIN_PASSWORD
BASE=$(docker volume create)
site=(-v "$BASE:/fuseki" -v "$PWD/testdata/config-geosparql.ttl:/etc/site/addresses.ttl:ro" -e ASSEMBLER=/etc/site/addresses.ttl)
# This assembler queries the union of named graphs; put the Turtle triples in one.
docker run --rm --no-healthcheck "${site[@]}" -e GRAPH=https://example.org/addresses \
  -v "$PWD/testdata/data-geosparql.ttl:/rdf/addresses.ttl:ro" "$IMAGE" build &&
  SERVER=$(docker run -d --rm -p 127.0.0.1::3030 -e ADMIN_PASSWORD "${site[@]}" "$IMAGE" serve)
```

If the build fails, the server won't start. Run the step again to start over.

**2. Wait for the server and make a shortcut.** This creates a command called `addresses` that sends a query and prints the results.

```bash
set -o pipefail
URL=http://$(docker port "$SERVER" 3030/tcp)
curl -fsS --retry 60 --retry-delay 1 --retry-all-errors --retry-max-time 90 "$URL/\$/ping" >/dev/null
addresses() {
  curl -fsS -u "admin:$ADMIN_PASSWORD" -G "$URL/test-geosparql/sparql" \
    -H 'Accept: application/sparql-results+json' --data-urlencode "query=$1" | jq '.results.bindings'
}
```

### Inside an area

You should get two addresses, in Springwood and Moorooka:

```bash
addresses 'PREFIX geo: <http://www.opengis.net/ont/geosparql#>
PREFIX geof: <http://www.opengis.net/def/function/geosparql/>
SELECT DISTINCT ?address WHERE {
  ?address geo:hasGeometry/geo:asWKT ?point .
  FILTER(geof:sfWithin(?point, "POLYGON ((152.685242 -27.161808, 152.698975 -27.829361, 153.492737 -27.829361, 153.435059 -27.178912, 152.685242 -27.161808))"^^geo:wktLiteral))
}'
```

### Inside another place

All four addresses are inside the Australia rectangle:

```bash
addresses 'PREFIX addr: <https://linked.data.gov.au/def/addr/>
PREFIX geo: <http://www.opengis.net/ont/geosparql#>
SELECT DISTINCT ?address WHERE {
  ?address a addr:Address ; geo:sfWithin <https://example.org/australia> .
}'
```

### Words and location together

This finds labels containing "Drive", then keeps only the ones inside the rectangle. You should get two:

```bash
addresses 'PREFIX text: <http://jena.apache.org/text#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX geo: <http://www.opengis.net/ont/geosparql#>
SELECT DISTINCT ?address ?label WHERE {
  (?address ?score ?label) text:query (rdfs:label "Drive") .
  ?address geo:sfWithin <https://example.org/australia> .
}'
```

Getting the right rows doesn't prove which index was used. To learn more, see Jena's guides to [GeoSPARQL](https://jena.apache.org/documentation/geosparql/) and [text search](https://jena.apache.org/documentation/query/text-query.html).

### Clean up

Stop the sample with `docker stop "$SERVER"`. To **permanently delete** its database as well, run `docker volume rm "$BASE"`.
