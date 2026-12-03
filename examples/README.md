# Load files and serve them with Compose

If your application needs label search or geographic lookups as well as SPARQL, this example builds a park catalogue with Lucene and a saved spatial index. You get a local, authenticated **query-only** service at `/ds/query`. For plain RDF queries you can [load files without a custom assembler](../docs/loader.md); for an empty Admin UI, [start just the server](../README.md#run-the-server).

## Build the catalogue and check it

Run from **`examples/`**, not the repository root, on a Linux host with local rootful Docker, Compose, curl, OpenSSL and port 3030 free. Use a fresh Compose project: the default name is `fuseki-worked`; export `COMPOSE_PROJECT_NAME` with an unused name if it already exists. Both services use the [same assembler](config.ttl) to locate the database and indexes. The loader must finish **before** the server opens them.

```sh
ADMIN_PASSWORD=$(openssl rand -hex 24) && export ADMIN_PASSWORD
STATE=$(mktemp -d) && export STATE
if [ "$(id -u)" != 1000 ]; then sudo chown 1000:1000 "$STATE"; fi
docker compose run --rm loader && docker compose up -d --wait server
```

Use a **fresh** state directory for each build. If the build fails, don't serve it; [check the error](../docs/loader-logging.md), fix it and build in a new directory. With the [sample inputs](rdf/), the park description is in the default graph and its status is in the catalogue's named graph. This query should return `"boolean": true`:

```sh
query() {
  curl -fsS -u "admin:$ADMIN_PASSWORD" -G http://127.0.0.1:3030/ds/query \
    -H 'Accept: application/sparql-results+json' --data-urlencode "query=$1"
}
query 'ASK { GRAPH <https://example.org/catalog> { <https://example.org/park> <https://example.org/status> "open" } }'
```

`docker compose down` stops and removes the server but keeps `$STATE`. To serve it again, reuse the same `STATE`, password and configuration and run `docker compose up -d --wait server` **without** the loader. The temporary host directory is for this exercise; use persistent storage for a deployment.

## Optional variations

- **Your own snapshot:** Before building, `export INPUT=/absolute/path/to/rdf` (files readable by UID 1000). Query a fact from that snapshot instead of the park example. The [Compose file](compose.yaml) mounts the input read-only; changing it does not change an already built database.
- **Your own image or access policy:** Export `IMAGE` before running Compose to use a [local build](../docs/local-quickstarts.md). The [example Shiro policy](shiro.ini) permits anonymous `/$/ping` only. Keep it unless you need [separate reader or writer access](access/README.md); use HTTPS for remote access.

<details><summary>Try the sample's label and geometry queries</summary>

While the sample is running, the first query should find `https://example.org/park` by label. The second reads its WKT point from the RDF; it is not a test of the spatial index.

```sh
query 'PREFIX text: <http://jena.apache.org/text#> SELECT ?park WHERE { ?park text:query "Riverside" }'
query 'PREFIX geo: <http://www.opengis.net/ont/geosparql#> SELECT ?w WHERE { ?park geo:hasGeometry/geo:asWKT ?w }'
```

For polygon and combined text/location searches, try the separate [Queensland address sample](../docs/geographic-queries.md).

</details>

<details><summary>Load triples into a named graph instead of the default graph</summary>

Use `GRAPH` if the consumer expects triples in a particular named graph; omit it otherwise. Quads retain their own graphs. In the same shell, stop the sample and build a separate store. The ASK should now find the label in the parks graph.

```sh
docker compose down
export STATE=$(mktemp -d) INPUT=$(mktemp -d)
if [ "$(id -u)" != 1000 ]; then sudo chown 1000:1000 "$STATE"; fi
cp rdf/park.ttl "$INPUT/"; chmod 755 "$INPUT"; chmod 644 "$INPUT/park.ttl"
docker compose run --rm -e GRAPH=https://example.org/parks loader && docker compose up -d --wait server
query 'ASK { GRAPH <https://example.org/parks> { ?p ?property "Riverside park" } }'
```

</details>

<details><summary>Make a separate index file for an offline check</summary>

The normal build already creates the configured spatial index. Only use the low-level tool if you want an **additional** file. Stop the server first and choose an unused output filename:

```sh
docker compose down &&
  docker run --rm --no-healthcheck -v "$STATE:/fuseki" "${IMAGE:-ghcr.io/kurrawong/fuseki:6.3.0-0}" \
    spatial-index --dataset /fuseki/databases/ds --index /fuseki/check.index \
    --srs http://www.opengis.net/def/crs/OGC/1.3/CRS84
```

`check.index` is not selected by the running configuration. To correct stale query results instead, follow [Refresh the spatial index](../docs/spatial-refresh.md).

</details>
