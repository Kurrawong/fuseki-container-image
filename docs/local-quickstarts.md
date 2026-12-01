# Build and run 6.3.0-0 locally

From the repository root, build your checkout and select it for the [Compose example](../examples/README.md). A successful build creates a local tag; nothing is published.

## Shared setup

```bash
export IMAGE=fuseki-local:6.3.0-0
docker build -t "$IMAGE" docker/
```

For Compose, change to `examples/` and follow its instructions in the same shell. To run the park sample without Compose, **stay at the repository root** and follow both steps below.

<details><summary>1. Set up the Docker-only example</summary>

Use Bash, curl, jq, OpenSSL and a free port 3030. Keep this shell open:

```bash
export ADMIN_PASSWORD=$(openssl rand -hex 24)
URL=http://127.0.0.1:3030
wait_for_server() {
  curl -fsS --retry 60 --retry-delay 1 --retry-connrefused --retry-all-errors \
    --retry-max-time 90 "$URL/\$/ping" >/dev/null
}
```

</details>

<details><summary>2. Load and query the park catalogue without Compose</summary>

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

If the build fails, don't serve the output. Inspect the error and repeat with a new volume.

</details>
