# Glossary

Short explanations of the words used in these guides.

## Data

| Word | What it means |
| --- | --- |
| **RDF** | A way of writing facts as three-part statements, such as "Riverside park – status – open". |
| **Triple** | One of those statements. |
| **Graph** | A group of triples. A **named graph** has its own web-style address. The **default graph** is the one without a name. |
| **Quad** | A triple plus the name of the graph it belongs to. |
| **IRI** | A web-style address used as a name, such as `https://example.org/park`. It doesn't have to open in a browser. |
| **Turtle, N-Quads, TriG** | File formats for RDF (`.ttl`, `.nq`, `.trig`). Turtle holds triples; the other two can hold named graphs. |
| **SPARQL** | The language for asking questions of RDF data. An `ASK` query answers true or false; a `SELECT` query returns rows. |
| **Snapshot** | A complete copy of your data at one moment. |

## Server

| Word | What it means |
| --- | --- |
| **Fuseki** | The server program. It answers SPARQL queries over HTTP. |
| **TDB2** | The database format Fuseki uses to keep RDF on disk. |
| **Dataset** | One database that Fuseki knows about. |
| **Service** | A dataset made available at a URL, such as `/ds`. |
| **Endpoint** | One URL that does one job, such as `/ds/query`. |
| **Base** | The `/fuseki` folder inside the container. It holds databases and settings, and you normally keep it in a Docker volume. |
| **Assembler** | A Turtle (`.ttl`) settings file that says where a database is and what the server may do with it. |
| **Shiro** | The part that checks passwords and decides who may use each URL. Its settings are in `shiro.ini`. |
| **Graph Store Protocol (GSP)** | A way to fetch or replace a whole graph with ordinary HTTP requests. |

## Searching

| Word | What it means |
| --- | --- |
| **Index** | A lookup structure that makes searching fast, like the index of a book. It can become out of date when the data changes. |
| **Lucene** | The tool behind text searches, such as finding a park by its label. |
| **GeoSPARQL** | The parts of SPARQL that deal with places and shapes. |
| **WKT** | A way to write a point or shape as text, such as `POINT (153.0 -27.5)`. |

## Running it

| Word | What it means |
| --- | --- |
| **Image** | The packaged software Docker runs. |
| **Container** | A running (or stopped) copy of an image. |
| **Volume** | Where Docker keeps your data. It's still there after you stop, remove or replace the container. |
| **Loader** | The program that `build` runs to turn RDF files into a database. |
| **Receipt** | A small file the loader writes when it succeeds, recording what it loaded. |
| **UID 1000** | The user number the container runs as. Files you give it must be readable by that user. |
