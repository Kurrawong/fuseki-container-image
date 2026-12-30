# Reload data every night on a Linux server

This rebuilds a read-only dataset from your files every night at 03:00. The old data stays online while the new version is built. If the new version fails its check, it tries to go back to the old one.

Queries stop briefly during the switch. Any edits made online are lost at the next reload.

## Install

You need a Linux server with systemd, Docker (not rootless), Python 3.11 or newer and OpenSSL. Allow about 5 GB of memory, and disk space for three copies of your data.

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
