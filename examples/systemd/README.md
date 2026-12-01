# Single-VM immutable input snapshots

On a Linux VM with rootful Docker Engine, systemd, curl, flock and GNU coreutils,
run the following as root from `examples/systemd/`. Provide disk capacity for the
old TDB2 store, new store, indexes and temporary load files at the same time.
Preload the unified image; use an immutable digest in production. Only trusted
operators should control the units, image, configs and host generation directories.

```sh
install -d /etc/fuseki-site /srv/fuseki/{releases,inputs} /srv/fuseki/inputs/initial
install -m 644 ../{config.ttl,shiro.ini} /etc/fuseki-site/
install -m 644 ../rdf/* /srv/fuseki/inputs/initial/
ln -s initial /srv/fuseki/inputs/current
install -m 600 /dev/null /etc/fuseki-site/site.env
printf 'IMAGE=ghcr.io/kurrawong/fuseki:6.3.0-0\nADMIN_PASSWORD=%s\n' "$(openssl rand -hex 24)" > /etc/fuseki-site/site.env
install -m 755 manage /usr/local/sbin/fuseki-manage
install -m 644 *.service *.timer /etc/systemd/system/
systemctl daemon-reload
systemctl start fuseki-reload.service
systemctl enable fuseki-serve.service
systemctl enable --now fuseki-reload.timer
```

Input publishers must finish writing **a new directory**, readable by UID 1000,
then publish a symlink with a same-filesystem rename, e.g. `ln -s batch2
/srv/fuseki/inputs/.next && mv -Tf /srv/fuseki/inputs/{.next,current}`. Never
modify or remove a snapshot while its build is running. The helper resolves the
link once. Builds take an exclusive reload/rollback lock and always mount a new
private `/fuseki`; only its `base` directory belongs to UID 1000. The assembler
and root-owned completion flag stay alongside it. Do not configure any dataset
or index outside `/fuseki` or mount shared writable storage into these containers.

The previous query-only server stays up during validation, load and indexing.
A nonzero build never advances `current`. On success the helper stops the old
server, atomically replaces `current`, starts the candidate and checks an
authenticated SPARQL request. Failed readiness switches back to the prior
release if one exists. This probe checks service availability, not dataset quality;
add site-specific acceptance checks if needed. Server downtime is confined to
the switch and any recovery. Don't point writers at a serving release.

```sh
journalctl -u fuseki-reload -u fuseki-serve --since today
readlink -f /srv/fuseki/current
ls -ld /srv/fuseki/releases/*
# Manual rollback: substitute the previous completed generation's basename.
systemctl stop fuseki-reload.timer
systemd-run --wait --collect -p EnvironmentFile=/etc/fuseki-site/site.env \
  /usr/local/sbin/fuseki-manage rollback gen.REPLACE
# After repairing inputs/config, test before resuming the schedule:
systemctl start fuseki-reload.service && systemctl start fuseki-reload.timer
```

Stopping the timer does not cancel an active reload: wait for it to finish.
After a host interruption, inspect `current`, service logs and `docker ps -a`.
An incomplete generation is diagnostic only; never add its `complete` flag.
Restart `fuseki-serve` or roll back to a known good completed generation. With
no prior release, fix the input and rerun reload. Retain previous releases and
matched image versions for rollback; back up off-host. Only remove individual
unused, unmounted releases after verifying container ownership; no global cleanup.

For spatial-only refresh and a warm cutover behind a proxy, see [Refresh the spatial index](../../docs/spatial-refresh.md).

### Testing before installation

From the repository root, run `FUSEKI_TEST_IMAGE=fuseki-ci:local tests/systemd/test-manage.sh` with a prebuilt image, local rootful Docker, Bash, Python 3, curl and jq (as UID 1000 or root). It uses the real helper, Docker builds of **datasets**, server processes and authenticated queries, but substitutes a private `systemctl` and shortens polling delays. It needs no installed units. Temporary release/site roots, a unique container name and a loopback port keep the test separate from the VM recipe.

The helper defaults remain `/srv/fuseki`, `/etc/fuseki-site`, `fuseki-vm`, and port `3030`. For a separate installation, `FUSEKI_RELEASE_ROOT`, `FUSEKI_SITE`, `FUSEKI_CONTAINER`, and `FUSEKI_PORT` override these in the helper only; also update the units' `ConditionPathExists` and `EnvironmentFile` paths when relocating them. Keep `ADMIN_PASSWORD` set: promotion checks an authenticated query before accepting the new service.
