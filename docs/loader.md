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
curl -u admin:choose-a-password http://localhost:3030/ds/query \
  --data-urlencode 'query=SELECT * WHERE { ?s ?p ?o } LIMIT 10'
```

## Load a newer version of your files

Load them into a new volume, by using a name such as `fuseki-data-2` in step 2. Then replace the server with one that uses it:

```sh
docker rm -f fuseki
docker run -d --name fuseki -p 127.0.0.1:3030:3030 \
  -e ADMIN_PASSWORD=choose-a-password \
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
| `ASSEMBLER=/config.ttl` | Uses your own [settings file](../templates/README.md). |
| `THREADS=2` | How many files to check at once. Use fewer if you run out of memory. |
| `USE_XLOADER=true` | Uses a different loader that may suit very large data. |
| `COMPRESS=true` | Also saves a compressed copy of the data as `export.nq.gz`. |
| `SKIP_LOAD=true` | Loads nothing, and only rebuilds search indexes and statistics. |

Less common options are in the [loader's source](../docker/loader/build.py).
