# Load RDF files into a database

This guide turns a folder of RDF files into a database, then starts a server so you can query it. It takes two steps: **build** the database, then **serve** it.

**This is only for making a new database.** You can't use it to add files to an existing one, and you must never run it on a database a server is using. To load changed files, build a new database.

Want an empty server instead? [Start here](../README.md#run-the-server).

## Build the database, then query it

You need Docker, OpenSSL and curl. Run these from the top folder of this repository, in one terminal.

**1. Choose your files.** Put them in one folder and give its **full path**:

```sh
export INPUT=/full/path/to/your/rdf
```

No files yet? Skip this command and you'll get the small [park sample](../examples/rdf) from this repository.

The container runs as user number 1000, so that user must be able to read the files. It accepts `.ttl`, `.nt`, `.nq`, `.trig` and `.rdf` files, and the same files compressed with gzip (`.gz`). It also looks in subfolders, and ignores other kinds of file.

If you [built your own image](local-quickstarts.md), set `IMAGE` as well.

**2. Build and start.** This loads your files into a new database, makes up a random admin password, and starts the server if the load worked.

```sh
IMAGE=${IMAGE:-ghcr.io/kurrawong/fuseki:6.4.0-0}
INPUT=${INPUT:-"$PWD/examples/rdf"}
BASE=$(docker volume create)
ADMIN_PASSWORD=$(openssl rand -hex 24) && export ADMIN_PASSWORD
docker run --rm --no-healthcheck -v "$BASE:/fuseki" \
  --mount "type=bind,src=$INPUT,dst=/rdf,readonly" "$IMAGE" build &&
  SERVER=$(docker run -d -p 127.0.0.1::3030 -v "$BASE:/fuseki" -e ADMIN_PASSWORD "$IMAGE")
```

You'll see many lines of JSON. That's normal. The last one should include `"outcome":"success"`.

**3. Look at your data.** This makes a shortcut called `query`, then shows ten facts from your database. It works with any data.

```sh
URL=http://$(docker port "$SERVER" 3030/tcp)
query() {
  curl -fsS --retry 30 --retry-delay 1 --retry-all-errors -G -u "admin:$ADMIN_PASSWORD" \
    -H 'Accept: text/csv' "$URL/ds/query" --data-urlencode "query=$1"
}
query 'SELECT ?s ?p ?o ?g WHERE { { ?s ?p ?o } UNION { GRAPH ?g { ?s ?p ?o } } } LIMIT 10'
```

Each row is one fact: `s` is the thing, `p` is the property and `o` is the value. `g` is the named graph it's in, or empty if it's in the default graph.

A few `Connection reset by peer` messages first are normal: the server is still starting, and the command keeps trying.

## Ask your own questions

Put any SPARQL query inside `query '…'`. **Where your data is stored changes how you ask for it:**

| Your data is in | Write |
| --- | --- |
| The default graph (`g` was empty) | `{ ?s ?p ?o }` |
| Any named graph | `{ GRAPH ?g { ?s ?p ?o } }` |
| One particular named graph | `{ GRAPH <https://your.graph/name> { ?s ?p ?o } }` |

If a query runs but finds nothing, looking in the wrong graph is a common reason.

**It's worth checking a fact you know is in your files.** An `ASK` query answers true or false. For example, the park sample says, in a named graph, that the park is open. This should answer `true`:

```sh
query 'ASK { GRAPH <https://example.org/catalog> { <https://example.org/park> <https://example.org/status> "open" } }'
```

For your own data, swap in your own graph, thing, property and value.

**To use it from an application,** send queries to `/ds/query` on the address in `$URL`, signing in as `admin`. This address is **read-only**. `ds` is just the default name for the dataset.

## If the build fails

[Find out what went wrong](loader-logging.md), fix it, then run step 2 again. It starts over with a new database, so nothing from the failed attempt is reused.

By default, **one bad file stops the whole load**. To load the good files and get a list of the bad ones, use `BAD_INPUTS=skip` (see [the options](#options)).

## Stop, restart or delete

`docker stop "$SERVER"` stops the server and `docker start "$SERVER"` starts it again. Your data stays put, so **don't run the build again**. The port can change after a restart, so run the `URL=` line from step 3 again.

To **permanently delete** the server and its database:

```sh
docker stop "$SERVER"
docker rm "$SERVER"
docker volume rm "$BASE"
```

## When you need something different

| I want to… | Do this |
| --- | --- |
| Search by words or location, or change the name `ds` | Use your own settings file, as in [Load and serve with Compose](../examples/README.md). |
| Edit the data through the server | Start from a [dataset template](../templates/README.md). |
| Replace the data while people keep using the old version | Build a separate database. The [Linux VM guide](../examples/systemd/README.md) does this on a schedule. |
| Put the data in a named graph | Add `-e GRAPH=https://your.graph/name` to the build. Files that already name their graphs keep them. |
| Make loading faster | Start with the defaults. If it's too slow, time `USE_XLOADER` or other `THREADS` values on your own data. Neither is always faster. |

Setting `DATASET` changes where the database is saved, but doesn't tell the server to use it. See [how the server finds databases](runtime.md).

## Options

Add options to the `docker run … build` command, before the image name. For example: `-e BAD_INPUTS=skip`.

<details><summary>All loader options</summary>

`build` has no other arguments. For on/off options you can use `1/0`, `true/false` or `yes/no`. Leaving one empty gives you the default.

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

<details><summary>How files are checked before loading</summary>

## Validation, indexing and recovery

The loader checks every file **before** it loads anything. For each one, it:

1. Decompresses the file if needed.
2. Looks through all of it for NUL bytes, which are a common sign of a damaged file.
3. Reads it with Jena's RIOT tool, using strict checks.
4. Writes a clean private copy, which is what gets loaded.

You can turn off step 2 or the strict checks in step 3. Broken RDF still won't load. Relative IRIs in a file are worked out from the original file's location. Unusual filenames, including ones with spaces or quotes, are safe.

A normal load needs a database folder that's missing or empty. The loader never overwrites or adds to a database, and never changes file ownership or permissions for you.

### Skipping bad files

With `BAD_INPUTS=skip`:

- A bad file is left out **completely**, even if its first part was fine.
- Warnings that wouldn't stop a normal build don't count as bad.
- If every file is bad, the build fails with `all_inputs_rejected`.
- Other problems, such as a full disk, still stop the build.

Each bad file produces an `input_rejected` event. If the build then succeeds, it also produces `completed_with_skips`. **Watch for that event, and decide whether an incomplete database is good enough to use.**

The list of bad files is in `$FUSEKI_BASE/input-rejections-<run_id>.jsonl`, normally under `/fuseki`. It gives each file's path in the container, its number and the reason. You get this list even if the build fails, but a failed build may not have checked every file. Only the owner can read it, because it contains file paths. Archive or delete it when you're done.

A successful build also records `rejected_input_count` and `rejected_input_report` in `generation.json`. Its list of inputs includes only the files that were loaded.

To get the missing data in, fix the files and build a **new** database from the full set.

### Rules for the settings file (assembler)

- Describe exactly one database: one `tdb2:DatasetTDB2` (or `tdb2:DatasetTDB`) with a `tdb2:location` on disk.
- You can wrap it for text search (`text:dataset`) and location search (`geosparql:dataset`), once each.
- Several databases, unclear paths, or wrappers that are broken or loop back on themselves are refused, even if you set `DATASET`.
- Use a local file you trust that doesn't depend on other files.
- Use full paths if you might move the file. A relative path written as text starts from the assembler's folder when you set `ASSEMBLER`. A relative IRI follows RDF's own base rules.
- Give `text:entityMap` a named IRI, not a blank node. Jena's text indexer needs it.

</details>

<details><summary>Rebuild indexes or statistics without reloading</summary>

Use this when the data is fine but you need to rebuild something made from it. **Stop the server and make a backup first.**

This example rebuilds only the query statistics for the database you made above. If your server uses its own assembler, add the same assembler and mounts here.

```sh
docker run --rm --no-healthcheck -v "${BASE:?}:/fuseki" \
  -e SKIP_LOAD=true -e STATS=true -e TEXT=false -e SPATIAL=false "${IMAGE:?}" build
```

You should get a new `stats.opt` and a `maintenance-UUID.json` receipt. `SKIP_LOAD` skips only the loading. Any text or location index in your settings is still rebuilt unless you turn it off, as this example does.

Always run this through the image's normal entrypoint, which [stops two programs using the database at once](runtime.md#store-ownership).

### Text index

- The loader renames its old index to `INDEX.before-UUID` and keeps it. If the rebuild fails, leave the server stopped, move the incomplete index aside and put the old one back.
- If the loader didn't make the old index, move it aside yourself **before** you start.
- `text_index_colocated` means the text index is set to use the database's own folder, or a folder above it. [The loader](../docker/loader/build.py) refuses this. Copies of the [full-text template](../templates/full-text-search.ttl) made before 6.4.0-0 have this problem: they use `/fuseki/databases/myds` for both. In a copy of the file, give the text index its own folder, such as `/fuseki/lucene-myds`, and use that copy for both build and serve. **Never rename or empty the database folder** to refresh a text index.

### Location (spatial) index

- The loader builds the new index separately, then swaps it in. To replace an existing file, its name must end in `.index`.
- To rebuild only this index, follow [Refresh the spatial index](spatial-refresh.md).

### Rebuilding only the text index when you also have location search

`TEXT=true SPATIAL=false` turns off the location rebuild, but the text indexer still reads your whole assembler. If `text:TextDataset` wraps `geo:GeosparqlDataset`, Jena still starts GeoSPARQL. It runs any inference or default-geometry work you've set up, and can create a missing location index that the receipt won't mention. It won't rebuild an existing one. To avoid this, put `text:TextDataset` **inside** `geo:GeosparqlDataset`.

Keep the two indexes in separate places, even for text-only runs. If you rebuild both, text goes first and the location index is built from the result.

The image won't delete backups, change your mounts back or restart your server if something fails.

</details>

<details><summary>Receipts: what was loaded, and what to back up</summary>

A successful load writes two files in the database folder (`$DATASET`):

| File | What's in it |
| --- | --- |
| `generation.json` | The receipt, written last. It has the run ID, finish time (UTC), settings, versions, and a hash of the assembler. |
| `generation-inputs.jsonl` | The full list of files loaded, one JSON object per line. |

**Check that the build command succeeded (exit code 0) before you use a database.** A crash at the wrong moment can leave the list without the receipt, and the list alone doesn't prove the load finished. If the loader itself hits an error while writing the receipt or registering the service, it removes the new files.

**In `generation.json`:** `receipt_version` is `2` for new loads. `input_count` and `total_decoded_bytes` give the totals. `input_manifest` names the full list. `input_preview` shows only the first files, up to 32 rows or 64 KiB (counted as compact JSON, without line breaks), so don't treat it as the full list unless its length matches `input_count`.

**In `generation-inputs.jsonl`:** files are sorted by path. `input_id` counts from 1, `source` is the original path and `syntax` is the file format. `decoded_bytes` and `sha256_decoded` describe the file after decompression, but **before** the loader cleaned it up or changed its graph.

Maintenance runs write their own `maintenance-UUID.json` (version 1) and leave these two files alone. Older receipts, version 1 or with no version, list their files in `inputs` instead.

**To make a backup,** stop the server and copy the **whole database**, plus any indexes stored elsewhere and the assembler. The receipts alone aren't a backup. Note the exact image digest too.

</details>

Working on the loader itself? See [Verify an image](ci.md).
