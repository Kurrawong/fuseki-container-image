# Refresh the spatial index

A spatial index is a lookup that makes location searches fast. **It doesn't update itself when your data changes.** If you add, move or delete a location, some searches can keep giving the old answer.

Restarting doesn't fix this when the index is saved to a file, because the server just loads the same old file. We [tested this on Jena 6.4.0](spatial-refresh-reference.md#what-was-measured).

You don't need this guide if you've just built the database and nothing has changed, or if you don't use location searches.

## 1. Check whether the index is out of date

Pick a place you know has changed. Run both queries below and compare the results. If your data is in a named graph, put the part inside `{ … }` in `GRAPH <https://your.graph/name> { … }`.

**What the data says.** This lists everything that has a location:

```sparql
SELECT DISTINCT ?s WHERE { ?s <http://www.opengis.net/ont/geosparql#hasGeometry>/<http://www.opengis.net/ont/geosparql#asWKT> ?w }
```

**What the index says.** This lists everything the index finds inside a box. **Change the numbers to a box around your place.** They are the south, west, north and east edges, in degrees:

```sparql
SELECT DISTINCT ?s WHERE { ?s <http://jena.apache.org/spatial#withinBox> (-28 152 -26 154) }
```

For example, the [park sample](../examples/README.md) has a park at latitude -27, longitude 153. That's inside the box above, so both queries should list `https://example.org/park`.

What your results mean:

- **Something inside the box is missing from the second list, or a deleted place still appears:** the index is out of date. Continue to step 2.
- **The first list is wrong:** the data itself is wrong. Fix that first; refreshing the index won't help.
- **Something outside the box is only in the first list:** that's normal.

Compare the names, not just how many there are.

## 2. Refresh it

First **stop anything that writes to the database** and let writes in progress finish. Otherwise the new index may already be out of date when it's done.

Then choose one option.

### Option A: refresh while the server is running

Use this only if an administrator has already set up a protected `fuseki:spatial-indexer` endpoint. People can keep reading while it runs.

Run this from the top folder of the repository, on Linux. Set `URL` to the full address of that endpoint (use HTTPS, or a private local address). Set `NETRC` to a curl password file that only you can read (mode 0400 or 0600).

```bash
NETRC="${NETRC:?}" scripts/spatial-refresh.sh "${URL:?}"
```

The script waits for the rebuild to finish. **If it times out, don't just run it again**: the job may still be running. Sign in and check the endpoint with `?command=status` first.

### Option B: refresh a copy while the server is stopped

Use this for everything else, including query-only servers.

1. Follow the [copy procedure](spatial-refresh-reference.md#offline-maintenance-without-reloading-triples) to stop the server and copy its database. **Never copy a database while it's in use.**
2. Rebuild the index in the copy. Set `GREEN` to the volume holding the stopped copy, `CONFIG` to the full path of its settings file, and `IMAGE` to the image you run:

   ```bash
   docker run --rm --no-healthcheck -v "${GREEN:?}:/fuseki" -v "${CONFIG:?}:/etc/site/config.ttl:ro" \
     -e ASSEMBLER=/etc/site/config.ttl -e SKIP_LOAD=true -e SPATIAL=true \
     -e TEXT=false -e STATS=false -e COMPRESS=false "${IMAGE:?}" build
   ```

3. Start the copy privately, with the same settings and passwords as the original.

Every file the settings mention must be inside the copy, or you could change the original by mistake. Never delete the index of a running server.

## 3. Check again

Run both queries from step 1 again. Check that new places appear **and** deleted ones are gone. If the index is saved to a file, restart and check once more.

- **Answers are right:** allow writes again, or switch people over to the copy.
- **Answers are still wrong:** don't switch over. Keep the old version and keep writes stopped until you've sorted it out.

For endpoint setup, recovery and switching with less downtime, see the [detailed reference](spatial-refresh-reference.md).
