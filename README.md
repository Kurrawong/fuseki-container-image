# Kurrawong Fuseki

This is a Docker image for running [Apache Jena Fuseki](https://jena.apache.org/documentation/fuseki2/), a database server for RDF data. You put RDF in, then ask it questions using SPARQL.

New to these words? See the [plain-English glossary](docs/glossary.md).

The image does two jobs:

- **serve** runs the database server. This is what happens if you don't ask for anything else.
- **build** loads RDF files into a new database, then exits. You do this once, not every time the server starts.

## Where do I start?

| I want to… | Go to |
| --- | --- |
| Get an empty server running and look around | [Run the server](#run-the-server), just below |
| Load my RDF files and query them | [Load RDF files](docs/loader.md) |
| Load files and also search by words or location | [Load and serve with Compose](examples/README.md) |
| Set up a dataset I can also edit | [Dataset templates](templates/README.md) |

## Run the server

You need Docker and OpenSSL. Port 3030 must be free, and you must not already have a container called `fuseki` or a volume called `fuseki-data`.

**1. Start it.** Paste this into a terminal. It makes up a random password, creates a place to keep your data, and starts the server.

```sh
IMAGE=${IMAGE:-ghcr.io/kurrawong/fuseki:6.4.0-0}
ADMIN_PASSWORD=$(openssl rand -hex 24) && export ADMIN_PASSWORD
docker volume create fuseki-data
docker run -d --name fuseki -p 127.0.0.1:3030:3030 \
  -e ADMIN_PASSWORD -v fuseki-data:/fuseki "$IMAGE"
```

If Docker can't download the image, [build it yourself](docs/local-quickstarts.md) first.

**2. Get your password.** In the same terminal, run this and save the result somewhere safe:

```sh
printf '%s\n' "$ADMIN_PASSWORD"
```

**3. Sign in.** Open <http://localhost:3030/>. The username is `admin`.

You should see **no datasets yet**. That's correct: the server is new and empty. You can create datasets from this page.

**Stopping and starting.** Your data is kept in the `fuseki-data` volume, so it survives a restart. You don't need to load it again.

```sh
docker stop fuseki     # stop
docker start fuseki    # start again
```

**Before you let other computers connect:** these commands only accept connections from your own machine. Set up HTTPS and check [who can do what](examples/access/README.md) before you change that.

## More guides

Most people won't need these on day one.

| I want to… | Go to |
| --- | --- |
| Change server settings, passwords or memory | [Configure the server](docs/runtime.md) |
| Give different people different access | [Access policies](examples/access/README.md) |
| Write a location or word search | [Search by location or words](docs/geographic-queries.md) |
| Fix location searches that miss recent changes | [Refresh the spatial index](docs/spatial-refresh.md) |
| Find out why a load failed or seems stuck | [Build logs](docs/loader-logging.md) |
| See which files a dataset was built from | [Dataset provenance page](docs/dataset-info.md) |
| Reload data on a schedule, with a way back | [Scheduled reloads on a Linux VM](examples/systemd/README.md) |
| Upgrade from an older version (**6.4.0 fixes security problems, so do this soon**) | [6.4.0-0 upgrade guide](docs/releases/6.4.0-0.md) |
| Test a change to this image | [Verify an image](docs/ci.md) |
