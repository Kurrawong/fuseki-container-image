# Settings

Set these when you create the server, with `-e NAME=value` before the image name. To change one later, remove the container with `docker rm -f fuseki` and run the [start command](../README.md#1-start-the-server) again. Your data is safe in its volume.

| Setting | What it does |
| --- | --- |
| `ADMIN_PASSWORD` | The admin password. **It's `admin` if you don't set it.** It can't contain commas. |
| `JAVA_OPTS` | Memory for the server, such as `-Xmx4g`. By default it uses half the available memory, up to 4 GB. |
| `JVM_ARGS` | The same, for [loading files](loader.md). It applies to each file being checked at once. |
| `ASSEMBLER` | Path to your own [settings file](../templates/README.md) inside the container. |
| `FUSEKI_DATASET_INFO=true` | Adds a **provenance** button for the admin, showing which files a dataset was loaded from. |

## Query time limit

Queries stop after 30 seconds. To change that, edit `/fuseki/config.ttl` in the volume and restart the server. If you use your own settings file, set the limit there instead.

If you upgraded from 6.2, this file is ignored until you turn it on:

```sh
docker exec fuseki touch /fuseki/.apply-config-ttl
docker restart fuseki
```

## Let other computers connect

The start command only accepts connections from your own computer. Before you change that, put a web proxy with HTTPS in front of the server, and check your [access rules](../examples/access/README.md).

## Back up

Stop the server, then copy the **whole** volume. Never copy it while the server is running.

```sh
docker stop fuseki
docker run --rm -v fuseki-data:/fuseki:ro -v "$PWD:/backup" --user root \
  --entrypoint tar ghcr.io/kurrawong/fuseki:6.4.0-0 czf /backup/fuseki-backup.tar.gz -C /fuseki .
docker start fuseki
```

## Other commands

The image also includes Jena's command-line tools. For example, this checks a file for mistakes. No output means it's fine:

```sh
docker run --rm -v /path/to/your/files:/rdf:ro \
  ghcr.io/kurrawong/fuseki:6.4.0-0 riot --validate /rdf/my-file.ttl
```

Don't use these tools on a database while the server is running.
