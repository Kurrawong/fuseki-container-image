# Kurrawong Fuseki

This image stores RDF and serves SPARQL queries with Apache Jena Fuseki. Use **serve** (the default) to run the HTTP server, or **build** to load RDF files into a new TDB2 database and exit. Loading is a one-off job, not part of every server start.

## Run the server

If you want to create and manage datasets in the Admin UI, start just the server. On a fresh volume, expect to sign in and see **no datasets yet**. If you already have RDF files and want a populated query endpoint instead, skip this step and [load them first](docs/loader.md).

Use Docker, OpenSSL, a free port 3030 and unused names `fuseki` and `fuseki-data` for this example. Use the release image if available, or set `IMAGE` to a [local build](docs/local-quickstarts.md).

```sh
IMAGE=${IMAGE:-ghcr.io/kurrawong/fuseki:6.4.0-0}
ADMIN_PASSWORD=$(openssl rand -hex 24) && export ADMIN_PASSWORD
docker volume create fuseki-data
docker run -d --name fuseki -p 127.0.0.1:3030:3030 \
  -e ADMIN_PASSWORD -v fuseki-data:/fuseki "$IMAGE"
```

Open <http://localhost:3030/> and sign in as `admin`. To retrieve the generated password in the same shell, use `printf '%s\n' "$ADMIN_PASSWORD"` and save it privately. Only the health check is anonymous. Keep the port local; use HTTPS and review access rules before allowing remote clients.

Stop with `docker stop fuseki`; resume with `docker start fuseki`. The volume keeps disk datasets and configuration. You do **not** need to run the loader to restart Fuseki.

## Load your own data

[Load RDF files and check a known answer](docs/loader.md) for a query-only `/ds/query` service on fresh storage. If you need label search or a saved spatial index, use the [indexed Compose example](examples/README.md) instead. Both workflows build offline, then serve the **same** storage; neither appends to a running database.

## Other workflows, only if you need them

| If you need to… | Start here |
| --- | --- |
| Change how Fuseki finds services, or give callers different rights | [Runtime settings](docs/runtime.md) · [Worked access policies](examples/access/README.md) |
| Configure a read-write dataset, with or without text and spatial search | [Dataset templates](templates/README.md) |
| See which inputs produced the running dataset | [Read-only admin provenance view](docs/dataset-info.md) |
| Diagnose an offline build that failed or appears stalled | [Loader events and diagnostics](docs/loader-logging.md) |
| Try a polygon or text-and-location query with known results | [Queensland address sample](docs/geographic-queries.md) |
| Check spatial results after geometry edits | [Verify and refresh the spatial index](docs/spatial-refresh.md) |
| Replace a read-only snapshot on a schedule and keep a rollback target | [Single-VM systemd example](examples/systemd/README.md) |
| Move an existing deployment or test an image change | [6.4.0-0 upgrade guide](docs/releases/6.4.0-0.md) · [Image verification](docs/ci.md) |
