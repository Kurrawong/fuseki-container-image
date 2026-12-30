# Build the image yourself

Do this if you changed something in this repository, or if you can't download the released image. Otherwise skip it and [start the server](../README.md#run-the-server) or [load your data](loader.md).

Building only creates an image on your computer. It doesn't start a server, load data or publish anything.

## Build the image

From the top folder of this repository:

```sh
export IMAGE=fuseki-local:6.4.0-0
docker build -t "$IMAGE" docker/
```

The other guides use the `IMAGE` setting, so stay in **the same terminal** and they'll use your new image.

**What next?** Follow whichever guide you'd normally use:

- [Start an empty server](../README.md#run-the-server)
- [Load RDF files](loader.md)
- [Load and serve with Compose](../examples/README.md), which adds searching by words and location

The section below does the same as the Compose guide, using plain Docker commands.

## Use a settings file without Compose

A [settings file](../examples/config.ttl) (assembler) tells the loader and the server where the database is and what to call it. **Both must get the same one.** You need Bash, curl and OpenSSL. Stay in the top folder of the repository.

**1. Choose your files.** To use your own, give full paths. Skip this to try the sample data and settings.

```bash
export INPUT=/full/path/to/your/rdf
export CONFIG=/full/path/to/your/config.ttl    # leave out to use the sample settings
```

**2. Load the data and start the server.**

```bash
INPUT=${INPUT:-"$PWD/examples/rdf"}
CONFIG=${CONFIG:-"$PWD/examples/config.ttl"}
ADMIN_PASSWORD=$(openssl rand -hex 24) && export ADMIN_PASSWORD
BASE=$(docker volume create)
site=(-v "$BASE:/fuseki" -v "$CONFIG:/etc/site/config.ttl:ro" -e ASSEMBLER=/etc/site/config.ttl)
docker run --rm --no-healthcheck "${site[@]}" -v "$INPUT:/rdf:ro" "$IMAGE" build &&
  SERVER=$(docker run -d --rm -p 127.0.0.1::3030 -e ADMIN_PASSWORD "${site[@]}" "$IMAGE" serve)
```

If the build fails, the server won't start. [Find out why](loader-logging.md), then run this step again. It starts over with a new database.

**3. Look at your data.** This shows ten facts from the database. The sample settings call the dataset `ds`; if yours use another `fuseki:name`, change `NAME` to match.

```bash
NAME=ds
URL=http://$(docker port "$SERVER" 3030/tcp)
curl -fsS --retry 30 --retry-delay 1 --retry-all-errors -G -u "admin:$ADMIN_PASSWORD" \
  -H 'Accept: text/csv' "$URL/$NAME/query" \
  --data-urlencode 'query=SELECT ?s ?p ?o ?g WHERE { { ?s ?p ?o } UNION { GRAPH ?g { ?s ?p ?o } } } LIMIT 10'
```

You'll probably also see facts you didn't load, with `geosparql` or `rdf-schema` in them. Location search adds these itself, and they're harmless. To check for your own data, [ask about a fact you know is in your files](loader.md#ask-your-own-questions).

**4. Stop it when you're done.**

```sh
docker stop "$SERVER"
```

This removes the container but keeps the database. If you want to **permanently delete** the database too, run `docker volume rm "$BASE"` afterwards.

Changing the image itself? Run the [full image checks](ci.md) as well.
