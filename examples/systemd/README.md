# Reload a read-only dataset on a Linux VM

Use this recipe if you operate **one VM serving periodic, complete RDF snapshots** and want to keep serving the old data while a replacement builds. The [helper](manage) builds in a separate Docker volume, stops the old server, starts the candidate on the same port, then checks an authenticated, dataset-specific `ASK`. A true result verifies the selection; on a failed switch it tries to restore and probe the previous one. A ping or HTTP 200 alone is not enough.

For a one-off load, use [Compose](../README.md) instead. This recipe **does not replay live edits or provide zero-downtime cutover**. Reads are interrupted while the servers switch, and the candidate starts on the serving port before its probe finishes. Measure restart time for your dataset; if clients must not reach an unverified candidate, [stage it on a private backend](../../docs/spatial-refresh-reference.md#short-read-interruption-stage-bluegreen-behind-a-proxy).

**Legacy `gen.*/base` installation? Stop here.** Do not replace its helper or run the new units in place. Use the [migration procedure](#migrate-a-legacy-installation) instead.

## Install on a fresh VM

Run as root in Bash from `examples/systemd/`. Use local rootful Docker with memory limits and local volumes, systemd, Python 3.11+, GNU coreutils, OpenSSL and a free loopback port (default 3030). Budget for **current + rollback + candidate + scratch + free disk reserve**, plus RAM for the server and builder together. Defaults are 2 GiB per container, 1 GiB host RAM reserve, 2 GiB minimum estimated build space and 2 GiB disk reserve. Measure with representative inputs and keep off-host backups; the space estimate is not a quota.

The installation below uses the [park catalogue](../rdf/), [query-only service](../config.ttl) and a [separate probe account](probe-shiro.ini). Set `IMAGE` to a locally available tag or a published digest if not using the example tag. The helper resolves the local image ID before each build; it never pulls. Keep all mutable database, scratch and index paths under `/fuseki`.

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
  image=${IMAGE:-ghcr.io/kurrawong/fuseki:6.3.0-0}
  docker image inspect "$image" >/dev/null 2>&1 || docker pull "$image"
  install -d -m 700 "$site" "$root" "$root/releases" "$root/inputs"
  install -d -m 755 "$root/inputs/initial" # bind-mounted as /rdf for UID 1000
  install -m 644 ../rdf/* "$root/inputs/initial/"
  ln -s initial "$root/inputs/current"
  install -m 600 ../config.ttl "$site/config.ttl"
  probe=$(openssl rand -hex 24); admin=$(openssl rand -hex 24)
  sed "s/@PROBE_PASSWORD@/$probe/" probe-shiro.ini > "$site/shiro.ini"
  echo 'ASK { <https://example.org/park> <http://www.w3.org/2000/01/rdf-schema#label> "Riverside park" }' > "$site/probe.rq"
  printf '%s\n' "IMAGE=$image" "ADMIN_PASSWORD=$admin" PROBE_USER=probe "PROBE_PASSWORD=$probe" \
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

**Check:** `systemctl is-active fuseki-serve` should say `active`, `readlink -e /srv/fuseki/current` should name a generation, and `systemctl list-timers fuseki-reload.timer` should list the next check. The [timer](fuseki-reload.timer) runs two minutes after boot and nightly at 03:00. On failure, inspect `journalctl -u fuseki-reload -u fuseki-serve --since today`.

## Publish the next snapshot

When the source changes, stage a **new, complete directory directly under `inputs/`**, readable by UID 1000. No symlinks, devices or FIFOs inside the snapshot. Don't edit a snapshot during scanning or loading. Set `probe.rq` to a fact specific to this batch (such as a version literal); serialize publication and configuration changes with reloads. For a prepared directory named `batch2`:

```bash
cd /srv/fuseki/inputs && test -d batch2 &&
  ln -s batch2 .next && mv -Tf .next current &&
  systemctl start fuseki-reload.service     # or leave the reload to the timer
```

A changed fingerprint triggers a build. Unchanged input and settings skip the build **only if** the current service has the expected identity and answers its probe correctly. A failed probe is an error, not a healthy timer tick.

<details><summary>Customize the deployment, budgets and retention</summary>

Use a trusted self-contained assembler and Shiro source. Match the query path in both and in `FUSEKI_PROBE_PATH`; use a reader that cannot call admin/update endpoints. The probe targets the identified local container on its Docker-published loopback port, without proxies or redirects. If relocating `site.env`, change `EnvironmentFile` in **both** service units before installation. Use absolute paths for the root/site. `FUSEKI_CONTAINER` defaults to `fuseki-vm`. Protect credentials, metadata and the Docker socket; use TLS for external access.

The fingerprint covers relative input filenames, lengths and contents; helper, assembler, Shiro and probe bytes; local image ID; build threads, build/serve memory limits, service identity/port, probe path and credentials. Hashing reads all input bytes even when unchanged. Mtimes, snapshot directory name and tag spelling do not identify a new batch. The helper checks the input again after building.

`BUILD_THREADS` defaults to 2. Docker `--memory` and `--memory-swap` are set to the same cap (minimum 256 MiB per container). Total host RAM must cover the builder, the larger of current/requested server caps, and `HOST_HEADROOM_MIB`; this is not a measurement of free memory. Free space in the candidate volume must cover `DISK_HEADROOM_MIB` plus the **largest** of `BUILD_SPACE_MIB`, 8× input bytes and 2× the previous built volume size. Metadata needs the reserve free too. `TMP_DIR=/fuseki` puts scratch on the candidate volume. Allow for decompression, staging, indexes and other workloads. Docker logs rotate (two 10 MiB files); size journald independently.

`current` and `rollback` link to metadata in `releases/gen.<id>`. **Data and loader receipts are in a dedicated local Docker volume**, not that directory. From the VM, use `docker volume ls --filter "label=org.apache.jena.example.generation=$(basename "$(readlink -e /srv/fuseki/current)")"` to locate it. Back up volumes, metadata, images, site config and inputs. Don't edit completion markers.

Retention keeps the current and rollback generations plus `KEEP_EXTRA=0..20` additional verified ones (default 0). The helper checks its private registry, directory identity and volume labels before collection; foreign paths, legacy releases and in-use volumes aren't forcibly removed. Inspect collection warnings before building. The publisher, not the helper, must bound retention of input snapshots after builds finish.

</details>

## Recover or roll back only when needed

A **build** failure leaves the selected server alone. For a **switch** failure the intent journal protects both generations during recovery. A failed first deployment leaves no previous selection to restore. If recovery itself fails or power is lost, inspect the journal, `pending.json` and Docker. Leave the intent and volumes intact, correct the cause, then rerun `fuseki-reload.service`; the timer can also retry. A standalone start refuses an abandoned switch. Keep traffic fenced if the previous service cannot be verified. See the journal and, when written, `last-failure.json` for diagnostics, not a retained partial database.

For a bad but previously accepted snapshot, select a **verified** rollback generation. It restores the recorded image, config **and credentials**: don't restore revoked access. If its old policy is no longer appropriate, rebuild the old RDF with the approved policy instead. As root, stop the timer and wait for any active reload to finish; both operations take the same nonblocking lock.

```bash
systemctl stop fuseki-reload.timer
# After the active reload (if any) finishes:
previous=$(readlink -e /srv/fuseki/rollback) &&
  systemd-run --wait --collect -p EnvironmentFile=/etc/fuseki-site/site.env \
    /usr/local/sbin/fuseki-manage rollback "$(basename "$previous")"
```

Rollback probes even a previously verified target. Check the selected generation and a known answer. Fix the inputs/config **before** resuming the timer with `systemctl start fuseki-reload.timer`, or it can redeploy the unwanted snapshot. `PROBE_TIMEOUT_SEC` defaults to 90 per startup/readiness wait, plus in-flight calls.

## Migrate a legacy installation

Only for operators with the old `gen.*/base` layout: the new helper does not adopt its releases or admin-only `site.env`. The goal is a **fresh, independently verified** generation, not an in-place conversion.

1. Keep the legacy helper, units, exact image, `site.env`, Shiro/assembler and `current` link together. Back up the whole stopped store and any external indexes, or use a verified transaction-consistent backup. Never copy live TDB2 files.
2. Prefer a separate VM. Install into fresh directories, rebuild from authoritative RDF (or a verified complete RDF export), provision the query reader and probe, set budgets, and check known queries and graph counts. Don't start two controllers of the same unit names on one host.
3. Switch traffic only after validation; retain the old read-only VM for route rollback. For a single VM, schedule downtime, stop/disable the old timer and service with the original units, archive its helper and units outside the systemd search path, and reload the daemon **before** installing replacements in fresh paths. Roll back legacy releases only with the saved legacy units, helper and credentials.

**For maintainers, not installation:** From the repository root, `FUSEKI_TEST_IMAGE=fuseki-ci:local tests/systemd/test-manage.sh` exercises real builds, volumes, probes and rollback with a private `systemctl` stand-in. It does not install host units or establish your production capacity or cutover time.
