# See which files a dataset was built from

This optional page in the Admin UI shows which files each dataset was loaded from, and when. **Only the admin can see it, it can't change anything, and it's off by default.**

It shows what was recorded when the data was loaded. It can't tell you whether someone has changed the data since.

## Turn it on

Set `FUSEKI_DATASET_INFO=true` and **recreate** the server container, keeping the same volume, settings and password. A restart isn't enough. You **don't** need to load your data again.

How to do that depends on how you started the server:

- **`docker run`:** stop and remove the old container, then run your original command again with `-e FUSEKI_DATASET_INFO=true` added before the image name. Use the **same volume**, or you'll get an empty server.
- **Your own Compose file:** add `FUSEKI_DATASET_INFO: "true"` to the server's `environment`, then run `docker compose up -d`.
- **The [Compose guide](../examples/README.md) in this repository:** run the command below in the terminal you started it from.

```sh
FUSEKI_DATASET_INFO=true docker compose up -d --wait server
```

For example, if you followed the [quick start](../README.md#run-the-server), run this in the same terminal. Removing the container is safe, because your data is in the `fuseki-data` volume:

```sh
docker stop fuseki && docker rm fuseki
docker run -d --name fuseki -p 127.0.0.1:3030:3030 -e FUSEKI_DATASET_INFO=true \
  -e ADMIN_PASSWORD -v fuseki-data:/fuseki "$IMAGE"
```

## Use it

1. Sign in as admin and open the datasets page.
2. Click **provenance**, next to **info**.

**No provenance button?** That dataset has no valid load record, for example because you created it in the Admin UI. You can still open <http://localhost:3030/$/dataset-info> (change the address to match your server). It lists the running datasets and explains when there's no record.

If your server can be reached from other machines, use HTTPS and make sure your admin rules cover this page.

## Turn it off

Remove the setting, or set it to `false`, and recreate the server. The page disappears. The load records stay on disk.

## More detail

<details>
<summary>Docker, Compose and custom webapps</summary>

For plain Docker, add `-e FUSEKI_DATASET_INFO=true` **before the image name** when recreating the server. Stop the old container first. Preserve the image, volume, port, policy, credentials and [configuration mode](runtime.md); inventing a new volume or setting `ASSEMBLER` on a discovery-mode server can show you a different dataset. No input mount or extra service is needed. In your own Compose file, add `FUSEKI_DATASET_INFO: "true"` to the server's `environment` and run `docker compose up -d` for that service. A plain restart does not change a container's environment. Only lowercase `true` and `false` are accepted; unset/empty means off. The switch has no effect on offline commands.

If Fuseki serves under a context prefix, append `/$/dataset-info` to that prefix. A downstream `--ui` or persistent `webapp/` keeps its own entry document: use the direct URL or add a relative `./$/dataset-info` link in that application's deployment. Nothing is installed into the base/webapp on startup. Turning the module off removes its servlet and stock UI link even when reusing the volume; existing loader receipts are neither removed nor published.

</details>

<details>
<summary>Shiro policy, custom deployments and JSON examples</summary>

Use the normal Admin UI credentials. Protect the whole deployment with TLS when not running on a trusted local interface. The page and JSON are two representations of **one exact route**. Both pass through Fuseki's Shiro filter and additionally require a request-bound, authenticated Shiro subject with the `admin` role. A custom `anon` catch-all does **not** make this a dashboard; Basic credentials on an `anon` chain alone do not authenticate a subject. There is no alternate static copy of the metadata.

With a custom Shiro configuration, apply **all of your admin restrictions** to `/$/dataset-info` as well. The module checks the active Shiro INI resolver: the view must match either the **same first URL rule** as `/$/datasets` or an **explicit first-match rule for `/$/dataset-info`**. Falling through to a broader rule when native administration has a separate policy is denied. Nonstandard replacement chain resolvers fail closed. For example, place `/$/dataset-info = authcBasic,roles[admin]` (plus any site-specific filters) **before** a public catch-all. Role names matter: with no `admin` role, the view remains inaccessible even to a user authorized on some native routes. The image does not rewrite the site's filter chains. A publicly accessible custom UI can display a link, not the protected data. The module rejects requests carrying `Origin`, regardless of Fuseki's server-wide CORS settings; normal same-origin GETs and navigation need no Origin header.

```sh
# curl prompts for the password. List live services, then inspect an exact registry key.
curl -fsS -u admin -H 'Accept: application/json' 'http://localhost:3030/$/dataset-info' | jq .
curl -fsS -u admin -H 'Accept: application/json' -G --data-urlencode 'service=/ds' \
  'http://localhost:3030/$/dataset-info' | jq '{service, observed_storage, generation, maintenance}'
```

Only GET is implemented. The detail selector is a registry key, not a filename. There are no write actions, jobs, backup downloads, remote lookups, queries or file browsing. With the switch off an authenticated request gets the native not-found response; anonymous requests may still be challenged by site policy.

</details>

<details>
<summary>Field reference: live services, assembler, generation and maintenance receipts</summary>

| Source | Reported information |
| --- | --- |
| Running Fuseki | The JSON list includes Fuseki version, uptime in seconds, registered service count, names, whether each accepts requests and its instantaneous active request count. The HTML list shows names and acceptance status. Details include registered endpoint names/operations, not a guarantee that a particular user can invoke them. No RDF scan or transaction is opened. |
| Recognized live backing store | Disk TDB2 location **from the service's actual dataset object**, not `databases/<service-name>`. Jena's text wrapper is recognized; the 6.4.0 GeoSPARQL assembler returns its base dataset. Only stores strictly inside `FUSEKI_BASE` are inspected. A nondefault subdirectory works. Memory, out-of-base stores and unrecognized/composite wrappers remain live services without inferred provenance. A directory containing a receipt is not by itself a registered service. |
| Explicit serving config | For services originating from the startup `--config` (including `ASSEMBLER`), the config filename and SHA-256 of the **current file on disk**, if readable. This is not a dump or hash of the in-memory assembler. Directory-discovered, dynamically replaced or otherwise unattributed services do not borrow that config. No scanning/guessing by service or assembler basename. |
| `generation.json` in that store | Recorded run UUID, UTC completion time, build assembler filename/hash, loader mode, threads, Jena RIOT and Python versions, loader source hashes, whether strict RIOT validation and the NUL scan ran (when recorded), input count, source filenames, RDF syntax, decoded sizes and SHA-256. `triples_graph` applies to triples files only (null = default graph); quads preserve their graphs. A build-vs-current config hash comparison is made **only** for the same attributable file path. |
| Recorded settings | Text directory, whether text indexing ran, backup name, statistics and compressed export flags. The raw receipt also records `stats_graph` when statistics were generated. Versioned receipts report the effective spatial index filename and SRS argument, **not** an inferred GeoSPARQL wrapper or measured CRS. A null SRS when an index was built means the tool chose it. Only older unversioned receipts can also carry the original spatial configuration hints. Analyzer mappings, all underlying index files and tool-internal settings are not in the receipt. |
| `maintenance-UUID.json` in that store | Separate completion records with their own timestamps, run IDs, `skip_load` and maintenance settings. Their IDs must agree with the filenames. They never replace the original generation. Directory order is **not chronological** and the bounded sample is not necessarily the latest run. |

</details>

<details>
<summary>What receipts can and cannot prove; redaction and resource limits</summary>

Missing, mismatched, unreadable, oversized or invalid receipts yield an explicit status, **not** a fabricated successful build. Receipts are local, unsigned statements from the [loader schema](loader.md); matching the recorded store location is a consistency check, not proof of authenticity. Copying or relocating a store may make comparison unavailable. Filesystem names are displayed as basenames only. Potentially credential-bearing or unusual paths/IRIs and unsafe service names are redacted; literal credentials should never be put in otherwise ordinary names or graph identifiers. Neither raw assembler text, arbitrary receipt fields, values from Shiro nor environment contents are returned.

**A receipt describes then, not now.** These observations cannot establish that no one subsequently changed the data, updated an index, ran unrecorded maintenance/compaction, or deleted an export. They do not certify backup completeness or recoverability. Use the live SPARQL service and your operational backup/restore checks for those questions.

For a fresh v2 generation the reader takes `input_count`, `total_decoded_bytes` and the embedded `input_preview` from `generation.json`. It returns the preview as redacted `inputs`, with `inputs_truncated` true when the count exceeds the preview length. The preview is a prefix capped at 32 rows and 64 KiB of compact ASCII-escaped JSON row bytes (excluding newlines). The reader checks that `input_manifest` is exactly `generation-inputs.jsonl` but never opens it or verifies its contents. A manifest alone is not a generation receipt. Unversioned and v1 receipts, including maintenance, still use inline `inputs` under the same read limits.

The list samples at most 128 registry entries. Details sample at most 32 endpoints, 32 inputs per receipt, 256 directory entries and eight maintenance files. Truncated collections are marked; an oversized receipt (>256 KiB) is not parsed. Explicit config hashing stops at 1 MiB. File lookups reject symlinks at every component and read only pinned regular files. A detail request may run a short-lived isolated Python reader (no shell or inherited environment): two concurrent readers, three-second process deadline, 192 KiB projected JSON limit. The list never scans stores. An unavailable or busy reader leaves live status usable. Responses are not cached.

</details>

<details>
<summary>Packaging, version compatibility and verification</summary>

All extension sources live in `docker/dataset-info/`. The optional jar is compiled against **the packaged Fuseki binary**, not an independently resolved Jena stack. With the switch off it isn't on the classpath. With it on, `FusekiAutoModule` registers the servlet and only for the stock jar webapp supplies the release's original entry HTML plus a template and script that add a provenance action to qualifying dataset rows. No compiled JavaScript or router bundle is patched. On upgrade, review [the exact 6.4.0 implementation](https://github.com/apache/jena/tree/jena-6.4.0/jena-fuseki2/jena-fuseki-main/src/main/java/org/apache/jena/fuseki): module build order, `FMod_UI` static base selection, `FMod_Shiro` filter order and dataset wrapper/location types are compatibility points. `package.sh` checks the upstream entry marker and the integration test compares the actual served document/assets.

Run the focused checks from the repository root (Docker, host Python 3):

```sh
docker build -t my-fuseki docker/
docker run --rm --entrypoint python3 -v "$PWD:/src:ro" -w /src my-fuseki \
  -B -m unittest discover -v -s tests/dataset-info
FUSEKI_TEST_IMAGE=my-fuseki python3 -B scripts/dataset-info-test.py
```

The integration test uses a private volume and loopback-assigned ports, exercises both stock and custom Shiro/UI selection, a real indexed generation and maintenance run, and an enabled → disabled container replacement. These checks also run in `scripts/verify-image.sh`.

</details>
