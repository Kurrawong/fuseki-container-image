# Dataset templates

These are ready-made [assembler files](../docs/runtime.md#assembler-files): they tell Fuseki how to set up a dataset. Use one for a dataset you can edit and search by words or location.

| What you need | Template |
| --- | --- |
| Query and edit | [basic-tdb2.ttl](basic-tdb2.ttl) |
| Plus search by words | [full-text-search.ttl](full-text-search.ttl) |
| Plus search by location | [geosparql.ttl](geosparql.ttl) |
| Plus both | [geosparql-full-text-search.ttl](geosparql-full-text-search.ttl) |

## Use a template

**1. Copy a template** and call it `config.ttl`. Replace every `myds` with a name for your dataset.

**2. Start the server** from the folder with `config.ttl` in it. If you already have a container called `fuseki`, remove it first with `docker rm -f fuseki`.

```sh
docker run -d --name fuseki -p 127.0.0.1:3030:3030 \
  -v fuseki-myds:/fuseki \
  -v "$PWD/config.ttl:/config.ttl:ro" -e ASSEMBLER=/config.ttl \
  ghcr.io/kurrawong/fuseki:6.4.0-0
```

**3. Add your data** on the web page at <http://localhost:3030>.

**Put it in a named graph.** With these templates, normal queries only look in named graphs. When you upload a file, fill in the graph name, such as `https://example.org/my-graph`.

To [load a folder](../docs/loader.md) instead, do it before step 2, using the same volume and `config.ttl`:

```sh
docker run --rm \
  -v fuseki-myds:/fuseki \
  -v "$PWD/config.ttl:/config.ttl:ro" -e ASSEMBLER=/config.ttl \
  -v /path/to/your/files:/rdf:ro \
  -e GRAPH=https://example.org/my-graph \
  ghcr.io/kurrawong/fuseki:6.4.0-0 build
```

## Search by words

This finds anything with "river" in its `rdfs:label`. The template lists the other properties you can search.

```sparql
PREFIX text: <http://jena.apache.org/text#>
SELECT ?thing WHERE { ?thing text:query "river" }
```

## Search by location

Each place needs a location in your data, written as longitude then latitude:

```turtle
PREFIX geo: <http://www.opengis.net/ont/geosparql#>
<https://example.org/park> geo:hasGeometry <https://example.org/park-location> .
<https://example.org/park-location> geo:asWKT "POINT(153.0 -27.5)"^^geo:wktLiteral .
```

This finds places within 20 km of a point. Here it's **latitude then longitude**:

```sparql
PREFIX spatial: <http://jena.apache.org/spatial#>
SELECT ?place WHERE { ?place spatial:nearby (-27.5 153.0 20) }
```

See Jena's [GeoSPARQL guide](https://jena.apache.org/documentation/geosparql/) for more searches.

## Refresh the location index

**Location searches don't notice changes to your data** until you rebuild the index. Run this from the folder with `config.ttl` in it:

```sh
docker stop fuseki
docker run --rm \
  -v fuseki-myds:/fuseki \
  -v "$PWD/config.ttl:/config.ttl:ro" -e ASSEMBLER=/config.ttl \
  -e SKIP_LOAD=true -e TEXT=false \
  ghcr.io/kurrawong/fuseki:6.4.0-0 build
docker start fuseki
```

Word searches update by themselves when you change data through the server.

## Moving from an older text template

Copies of `full-text-search.ttl` from before 6.4.0-0 kept the word index in the database's folder. After you switch to the new template, back up and run the command above **without** `-e TEXT=false`, or word searches will find nothing.
