# Refresh the spatial index after RDF changes

Use this if you operate a GeoSPARQL service and a geometry was added, moved or deleted after its index was built. **A SPARQL read can see committed RDF that a spatial lookup still misses.** On the Jena 6.3.0 [test fixture](spatial-refresh-reference.md#what-was-measured), restarting with the same saved index reused the stale result. Skip the rebuild for a fresh indexed snapshot whose known answers already match. Ordinary non-spatial RDF queries don't need this procedure.

## Check what is stale

On the intended backend and graph, choose a changed feature with a known location. Compare its RDF to a query that enumerates index hits. For the worked park in the default graph:

```sparql
SELECT DISTINCT ?s WHERE { ?s <http://www.opengis.net/ont/geosparql#hasGeometry>/<http://www.opengis.net/ont/geosparql#asWKT> ?w }
```

```sparql
SELECT DISTINCT ?s WHERE { ?s <http://jena.apache.org/spatial#withinBox> (-28 152 -26 154) }
```

The first query reads geometry links; the second starts with an **unbound** feature and searches a box (latitude/longitude bounds). Expect `https://example.org/park` inside this box. Compare IDs, not just counts: features outside the box shouldn't be hits. If the RDF itself is wrong, fix the data first; rebuilding an index won't supply a missing triple.

## Refresh only if needed: choose one route

Freeze and drain writes if you need an index current through a known commit. Don't run an offline tool against a serving TDB2 store.

- **Already have a protected `fuseki:spatial-indexer` endpoint?** Rebuild online so reads can continue. From the repository root on Linux, set `NETRC` to your owner-only (0400/0600) curl credentials file and `URL` to the exact admin operation (HTTPS or private loopback):

  ```bash
  NETRC="${NETRC:?}" scripts/spatial-refresh.sh "${URL:?}"
  ```

  The script submits one full replacement and waits for a new terminal status. On timeout, the outcome is **unknown**; inspect authenticated `?command=status` before submitting another job.
- **Query-only server or no admin endpoint?** Leave it query-only. Follow the [cold-copy procedure](spatial-refresh-reference.md#offline-maintenance-without-reloading-triples) first. With `GREEN` a **private, stopped copy**, `CONFIG` its matching assembler and `IMAGE` the deployed image, rebuild just the index:

  ```bash
  docker run --rm --no-healthcheck -v "${GREEN:?}:/fuseki" -v "${CONFIG:?}:/etc/site/config.ttl:ro" \
    -e ASSEMBLER=/etc/site/config.ttl -e SKIP_LOAD=true -e SPATIAL=true \
    -e TEXT=false -e STATS=false -e COMPRESS=false "${IMAGE:?}" build
  ```

  All writable paths must resolve into the copy. Start it privately with its matching configuration and authentication. **Never copy open TDB2 files or delete the live index.**

Repeat both queries before reopening writes or switching traffic. Check known additions **and** expected absences; on persistent deployments check again after a rehearsed restart. If the answers don't match, don't promote. Keep the old generation and writes fenced until you can restore or reconcile safely.

[Measured results, endpoint setup, recovery and blue/green cutover](spatial-refresh-reference.md)
