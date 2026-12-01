# Reload a dataset on a Linux VM

Use this example to serve a read-only dataset and rebuild it nightly from a new batch of RDF files. The current server stays online during the build; expect a brief outage when switching databases. Keep all store and index paths inside each generation's `/fuseki`.

For spatial-only refresh and a warm cutover behind a proxy, see [Refresh the spatial index](../../docs/spatial-refresh.md).

<details><summary>1. Install and start on a fresh VM</summary>

Run as root in **Bash** from `examples/systemd/`. You need rootful Docker Engine, systemd, curl, flock, OpenSSL, GNU coreutils and port 3030 free. Reserve space for two databases, their indexes and scratch files. Use fresh site and release directories; the setup creates the admin credential. Pin an image digest for production.

```bash
(
  set -e
  test ! -e /etc/fuseki-site && test ! -e /srv/fuseki || { echo 'Use fresh site and release directories'; exit 1; }
  image=ghcr.io/kurrawong/fuseki:6.3.0-0
  docker pull "$image"
  install -d /etc/fuseki-site /srv/fuseki/{releases,inputs/initial}
  install -m 644 ../{config.ttl,shiro.ini} /etc/fuseki-site/
  install -m 644 ../rdf/* /srv/fuseki/inputs/initial/
  ln -s initial /srv/fuseki/inputs/current
  install -m 600 /dev/null /etc/fuseki-site/site.env
  printf 'IMAGE=%s\nADMIN_PASSWORD=%s\n' "$image" "$(openssl rand -hex 24)" > /etc/fuseki-site/site.env
  install -m 755 manage /usr/local/sbin/fuseki-manage
  install -m 644 *.service *.timer /etc/systemd/system/
  systemctl daemon-reload
  systemctl start fuseki-reload.service
  systemctl enable fuseki-serve.service
  systemctl enable --now fuseki-reload.timer
)
```

Restrict the units, image, site configuration and release directories to trusted operators. The server listens on loopback; use HTTPS for remote access.

</details>

**Check:** `systemctl is-active fuseki-serve` should print `active`; `systemctl list-timers fuseki-reload.timer` shows the next run. If a load fails, inspect `journalctl -u fuseki-reload -u fuseki-serve --since today`. Never mark an incomplete generation ready by hand.

<details><summary>2. Supply a new batch or reload now</summary>

Write all files into a **new** directory (e.g. `/srv/fuseki/inputs/batch2`), readable by UID 1000. Once complete, switch the input link atomically on the same filesystem. Don't change or remove the batch during its build.

```bash
cd /srv/fuseki/inputs
ln -s batch2 .next && mv -Tf .next current
# Otherwise the timer picks it up at its next run:
systemctl start fuseki-reload.service
readlink -f /srv/fuseki/current
```

</details>

<details><summary>Recover after a failed switch or roll back</summary>

A failed build leaves the previous selection alone. If the new service cannot answer an authenticated query, the helper switches back when a previous release exists. After interruption check `current`, the journal and `docker ps -a`. Restart `fuseki-serve` or select a known-good, completed generation. If there is none, fix the inputs and rebuild.

```bash
systemctl stop fuseki-reload.timer
# Stopping the timer does not cancel a running reload. Wait for it to finish.
ls -ld /srv/fuseki/releases/*
# Replace gen.REPLACE with the basename of the completed release to serve.
systemd-run --wait --collect -p EnvironmentFile=/etc/fuseki-site/site.env \
  /usr/local/sbin/fuseki-manage rollback gen.REPLACE
# After repairing inputs/config, test before resuming nightly reloads:
systemctl start fuseki-reload.service && systemctl start fuseki-reload.timer
```

Keep previous releases with matching images; back up off-host. Remove only individual releases confirmed to be unused and unmounted.

</details>

<details><summary>How switching works, custom paths and installation tests</summary>

The [helper](manage) resolves the input link once and serializes reloads and rollbacks with an exclusive lock. Each build gets a new private `/fuseki`; only `base/` belongs to UID 1000. The assembler and root-owned completion flag are siblings. Don't share writable stores or indexes across generations. After a successful build, the helper stops the old server, atomically updates `current`, starts the candidate and checks `/ds/query` with `ADMIN_PASSWORD`. This checks availability, not data quality; add site-specific acceptance checks if needed.

The helper defaults to `/srv/fuseki`, `/etc/fuseki-site`, container `fuseki-vm` and port `3030`. Override those with `FUSEKI_RELEASE_ROOT`, `FUSEKI_SITE`, `FUSEKI_CONTAINER` and `FUSEKI_PORT`. Also update the units' `ConditionPathExists` and `EnvironmentFile` paths if relocating them.

From the repository root, test without installing units: `FUSEKI_TEST_IMAGE=fuseki-ci:local tests/systemd/test-manage.sh`. Use a prebuilt image, rootful Docker, Bash, Python 3, curl and jq as UID 1000 or root. The test uses real builds, servers and authenticated queries but a private `systemctl`, shorter polling delays, temporary directories, a unique container and a loopback port.

</details>
