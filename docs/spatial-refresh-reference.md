# Spatial refresh reference: Jena 6.3.0 evidence and deployment procedures

For operators planning a refresh window or deciding how to recover a stale index, this reference separates what the **6.3.0 fixture measures** from what your deployment must supply. For the usual known-answer check and choice of online **or** offline refresh, use the [short procedure](spatial-refresh.md). You don't need a proxy, another image or a new write endpoint just to refresh an index.

## What was measured

To reproduce these results, run `FUSEKI_TEST_IMAGE=fuseki-ci:local tests/spatial/test-refresh.sh` from the repository root with a prebuilt 6.3.0 image (local Docker, Bash, curl, jq, OpenSSL). The [regression fixture](../tests/spatial/test-refresh.sh) checks sets of feature IDs, not timing or throughput. It uses only new volumes, generated credentials and `127.0.0.1::3030` (Docker allocates the host port). The fixture extends the worked assembler: TDB2 inside Lucene inside GeoSPARQL, CRS84, an existing feature `park`. It uses the **default graph** for this comparison. After authenticated `INSERT DATA` of another feature with a point inside the same box:

| State | RDF geometry path (features) | Unbound `spatial:withinBox` (features) |
|---|---|---|
| Start with saved index | park | park |
| Insert `added` | added, park | park |
| Stop and start, same nonempty file | added, park | park |
| Explicit online full rebuild, no restart | added, park | added, park |
| Restart with refreshed file | added, park | added, park |
| Insert `later` | added, later, park | added, park |
| Cold copy, spatial-only offline rebuild, start copy | added, later, park | added, later, park |
| Omit `spatialIndexFile`, start, insert `memory` | all four | all except memory |
| Restart **without** configured file | all four | all four |
| Delete `memory`'s geometry link | added, later, park | all four |
| Explicit online full rebuild (memory only) | added, later, park | added, later, park |

The RDF control selects `?s geo:hasGeometry/geo:asWKT ?w`. The index probe is `SELECT DISTINCT ?s WHERE { ?s <http://jena.apache.org/spatial#withinBox> (-28 152 -26 154) } ORDER BY ?s` (lat/lon bounds; WKT is lon/lat). Compare the **IDs**, not just counts. A WKT filter, or even a spatial property function with an already bound subject, is not an equivalent index test. Use `GRAPH <…> { … }` for the graph you actually serve. Deletions/moves need checks that obsolete hits disappear as well as that new hits appear; no universal stale count is implied.

### Why: tagged upstream implementation, not a prediction from file timestamps

- [`GeoAssembler.prepareSpatialExtension`](https://github.com/apache/jena/blob/jena-6.3.0/jena-geosparql/src/main/java/org/apache/jena/geosparql/assembler/GeoAssembler.java#L166-L175) is called independently of the `indexEnabled` cache choice. [Its three startup paths](https://github.com/apache/jena/blob/jena-6.3.0/jena-geosparql/src/main/java/org/apache/jena/geosparql/assembler/GeoAssembler.java#L191-L213): no file → compute in memory; missing/empty file → initialize from the dataset; nonempty file → load precomputed index. It does not compare the store's transaction version with the file. `indexSizes`/cache expiry do not schedule this refresh. This is not a claim about every possible custom dataset wrapper.
- [`GenericSpatialPropertyFunction`](https://github.com/apache/jena/blob/jena-6.3.0/jena-geosparql/src/main/java/org/apache/jena/geosparql/spatial/property_functions/GenericSpatialPropertyFunction.java#L87-L176) distinguishes bound-feature lookup from index candidate enumeration for unbound features. Some operators further filter candidates against RDF: a deletion may not manifest as a false positive even when the tree is stale.
- The bundled [`FMod_SpatialIndexer`](https://github.com/apache/jena/blob/jena-6.3.0/jena-fuseki2/jena-fuseki-mod-geosparql/src/main/java/org/apache/jena/fuseki/mod/geosparql/FMod_SpatialIndexer.java#L35-L76) registers **`fuseki:spatial-indexer`**. Automatic creation of `<update-name>-spatial` is **disabled** in this tag. The following is a dataset service operation, not a global `/$/` API, SPARQL function or automatic write hook.
- [`SpatialIndexerService`](https://github.com/apache/jena/blob/jena-6.3.0/jena-fuseki2/jena-fuseki-mod-geosparql/src/main/java/org/apache/jena/fuseki/mod/geosparql/SpatialIndexerService.java#L134-L185) accepts GET `status`/`events` and POST `index`/`status`/`graphs`/`clean`/`cancel` via the `command` parameter. `clean` removes indexes for vanished graphs; it doesn't refresh changed features. `cancel` requests abortion, not confirmed termination. The [index operation](https://github.com/apache/jena/blob/jena-6.3.0/jena-fuseki2/jena-fuseki-mod-geosparql/src/main/java/org/apache/jena/fuseki/mod/geosparql/SpatialIndexerService.java#L500-L544) requires a configured spatial index, updates selected graph trees by default (updatable per-graph type required), or replaces the index with `replaceMode=true`. `graph` is a JSON array of graph IRIs. For full replacement **omit it**: default graph + current named graphs. Passing a subset in replace mode discards the other trees; `graph=[]` is not shorthand for all in replace mode.
- [Per-graph read transactions](https://github.com/apache/jena/blob/jena-6.3.0/jena-geosparql/src/main/java/org/apache/jena/geosparql/spatial/index/v2/SpatialIndexerComputation.java#L98-L120) and [installation of the result](https://github.com/apache/jena/blob/jena-6.3.0/jena-geosparql/src/main/java/org/apache/jena/geosparql/spatial/index/v2/SpatialIndexLib.java#L241-L313): the live index is replaced, then saved **if it has a location**. This is not a single consistent, continuously maintained snapshot across concurrent writes. A failed save can leave memory and disk different. Neither an HTTP acceptance nor a working live query alone proves durability.

## One server, online (simplest for an already authorized deployment)

Use this route if an operator can authorize index tasks on the existing service and readers need to stay on it. A successful full rebuild changes the live index (and saves it if a file is configured), without a server restart. Skip this route if the service must stay query-only.

1. Back up a coherent release and rehearse restoration. Finish any configuration deployment first. On **your existing service resource**, configure a named endpoint. For example, appended to `examples/config.ttl` with its prefixes and base IRI:

   ```turtle
   <#service> fuseki:endpoint [ fuseki:operation fuseki:spatial-indexer ; fuseki:name "reindex" ] .
   ```

   No SPARQL update endpoint is needed just to submit index tasks. Do **not** expose `/ds/reindex` to untrusted writers or query users. Protect GET and POST with administrator authorization (including status, graph listings and task controls), authentication and TLS or private loopback; a site's query policy is not necessarily a safe admin policy. The fixture uses the bundled admin-only policy and checks unauthenticated status is denied. Don't enable the endpoint for all datasets by default.
2. Freeze **all** writes and drain in-flight updates if you need an index current at a known watermark. Serialize operators/jobs per dataset; status is dataset-wide, not a per-request ticket. Existing reads can continue on the old index while the task runs. Allocate RAM for old and new indexes and spare disk for the saved result; a busy single host can still have latency spikes.
3. From the repository root on Linux, with the correct private URL and a curl netrc file owned by you (0400/0600):

   ```bash
   # Example using the hex ADMIN_PASSWORD from the worked deployment, not a new password.
   # Do not enable shell tracing. Replace the hostname in both places for HTTPS.
   (
     set -eu; umask 077; NETRC=$(mktemp); export NETRC; trap 'rm -f "$NETRC"' EXIT
     printf 'machine 127.0.0.1 login admin password %s\n' "${ADMIN_PASSWORD:?}" > "$NETRC"
     scripts/spatial-refresh.sh "http://127.0.0.1:${PORT:?set deployed loopback port}/ds/reindex"
   )
   ```

   The script submits one full replacement, one worker, and polls for a **new** terminal status without `error`. Each HTTP call times out; polling stops after five minutes plus any in-flight call. A timeout/disconnect is **unknown outcome**, not a reason to retry blindly. Inspect authenticated `GET /ds/reindex?command=status`, server logs and disk health. On `error` or ambiguous state keep writes fenced, withhold spatial traffic if correctness matters, and validate or recover from the coherent backup/offline procedure. Do not delete the live file. This API does not write the loader's `maintenance-*.json`; record endpoint, watermark, status and known answers in your deployment log.
4. Run the direct RDF **and** unbound index known-answer probes against the intended graph; include known insertions/removals, data version and negative/out-of-box controls appropriate to the site. For persistent mode rehearse a restart and repeat both checks. Only then reopen writes/traffic. Subsequent writes can require another refresh. In-memory mode has no saved file to verify.

## Offline maintenance without reloading triples

Use this if the admin operation is unavailable, the service must stay query-only, or failure isolation matters. The goal is a **separate, queryable copy** with a rebuilt spatial index and unchanged generation receipt. Stop all clients/writers and the serving process, disable competing restarts/timers, and retain the original for recovery. Budget time for copying, rebuilding, warming up and validation; there is no fixed downtime bound.

Before copying, verify that **all** TDB2, Lucene, spatial files and receipts are in one named volume under `/fuseki`. `CONFIG` must be the matching, self-contained assembler: its writable paths must resolve into the candidate, not a symlink or shared mount. Capture the Shiro policy, credentials, image digest, SRS, mounts and service options too. **If files span volumes, this one-volume command is insufficient**; take a coherent snapshot of all components instead. Never copy open TDB2 files, even from a read-only mount.

```bash
# Bash; stop on error. BLUE is the verified volume from the stopped server's mounts.
# No process may still have this store open, including on other hosts.
set -eu
: "${BLUE:?}" "${IMAGE:?}" "${CONFIG:?}"
[[ $CONFIG == /* && -f $CONFIG ]] || { echo 'Expected absolute assembler filename' >&2; exit 1; }
docker volume inspect "$BLUE" >/dev/null
GREEN=$(docker volume create)     # new/private; never reuse a previous candidate
# Read-only source; isolated one-shot root copy preserves owners/modes, including root-owned config.
docker run --rm --network none --read-only --user 0 --entrypoint cp \
  -v "$BLUE:/source:ro" --mount "type=volume,src=$GREEN,dst=/candidate,volume-nocopy" \
  "$IMAGE" -a /source/. /candidate/
mounts=(-v "$GREEN:/fuseki" -v "$CONFIG:/etc/site/config.ttl:ro" -e ASSEMBLER=/etc/site/config.ttl)
docker run --rm --no-healthcheck "${mounts[@]}" -e SKIP_LOAD=true -e SPATIAL=true \
  -e TEXT=false -e STATS=false -e COMPRESS=false "$IMAGE" build
```

If you restore from a tested, transaction-consistent RDF export instead, include default and named graphs at the chosen data version, rebuild derived indexes and preserve provenance separately. An export alone is not a byte-for-byte deployment backup.

`build` runs the existing `spatial-index` tool into a temporary sibling before replacement. `SKIP_LOAD` avoids input discovery; `TEXT=false` avoids accidental Lucene maintenance. Inspect the **new** `$DATASET/maintenance-UUID.json` (`skip_load`, resolved spatial path, SRS, assembler digest, text/stats/export flags); compare `generation.json` with the source hash, do not rewrite it as fresh load provenance. A receipt is not proof of data freshness. Direct `spatial-index --dataset … --index … [--srs …]` is a lower-level offline tool; use a fresh output, and do not expect a loader receipt. Never run either tool against a live store through a different base to bypass its lock.

- **Success:** Start the candidate against green only, with the same config and policy. Authenticate and verify both RDF and index answers privately before switching traffic.
- **Copy, build, receipt or query failure:** Do **not** promote. Stop or isolate green. A retained standalone container can be restarted with `docker start "$ORIGINAL_CONTAINER"`. This reuses its mounts and environment; look up a Docker-assigned port again with `docker port "$ORIGINAL_CONTAINER" 3030/tcp`. With `--rm`, rerun the original service definition against **blue**, not the failed copy. For a managed service, use the supervisor that stopped it.
- **After recovery:** Check the previous release's credentials, data version and known answers before reopening the route. The fixture confirms that restoring the original also restores its **stale** box result. Keep spatial queries fenced if they must be correct; restarting blue is not a repair.

## Short read interruption: stage blue/green behind a proxy

Only stage two running servers if the read interruption of a stop/start is unacceptable and you can operate two independent stores and a proxy. The goal is a **verified backend at a known data version**, not a guarantee of zero downtime or zero lost writes. The image does not supply routing, write capture or replay; if you can't account for updates, schedule a write freeze instead.

1. Record the input snapshot ID or committed source watermark **W**. For immutable RDF, build green from the completed read-only snapshot while blue serves. For a cold copy, the stop/copy is **real downtime** unless a separate reader remains; blue can resume reads once the copy is complete. An application-consistent online backup/export can avoid that stop if its snapshot semantics and restore have been verified. The [systemd reload recipe](../examples/systemd/README.md) already stages immutable inputs while blue serves, but stops blue before starting the candidate on the same port; it is **not** a warm proxy cutover.
2. Green needs its own base, TDB2, spatial and Lucene indexes, staging/receipts, container identity and private address. Reserve peak disk for both releases, staging and backup; cap loader threads/heap and monitor disk, IO and blue latency. Pin identical image/config/SRS and enforce equivalent Shiro/proxy policy. Keep the private green endpoints unreachable by clients/writers. Build offline **within green** while blue serves; only open green's store in its server after the builder exits.
3. Warm green with representative authenticated spatial queries. Verify the watermark, graph counts/IDs, a known added and removed feature, out-of-box controls, Lucene if used, and index-specific answers. Probe both backends directly so a proxy cache cannot give a false pass. A health ping, receipt or `ASK { ?s ?p ?o }` is not acceptance. The fixture verifies two simultaneously warm backends and selects their addresses directly; proxy configuration/draining is deployment-specific.
4. **Active writers:** either freeze/drain from W through promotion (explicit writer interruption), or durably capture **ordered committed** mutations including deletes/graph replacements, replay idempotently into green, then fence/drain blue, record final watermark **F**, apply the tail, refresh indexes **after** it, and verify green at F. Without proven capture/replay, use the freeze. A stale green at W while blue accepts writes has RPO = all changes since W, not zero. RPO zero at cutover requires equality through F and no acknowledged unaccounted writes. Final catch-up/reindex can dominate the write outage even if reads mostly continue.
5. Atomically route new reads to validated green at the proxy, drain bounded in-flight requests on blue and retain blue fenced. Switch the single writer only after final checks; never allow split-brain. Read interruption is routing/drain dependent; measure it rather than promising zero. Before any green-only writes, roll back by restoring the old route and validating blue. **After** green accepts writes, freeze/drain and reconcile or replay them into blue (and refresh/verify its indexes) before reverting, or explicitly accept the documented data loss. Keep off-host backups and retire only verified unused generations.
