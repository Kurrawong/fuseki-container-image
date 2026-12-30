# Load files and serve them with Compose

This loads your RDF files and starts a password-protected server you can query. It also sets up two kinds of search that a plain load doesn't: **by words** and **by location**.

Don't need those? [Loading plain RDF files](../docs/loader.md) is simpler. Just want an empty server? [Start here](../README.md#run-the-server).

## Load and serve

You need a Linux machine with a normal Docker install (not rootless), Docker Compose, curl and OpenSSL. Port 3030 must be free.

**1. Go to the examples folder.** Everything below runs from there, in one terminal.

```sh
cd examples
```

**2. Choose your files.** Give the full path to their folder. User 1000 must be able to read them.

```sh
export INPUT=/full/path/to/your/rdf
```

No files yet? Skip this command and you'll get the small [park sample](rdf/).

**3. Load the data, then start the server.** This also makes up a random admin password and a folder to keep the database in.

```sh
ADMIN_PASSWORD=$(openssl rand -hex 24) && export ADMIN_PASSWORD
STATE=$(mktemp -d) && export STATE
if [ "$(id -u)" != 1000 ]; then sudo chown 1000:1000 "$STATE"; fi
docker compose run --rm loader && docker compose up -d --wait server
```

It may ask for your `sudo` password, because the container's user (number 1000) must own the folder. If you already have a Compose project called `fuseki-worked`, first run `export COMPOSE_PROJECT_NAME=` followed by an unused name.

**4. Look at your data.** This makes a shortcut called `query`, then shows ten facts from your database:

```sh
query() {
  curl -fsS -u "admin:$ADMIN_PASSWORD" -G http://127.0.0.1:3030/ds/query \
    -H 'Accept: text/csv' --data-urlencode "query=$1"
}
query 'SELECT ?s ?p ?o ?g WHERE { { ?s ?p ?o } UNION { GRAPH ?g { ?s ?p ?o } } } LIMIT 10'
```

You'll probably also see facts you didn't load, with `geosparql` or `rdf-schema` in them. Location search adds these itself, and they're harmless. To check for your own data, [ask about a fact you know is in your files](../docs/loader.md#ask-your-own-questions).

New to queries? See [Ask your own questions](../docs/loader.md#ask-your-own-questions). `query` works the same way here.

If the load failed, the server won't start. [Find out why](../docs/loader-logging.md), fix it, then repeat step 3. It starts over with a new database.

## Search by words or location

These searches only work if your data matches the [settings file](config.ttl):

- **Words:** only text in `rdfs:label` is searchable.
- **Location:** each place needs a `geo:hasGeometry` link to a shape, and the shape needs its position in `geo:asWKT`.

To search by words, put your word where it says `YOUR WORD`:

```sh
query 'PREFIX text: <http://jena.apache.org/text#> SELECT ?thing WHERE { ?thing text:query "YOUR WORD" }'
```

For example, with the park sample, the first query below finds the park by the word "Riverside". The second shows the location stored for it:

```sh
query 'PREFIX text: <http://jena.apache.org/text#> SELECT ?park WHERE { ?park text:query "Riverside" }'
query 'PREFIX geo: <http://www.opengis.net/ont/geosparql#> SELECT ?w WHERE { ?park geo:hasGeometry/geo:asWKT ?w }'
```

[Search by location or words](../docs/geographic-queries.md) shows how to find things in an area or near a point.

## Change the settings

Copy [`config.ttl`](config.ttl), edit the copy, and change the `./config.ttl` line in [`compose.yaml`](compose.yaml) to point to it. The loader and the server then both use it. **Make these changes before you load.** After changing the search settings, build a new database.

| To change | Edit in `config.ttl` |
| --- | --- |
| The dataset's name, and so its address | `fuseki:name "ds"`. With the name `parks`, you'd query `/parks/query`. |
| Which text is searchable | `text:predicate rdfs:label`. For example, use `skos:prefLabel` if that's where your names are, and add its `PREFIX` line at the top. |
| Where files are kept | `tdb2:location`, `text:directory` and `geo:spatialIndexFile`. Keep all three under `/fuseki`, and keep the text index out of the database's folder. |

Want to edit data through the server, or search several properties at once? Start from a [dataset template](../templates/README.md) instead.

**Your own image:** set `IMAGE`, as shown in [Build the image yourself](../docs/local-quickstarts.md).

**Other people:** the [access rules](shiro.ini) only let in the admin. To let in others, see [Access policies](access/README.md), and use HTTPS if they connect from other machines.

## Stop and restart

`docker compose down` stops the server but keeps your database in the `$STATE` folder. To start again **without reloading**, run this in the same terminal:

```sh
docker compose up -d --wait server
```

The folder is a temporary one, which is fine for trying things out. For real use, set `STATE` to a new, empty permanent folder instead of using `mktemp`.

If your files change, the database doesn't. Repeat step 3 to build a new one.

## Extras

<details><summary>Put the data in a named graph</summary>

Do this if whatever reads your data expects it in a particular named graph. It only affects files of plain triples, such as Turtle; files that already name their graphs keep them.

Add `-e GRAPH=` and your graph's name to the load command in step 3:

```sh
docker compose run --rm -e GRAPH=https://your.graph/name loader && docker compose up -d --wait server
```

Then ask for the data using that name:

```sh
query 'SELECT * WHERE { GRAPH <https://your.graph/name> { ?s ?p ?o } } LIMIT 10'
```

</details>

<details><summary>Make an extra spatial index file</summary>

The normal load already makes a location index. Only do this if you want a **second** one to inspect. It stops the server first. The output filename must not exist yet.

```sh
docker compose down &&
  docker run --rm --no-healthcheck -v "$STATE:/fuseki" "${IMAGE:-ghcr.io/kurrawong/fuseki:6.4.0-0}" \
    spatial-index --dataset /fuseki/databases/ds --index /fuseki/check.index \
    --srs http://www.opengis.net/def/crs/OGC/1.3/CRS84
```

`--dataset` is the database folder from `config.ttl`, and `--srs` is the coordinate system your data uses. CRS84 means ordinary longitude and latitude.

The server won't use `check.index`. If your location searches give old answers, see [Refresh the spatial index](../docs/spatial-refresh.md) instead.

</details>
