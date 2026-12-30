# Choose a dataset template

Copy one of these assemblers if you want a persistent, read-write dataset and don't already have a configuration. Each one defines a service called `myds`.

| You need | Template |
| --- | --- |
| Plain SPARQL and updates | [basic-tdb2.ttl](basic-tdb2.ttl) |
| Search over labels and descriptions | [full-text-search.ttl](full-text-search.ttl) |
| GeoSPARQL functions and a spatial index | [geosparql.ttl](geosparql.ttl) |
| Both kinds of search | [geosparql-full-text-search.ttl](geosparql-full-text-search.ttl) |

For replicated datasets using RDF Delta, use the separate [rdf-delta image](https://github.com/Kurrawong/rdf-delta-container-image). This image doesn't include RDF Delta.

## Use a template

1. Copy the file to `config.ttl` and replace every `myds` with your dataset name. This changes the service name and the database and index paths together.
2. Mount the copy outside `/fuseki` and point `ASSEMBLER` at it. With `ADMIN_PASSWORD` exported, start on a new volume:

```sh
docker run -d --name fuseki -p 127.0.0.1:3030:3030 \
  -e ADMIN_PASSWORD -v fuseki-data:/fuseki \
  -v "$PWD/config.ttl:/etc/site/config.ttl:ro" -e ASSEMBLER=/etc/site/config.ttl \
  "${IMAGE:-ghcr.io/kurrawong/fuseki:6.4.0-0}"
```

To load files first, run the [offline loader](../docs/loader.md) with the same volume, assembler mount and `ASSEMBLER`, then start the server.

## Before you load data

- **Use named graphs.** The templates set `tdb2:unionDefaultGraph true`, so ordinary triple patterns without `GRAPH` match the union of named graphs, not the stored default graph. An unscoped `text:query` can still return matches from the stored default graph. For Turtle and other triple formats, pass `-e GRAPH=https://example.org/my-graph` to the loader, or remove the `tdb2:unionDefaultGraph` line.
- **Refresh the spatial index after geometry changes.** The text index follows updates made through the server; the saved spatial index doesn't. See [Refresh the spatial index](../docs/spatial-refresh.md).
- **Moving from an older `full-text-search.ttl`?** Its Lucene index is in the database directory, so changing `text:directory` alone gives you an empty index. Stop the server, back up the volume, then run the loader's `build` with the new assembler and `-e SKIP_LOAD=true` to index the existing data.
