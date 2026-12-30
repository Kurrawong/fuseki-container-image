# Choose a dataset template

These are ready-made settings files for a dataset you can **both query and edit**. Use one if you don't already have your own settings file. New to these words? See the [glossary](../docs/glossary.md).

| What you need | Template |
| --- | --- |
| Just storing, querying and editing data | [basic-tdb2.ttl](basic-tdb2.ttl) |
| Also searching the words in labels and descriptions | [full-text-search.ttl](full-text-search.ttl) |
| Also searching by location | [geosparql.ttl](geosparql.ttl) |
| Both kinds of search | [geosparql-full-text-search.ttl](geosparql-full-text-search.ttl) |

Need copies of a dataset kept in sync with RDF Delta? This image doesn't include it. Use the [rdf-delta image](https://github.com/Kurrawong/rdf-delta-container-image).

## Use a template

**1. Copy the one you want** to a new file called `config.ttl`.

**2. Choose a name.** The templates call the dataset `myds`. Replace **every** `myds` in your copy with your own name. This changes its web address and its folders together.

**3. Start the server.** Set `ADMIN_PASSWORD` first, as in the [quick start](../README.md#run-the-server). Run this from the folder containing `config.ttl`. You must not already have a container called `fuseki`, and the `fuseki-data` volume should be new.

```sh
docker run -d --name fuseki -p 127.0.0.1:3030:3030 \
  -e ADMIN_PASSWORD -v fuseki-data:/fuseki \
  -v "$PWD/config.ttl:/etc/site/config.ttl:ro" -e ASSEMBLER=/etc/site/config.ttl \
  "${IMAGE:-ghcr.io/kurrawong/fuseki:6.4.0-0}"
```

**Want to load files first?** Run the [loader](../docs/loader.md) before you start the server, with the same volume, `config.ttl` mount and `ASSEMBLER` setting.

## Before you load data

**Put your data in a named graph.** With these templates, a normal query looks in all the **named** graphs and ignores the default graph. If you load plain triples (such as Turtle files) without naming a graph, **your queries won't find them**. Do one of these:

- Add `-e GRAPH=https://example.org/my-graph` when you run the loader.
- Remove the `tdb2:unionDefaultGraph` line from your copy.

Text searches are an exception: without `GRAPH`, `text:query` can still find matches in the default graph.

**Refresh the location index after you change locations.** The text index keeps up with changes made through the server, but the saved location index doesn't. See [Refresh the spatial index](../docs/spatial-refresh.md).

**Using an older copy of `full-text-search.ttl`?** It kept the text index in the database's own folder. If you only change `text:directory`, you'll get an **empty** index. Instead:

1. Stop the server and back up the volume.
2. Run the loader's `build` with the new settings file and `-e SKIP_LOAD=true`. This indexes the data you already have.
