# Settings

There are three places to change settings:

| To change | Use |
| --- | --- |
| Password, memory, optional features | [Docker settings](#docker-settings) |
| Dataset names, where data is kept, what each dataset can do, text and location search, query time limit | An [assembler file](#assembler-files) |
| Who can sign in, and what they can do | A [Shiro file](#shiro-files) |

## Docker settings

Set these when you create the server, with `-e NAME=value` before the image name. To change one later, remove the container with `docker rm -f fuseki` and run the [start command](../README.md#1-start-the-server) again. Your data is safe in its volume.

| Setting | What it does |
| --- | --- |
| `ADMIN_PASSWORD` | The admin password. **It's `admin` if you don't set it.** Commas and double quotes don't work until [issue #30](https://github.com/Kurrawong/fuseki-container-image/issues/30) is fixed. |
| `JAVA_OPTS` | Memory for the server, such as `-Xmx4g`. By default it uses half the available memory, up to 4 GB. |
| `JVM_ARGS` | The same, for [loading files](loader.md). It applies to each file being checked at once. |
| `ASSEMBLER` | Path, inside the container, to your own [assembler file](#assembler-files). |
| `FUSEKI_DATASET_INFO=true` | Adds an admin page showing [what was loaded into each dataset](loader.md#see-what-was-loaded), and how. Off by default. |

## Assembler files

An assembler file tells Fuseki which datasets to serve and how to set them up. It's written in Turtle, like RDF data, and usually ends in `.ttl`.

**You may not need one.** When you create a dataset on the web page or [load a folder](loader.md), its setup is saved for you.

**The bundled file.** The image comes with one at `/fuseki/config.ttl`. It doesn't set up any datasets. It's there for settings that apply to the whole server, and the only one it sets is the [query time limit](#query-time-limit).

**Write your own** if you want text or location search, or to choose exactly what a dataset can do. Start from one of these:

- [Dataset templates](../templates/README.md): editable datasets, with or without search. They also show how to run the server with your file.
- [Compose example](../examples/config.ttl): a read-only dataset with search.
- [Access examples](../examples/access/README.md): separate addresses for reading and editing.

When you set `ASSEMBLER`, your file is used **instead of** the bundled one. Datasets you created on the web page still work, but don't use the same name twice.

To learn more, see the Jena guides:

- [Configuring Fuseki](https://jena.apache.org/documentation/fuseki2/fuseki-configuration.html)
- [What a dataset's addresses can do](https://jena.apache.org/documentation/fuseki2/fuseki-config-endpoint.html)
- [Text search](https://jena.apache.org/documentation/query/text-query.html) and [location search](https://jena.apache.org/documentation/geosparql/geosparql-fuseki.html)
- [How assembler files work](https://jena.apache.org/documentation/assembler/assembler-howto.html)

## Query time limit

With the bundled file, queries stop after 30 seconds. To change that, copy the file out of the container:

```sh
docker cp fuseki:/fuseki/config.ttl config.ttl
```

Change `30000` (it's in milliseconds), then copy it back and restart:

```sh
docker cp config.ttl fuseki:/fuseki/config.ttl
docker restart fuseki
```

**If you use your own assembler file,** there's no limit unless you add one. The templates don't have one. To add it, replace the `fuseki:Server` line with:

```turtle
PREFIX ja: <http://jena.hpl.hp.com/2005/11/Assembler#>
[] a fuseki:Server ;
  ja:context [ ja:cxtName "arq:queryTimeout" ; ja:cxtValue "30000" ] .
```

**If you upgraded from 6.2,** the bundled file is ignored until you turn it on:

```sh
docker exec fuseki touch /fuseki/.apply-config-ttl
docker restart fuseki
```

## Shiro files

A Shiro file says who can sign in and which addresses they can use. It's named after [Apache Shiro](https://shiro.apache.org/), the security tool built into Fuseki, and is usually called `shiro.ini`.

**You may not need your own.** If you're the only person using the server, just set `ADMIN_PASSWORD`.

**The bundled file.** The image comes with [one](../docker/shiro.ini) at `/opt/fuseki/shiro.ini`, so your data is protected from the start. It has one user, `admin`, who can do everything. Nobody else can do anything, except use the health check at `/$/ping`. Its password comes from `ADMIN_PASSWORD`.

**Write your own** if you want to add people, let anyone read your data, or let some people read but not edit. Start from one of the [access examples](../examples/access/README.md).

- **Your file replaces the bundled one,** so include an admin user.
- **`ADMIN_PASSWORD` only works if your file uses it.** Write `admin = ${ADMIN_PASSWORD}, admin` under `[users]`, or put a password there directly.
- **You don't have to store plain text passwords.** You can [hash them](../examples/access/README.md#hash-the-passwords) or [use your organisation's accounts](../examples/access/README.md#use-your-organisations-accounts).
- **Don't edit `/fuseki/shiro.ini`.** That's a copy, and it's replaced every time the server starts.

To learn more, see:

- [Combining Shiro with rules in the assembler file](../examples/access/README.md#name-people-in-the-assembler-file), for people, endpoints or named graphs
- [Fuseki security](https://jena.apache.org/documentation/fuseki2/fuseki-security.html)
- [Users, roles and permissions in Shiro](https://shiro.apache.org/configuration.html)
- [Rules for addresses in Shiro](https://shiro.apache.org/web.html)

## Keep it running with systemd

On a Linux server, systemd can look after Fuseki for you. It starts the server when the computer starts, and brings it back if it crashes.

**1. Create the server** with the [start command](../README.md#1-start-the-server), if you haven't already. The service below looks after the container called `fuseki`.

**2. Create a file** called `/etc/systemd/system/fuseki.service`:

```ini
[Unit]
Description=Fuseki server
# Wait for Docker to start first.
Wants=docker.service
After=docker.service
# Never give up. Normally, systemd stops trying after a few quick failures.
StartLimitIntervalSec=0

[Service]
# Start the container and stay attached to it, so systemd notices if it stops.
ExecStart=/usr/bin/docker start --attach fuseki
# Give Fuseki up to a minute to finish what it's doing before stopping it.
ExecStop=/usr/bin/docker stop -t 60 fuseki
TimeoutStopSec=90
# If it stops for any reason, wait 10 seconds and start it again.
Restart=always
RestartSec=10
# Java uses this number to say it was asked to stop. It isn't an error.
SuccessExitStatus=143

[Install]
# Start when the computer starts.
WantedBy=multi-user.target
```

**3. Turn it on:**

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now fuseki
```

From now on, use systemd to stop and start the server. If you use `docker stop`, systemd starts it again after 10 seconds.

| To… | Run |
| --- | --- |
| See if it's running | `systemctl status fuseki` |
| Read its messages | `journalctl -u fuseki` |
| Stop it | `sudo systemctl stop fuseki` |
| Start it | `sudo systemctl start fuseki` |

**To change a setting or upgrade,** stop the service and remove the container with `docker rm fuseki`. Run the start command again with your changes, then start the service.

**It can't tell if the server is running but stuck.** `docker ps` shows `unhealthy` if that happens, and `sudo systemctl restart fuseki` restarts it.

To load new data automatically as well, see [Reload data automatically](../examples/reload/README.md). The two work together.

## Let other computers connect

The start command only accepts connections from your own computer. Before you change that, put a web proxy with HTTPS in front of the server, and check your [Shiro file](#shiro-files).

## Other commands

The image also includes Jena's command-line tools. For example, this checks a file for mistakes. No output means it's fine:

```sh
docker run --rm -v /path/to/your/files:/rdf:ro \
  ghcr.io/kurrawong/fuseki:6.4.0-0 riot --validate /rdf/my-file.ttl
```

Don't use these tools on a database while the server is running.
