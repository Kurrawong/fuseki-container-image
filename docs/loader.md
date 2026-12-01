# Offline build (`build`, alias `load`)

The default command still serves Fuseki. To generate a database instead, **stop the server**, mount a writable Fuseki base and read-only RDF inputs, and pass `build` after the image name. Always use the image entrypoint: it supplies JVM defaults and holds the base-directory lock for the entire run. All processes accessing the same store or indexes must share that base/locking protocol; do not point different base mounts at the same physical store.

```sh
# The base must be writable by the image's fuseki user (UID 1000).
docker run --rm -v "$PWD/base:/fuseki" -v "$PWD/input:/rdf:ro" \
  -e ASSEMBLER=config.ttl -e GRAPH=https://example.org/imported my-fuseki build
# Recompute statistics and any configured indexes, without reading RDF again:
docker run --rm -v "$PWD/base:/fuseki" -e ASSEMBLER=config.ttl \
  -e SKIP_LOAD=true -e STATS=true my-fuseki build
```

Use `serve` with the **same assembler** to expose the dataset. Loading on its own does not register a Fuseki service. For zero-risk reloads, build in a *separate* base with separate dataset and index paths, verify `generation.json`, then stop the old service and switch mounts. Do not use `SKIP_LOAD` to append data.

For live progress, failure reasons, diagnostic options and durable job records, see [Recording a build](loader-logging.md).

## Environment contract

`build` takes no positional arguments. Boolean options accept `1/0`, `true/false`, `yes/no` (case insensitive); unset/empty uses the default.

| Variable | Meaning and default |
| --- | --- |
| `ASSEMBLER` | Local RDF assembler (typically Turtle); default `$FUSEKI_BASE/config.ttl`. An explicitly named missing file is an error. Relative assembler names on the image entrypoint are relative to `FUSEKI_BASE` (default `/fuseki`). Both modes run from the assembler's directory, or the base if unset. |
| `DATASET` | Output TDB2 directory. Overrides the assembler location. With no assembler or only a `fuseki:Server` settings file, defaults to `$FUSEKI_BASE/databases/ds`. An override doesn't rewrite the assembler for serving. |
| `RDF_DIR` | Input tree, default `/rdf`. Recursively selects regular `.nt`, `.ttl`, `.rdf` (RDF/XML), `.nq`, `.trig`, optionally `.gz`, case insensitive. Ignores other files and symlinks; no supported files is an error. Stage input updates before starting a generation. |
| `GRAPH` | Optional **absolute graph IRI** for triples files only. N-Quads and TriG retain all original graphs, including their default graph. |
| `THREADS` | Maximum simultaneous preflight workers; also xloader sort thread count. Image defaults account for CPU and memory limits. Set `JVM_ARGS` for Jena tools or use the image-wide `JAVA_OPTS` default. Size heaps for *all* simultaneous validators, not just one process. |
| `TMP_DIR` | Existing writable scratch parent (system temporary directory by default). Each run creates its own private subdirectory. Allow space for decompressed inputs, normalized NT/NQ and, with xloader, sorting. |
| `TDB2_MODE` | `phased` (default), `basic`, `sequential`, `parallel`, `light`; passed to `tdb2.tdbloader`. |
| `USE_XLOADER` | Default false. Uses `tdb2.xloader` instead. Its dataset must **not exist**, even as an empty directory. Use simple absolute dataset/scratch paths (letters, digits, dots, underscores, hyphens and `/`) because the upstream shell tool does not quote all expansions. Original input filenames need no such restrictions. |
| `SKIP_LOAD` | Default false. Requires a TDB2 `Data-*/nodes.dat`; skips input discovery and loading, runs selected maintenance steps. |
| `SKIP_VALIDATION` | Legacy unsafe bypass **not supported**: setting true fails. |
| `TEXT` | Auto-on for a Lucene `text:TextDataset`. Use false to disable. True requires the assembler's dataset to match `DATASET`; fields, analyzer and index directory come from the assembler. Use a **dedicated** disk index directory. |
| `SPATIAL` | Auto-on when the GeoSPARQL dataset specifies `geosparql:spatialIndexFile`. A wrapper without a file does not request a persistent index. Use true/false to override. |
| `SPATIAL_INDEX_FILE` | Overrides assembler spatial index filename, otherwise defaults to `$DATASET/spatial.index` when spatial indexing is enabled. Run the server with the corresponding settings. Inside a store choose a `.index` file outside `Data-*`. Overriding the assembler's dataset requires an explicit separate spatial index path if spatial indexing is enabled. |
| `SRS_URI` | Overrides `geosparql:srsUri`; otherwise lets the spatial tool choose. |
| `STATS` | Default false. Computes union-graph optimizer statistics via `tdb2.tdbstats` and atomically installs `stats.opt` in the active TDB2 `Data-*` directory. |
| `COMPRESS` | Default false. Writes a separate gzip-compressed N-Quads export to `$DATASET/export.nq.gz`. Never compresses live TDB or Lucene files. |

## Validation, indexing and recovery

ARQ reads RDF properties, not text patterns. Use one typed `tdb2:DatasetTDB2` (or `tdb2:DatasetTDB`) with a disk `tdb2:location`. A Fuseki service can point at it through `text:dataset` and `geosparql:dataset` wrappers. Multiple stores, text/geo configurations of the same kind, ambiguous paths and broken/cyclic wrapper chains are rejected, even with a dataset override. Use local, self-contained trusted assemblers. Relative filename **literals** use the process working directory; relative **IRIs** resolve per RDF base rules. Use absolute paths if moving the assembler. Give `text:entityMap` a named IRI, not an anonymous node, for Jena's textindexer.

Each worker decompresses and scans the **whole decoded byte stream** for NUL, then runs RIOT in strict, checked streaming mode. Relative input IRIs use the original input file URI. Only private, normalized snapshots are loaded. Original paths (including spaces, quotes or newlines) are never evaluated by a shell. A decoding, syntax or preflight error leaves the target untouched. An ordinary load requires an absent or empty dataset; no implicit overwrite, recursive chmod/chown, or append.

A failure *after* preflight may leave an incomplete new store/index: no success receipt is written. Don't serve it. Inspect errors and build again into fresh paths. For text reindex, a separate index previously marked by this loader is renamed to `INDEX.before-UUID` before creating the replacement; the backup is retained (restore it while offline if reindex fails). For an unmanaged separate index, move it aside yourself first. For a co-located Lucene index, configure a new, dedicated directory before reindexing. Never rename or clear the active TDB directory to refresh Lucene. Spatial results are built in a temporary sibling directory before replacement; use a `.index` filename for replacing an existing index in maintenance mode. The image does not prune backups, roll back your mounts, or start a service on failure.

`$DATASET/generation.json` is the completion marker: UUID `run_id`, UTC completion time, effective dataset, assembler path and SHA-256, input source paths, decoded SHA-256/size and syntax, graph, loader mode/threads, index settings and version information. Successful maintenance writes a separate `maintenance-UUID.json` without replacing load provenance. For snapshots, copy the **whole stopped database** and any external indexes/assembler, not just the receipts. Pin the image digest separately for deployment provenance.

## Scoped tests

With Jena 6.3.0 `bin` on `PATH`, set `FUSEKI_HOME` to the directory containing the matching `fuseki-server.jar` and run `python3 -m unittest discover -v -s tests/loader`. Tests use disposable directories, the real CLI loaders/text indexer, and a stub only for the spatial command boundary. No Docker cleanup is performed.
