# Load RDF files into a database

If you publish RDF from files, use `build` to turn one input snapshot into a persistent database before anyone queries it. On a fresh stock base, the loader also registers a **query-only** service; no custom assembler, admin login or index flags are needed for the build. Skip it to [start a blank server](../README.md#run-the-server) or restart an existing store. **Never use this as an append or refresh command against a live database.**

## Build once, then query the same volume

From the repository root, use Docker, OpenSSL and curl. This uses the [park sample](../examples/rdf); to load your own files, set `INPUT` to their absolute directory, readable by UID 1000. Set `IMAGE` to a [local build](local-quickstarts.md) if not using the release tag.

```sh
IMAGE=${IMAGE:-ghcr.io/kurrawong/fuseki:6.4.0-0}
INPUT=${INPUT:-"$PWD/examples/rdf"}
BASE=$(docker volume create)
ADMIN_PASSWORD=$(openssl rand -hex 24) && export ADMIN_PASSWORD
docker run --rm --no-healthcheck -v "$BASE:/fuseki" \
  --mount "type=bind,src=$INPUT,dst=/rdf,readonly" "$IMAGE" build &&
  SERVER=$(docker run -d -p 127.0.0.1::3030 -v "$BASE:/fuseki" -e ADMIN_PASSWORD "$IMAGE")
```

A successful load exits zero and writes `generation.json` under `/fuseki/databases/ds`. The server discovers the generated `configuration/ds.ttl`. Once it starts, check the **data**, not just `/$/ping`. This ASK should return `"boolean": true` for the sample; substitute a fact from your own snapshot otherwise.

```sh
URL=http://$(docker port "$SERVER" 3030/tcp)
curl -fsS --retry 30 --retry-delay 1 --retry-all-errors -G -u "admin:$ADMIN_PASSWORD" \
  -H 'Accept: application/sparql-results+json' "$URL/ds/query" \
  --data-urlencode 'query=ASK { GRAPH <https://example.org/catalog> { <https://example.org/park> <https://example.org/status> "open" } }'
```

Stop with `docker stop "$SERVER"`; restarting the container does not reload the files (look up its port again). If the build fails, **do not serve the output**. Read the [build diagnostics](loader-logging.md) and retry with fresh database **and index** paths, not a partially built store.

## When the defaults don't fit

- For a different service name, Lucene label search or a saved spatial index, follow the [Compose example](../examples/README.md). It passes the same explicit `ASSEMBLER` for build and serve so both open the same files. `DATASET` alone does not publish a service. [When the default registration applies](runtime.md).
- To replace a snapshot while readers use the old one, build a **separate generation**. The [VM example](../examples/systemd/README.md) also schedules the build and checks a query at cutover.
- To change where triples land, set `GRAPH` to the graph your consumer queries. Leave it unset for the default graph; quads already name their own graphs.
- Leave the `phased` loader and automatic worker count alone for a first build. If bulk load time is a problem, compare `USE_XLOADER` or a different worker count on representative inputs and storage; the image does not establish a universally faster setting.

<details><summary>Choose inputs, graphs, indexes and other loader options</summary>

## Environment contract

`build` takes no positional arguments. Boolean options accept `1/0`, `true/false`, `yes/no` (case insensitive); unset/empty uses the default.

| Variable | Meaning and default |
| --- | --- |
| `ASSEMBLER` | Local RDF assembler (typically Turtle); default `$FUSEKI_BASE/config.ttl`. An explicitly named missing file is an error. Relative assembler names on the image entrypoint are relative to `FUSEKI_BASE` (default `/fuseki`). With `ASSEMBLER` set, `build` and `serve` both run from the resolved assembler's directory. Without it, `build` runs from the base while the discovery-mode server keeps the container's working directory. |
| `DATASET` | Output TDB2 directory. Overrides the assembler location. With no assembler or only a `fuseki:Server` settings file, defaults to `$FUSEKI_BASE/databases/ds`. An override doesn't rewrite the assembler for serving. |
| `RDF_DIR` | Input tree, default `/rdf`. Recursively selects regular `.nt`, `.ttl`, `.rdf` (RDF/XML), `.nq`, `.trig`, optionally `.gz`, case insensitive. Ignores other files and symlinks; no supported files is an error. Stage input updates before starting a generation. |
| `GRAPH` | Optional **absolute graph IRI** for triples files only. N-Quads and TriG retain all original graphs, including their default graph. |
| `THREADS` | Maximum simultaneous preflight workers; also xloader sort thread count. Image defaults account for CPU and memory limits. Set `JVM_ARGS` for Jena tools or use the image-wide `JAVA_OPTS` default. Size heaps for *all* simultaneous validators, not just one process. |
| `TMP_DIR` | Existing writable scratch parent (system temporary directory by default). Each run creates its own private subdirectory. Allow space for decompressed inputs, normalized NT/NQ and, with xloader, sorting. |
| `TDB2_MODE` | `phased` (default), `basic`, `sequential`, `parallel`, `light`; passed to `tdb2.tdbloader`. |
| `USE_XLOADER` | Default false. Uses `tdb2.xloader` instead. Its dataset must **not exist**, even as an empty directory. Use simple absolute dataset/scratch paths (letters, digits, dots, underscores, hyphens and `/`) because the upstream shell tool does not quote all expansions. Original input filenames need no such restrictions. |
| `SKIP_LOAD` | Default false. Requires a TDB2 `Data-*/nodes.dat`; skips input discovery and loading, runs selected maintenance steps. |
| `SKIP_VALIDATION` | Default `false`. Set `true` to turn off RIOT's strict mode and additional RDF-term checks. RIOT still parses and normalizes every input. |
| `SKIP_NUL_CHECK` | Default `false`. Set `true` to skip the explicit scan for NUL bytes in the decoded input. RIOT can still reject NULs where they make the RDF invalid. |
| `BAD_INPUTS` | `fail` (default) or `skip`. Skip only whole files rejected during preflight for invalid gzip, NUL bytes, malformed UTF-8 in non-XML inputs, or RIOT parse/validation errors. Operational failures and runs with no accepted files still fail. |
| `TEXT` | Build a Lucene index for `text:query` (e.g. label search), not ordinary triple patterns. Auto-on for a Lucene `text:TextDataset`; false disables the offline stage. True requires the assembler's store to match `DATASET`; fields and analyzer come from the assembler. Use a **dedicated** disk index directory. |
| `SPATIAL` | Auto-on when the GeoSPARQL dataset specifies `geosparql:spatialIndexFile`. A wrapper without a file does not request a persistent index. Use true/false to override. |
| `SPATIAL_INDEX_FILE` | Overrides assembler spatial index filename, otherwise defaults to `$DATASET/spatial.index` when spatial indexing is enabled. Run the server with the corresponding settings. Inside a store choose a `.index` file outside `Data-*`. Overriding the assembler's dataset with spatial indexing enabled requires a non-empty override that resolves to a different path from the assembler's index and is outside the assembler's dataset. |
| `SRS_URI` | Overrides `geosparql:srsUri`; otherwise lets the spatial tool choose. |
| `STATS` | On by default, including with `SKIP_LOAD=true`. Generates one `stats.opt` for query planning in the active `Data-*` directory. Set `false` to skip generation without deleting any existing stats. |
| `STATS_GRAPH` | Defaults to `combined` (the default graph plus the named-graph union). Accepts `combined`, `default`, `union` (named graphs only), or absolute named-graph IRIs. Separate multiple selectors with whitespace, for example `-e 'STATS_GRAPH=default https://example.org/graph-a https://example.org/graph-b'`. Each distinct triple across the selection is counted once in the same `stats.opt`. This does not change query graph selection or where RDF is loaded. |
| `COMPRESS` | Off by default. Set true if you also need a portable RDF copy: `$DATASET/export.nq.gz` contains N-Quads. Leave off if you're just serving TDB2. It doesn't shrink the database or back up indexes, configuration or credentials. |

</details>

<details><summary>How input and configuration checks work</summary>

## Validation, indexing and recovery

ARQ reads RDF properties, not text patterns. Use one typed `tdb2:DatasetTDB2` (or `tdb2:DatasetTDB`) with a disk `tdb2:location`. A Fuseki service can point at it through `text:dataset` and `geosparql:dataset` wrappers. Multiple stores, text/geo configurations of the same kind, ambiguous paths and broken/cyclic wrapper chains are rejected, even with a dataset override. Use local, self-contained trusted assemblers. Relative filename **literals** use the process working directory (the assembler's directory, see `ASSEMBLER`); relative **IRIs** resolve per RDF base rules. Use absolute paths if moving the assembler. Give `text:entityMap` a named IRI, not an anonymous node, for Jena's textindexer.

By default each worker decompresses and scans the **whole decoded byte stream** for NUL, then runs RIOT in strict, checked streaming mode. The checks can be disabled independently; neither option bypasses decompression or makes malformed RDF syntax loadable. Relative input IRIs use the original input file URI. Only private, normalized snapshots are loaded. Original paths (including spaces, quotes or newlines) are never evaluated by a shell. By default a decoding, syntax or other preflight failure aborts before any triples are loaded; the entrypoint may already have marked a fresh base for server configuration. An ordinary load requires an absent or empty dataset; no implicit overwrite, recursive chmod/chown, or append.

With `BAD_INPUTS=skip`, a rejected file contributes **no triples**, even if parsing failed after a valid prefix. Parser warnings that would not fail the default build are not rejections. Each rejection emits an `input_rejected` warning, and a successful partial build emits `completed_with_skips`. If every file is rejected, the build fails with `all_inputs_rejected` before loading. Discovery, filesystem, tool, and later-stage failures remain fatal.

If anything is rejected, look for `$FUSEKI_BASE/input-rejections-<run_id>.jsonl` (normally under `/fuseki`), even on a failed run. The owner-only report lists the container source path, discovery ordinal and reason for each observed rejection. A failed run may stop before all files are checked. A successful partial build also records `rejected_input_count` and `rejected_input_report` in `generation.json`; its input manifest includes accepted files only. Alert on `completed_with_skips` and decide whether to promote the partial dataset. To recover omitted data, fix the listed sources and rebuild with the full input set in a fresh dataset, rather than appending to the partial one. Archive or remove the report as appropriate; it contains source paths.

</details>

<details><summary>Rebuild indexes or statistics on a stopped store</summary>

Use maintenance only when you need derived files **without reloading RDF**. Stop the server and take a coherent backup first. For example, to generate just optimizer statistics on the **stopped** stock volume from the walkthrough, reuse its image and base. An explicitly configured service needs its original assembler and mounts too.

```sh
docker run --rm --no-healthcheck -v "${BASE:?}:/fuseki" \
  -e SKIP_LOAD=true -e STATS=true -e TEXT=false -e SPATIAL=false "${IMAGE:?}" build
```

Expect a new `stats.opt` and `maintenance-UUID.json`, not a new generation. `SKIP_LOAD` skips input processing, **not** configured index stages; disable the ones you don't want.

**Text-only maintenance on a GeoSPARQL dataset:** `TEXT=true SPATIAL=false` disables the loader's spatial rebuild stage, but `textindexer` still reads the original assembler. If `text:TextDataset` wraps `geo:GeosparqlDataset`, Jena initializes GeoSPARQL, runs any configured inference or default-geometry processing, and can create a missing spatial index file without recording it in the receipt. An existing spatial index isn't rebuilt. To avoid GeoSPARQL initialization during text-only indexing, put `text:TextDataset` inside `geo:GeosparqlDataset` instead. Keep the configured spatial index path separate from the Lucene directory even for text-only runs. When both stages are enabled, the loader runs text indexing first and then builds the final spatial index from the resulting store.

For an intentional index rebuild, keep the image entrypoint for [store locking and JVM defaults](runtime.md):

- **Text index in its own directory:** the loader moves its previously marked index to `INDEX.before-UUID` and retains it. If rebuilding fails, keep the server stopped, move the incomplete replacement aside, then restore that backup. For an unmanaged index, move the old index aside yourself **before** rebuilding.
- **`text_index_colocated`:** the [loader](../docker/loader/build.py) refuses a Lucene directory equal to the database directory or one of its parents before loading. Copies of the [full-text template](../templates/full-text-search.ttl) made before 6.4.0-0 use `/fuseki/databases/myds` for both. In a copy of the assembler, give Lucene its own directory (e.g. `/fuseki/lucene-myds`) and use that file for both build and serve. **Never rename or clear the TDB2 directory** to refresh Lucene.
- **Spatial index:** maintenance builds the replacement in a temporary sibling directory; replacing an existing file requires a `.index` filename. For spatial-only maintenance, including cold-copy recovery, follow [Refresh the spatial index](spatial-refresh.md).

The image does not remove backups, switch your mounts back, or restart the service on failure.

</details>

<details><summary>What the run receipt records and what to back up</summary>

If you need to identify a release or audit its inputs, start with `$DATASET/generation.json`, the completion marker. It records the run UUID, UTC completion time, effective dataset, assembler path and SHA-256, graph, loader mode/threads, index settings and version information. Fresh builds use `receipt_version: 2`: `input_count`, `total_decoded_bytes`, `input_preview` and `input_manifest: "generation-inputs.jsonl"` replace the old inline `inputs` array.

For full provenance, read `$DATASET/generation-inputs.jsonl` one JSON object per line. Rows are in discovery order (sorted source paths): `input_id` starts at 1, `source` is the original path, `syntax` is its RDF format, and `decoded_bytes` and `sha256_decoded` describe the source after optional gzip decompression, **before** RIOT normalization or graph rewriting. The preview is the first rows, stopping before either 32 rows or 64 KiB would be exceeded (sum of compact, ASCII-escaped JSON row sizes, excluding newlines). Do not treat the preview as the full list unless its length matches `input_count`.

After scratch cleanup the loader installs the manifest, then the marker, each by atomic replacement. A handled failure installing the marker or registering the service rolls back newly published provenance. A crash between replacements can leave a manifest without a marker: it is **not** proof of completion. Check the run's exit status before promotion. Successful maintenance writes a separate v1 `maintenance-UUID.json` and leaves both generation files unchanged. Existing v1 and unversioned generations keep their inline `inputs`.

For snapshots, copy the **whole stopped database** and any external indexes/assembler, not just the receipts. Pin the image digest separately for deployment provenance.

</details>

For development tests, see [image verification](ci.md).
