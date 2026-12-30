# Docker Compose example

This loads a folder of RDF files and serves them, with text and location search. It uses [compose.yaml](compose.yaml) and the [assembler file](../docs/runtime.md#assembler-files) [config.ttl](config.ttl). Run everything from this folder (`examples`).

**1. Choose your files.** Skip this to try the small [sample](rdf/).

```sh
export INPUT=/path/to/your/files
```

**2. Load the files, then start the server.**

```sh
docker compose run --rm loader
docker compose up -d server
```

If the first command fails, see [If it fails](../docs/loader.md#if-it-fails) before you go on.

**3. Open <http://localhost:3030>**, sign in as `admin` with password `admin`, and query the dataset `ds`. See [example searches](../templates/README.md#search-text).

To stop, run `docker compose down`. Your data is kept. To **delete the data** and load again, run `docker compose down -v`, then repeat step 2.

## Other examples

- [Let other people in](access/README.md)
- [Reload data automatically](reload/README.md)
- [Watch the server with charts and alerts](../docs/metrics.md)
