# Load RDF files

Use this to load a whole folder of files at once. It makes a **new** read-only dataset called `ds`. To add to a dataset you already have, use **add data** on the web page instead.

It reads `.ttl`, `.nt`, `.nq`, `.trig` and `.rdf` files, including gzipped ones (`.gz`).

## Load and serve

**1. Stop the server** if it's running: `docker stop fuseki`

**2. Load your files.** Change `/path/to/your/files` to the full path of your folder:

```sh
docker run --rm \
  -v fuseki-data:/fuseki \
  -v /path/to/your/files:/rdf:ro \
  ghcr.io/kurrawong/fuseki:6.4.0-0 build
```

It prints a lot of messages. The last one should say `"outcome":"success"`.

**3. Start the server** with `docker start fuseki`, or with the [command in the README](../README.md#1-start-the-server) if this is your first time.

Your data is now on the web page as `ds`. Applications can query it like this:

```sh
curl -u admin:admin http://localhost:3030/ds/query \
  --data-urlencode 'query=SELECT * WHERE { ?s ?p ?o } LIMIT 10'
```

## Load a newer version of your files

Load them into a new volume, by using a name such as `fuseki-data-2` in step 2. Then replace the server with one that uses it:

```sh
docker rm -f fuseki
docker run -d --name fuseki -p 127.0.0.1:3030:3030 \
  -v fuseki-data-2:/fuseki \
  ghcr.io/kurrawong/fuseki:6.4.0-0
```

The old data stays in `fuseki-data` until you delete it.

## If it fails

Look for `reason` in the last message:

| Reason | What to do |
| --- | --- |
| `no_supported_inputs` | Check the folder path and file types. |
| `riot_failed` | A file probably has a mistake in it. Add `-e BUILD_DIAGNOSTICS=raw` to see where. |
| `input_unreadable` | Check the file isn't damaged and that everyone can read it (`chmod a+r`). |
| `store_not_empty` | There's already a dataset there. Use a new volume. |
| `default_service_conflict` | The volume already has datasets. Use a new volume. |
| `base_busy` | Stop the server first. |

Then try again with a new volume.

## Options

Add these before the image name, for example `-e BAD_INPUTS=skip`.

| Option | What it does |
| --- | --- |
| `BAD_INPUTS=skip` | Skips files with mistakes instead of stopping. The skipped files are listed in `/fuseki/input-rejections-….jsonl`. |
| `GRAPH=https://example.org/my-graph` | Puts plain triples (such as Turtle) in this named graph. |
| `ASSEMBLER=/config.ttl` | Uses your own [assembler file](runtime.md#assembler-files). |
| `THREADS=2` | How many files to check at once. Use fewer if you run out of memory. By default, up to 4. |
| `USE_XLOADER=true` | Uses a different loader that may suit very large data. |
| `SKIP_LOAD=true` | Loads nothing, and only rebuilds search indexes and statistics. |

<details>
<summary>All other options</summary>

Most people won't need these. For on/off options, use `true` or `false`.

**Files and folders**

| Option | Default | What it does |
| --- | --- | --- |
| `RDF_DIR` | `/rdf` | Folder inside the container to load files from. |
| `DATASET` | From your assembler file, or `/fuseki/databases/ds` | Where to save the database. If you set this, you also need an assembler file that points the server to the same place. |
| `TMP_DIR` | The container's temporary folder | Folder for temporary files. It must already exist. Set it to `/fuseki` if you run out of temporary space. |

**Checking files**

| Option | Default | What it does |
| --- | --- | --- |
| `SKIP_VALIDATION` | `false` | Turns off the strict checks. Files that aren't valid RDF still won't load. |
| `SKIP_NUL_CHECK` | `false` | Turns off the check for NUL bytes, which are often a sign of a damaged file. |

**Loading**

| Option | Default | What it does |
| --- | --- | --- |
| `TDB2_MODE` | `phased` | How the normal loader works: `phased`, `basic`, `sequential`, `parallel` or `light`. See [Jena's guide](https://jena.apache.org/documentation/tdb2/tdb2_cmds.html). |
| `JVM_ARGS` | Automatic | Java memory settings, such as `-Xmx2g`. Each file being checked at once can use this much. |

**Search indexes and statistics**

| Option | Default | What it does |
| --- | --- | --- |
| `TEXT` | On if your assembler file has a `text:TextDataset` | Builds the text index. |
| `SPATIAL` | On if your assembler file sets `geosparql:spatialIndexFile` | Builds the spatial index. |
| `SPATIAL_INDEX_FILE` | `geosparql:spatialIndexFile` in your assembler file | Saves the spatial index somewhere else. The server's assembler file must use the same path. |
| `SRS_URI` | `geosparql:srsUri` in your assembler file, or worked out from the data | The coordinate system for the spatial index. |
| `STATS` | `true` | Collects statistics that help Fuseki run queries faster. |
| `STATS_GRAPH` | `combined` | Which data to collect statistics from: `combined` (everything), `default` (the default graph), `union` (all named graphs), or the names of graphs. Separate several with spaces. |

**Messages**

| Option | Default | What it does |
| --- | --- | --- |
| `BUILD_DIAGNOSTICS` | `summary` | How much detail to show when something fails: `quiet`, `summary` or `raw`. `raw` can include your data and passwords, so check it before sharing. |
| `BUILD_PROGRESS_SECONDS` | `15` | How often to print a progress message, from 5 to 300 seconds. |

</details>
