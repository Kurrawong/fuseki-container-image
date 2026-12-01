# Kurrawong Fuseki

Store RDF data and query it with SPARQL using Apache Jena Fuseki. The image starts the server by default; you don't need to supply a command.

## Run the server

Start with a new `fuseki-data` volume. In a shell with Docker and OpenSSL:

```sh
IMAGE=ghcr.io/kurrawong/fuseki:6.3.0-0
docker pull "$IMAGE"
export ADMIN_PASSWORD=$(openssl rand -hex 24)
docker volume create fuseki-data
docker run -d --name fuseki -p 127.0.0.1:3030:3030 \
  -e ADMIN_PASSWORD -v fuseki-data:/fuseki "$IMAGE"
```

Open **<http://localhost:3030/>** and sign in as `admin` with the generated password (`printf '%s\n' "$ADMIN_PASSWORD"` in the same shell). Save it in a password manager. Use HTTPS before allowing remote access.

Stop with `docker stop fuseki`; resume with `docker start fuseki`. The volume keeps your datasets.

## Load your own data

[Build a database from RDF files and serve it](examples/README.md) with the same image.

- [Server settings and access control](docs/runtime.md) · [Loader options](docs/loader.md)
- [View dataset details (optional, read-only)](docs/dataset-info.md)
- [Scheduled reloads and rollback on a VM](examples/systemd/README.md)
- [6.3.0-0 release notes and upgrade guide](docs/releases/6.3.0-0.md)
