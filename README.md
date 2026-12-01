# Fuseki Container Image

- Base Fuseki with Jena Commands
- GeoSPARQL
- RDF Delta Fuseki
- RDF Delta Server

## Container Image

The image is available as `ghcr.io/kurrawong/fuseki:<version>` where version is composed of the jena version and this container image's build version number.

For example, `ghcr.io/kurrawong/fuseki:5.6.0-0` is built on Jena Fuseki 5.6.0 and the `0` indicates the build number of this container image. If we release a new build that's still based on Jena 5.6.0, the build number will be incremented to 1 to form `ghcr.io/kurrawong/fuseki:5.6.0-1`.

This image builds and runs on Java 21.

See the tagged [images here](https://github.com/Kurrawong/fuseki-container-image/pkgs/container/fuseki).

## Usage

### Prerequisites

To make data loading an managing easier, it is recommended to install the [kurra](https://github.com/Kurrawong/kurra) CLI.

```
uv tool install kurra
```

### Running a single Fuseki server with GeoSPARQL support

```
task fuseki:build

task fuseki:up
```

This will enable the Fuseki UI at http://localhost:3030/

The bundled security policy leaves `/$/ping` anonymous and requires HTTP Basic
authentication for every other endpoint. The default credentials are
`admin`/`admin`. Override `ADMIN_PASSWORD` with a strong password before
exposing the server, and use HTTPS outside a trusted local environment.

`JAVA_OPTS` configures JVM arguments. For example:

```
JAVA_OPTS='-Xms1g -Xmx1g' ADMIN_PASSWORD='replace-with-a-strong-password' task fuseki:up
```

#### GeoSPARQL config and testing

A testdatabase is configured in `testdata/config-geosparql.ttl`. It has all features enabled by default. You can disable them by setting the following properties to `false`:

```
# some GeoSPARQL settings. See https://jena.apache.org/documentation/geosparql/geosparql-fuseki.html
geosparql:inference            true ; # GeoSPARQL RDFS schema and inferencing (adds additional statements to the dataset)
geosparql:queryRewrite         true ; # Simplifies queries, relies on applyDefaultGeometry
geosparql:applyDefaultGeometry true ; # Makes the dataset less dependent on one serialization. Adds additional geo:hasSerialization statements to the dataset
geosparql:indexEnabled         true ; # Enable caching of re-usable data to improve query performance
geosparql:validateGeometryLiterals true ; # Logs warnings when adding invalid geometry

```

With the fuseki up and running, you can create this dataset using the following command:

```
kurra db create http://localhost:3030 --config ./testdata/config-geosparql.ttl
```

You'll see a warning in the docker logs of the `fuseki` service:

```
WARN  GeoAssembler    :: Dataset empty. Spatial Index not constructed. Server will require restarting after adding data and any updates to build Spatial Index.
```

We can add some data and restart the server:
```
kurra db upload ./testdata/data-geosparql.ttl http://localhost:3030/test-geosparql

task fuseki:restart
```

Now you should see that the spatial index was created:

```
SpatialIndex    :: Saving Spatial Index - Completed: /fuseki/databases/test-geosparql/spatial.index
```

To verify that the dataset is working, go to http://localhost:3030/#/dataset/test-geosparql/query and try some GeoSPARQL queries.

#### Example queries using the testdata

Useful tools to construct and query WKT geometries: https://www.geometrymapper.com/ https://wktmap.com/

Find all addresses within a certain area:

```
PREFIX geo: <http://www.opengis.net/ont/geosparql#>
PREFIX geof: <http://www.opengis.net/def/function/geosparql/>

SELECT DISTINCT ?address
WHERE {
  BIND("POLYGON ((152.685242 -27.161808, 152.698975 -27.829361, 153.492737 -27.829361, 153.435059 -27.178912, 152.685242 -27.161808))"^^geo:wktLiteral AS ?polygon)
  ?address geo:hasGeometry / geo:asWKT ?point .
  FILTER(geof:sfWithin(?point, ?polygon))
}
# returns
# 1<https://linked.data.gov.au/dataset/qld-addr/address/65cb1e52-fc1d-5dee-a2d2-ea7882d12c7e>
# 2<https://linked.data.gov.au/dataset/qld-addr/address/beb30200-2988-5c0a-942b-36cd2138805a>
```

Note that thanks to the `applyDefaultGeometry` and `inference` options, the following also works:

```
PREFIX geo: <http://www.opengis.net/ont/geosparql#>
PREFIX geof: <http://www.opengis.net/def/function/geosparql/>

SELECT DISTINCT ?address
WHERE {
  BIND("POLYGON ((152.685242 -27.161808, 152.698975 -27.829361, 153.492737 -27.829361, 153.435059 -27.178912, 152.685242 -27.161808))"^^geo:wktLiteral AS ?polygon)
  ?address geo:hasDefaultGeometry / geo:hasSerialization ?point .
  FILTER(geof:sfWithin(?point, ?polygon))
}

# returns
# 1<https://linked.data.gov.au/dataset/qld-addr/address/65cb1e52-fc1d-5dee-a2d2-ea7882d12c7e>
# 2<https://linked.data.gov.au/dataset/qld-addr/address/beb30200-2988-5c0a-942b-36cd2138805a>
```

These queries are useful when dealing with dynamic, user-defined polygons. However, much more is possible when polygons are included in the dataset, and thus also in the spatial index.


The dataset also contains a broad bounding box of Australia, which then gets included in the spatial index.

Thanks to the query rewriting, it means we can use a much simpler query to list all addresses in Australia:

```
PREFIX addr:    <https://linked.data.gov.au/def/addr/>
PREFIX geo: <http://www.opengis.net/ont/geosparql#>
PREFIX geof: <http://www.opengis.net/def/function/geosparql/>

SELECT DISTINCT ?address
WHERE {
  ?address a addr:Address .
  <https://example.org/australia> geo:sfContains ?address .
}

# returns all 4 addresses in the test dataset
```

Or in reverse, we can look up which country a certain address is located in:

```
PREFIX dbo: <http://dbpedia.org/ontology/>
PREFIX geo: <http://www.opengis.net/ont/geosparql#>
PREFIX geof: <http://www.opengis.net/def/function/geosparql/>

SELECT DISTINCT ?country
WHERE {
  ?country a dbo:Country .
  <https://linked.data.gov.au/dataset/qld-addr/address/65cb1e52-fc1d-5dee-a2d2-ea7882d12c7e> geo:sfWithin ?country .
}

# returns <https://example.org/australia>
```

#### Property & filter functions

Note that there might be some confusion between the spatial property & filter functions in the Jena namespace ([spatial:](http://jena.apache.org/spatial#) and [spatialF:](http://jena.apache.org/function/spatial#)) and those specified in the [standard GeoSPARQL ontology namespace](https://docs.ogc.org/is/22-047r1/22-047r1.html#_ba86b43c-9cf4-fa58-f9b0-83d082598047) ([geo:](http://www.opengis.net/ont/geosparql#) and [geof:](http://www.opengis.net/def/function/geosparql/)).

Because of this, none of the [Non-topological Query Functions](https://docs.ogc.org/is/22-047r1/22-047r1.html#_32d62c99-ffc4-40b3-93ca-aeef5272b492) specified in the GeoSPARQL standard seem to work with the correct namespaces. Instead, there are equivalent implementations of these functions in the Jena namespace, sometimes under a different name.  

For example, `geof:distance` does not seem to work with Jena, whereas `spatialF:distance` does.

```
PREFIX spatialF: <http://jena.apache.org/function/spatial#>
PREFIX uom: <http://www.opengis.net/def/uom/OGC/1.0/>
PREFIX geo: <http://www.opengis.net/ont/geosparql#>
PREFIX xsd: <http://www.w3.org/2001/XMLSchema#>

SELECT ?distance
WHERE {
  <https://linked.data.gov.au/dataset/qld-addr/address/65cb1e52-fc1d-5dee-a2d2-ea7882d12c7e> geo:hasDefaultGeometry / geo:hasSerialization ?point1 .
  <https://linked.data.gov.au/dataset/qld-addr/address/2fd46078-88c0-5f30-b43e-d2908d9445b6> geo:hasDefaultGeometry / geo:hasSerialization ?point2 .
  BIND(xsd:decimal(spatialF:distance(?point1, ?point2, uom:kilometre)) AS ?distance) .
}
# returns "129.601686"^^<http://www.w3.org/2001/XMLSchema#decimal>
```

That means when migrating from other systems that do implement the GeoSPARQL standard as-is, some query rewriting might be required to ensure a seamless transition.

Jena supports property & filter functions as specified in the documentation: https://jena.apache.org/documentation/geosparql/index

For example, find addresses less than 150 kilometres from a reference point using latitude -27.5 and longitude 152.5

```
PREFIX spatial: <http://jena.apache.org/spatial#>
PREFIX uom: <http://www.opengis.net/def/uom/OGC/1.0/>
PREFIX addr:    <https://linked.data.gov.au/def/addr/>

SELECT DISTINCT ?address
WHERE {
  ?address a addr:Address ;
           spatial:nearby(-27.5 152.5 100 uom:kilometre)
}

# returns
#<https://linked.data.gov.au/dataset/qld-addr/address/2fd46078-88c0-5f30-b43e-d2908d9445b6>
#<https://linked.data.gov.au/dataset/qld-addr/address/65cb1e52-fc1d-5dee-a2d2-ea7882d12c7e>
```

Find all addresses north of that same point:
```
PREFIX spatial: <http://jena.apache.org/spatial#>
PREFIX uom: <http://www.opengis.net/def/uom/OGC/1.0/>
PREFIX addr:    <https://linked.data.gov.au/def/addr/>

SELECT DISTINCT ?address
WHERE {
  ?address a addr:Address ;
           spatial:north(-27.5 152.5)
}

# returns <https://linked.data.gov.au/dataset/qld-addr/address/2fd46078-88c0-5f30-b43e-d2908d9445b6>
```

### Lucene full-text search

When configuring a spatial dataset, combined with a Lucene index, it's important that the `fuseki:dataset` of the `fuseki:Service` points to the dataset with type `text:TextDataset`, and not to the `geosparql:geosparqlDataset`. Only then can we combine a spatial index with a full-text index. See `testdata/config-geosparql.ttl` for an example.

With the lucene index enabled, the following queries are supported, according to the [documentation](https://jena.apache.org/documentation/query/text-query.html):

```
?s text:query 'Queensland'                              # simplest query
?s text:query ('Queensland' 2)                          # with limit on results
?s text:query (rdfs:label 'Queensland')                 # query specific property
?s text:query (rdfs:label 'Queensland' 'lang:en')       # restrict search to one language
(?s ?score) text:query 'Queensland'                     # include the score
(?s ?score ?literal) text:query 'Queensland'            # include the original literal value
(?s ?score ?literal ?g) text:query 'Queensland'         # include the graph
(?s ?score ?literal) text:query (rdfs:label "(Barbaralla AND Queensland)") # Boolean operators
(?s ?score ?literal) text:query (rdfs:label "(Queensla~)") # Fuzzy search
(?s ?sc ?lit) text:query ( "Queensland" "highlight:" ) # highlighting
(?s ?sc ?lit) text:query ( "Queensland" "highlight:s:<em class='hiLite'> | e:</em>" ) # highlighting with HTML

```

That means now we can combine the full-text search with the spatial index, which means we can search for text occurrences within a certain geographical area:

```
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
PREFIX geo: <http://www.opengis.net/ont/geosparql#>
PREFIX geof: <http://www.opengis.net/def/function/geosparql/>
PREFIX text: <http://jena.apache.org/text#>

SELECT DISTINCT ?address ?literal
WHERE {
  BIND("POLYGON ((152.685242 -27.161808, 152.698975 -27.829361, 153.492737 -27.829361, 153.435059 -27.178912, 152.685242 -27.161808))"^^geo:wktLiteral AS ?polygon)
  ?address geo:hasGeometry / geo:asWKT ?point ;
           rdfs:label ?addressLabel .
  FILTER(geof:sfWithin(?point, ?polygon))
  (?address ?score ?literal) text:query ( "Drive" "highlight:" ) .
}
# returns
# 1<https://linked.data.gov.au/dataset/qld-addr/address/65cb1e52-fc1d-5dee-a2d2-ea7882d12c7e> "32 Barbaralla ↦Drive↤, Springwood, Queensland, Australia"@en
```

## Entrypoints

**No command starts Fuseki**, as before; `serve` selects the server explicitly.
`build` (alias `load`) is an offline one-shot, not a server startup hook.
Never run it, or `spatial-index`, on a dataset owned by a running Fuseki.
See the [worked local deployment](examples/README.md) for triples, quads,
named graphs, Lucene, GeoSPARQL and Shiro, and the [systemd VM recipe](examples/systemd/README.md)
for scheduled generation builds, switching and rollback. The full option
references are [loader](docs/loader.md) and [runtime](docs/runtime.md).

### Shiro configuration lifecycle

The image stores its Shiro source at `/opt/fuseki/shiro.ini`, outside the
persistent `FUSEKI_BASE` directory. On every startup, the entrypoint renders
`${ADMIN_PASSWORD}` and atomically installs the result as
`/fuseki/shiro.ini`, owned by UID/GID 1000 with mode `0600`. The image defaults
`ADMIN_PASSWORD` to `admin`; setting the variable overrides it. Rendered
credentials are never printed by the entrypoint.

Configuration precedence is:

1. `/opt/fuseki/shiro.ini` is the authoritative source and is rendered on every
   startup. Bind-mount a custom source at this path to manage credentials and
   access policy.
2. `/fuseki/shiro.ini` is generated output. An existing file at this path is
   replaced on startup, including when `FUSEKI_BASE` is persistent.

Only the `${ADMIN_PASSWORD}` placeholder is substituted. Shiro references such
as `$plainMatcher` remain unchanged. Because Shiro's user record is
comma-delimited, `ADMIN_PASSWORD` must not contain commas, line breaks, or
leading/trailing whitespace. Other punctuation is supported. After updating a
mounted source, restart or recreate the container to apply the new policy.

When upgrading, any directly managed `/fuseki/shiro.ini` is replaced on the
next startup. Move custom configuration to the authoritative source path before
upgrading.

For example, to use a custom source:

```
docker run --rm \
  -e ADMIN_PASSWORD='replace-with-a-strong-password' \
  -v fuseki-data:/fuseki \
  -v ./shiro.ini:/opt/fuseki/shiro.ini:ro \
  ghcr.io/kurrawong/fuseki:<version>
```

## Adding Fuseki extensions to the classpath

## Local Development

See [Taskfile.yml](Taskfile.yml) for local development commands.

Run the complete runtime verification with:

```
task fuseki:verify
```

## Jena patches/expansions

We can build patches for Jena ourselves by developing on a specific version of the Jena source code, and including patches in `/docker/patches`.
A simple example is the addition of the GeoSPARQL dependency in `/docker/patches/enable-geosparql.diff`.

### Upgrading to a new upstream Jena version

For this repository's current setup, the only required change for a normal upstream bump is:

- update `ARG JENA_VERSION=...` in `docker/Dockerfile`

The GeoSPARQL dependency patch file (`docker/patches/enable-geosparql.diff`) is already applied by `docker/Dockerfile`; it does not need to be edited for normal version bumps.

Then verify locally with:

```
task fuseki:smoke
```

The smoke test is deterministic and will fail fast if the image/runtime behaviour changes.

### When you need a Jena source patch

Only follow this path when you need behaviour that is not available in upstream Jena:

- check out the target Jena tag from https://github.com/apache/jena (for example `git checkout jena-5.6.0`)
- make your changes in Jena source
- generate a patch with `git diff > my-patch.diff`
- add the patch to `/docker/patches`
- apply it from `docker/Dockerfile` in the builder stage (as done for `enable-geosparql.diff`)
