# Build and run 6.3.0-0 locally

Build the **image** if you're testing a change in this checkout or can't use the release tag. This gives you a local Docker tag; it does not publish anything, start Fuseki or load any RDF. If you already have the image you want to deploy, skip the build and [start the server](../README.md#run-the-server) or [load your data](loader.md).

## Build the image

From the repository root:

```sh
export IMAGE=fuseki-local:6.3.0-0
docker build -t "$IMAGE" docker/
```

To try the result, follow the [Compose example](../examples/README.md) in the same shell; it uses the exported `IMAGE`. That is enough for a local catalogue. Use the alternative below **instead of Compose**, not after it.

## Without Compose: build the park catalogue, then serve it

If you use plain Docker and want the same indexed sample, stay at the repository root. Use Bash, curl, jq and OpenSSL. The [assembler](../examples/config.ttl) tells the loader **and** the server where the store and indexes live. Only the loader needs the [RDF inputs](../examples/rdf). Use a new volume and let Docker assign a free loopback port.

```bash
ADMIN_PASSWORD=$(openssl rand -hex 24) && export ADMIN_PASSWORD
BASE=$(docker volume create)
site=(-v "$BASE:/fuseki" -v "$PWD/examples/config.ttl:/etc/site/config.ttl:ro" -e ASSEMBLER=/etc/site/config.ttl)
docker run --rm --no-healthcheck "${site[@]}" -v "$PWD/examples/rdf:/rdf:ro" "$IMAGE" build &&
  SERVER=$(docker run -d --rm -p 127.0.0.1::3030 -e ADMIN_PASSWORD "${site[@]}" "$IMAGE" serve)
```

If the build fails, don't start Fuseki on its output. [Inspect the failure](loader-logging.md) and retry with fresh storage. After success, verify the catalogue's named graph. This should print `true`:

```bash
set -o pipefail
URL=http://$(docker port "$SERVER" 3030/tcp)
curl -fsS --retry 60 --retry-delay 1 --retry-all-errors --retry-max-time 90 "$URL/\$/ping" >/dev/null &&
  curl -fsS -G -u "admin:$ADMIN_PASSWORD" "$URL/ds/query" \
    -H 'Accept: application/sparql-results+json' \
    --data-urlencode 'query=ASK { GRAPH <https://example.org/catalog> { <https://example.org/park> <https://example.org/status> "open" } }' \
  | jq -e '.boolean == true'
```

Stop the sample with `docker stop "$SERVER"`. The container is removed; the database remains in `$BASE`. **Only to discard this sample**, run `docker volume rm "$BASE"` after stopping it. To test image behavior beyond this one query, use the [maintainer verification suite](ci.md).
