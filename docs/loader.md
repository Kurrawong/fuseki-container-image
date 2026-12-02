# Load RDF files into a database

Follow the [Compose example](../examples/README.md) to load `/rdf` into a fresh, writable `/fuseki`. It sets `ASSEMBLER` for both `build` (or `load`) and the server: the same file describes the store, its indexes and the `/ds` service. Server-wide settings alone don't define a service. If your server already discovers registered services (including ones created through the admin UI), keep `ASSEMBLER` unset on that server. See [server configuration modes](runtime.md).

**Never run the offline loader on a store in use.** To replace live data, [build a separate generation](../examples/systemd/README.md).

- **Successful build:** look for exit code zero and a new `generation.json` in the dataset directory. Then test a known query against the service.
- **Failed build:** keep partial output offline. Check the [build diagnostics](loader-logging.md), fix the cause, and retry with fresh database **and index** paths. No success receipt is written for the failed run.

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
| `SKIP_VALIDATION` | Legacy unsafe bypass **not supported**: setting true fails. |
| `TEXT` | Auto-on for a Lucene `text:TextDataset`. Use false to disable. True requires the assembler's dataset to match `DATASET`; fields, analyzer and index directory come from the assembler. Use a **dedicated** disk index directory. |
| `SPATIAL` | Auto-on when the GeoSPARQL dataset specifies `geosparql:spatialIndexFile`. A wrapper without a file does not request a persistent index. Use true/false to override. |
| `SPATIAL_INDEX_FILE` | Overrides assembler spatial index filename, otherwise defaults to `$DATASET/spatial.index` when spatial indexing is enabled. Run the server with the corresponding settings. Inside a store choose a `.index` file outside `Data-*`. Overriding the assembler's dataset requires an explicit separate spatial index path if spatial indexing is enabled. |
| `SRS_URI` | Overrides `geosparql:srsUri`; otherwise lets the spatial tool choose. |
| `STATS` | Default false. Computes union-graph optimizer statistics via `tdb2.tdbstats` and atomically installs `stats.opt` in the active TDB2 `Data-*` directory. |
| `COMPRESS` | Default false. Writes a separate gzip-compressed N-Quads export to `$DATASET/export.nq.gz`. Never compresses live TDB or Lucene files. |

</details>

<details><summary>How input and configuration checks work</summary>

## Validation, indexing and recovery

ARQ reads RDF properties, not text patterns. Use one typed `tdb2:DatasetTDB2` (or `tdb2:DatasetTDB`) with a disk `tdb2:location`. A Fuseki service can point at it through `text:dataset` and `geosparql:dataset` wrappers. Multiple stores, text/geo configurations of the same kind, ambiguous paths and broken/cyclic wrapper chains are rejected, even with a dataset override. Use local, self-contained trusted assemblers. Relative filename **literals** use the process working directory (the assembler's directory, see `ASSEMBLER`); relative **IRIs** resolve per RDF base rules. Use absolute paths if moving the assembler. Give `text:entityMap` a named IRI, not an anonymous node, for Jena's textindexer.

Each worker decompresses and scans the **whole decoded byte stream** for NUL, then runs RIOT in strict, checked streaming mode. Relative input IRIs use the original input file URI. Only private, normalized snapshots are loaded. Original paths (including spaces, quotes or newlines) are never evaluated by a shell. A decoding, syntax or preflight error leaves the target untouched. An ordinary load requires an absent or empty dataset; no implicit overwrite, recursive chmod/chown, or append.

</details>

<details><summary>Rebuild indexes or statistics on a stopped store</summary>

For a stopped store in `base/`, use the same image, mounts and dataset configuration as its server. This example assumes `base/config.ttl` describes the dataset and indexes (not just server settings):

```sh
docker run --rm --no-healthcheck -v "$PWD/base:/fuseki" -e ASSEMBLER=config.ttl \
  -e SKIP_LOAD=true -e STATS=true ghcr.io/kurrawong/fuseki:6.3.0-0 build
```

This runs configured maintenance without appending data. Keep the image entrypoint for [store locking and JVM defaults](runtime.md).

- **Text index in its own directory:** the loader moves its previously marked index to `INDEX.before-UUID` and retains it. If rebuilding fails, keep the server stopped, move the incomplete replacement aside, then restore that backup. For an unmanaged index, move the old index aside yourself **before** rebuilding.
- **Text index sharing the database directory:** point `text:directory` at a new, dedicated directory in the build and server config. **Never rename or clear the TDB2 directory** to refresh Lucene.
- **Spatial index:** maintenance builds the replacement in a temporary sibling directory; replacing an existing file requires a `.index` filename. For spatial-only maintenance, including cold-copy recovery, follow [Refresh the spatial index](spatial-refresh.md).

The image does not remove backups, switch your mounts back, or restart the service on failure.

</details>

<details><summary>What the run receipt records and what to back up</summary>

`$DATASET/generation.json` is the completion marker. It records the run UUID, UTC completion time, effective dataset, assembler path and SHA-256, graph, loader mode/threads, index settings and version information. Fresh builds use `receipt_version: 2`: `input_count`, `total_decoded_bytes`, `input_preview` and `input_manifest: "generation-inputs.jsonl"` replace the old inline `inputs` array.

For full provenance, read `$DATASET/generation-inputs.jsonl` one JSON object per line. Rows are in discovery order (sorted source paths): `input_id` starts at 1, `source` is the original path, `syntax` is its RDF format, and `decoded_bytes` and `sha256_decoded` describe the source after optional gzip decompression, **before** RIOT normalization or graph rewriting. The preview is the first rows, stopping before either 32 rows or 64 KiB would be exceeded (sum of compact, ASCII-escaped JSON row sizes, excluding newlines). Do not treat the preview as the full list unless its length matches `input_count`.

After scratch cleanup the loader installs the manifest, then the marker, each by atomic replacement. A handled failure installing the marker or registering the service rolls back newly published provenance. A crash between replacements can leave a manifest without a marker: it is **not** proof of completion. Check the run's exit status before promotion. Successful maintenance writes a separate v1 `maintenance-UUID.json` and leaves both generation files unchanged. Existing v1 and unversioned generations keep their inline `inputs`.

For snapshots, copy the **whole stopped database** and any external indexes/assembler, not just the receipts. Pin the image digest separately for deployment provenance.

</details>

For development tests, see [image verification](ci.md).
