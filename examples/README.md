# Docker Compose example

This loads a folder of RDF files and serves them, with word and location search. It uses [compose.yaml](compose.yaml) and the settings in [config.ttl](config.ttl). Run everything from this folder (`examples`).

**1. Choose a password and your files.** Leave out `INPUT` to try the small [sample](rdf/).

```sh
export ADMIN_PASSWORD=choose-a-password
export INPUT=/path/to/your/files
```

**2. Load the files, then start the server.**

```sh
docker compose run --rm loader
docker compose up -d server
```

If the first command fails, see [If it fails](../docs/loader.md#if-it-fails) before you go on.

**3. Open <http://localhost:3030>**, sign in as `admin` and query the dataset `ds`. See [example searches](../templates/README.md#search-by-words).

To stop, run `docker compose down`. Your data is kept. To **delete the data** and load again, run `docker compose down -v`, then repeat step 2.

## Other examples

- [Let other people in](access/README.md)
- [Reload data every night](systemd/README.md)
