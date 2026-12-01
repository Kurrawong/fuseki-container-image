# Refresh the spatial index after RDF changes

**On Jena 6.3.0 a new point can be visible to SPARQL but missing from `spatial:withinBox`. Restarting with the same saved index did not fix it.** Freeze and drain writes if you need an index current through the last commit. Pick one route:

- **Already have a protected `fuseki:spatial-indexer` endpoint?** Refresh online; reads can continue. From the repo root, set `NETRC` to your 0400/0600 curl credentials file and `URL` to the exact admin endpoint (HTTPS or private loopback):

  ```bash
  NETRC="$NETRC" scripts/spatial-refresh.sh "$URL"
  ```

  The command waits for the server task to finish. On timeout or error, inspect its authenticated `?command=status`; don't assume it stopped or submit another job blindly.
- **Query-only server or no admin endpoint?** Leave it query-only. Use a **private, stopped copy** of the generation (`GREEN`), with all paths in the matching assembler pointing into that copy. Rebuild only its spatial index:

  ```bash
  docker run --rm --no-healthcheck -v "${GREEN:?}:/fuseki" -v "${CONFIG:?}:/etc/site/config.ttl:ro" \
    -e ASSEMBLER=/etc/site/config.ttl -e SKIP_LOAD=true -e SPATIAL=true \
    -e TEXT=false -e STATS=false -e COMPRESS=false "${IMAGE:?}" build
  ```

  Start green with the same config and authentication on a private address. **Never copy open TDB2 files, delete the live index, or point this command at a serving store.** See the [cold-copy and recovery steps](spatial-refresh-reference.md#offline-maintenance-without-reloading-triples) before running it.

**Verify before reopening writes or switching traffic.** On the target backend and graph, compare the actual IDs against a known changed feature inside your box. Run both queries (example coordinates for the worked park):

```sparql
SELECT DISTINCT ?s WHERE { ?s <http://www.opengis.net/ont/geosparql#hasGeometry>/<http://www.opengis.net/ont/geosparql#asWKT> ?w }
```
```sparql
SELECT DISTINCT ?s WHERE { ?s <http://jena.apache.org/spatial#withinBox> (-28 152 -26 154) }
```

The first reads the RDF; only the second tests lookup through the index. Check expected additions **and** absences; not all RDF geometries should match every box. If verification fails, don't promote the candidate. Keep the old generation and writes fenced until you can restore or reconcile safely.

[Measured results, upstream sources, credentials and endpoint configuration, failure recovery, and minimal-downtime blue/green design →](spatial-refresh-reference.md)
