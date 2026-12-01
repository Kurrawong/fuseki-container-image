# Build a query-only park catalogue and serve it

Choosing an access policy? See the [worked Fuseki assembler and Shiro examples](access/README.md).

Run in `examples/` on a Linux Docker host with Compose. Both steps use
`ghcr.io/kurrawong/fuseki:6.3.0-0` by default. To use a [local build](../docs/local-quickstarts.md)
instead, set `IMAGE` to its tag.

```sh
export ADMIN_PASSWORD=$(openssl rand -hex 24)
export STATE=$(mktemp -d)
sudo chown 1000:1000 "$STATE"  # bind mount must be writable by the container user
# Fresh store only. Do not start server unless build exits zero.
docker compose run --rm loader && docker compose up -d server
```

The assembler selects TDB2, a persistent GeoSPARQL index and a Lucene label index.
`/rdf/park.ttl` goes into the default graph; `/rdf/catalog.nq` retains its named graph.
No server command is supplied. The server uses the normal image healthcheck; the
short-lived loader has none. Check `docker compose ps` and wait for healthy.
`shiro.ini` allows anonymous `/$/ping` only; use TLS at a reverse proxy before
exposing Basic authentication remotely. The example binds only to loopback.

```sh
query() { curl -fsS -u "admin:$ADMIN_PASSWORD" -G http://localhost:3030/ds/query --data-urlencode "query=$1"; }
query 'ASK { GRAPH <https://example.org/catalog> { ?park ?p "open" } }'
query 'PREFIX text: <http://jena.apache.org/text#> SELECT ?park WHERE { ?park text:query "Riverside" }'
query 'PREFIX geo: <http://www.opengis.net/ont/geosparql#> SELECT ?w WHERE { ?park geo:hasGeometry/geo:asWKT ?w }'
docker compose down
```

To direct **triples** into a named graph, repeat with a new state directory and
triples-only input (do not relabel quads):

```sh
export STATE=$(mktemp -d) INPUT=$(mktemp -d)
sudo chown 1000:1000 "$STATE"
cp rdf/park.ttl "$INPUT/"; chmod 755 "$INPUT"
docker compose run --rm -e GRAPH=https://example.org/parks loader && docker compose up -d server
# After startup:
query 'ASK { GRAPH <https://example.org/parks> { ?p ?property "Riverside park" } }'
docker compose down
```

Equivalent standalone spatial indexing command (offline, after stopping the server;
use a fresh output file here to leave the configured index intact):

```sh
docker run --rm --no-healthcheck -v "$STATE:/fuseki" "${IMAGE:-ghcr.io/kurrawong/fuseki:6.3.0-0}" \
  spatial-index --dataset /fuseki/databases/ds --index /fuseki/check.index \
  --srs http://www.opengis.net/def/crs/OGC/1.3/CRS84
```

On a failed load, retain logs and retry in a new directory, never serve the
failed build. See [VM automation](systemd/README.md), [loader options and run
metadata](../docs/loader.md), and [runtime and JVM overrides](../docs/runtime.md).
