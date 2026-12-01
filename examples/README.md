# Load files and serve them with Compose

Choosing an access policy? See the [worked Fuseki assembler and Shiro examples](access/README.md).

From `examples/` on a Linux Docker host, build the sample park catalogue. To use your own files instead, set `INPUT` to their absolute directory. Always use a **fresh** state directory; never load into a database someone is querying.

```sh
export ADMIN_PASSWORD=$(openssl rand -hex 24)
export STATE=$(mktemp -d)
sudo chown 1000:1000 "$STATE"
docker compose run --rm loader && docker compose up -d server
docker compose ps
```

Wait for `server` to be healthy. With the sample data this query returns `true` (the park is open):

```sh
query() { curl -fsS -u "admin:$ADMIN_PASSWORD" -G http://localhost:3030/ds/query --data-urlencode "query=$1"; }
query 'ASK { GRAPH <https://example.org/catalog> { <https://example.org/park> <https://example.org/status> "open" } }'
```

`docker compose down` stops the server and keeps `$STATE`. If the build failed, inspect its output and retry in a new directory; don't serve the failed build.

<details><summary>Where the data, indexes and credentials come from</summary>

[Compose](compose.yaml) uses `ghcr.io/kurrawong/fuseki:6.3.0-0` for both steps. Set `IMAGE` to use a [local build](../docs/local-quickstarts.md) instead. The [assembler](config.ttl) selects TDB2, a persistent spatial index and a Lucene label index. `/rdf/park.ttl` goes in the default graph; `/rdf/catalog.nq` keeps its named graph. The server uses the image's default command and healthcheck. The one-shot loader disables the healthcheck. The [Shiro policy](shiro.ini) allows anonymous `/$/ping` only. Access is local; use HTTPS for remote clients.

</details>

<details><summary>Try text and geometry queries</summary>

While the example is running, use the same `query` function:

```sh
query 'PREFIX text: <http://jena.apache.org/text#> SELECT ?park WHERE { ?park text:query "Riverside" }'
query 'PREFIX geo: <http://www.opengis.net/ont/geosparql#> SELECT ?w WHERE { ?park geo:hasGeometry/geo:asWKT ?w }'
```

See also the [Queensland address queries](../docs/geographic-queries.md).

</details>

<details><summary>Load triples into a named graph</summary>

In the same shell, stop the first server and build a separate store. `GRAPH` applies only to triples; quads keep their graphs.

```sh
docker compose down
export STATE=$(mktemp -d) INPUT=$(mktemp -d)
sudo chown 1000:1000 "$STATE"
cp rdf/park.ttl "$INPUT/"; chmod 755 "$INPUT"
docker compose run --rm -e GRAPH=https://example.org/parks loader && docker compose up -d server
# Once docker compose ps shows healthy:
query 'ASK { GRAPH <https://example.org/parks> { ?p ?property "Riverside park" } }'
```

</details>

<details><summary>Build a separate spatial index offline</summary>

Stop the server first. A fresh output filename leaves the configured index intact:

```sh
docker compose down
docker run --rm --no-healthcheck -v "$STATE:/fuseki" "${IMAGE:-ghcr.io/kurrawong/fuseki:6.3.0-0}" \
  spatial-index --dataset /fuseki/databases/ds --index /fuseki/check.index \
  --srs http://www.opengis.net/def/crs/OGC/1.3/CRS84
```

</details>

[Loader options and receipts](../docs/loader.md) · [Runtime settings](../docs/runtime.md) · [Scheduled VM reloads](systemd/README.md)
