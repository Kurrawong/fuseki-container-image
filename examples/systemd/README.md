# Reload data every night on a Linux server

This rebuilds a read-only dataset from your files every night at 03:00. The old data stays online while the new version is built. If the new version fails its check, it tries to go back to the old one.

**New to this? Start with [Reload data automatically](../reload/README.md),** which explains the idea with a much shorter script. This version adds more checks for running unattended.

Queries stop briefly during the switch. Any edits made online are lost at the next reload.

## Install

You need a Linux server with systemd, Docker (not rootless), Python 3.11 or newer and OpenSSL. Allow enough disk space for three copies of your data.

The server and each load can use 2 GB of memory each. For more data, or text and spatial indexes, you may need to raise `SERVE_MEMORY_MIB` and `BUILD_MEMORY_MIB` in `/etc/fuseki-site/site.env` after installing.

**To try it with sample data,** run this from this folder:

```sh
sudo ./install.sh
```

**To use your own data,** also give the folder with your files, and a question that's only true if they loaded properly:

```sh
sudo INPUT=/path/to/your/files \
  PROBE_QUERY='ASK { <https://example.org/thing> <https://example.org/property> "a value" }' \
  ./install.sh
```

To use your own [assembler file](../../docs/runtime.md#assembler-files), add `CONFIG=/path/to/config.ttl` and `SERVICE=your-dataset-name`.

**Check it:** `systemctl status fuseki-serve` should say `active`. The server is at <http://localhost:3030>, and the admin password is in `/etc/fuseki-site/site.env`.

## Load new files

Put the complete new set in a new folder, such as `/srv/fuseki/inputs/batch2`. If the check question no longer fits, edit `/etc/fuseki-site/probe.rq`. Then, as root:

```sh
cd /srv/fuseki/inputs
ln -sfn batch2 current
systemctl start fuseki-reload
```

If nothing has changed, it doesn't rebuild.

## If something goes wrong

See what happened:

```sh
journalctl -u fuseki-reload -u fuseki-serve --since today
```

Fix the problem and run `systemctl start fuseki-reload` again. Don't delete anything in `/srv/fuseki`.

**To go back to the previous version,** run this as root. It also brings back the old passwords.

```sh
systemctl stop fuseki-reload.timer
systemd-run --wait --collect -p EnvironmentFile=/etc/fuseki-site/site.env \
  /usr/local/sbin/fuseki-manage rollback "$(basename "$(readlink -e /srv/fuseki/rollback)")"
```

Fix your files, then turn the nightly reload back on with `systemctl start fuseki-reload.timer`.

## Migrate a legacy installation

If you have the old version, with `gen.*/base` folders, **don't install over it**. Set this up on a new server, check it, then switch over. Keep the old server until you're happy.
