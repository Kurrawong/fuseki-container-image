# Kurrawong Fuseki image · Jena 6.3.0

**No command starts the Fuseki server on port 3030**, as in earlier images. The same image can also build the database offline. Choose the command **after** the image name; don't replace the entrypoint.

| Command | What it does |
| --- | --- |
| *(none)* or `serve` | Starts Fuseki. Leave `ASSEMBLER` unset for normal server configuration discovery. |
| `build` or `load` | Validates RDF, builds a fresh TDB2 store and its configured indexes, writes a receipt, then exits. Does not start or register a service. |
| `spatial-index --dataset PATH --index FILE [--srs URI]` | Rebuilds a spatial index for an existing **offline** TDB2 store. |

## Quickstarts

| [A. Server only](#a-server-only) | [B. Build data and serve it](#b-build-data-and-serve-it) |
| --- | --- |
| Keep the default startup and manage datasets through Fuseki. | Load the supplied park catalogue into a fresh volume, then open it with the matching assembler. |

Run the shared setup **from the repository root**, in Bash on a Linux Docker host with curl, jq, OpenSSL and port 3030 free. No host Jena or `kurra` installation is needed. `6.3.0-0` means Jena 6.3.0, image revision 0. **Build this revision locally until it is released**; for production select a [published image](https://github.com/Kurrawong/fuseki-container-image/pkgs/container/fuseki) and pin its digest.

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

### A. Server only

Start without an assembler or a command. On a fresh volume the bundled config has no datasets. The management request should return an empty list; the UI at `http://127.0.0.1:3030/` uses the same `admin` credentials.

```bash
SERVER_BASE=$(docker volume create)
SERVER=$(docker run -d --rm -p 127.0.0.1:3030:3030 -e ADMIN_PASSWORD \
  -v "$SERVER_BASE:/fuseki" "$IMAGE")
wait_for_server && curl -fsS -u "admin:$ADMIN_PASSWORD" "$URL/\$/datasets" | jq '.datasets'
# Stop before trying B on the same port. Remove only this disposable volume.
docker stop "$SERVER" && docker volume rm "$SERVER_BASE"
```

### B. Build data and serve it

Use the same volume, image and assembler in both commands. The [park assembler](examples/config.ttl) exposes `/ds/query`; the GeoSPARQL dataset wraps the Lucene text dataset, which wraps TDB2. The Turtle file supplies the park and its geometry. The N-Quads file says the park is open in a named graph.

```bash
BASE=$(docker volume create)
site=(-v "$BASE:/fuseki" -v "$PWD/examples/config.ttl:/etc/site/config.ttl:ro" -e ASSEMBLER=/etc/site/config.ttl)
docker run --rm --no-healthcheck "${site[@]}" -v "$PWD/examples/rdf:/rdf:ro" "$IMAGE" build &&
  SERVER=$(docker run -d --rm -p 127.0.0.1:3030:3030 -e ADMIN_PASSWORD "${site[@]}" "$IMAGE" serve)
```

Continue **only if the build and server start succeeded**. Check the actual graph and value, not just HTTP readiness; the following prints `true`:

```bash
wait_for_server && curl -fsS -G -u "admin:$ADMIN_PASSWORD" "$URL/ds/query" \
  -H 'Accept: application/sparql-results+json' \
  --data-urlencode 'query=ASK { GRAPH <https://example.org/catalog> { <https://example.org/park> <https://example.org/status> "open" } }' \
  | jq -e '.boolean == true'
docker stop "$SERVER"
# Optional: delete only this demo volume, including its receipt and indexes.
docker volume rm "$BASE"
```

For bind mounts and Compose, follow the [worked deployment](examples/README.md); for more queries see [geographic and text search](docs/geographic-queries.md).

## Plan a load or migrate an existing job

- **Mounts and paths.** `/fuseki` is the writable `FUSEKI_BASE`; a fresh Docker volume inherits the image layout. For host directories, create a fresh directory writable by **1000:1000**; ensure input and config files are readable by that user. Mount inputs read-only at `/rdf` (`RDF_DIR`). `build` looks for `/fuseki/config.ttl` by default. Set `ASSEMBLER` explicitly in **both** modes to use a site config. A relative assembler path starts at `FUSEKI_BASE`; relative filesystem settings then use the assembler directory. A `DATASET` override does not rewrite the server config.
- **Migrating from `tdb2-generation`.** Change the invocation to `IMAGE build`; select Jena via the image version, not a runtime `JENA_VERSION`. A mount at `/config.ttl` needs `ASSEMBLER=/config.ttl`. Use a fresh dataset, not an update-in-place job. Discovery recursively selects `.ttl`, `.nt`, `.rdf` (RDF/XML), `.nq` and `.trig`, including `.gz`, case-insensitively; other files and symlinks are ignored. No supported files is an error. `GRAPH` takes an absolute named-graph IRI for **triples**; quads retain their original graphs, including the default graph.
- **Failure boundary.** Parallel preflight checks the entire decoded input for NUL and runs strict RIOT validation. Invalid RDF or gzip fails before loading; `SKIP_VALIDATION=true` is rejected. Allow scratch space for decoded and normalized inputs. The loader rejects ambiguous stores or broken wrapper chains rather than guessing. A later failure can leave a partial store: don't serve it or retry in place. Rebuild in a fresh base. `COMPRESS=true` creates a separate N-Quads export, not compressed live database files.
- **Receipts and indexes.** On success, `$DATASET/generation.json` records the generation ID, input hashes, assembler hash, effective settings and tool versions. Unlike the standalone generator's opt-in indexing, the assembler now selects text and persistent spatial indexes by default. Boolean overrides parse their values: `TEXT=false` and `SPATIAL=false` disable those stages. Use a named `text:entityMap` IRI and a dedicated Lucene directory. For offline maintenance, `SKIP_LOAD=true` requires an existing store and writes a separate maintenance receipt. The [loader guide](docs/loader.md) explains index replacement, retained backups, statistics and overrides.
- **Migrating from `spatial-indexer`.** Use `IMAGE spatial-index --dataset PATH --index FILE` with the same base mounted, the server stopped, and an existing writable index parent; pass `--srs URI` to choose the SRS. `build` normally handles this for assemblers with `geosparql:spatialIndexFile`. Disable the server healthcheck (`--no-healthcheck`) on one-shots, not on servers.

## Operate the server

**Ownership and reloads.** The entrypoint holds an exclusive lock on the shared base. Never point different bases or hosts at the same store or indexes. For periodic updates, build in a separate generation while the old one serves, then stop, switch and check the new server. The [systemd VM recipe](examples/systemd/README.md) includes immutable inputs, a reload timer, failure recovery and rollback. Back up the entire stopped store, indexes and matching assembler, not just receipts.

**Access control.** The bundled [Shiro policy](docker/shiro.ini) permits anonymous `/$/ping` only. Override the compatibility password (`admin`) and use TLS before exposing Basic authentication beyond loopback. A custom policy belongs at `/opt/fuseki/shiro.ini` (mount read-only). Each server start substitutes only `${ADMIN_PASSWORD}` and atomically replaces `/fuseki/shiro.ini` with mode `0600`; move any policy previously managed there to the source path. With the placeholder, passwords must be nonempty with no commas, line breaks or leading/trailing whitespace.

**CPU and memory.** Set container limits first. Server and loader JVM defaults account for detected CPU and RAM; loader heap sizing also accounts for simultaneous preflight workers. `THREADS`, `JAVA_OPTS` and `JVM_ARGS` override those defaults. Explicit JVM flags replace the automatic flags; budget for **all** workers. See the [runtime guide](docs/runtime.md) for sizing and path details.

## Verify, upgrade and release

From the repository root, build with context `docker/` and run `FUSEKI_TEST_IMAGE="$IMAGE" scripts/verify-image.sh` (requires Docker Compose, Bash, curl, jq and port 3030 free). It exercises default startup, auth, offline build/serve, indexes, invalid inputs and xloader. See [CI and release checks](docs/ci.md) for local test commands and the HIGH/CRITICAL Trivy gate.

[CI](.github/workflows/ci.yml) checks for upstream Jena releases; [Dependabot](.github/dependabot.yml) proposes base image and Actions updates. On upgrade, verify both Apache distributions and update `JENA_VERSION` and their checksum pins in the [Dockerfile](docker/Dockerfile), update example references and rerun verification. The [release workflow](.github/workflows/release.yml) publishes the multi-platform image only after native build, scan and test jobs pass; building locally does not publish a tag.
