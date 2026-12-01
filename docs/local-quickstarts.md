# Build and run 6.3.0-0 locally

## Shared setup

Use Bash on a Linux Docker host with curl, jq, OpenSSL and port 3030 free. From the **repository root**, build the local image and generate a password. Stay in the same shell for the steps below or the [geographic query tutorial](geographic-queries.md).

```bash
export IMAGE=fuseki-local:6.3.0-0
docker build -t "$IMAGE" docker/
export ADMIN_PASSWORD=$(openssl rand -hex 24)
URL=http://127.0.0.1:3030
wait_for_server() {
  curl -fsS --retry 60 --retry-delay 1 --retry-connrefused --retry-all-errors \
    --retry-max-time 90 "$URL/\$/ping" >/dev/null
}
```

## Build the park catalogue, then serve it

Mount the same fresh volume and [configuration](../examples/config.ttl) in both steps. Supply the [sample input files](../examples/rdf) only to the build. Continue only if the build and server start succeed.

```bash
BASE=$(docker volume create)
site=(-v "$BASE:/fuseki" -v "$PWD/examples/config.ttl:/etc/site/config.ttl:ro" -e ASSEMBLER=/etc/site/config.ttl)
docker run --rm --no-healthcheck "${site[@]}" -v "$PWD/examples/rdf:/rdf:ro" "$IMAGE" build &&
  SERVER=$(docker run -d --rm -p 127.0.0.1:3030:3030 -e ADMIN_PASSWORD "${site[@]}" "$IMAGE" serve)
```

The catalogue records that the park is open. This authenticated query should print `true`:

```bash
wait_for_server && curl -fsS -G -u "admin:$ADMIN_PASSWORD" "$URL/ds/query" \
  -H 'Accept: application/sparql-results+json' \
  --data-urlencode 'query=ASK { GRAPH <https://example.org/catalog> { <https://example.org/park> <https://example.org/status> "open" } }' \
  | jq -e '.boolean == true'
docker stop "$SERVER"
# Optional: delete only this disposable catalogue and its indexes.
docker volume rm "$BASE"
```

For Compose and host directories, follow the [worked example](../examples/README.md).
