# Kurrawong Fuseki

Store RDF data and query it with SPARQL using Apache Jena Fuseki. The image starts the server by default; you don't need to supply a command.

## Run the server

Choose a [published image tag](https://github.com/Kurrawong/fuseki-container-image/pkgs/container/fuseki). This example uses `6.2.0-0`. In a shell with Docker and OpenSSL, run:

```sh
IMAGE=ghcr.io/kurrawong/fuseki:6.2.0-0
docker pull "$IMAGE"
export ADMIN_PASSWORD=$(openssl rand -hex 24)
docker volume create fuseki-data
docker run -d --name fuseki -p 127.0.0.1:3030:3030 \
  -e ADMIN_PASSWORD -v fuseki-data:/fuseki "$IMAGE"
```

Open **<http://localhost:3030/>** and sign in as `admin`. Run `printf '%s\n' "$ADMIN_PASSWORD"` in the same shell to see your password; save it in a password manager. Start with a new `fuseki-data` volume. Your datasets stay there when the container stops. Use `docker stop fuseki` and `docker start fuseki` to stop and restart it. The example is local only; use HTTPS before allowing remote access.

## Load your own data

With **6.3.0-0 or later**, the same image can build a database from RDF files before serving it. Follow the [worked load-and-serve example](examples/README.md). Until `6.3.0-0` is published, use the [local image setup](docs/local-quickstarts.md).

- [Server settings and access control](docs/runtime.md) · [Loader options](docs/loader.md)
- [Dataset details (read-only)](docs/dataset-info.md)
- [Scheduled reloads and rollback on a VM](examples/systemd/README.md)
- [6.3.0-0 release notes and upgrade guide](docs/releases/6.3.0-0.md)
