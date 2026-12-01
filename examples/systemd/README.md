# Reload a read-only dataset on a Linux VM

The timer checks after boot and nightly, but builds only when RDF contents or deployment settings change. Fuseki stays up during the build; switching requires a brief restart. An authenticated **true ASK** must pass before promotion. Set the **local query path, read-only probe identity and dataset-specific query** at install time. A failed build/probe is an error, not a successful timer tick.

**Budget first:** allow RAM for the live server + concurrent builder + OS/other services. Allow disk for **current + rollback + candidate + scratch + free reserve**, both TDB2 and indexes. Defaults are 2 GiB per container, 1 GiB host RAM reserve, 2 GiB estimated build space minimum and 2 GiB disk reserve. Increase the estimate for your data (especially compressed inputs); a preflight is not a quota. Keep off-host backups. For a warm proxy cutover see [spatial refresh](../../docs/spatial-refresh.md).

**Existing `gen.*/base` installation? Do not replace its helper or run these units in place.** Legacy roots, old rollback targets and the old admin-only `site.env` are not adopted. See migration below.

<details><summary>Migrate a legacy installation without modifying its releases</summary>

1. Keep the legacy helper, units, exact image, `site.env`, Shiro/assembler and `current` link together. Back up the whole stopped store and any external indexes, or use a verified transaction-consistent backup. Never copy live TDB2 files.
2. On a **separate VM**, install below into fresh directories. Rebuild from authoritative RDF (or a verified complete RDF export), create the query reader and `probe.rq`, set budgets, and verify known queries and graph counts. Do not enable a second controller of the same unit names on the old host.
3. Switch traffic only after validation; keep the old read-only VM available for route rollback. Roll back **legacy** generations only with the saved **legacy** helper/units and credentials. Retire old backups/releases manually when no longer needed. For a single VM, schedule downtime, stop/disable the old timer and service with their original units, archive the old helper and unit files outside the systemd search path, and reload the daemon **before** installing replacements. Use new empty paths; restore the old units/helper/env together if reverting.

</details>

<details><summary>1. Install on a fresh VM and check the first deployment</summary>

Run as root in Bash from `examples/systemd/`. Requires local rootful Docker with memory limits and local volumes, systemd, Python 3.11+, GNU coreutils, OpenSSL, and a free loopback port. Use trusted self-contained assembler/Shiro files; all mutable database, scratch and index paths must be under `/fuseki`. Pin the image by digest in production. The helper resolves the local image ID before each build; it never pulls.

```bash
(
  set -eu; umask 077
  root=/srv/fuseki site=/etc/fuseki-site
  units=(fuseki-reload.service fuseki-serve.service fuseki-reload.timer)
  for path in "$root" "$site" /usr/local/sbin/fuseki-manage; do
    [[ ! -e $path && ! -L $path ]] || { echo "Refusing to replace $path" >&2; exit 1; }
  done
  for unit in "${units[@]}"; do
    path=/etc/systemd/system/$unit
    [[ ! -e $path && ! -L $path && $(systemctl show -p LoadState --value "$unit") == not-found ]] || {
      echo "Refusing to replace unit: $unit" >&2; exit 1;
    }
  done
  image=ghcr.io/kurrawong/fuseki:6.3.0-0
  docker pull "$image"
  install -d -m 700 "$site" "$root" "$root/releases" "$root/inputs"
  install -d -m 755 "$root/inputs/initial" # bind-mounted as /rdf for UID 1000
  install -m 644 ../rdf/* "$root/inputs/initial/"
  ln -s initial "$root/inputs/current"
  install -m 600 ../config.ttl "$site/config.ttl"
  probe=$(openssl rand -hex 24)
  sed "s/@PROBE_PASSWORD@/$probe/" probe-shiro.ini > "$site/shiro.ini"
  echo 'ASK { <https://example.org/park> <http://www.w3.org/2000/01/rdf-schema#label> "Riverside park" }' > "$site/probe.rq"
  printf '%s\n' "IMAGE=$image" "ADMIN_PASSWORD=$(openssl rand -hex 24)" PROBE_USER=probe "PROBE_PASSWORD=$probe" \
    "FUSEKI_RELEASE_ROOT=$root" "FUSEKI_SITE=$site" FUSEKI_PROBE_PATH=/ds/query \
    SERVE_MEMORY_MIB=2048 BUILD_MEMORY_MIB=2048 HOST_HEADROOM_MIB=1024 \
    BUILD_SPACE_MIB=2048 DISK_HEADROOM_MIB=2048 > "$site/site.env"
  install -m 755 manage /usr/local/sbin/fuseki-manage
  install -m 644 "${units[@]}" /etc/systemd/system/
  systemctl daemon-reload
  systemctl start fuseki-reload.service
  systemctl enable fuseki-serve.service
  systemctl enable --now fuseki-reload.timer
)
```

Use matching paths in `config.ttl`, the query-only Shiro rule and `FUSEKI_PROBE_PATH`; use a reader that cannot call admin/update endpoints. The helper contacts only its own Docker-published loopback port, without redirects/proxies. If relocating, set absolute `root`/`site` paths in the recipe. Before installation, change `EnvironmentFile` in **both** units if moving `site.env`. There is no unit start condition: a missing selection fails explicitly. `FUSEKI_CONTAINER` and `FUSEKI_PORT` default to `fuseki-vm` and `3030`. Protect secrets/metadata and the Docker socket; use TLS for external access.

**Check:** `systemctl is-active fuseki-serve`, `readlink -e /srv/fuseki/current` and `systemctl list-timers fuseki-reload.timer`. See `journalctl -u fuseki-reload -u fuseki-serve --since today` on failure.

</details>

<details><summary>2. Publish new RDF or change settings</summary>

Put completed RDF files in a **new immutable direct child** of `inputs/`, readable by UID 1000; no symlinks, devices or FIFOs. Never modify a snapshot during scanning/loading. As the operator, update `probe.rq` for the expected new batch (e.g. query a published version literal). Switch the input after both are ready; serialize publisher/config changes with reloads. Example:

```bash
cd /srv/fuseki/inputs
ln -s batch2 .next && mv -Tf .next current
systemctl start fuseki-reload.service     # or wait for timer
```

Schema v1 SHA-256 fingerprints cover sorted relative filenames, file lengths and contents; helper, assembler, Shiro and probe bytes; resolved image ID; supported build threads, build/serve limits, service identity/port, probe path and credentials. Hashing is streamed, O(input bytes) even when unchanged. It ignores mtimes, snapshot directory name and tag spelling; the selected snapshot is checked again after building. Only a matching **current** generation with a running, correctly identified service and true ASK skips. The probe must say something meaningful about *this* batch. Authentication alone, HTTP 200/redirect and false ASK are not success.

`BUILD_THREADS` defaults to 2. Caps (`*_MEMORY_MIB`) are Docker `--memory` limits, with equal `--memory-swap`; choose at least 256 MiB each and allow native memory/parallel JVMs. Total host RAM must cover the builder, larger of current/requested server caps, and `HOST_HEADROOM_MIB`. Other workloads still compete; use a dedicated VM or reserve for them. Free bytes on the candidate volume must exceed `DISK_HEADROOM_MIB` plus the **largest** of `BUILD_SPACE_MIB`, 8× input bytes and 2× the previous built volume size. The metadata filesystem must also have the reserve free. Build and server Docker logs are rotated (2 × 10 MiB); size journald independently. Size `BUILD_SPACE_MIB` for observed peak candidate **including** staging, decompression, indexes and logs; competing writers and dataset growth can still cause ENOSPC. `TMP_DIR=/fuseki` puts loader staging on that same volume.

</details>

<details><summary>3. Retention, recovery and manual rollback</summary>

`current` and `rollback` link to private metadata in `releases/gen.<id>`. Each release captures its exact image ID, assembler, Shiro, query, limits and credentials (operator-only parent and `plan.json`). Keep old images/credentials usable during the rollback window; a rollback deliberately restores the old policy and password. After credential revocation, rebuild the older RDF with the approved policy instead of restoring revoked access. **Data is in a dedicated local Docker volume**, not in the release directory. Use `docker volume ls --filter "label=org.apache.jena.example.generation=$(basename "$(readlink -e /srv/fuseki/current)")"` to locate it; generation/maintenance receipts stay under the dataset in that volume. Never edit metadata or create completion markers by hand.

Reloads and rollbacks take the same nonblocking lock. Before/after runs, retention keeps current, known rollback, and optionally `KEEP_EXTRA=0..20` additional verified generations (default 0). Failed and interrupted staging is reclaimed; the journal and one bounded `last-failure.json` retain diagnostics, not partial databases. Registry (directory inode/device) and private installation/generation labels identify ownership. No recursive host deletion. Foreign directories, symlinks and legacy generations are not adopted; in-use or mismatched volumes are not forcibly removed. Inspect warnings and resolve a blocked collection before starting another build. Input snapshots are publisher-owned: separately bound their retention **after** builds finish. Local volumes, metadata, images, logs and the input filesystem all need monitoring and backups.

An intent journal protects both sides during cutover. Failure restores and probes the previous selected generation, or leaves no selection after a failed first deploy. A failed recovery leaves the intent and volumes for retry: correct the underlying problem and rerun reload/rollback. After power loss check the journal and Docker first. A standalone service start refuses an abandoned cutover rather than treating an unconfirmed generation as healthy. The enabled timer retries recovery two minutes after boot; you can explicitly start `fuseki-reload.service` sooner. Keep access fenced if the previous service cannot be verified. Never prune globally. To roll back:

```bash
systemctl stop fuseki-reload.timer   # wait for any active reload to finish
previous=$(basename "$(readlink -e /srv/fuseki/rollback)")
systemd-run --wait --collect -p EnvironmentFile=/etc/fuseki-site/site.env \
  /usr/local/sbin/fuseki-manage rollback "$previous"
# Fix inputs/config before resuming the timer or it will redeploy that version.
```

`PROBE_TIMEOUT_SEC=90` bounds each startup/readiness wait (plus in-flight local calls). Manual rollback probes even a previously verified generation. Legacy/foreign directories are never safe candidates for automatic deletion.

Test without installing units: `FUSEKI_TEST_IMAGE=fuseki-ci:local tests/systemd/test-manage.sh` (local Docker, Python, Bash, curl, jq). It uses real volumes/builds/servers and a private `systemctl` stand-in; no host port 3030 required.

</details>
