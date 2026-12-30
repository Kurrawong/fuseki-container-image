# Reload data on a schedule on a Linux VM

This setup reloads a **read-only** dataset from files every night on one Linux machine. The old data stays online while the new database is built. If the new one fails its check, the [helper script](manage) tries to put the old one back.

## Is this right for you?

**Use it if** you regularly get a **complete** new set of RDF files and run a single machine.

**Don't use it if:**

- You only need to load data once. Use [Compose](../README.md).
- People edit the data online. **Those edits would be lost** at the next reload.
- You can't have any interruption. Queries stop briefly while the servers swap, so time it with your own data.
- Nobody may ever see unchecked data. The new server uses the public port for a moment before its check finishes. [Test it on a private server first](../../docs/spatial-refresh-reference.md#short-read-interruption-stage-bluegreen-behind-a-proxy) instead.

**Already have an older version of this setup,** with `gen.*/base` folders? Stop here. Don't replace its script or start the new units. Follow [Migrate a legacy installation](#migrate-a-legacy-installation).

## How a reload works

1. The script checks whether the files or settings have changed.
2. If so, it builds a new database in its own Docker volume.
3. It stops the old server and starts the new one on the same port.
4. It signs in and asks a question you chose, the **probe**. The answer must be `true`.
5. If that fails, it tries to go back to the old server and check that too.

## Install on a fresh VM

**You need:**

- Root access, Bash and systemd
- Docker on the same machine (not rootless), with memory limits and local volumes
- Python 3.11 or newer, GNU coreutils and OpenSSL
- A free local port (3030 unless you change it)
- Enough **disk** for three databases at once (current, previous and new), plus working space and some spare
- Enough **memory** for the server and the loader to run together. By default each gets 2 GiB, and 1 GiB is kept for the machine.

By default the script wants at least 2 GiB for building and 2 GiB spare disk. That's an estimate, not a limit, so test with data of a realistic size. Keep backups on another machine.

### 1. Choose what to install

You can skip this and install the [park sample](../rdf/) first to see how everything works. To use your own data, set these in the root terminal you'll install from:

| Setting | What it is | If you leave it out |
| --- | --- | --- |
| `INPUT` | Full path to the folder with your RDF files | The park sample |
| `PROBE_QUERY` | A question that's only `true` when your data has loaded properly | A question about the park. **You must set this if you set `INPUT`.** |
| `CONFIG` | Full path to your [settings file](../README.md#change-the-settings) | The [sample settings](../config.ttl): read-only, with word and location search |
| `SERVICE` | The dataset's name. It must match `fuseki:name` in your settings file. | `ds` |

For example:

```bash
export INPUT=/data/my-rdf
export PROBE_QUERY='ASK { <https://your.data/thing> <https://your.data/property> "a value you know is there" }'
```

If that fact is in a named graph, write `ASK { GRAPH <https://your.graph/name> { … } }`. Avoid something like `ASK { ?s ?p ?o }`: it's true for almost any data, so it wouldn't notice if the wrong files were loaded.

### 2. Install

Run this as root, in the same terminal, from the `examples/systemd/` folder. It also makes a [separate account for the probe](probe-shiro.ini). It stops if any of its files already exist.

```bash
(
  set -eu; umask 077
  input=${INPUT:-../rdf} config=${CONFIG:-../config.ttl} service=${SERVICE:-ds}
  if [[ -n ${INPUT:-} && -z ${PROBE_QUERY:-} ]]; then echo "Set PROBE_QUERY for your own data" >&2; exit 1; fi
  query=${PROBE_QUERY:-'ASK { <https://example.org/park> <http://www.w3.org/2000/01/rdf-schema#label> "Riverside park" }'}
  [[ -d $input && -f $config && $service =~ ^[A-Za-z0-9_-]+$ ]] || { echo "Check INPUT, CONFIG and SERVICE" >&2; exit 1; }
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
  image=${IMAGE:-ghcr.io/kurrawong/fuseki:6.4.0-0}
  docker image inspect "$image" >/dev/null 2>&1 || docker pull "$image"
  install -d -m 700 "$site" "$root" "$root/releases" "$root/inputs"
  install -d -m 755 "$root/inputs/initial" # bind-mounted as /rdf for UID 1000
  cp -R "$input/." "$root/inputs/initial/"
  chmod -R u=rwX,go=rX "$root/inputs/initial"
  ln -s initial "$root/inputs/current"
  install -m 600 "$config" "$site/config.ttl"
  probe=$(openssl rand -hex 24); admin=$(openssl rand -hex 24)
  sed "s/@PROBE_PASSWORD@/$probe/; s#^/ds/query#/$service/query#" probe-shiro.ini > "$site/shiro.ini"
  printf '%s\n' "$query" > "$site/probe.rq"
  printf '%s\n' "IMAGE=$image" "ADMIN_PASSWORD=$admin" PROBE_USER=probe "PROBE_PASSWORD=$probe" \
    "FUSEKI_RELEASE_ROOT=$root" "FUSEKI_SITE=$site" "FUSEKI_PROBE_PATH=/$service/query" \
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

To use another image, set `IMAGE` first. After installation, the script never downloads images, so any new one must already be on the machine. To upgrade later, follow the [6.4.0-0 steps](../../docs/releases/6.4.0-0.md#systemd-snapshot-deployments); restarting the server alone keeps the old image. Keep every database, index and working folder in your settings under `/fuseki`.

### 3. Check that it worked

```bash
systemctl is-active fuseki-serve                 # active
readlink -e /srv/fuseki/current                  # a folder named gen.…
systemctl list-timers fuseki-reload.timer        # when it next runs
```

It runs two minutes after the machine starts, and every night at 03:00. You can change that in the [timer file](fuseki-reload.timer).

**If something went wrong,** look at the logs:

```bash
journalctl -u fuseki-reload -u fuseki-serve --since today
```

## Load new data

1. Put the **complete** new set of files in a new folder under `/srv/fuseki/inputs/`. Give it any name you like, such as `batch2` or a date. User 1000 must be able to read them. Only use ordinary files and folders, not links.
2. Edit `/etc/fuseki-site/probe.rq` so it asks about something that's **only in the new data**, such as a version number. Do this and step 3 together, while no reload is running or about to start.
3. Switch to the new folder and reload. Set `NEW` to its name:

```bash
NEW=batch2
cd /srv/fuseki/inputs && test -d "$NEW" &&
  ln -s "$NEW" .next && mv -Tf .next current &&
  systemctl start fuseki-reload.service     # or leave the reload to the timer
```

Don't change a folder while it's being loaded.

If nothing has changed, the script skips the build, but still checks that the server gives the right answer. If it doesn't, the script reports an error.

<details><summary>Customize the deployment, budgets and retention</summary>

Use a trusted self-contained assembler and Shiro source. Match the query path in both and in `FUSEKI_PROBE_PATH`; use a reader that cannot call admin/update endpoints. The probe targets the identified local container on its Docker-published loopback port, without proxies or redirects. If relocating `site.env`, change `EnvironmentFile` in **both** service units before installation. Use absolute paths for the root/site. `FUSEKI_CONTAINER` defaults to `fuseki-vm`. Protect credentials, metadata and the Docker socket; use TLS for external access.

The fingerprint covers relative input filenames, lengths and contents; helper, assembler, Shiro and probe bytes; local image ID; build threads, build/serve memory limits, service identity/port, probe path and credentials. Hashing reads all input bytes even when unchanged. Mtimes, snapshot directory name and tag spelling do not identify a new batch. The helper checks the input again after building.

`BUILD_THREADS` defaults to 2. Docker `--memory` and `--memory-swap` are set to the same cap (minimum 256 MiB per container). Total host RAM must cover the builder, the larger of current/requested server caps, and `HOST_HEADROOM_MIB`; this is not a measurement of free memory. Free space in the candidate volume must cover `DISK_HEADROOM_MIB` plus the **largest** of `BUILD_SPACE_MIB`, 8× input bytes and 2× the previous built volume size. Metadata needs the reserve free too. `TMP_DIR=/fuseki` puts scratch on the candidate volume. Allow for decompression, staging, indexes and other workloads. Docker logs rotate (two 10 MiB files); size journald independently.

`current` and `rollback` link to metadata in `releases/gen.<id>`. **Data and loader receipts are in a dedicated local Docker volume**, not that directory. From the VM, use `docker volume ls --filter "label=org.apache.jena.example.generation=$(basename "$(readlink -e /srv/fuseki/current)")"` to locate it. Back up volumes, metadata, images, site config and inputs. Don't edit completion markers.

Retention keeps the current and rollback generations plus `KEEP_EXTRA=0..20` additional verified ones (default 0). The helper checks its private registry, directory identity and volume labels before collection; foreign paths, legacy releases and in-use volumes aren't forcibly removed. Inspect collection warnings before building. The publisher, not the helper, must bound retention of input snapshots after builds finish.

</details>

## If something goes wrong

**The build failed.** Nothing has changed: the old server is still running. Fix the files and reload.

**The swap failed.** The script tries to go back to the old server. (If this was your first load, there's nothing to go back to.)

**Going back failed too, or the power went out.** Don't delete anything.

1. Look at the logs, `last-failure.json` if there is one, `pending.json`, and Docker.
2. Fix the cause.
3. Run `systemctl start fuseki-reload.service` again. The timer may also retry by itself.

The server won't start by itself in the middle of an unfinished swap. If you can't confirm the old server is right, keep people away from it until you can.

### Go back to the previous data

Use this if the new data loaded fine but turns out to be wrong.

**This also brings back the old passwords and access rules.** If you've since removed someone's access, they'd get it back. In that case, reload the old files with your current rules instead.

Run as root. Stop the timer, wait for any reload to finish, then roll back:

```bash
systemctl stop fuseki-reload.timer
# After the active reload (if any) finishes:
previous=$(readlink -e /srv/fuseki/rollback) &&
  systemd-run --wait --collect -p EnvironmentFile=/etc/fuseki-site/site.env \
    /usr/local/sbin/fuseki-manage rollback "$(basename "$previous")"
```

The script checks the old version before accepting it. Check an answer yourself too.

**Fix the files or settings before you turn the timer back on**, or it may load the bad data again:

```bash
systemctl start fuseki-reload.timer
```

If your server is slow to start, raise `PROBE_TIMEOUT_SEC`. The default is 90 seconds for each wait.

## Migrate a legacy installation

This is only for the old setup with `gen.*/base` folders. The new script can't use the old databases or the old `site.env`, so you'll build a fresh copy and move over to it.

1. **Save everything from the old setup together:** the script, units, exact image, `site.env`, Shiro and assembler files, and the `current` link. Stop the server and back up the whole database and any indexes stored elsewhere (or use a backup method you've proved is consistent). Never copy a database while it's in use.
2. **Install the new setup, on a different VM if you can.** Use new folders and build from your original RDF files, or a complete export you've checked. Create the query and probe accounts, set the memory and disk limits, and check known queries and graph sizes. Don't run both setups on one machine: their units have the same names.
3. **Switch people over only after you've checked it.** Keep the old VM, read-only, so you can switch back.

**If you only have one VM,** plan for downtime. Use the old units to stop and disable the old timer and service. Move the old script and units somewhere systemd doesn't look, and run `systemctl daemon-reload`. Only **then** install the new setup, in new folders. To go back to an old database, use the saved old units, script and passwords.

<details><summary>For maintainers: test the script</summary>

From the top folder of the repository, run `FUSEKI_TEST_IMAGE=fuseki-ci:local tests/systemd/test-manage.sh`. It tests real builds, volumes, probes and rollback, but uses a stand-in for `systemctl`. It doesn't install units, and doesn't tell you how your own machine will perform.

</details>
