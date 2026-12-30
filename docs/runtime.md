# Configure a Fuseki server

You only need this guide to change how the server works. To just run one, the [quick start](../README.md#run-the-server) is enough.

By default the server listens on port 3030. Everything needs the admin password except the health check at `/$/ping`. **If you don't set `ADMIN_PASSWORD`, the password is `admin`**, so always set your own, and use HTTPS if other machines can connect.

## Choose how the server finds your databases

| What you have | What to do | What you'll see |
| --- | --- | --- |
| Nothing yet, or datasets you made in the Admin UI | Start the server with no command, and don't set `ASSEMBLER` | An empty list the first time. After that, the datasets you've created. |
| RDF files, and you just want to query them | Follow [Load RDF files](loader.md) | Your data at `/ds/query`, once the files have loaded successfully. |
| Your own service name, or label or location search | Set the **same `ASSEMBLER` file** for both build and serve, as in the [Compose example](../examples/README.md) | The services in that file. |

An **assembler** is a settings file that says where a database is and how to serve it.

Three things to remember:

- **Stop the server before you load or index its database.**
- Don't define the same service name both in the assembler and under `configuration/`.
- `DATASET` only changes where the loader saves. It doesn't change what the server opens.

<details><summary>How file paths are worked out</summary>

Use full paths and you can skip this section.

- **Without `ASSEMBLER`:** the server starts in the container's working folder, which is `/` unless you set `-w`. Version 6.2 did the same.
- **With `ASSEMBLER`:** a relative filename starts from `FUSEKI_BASE`. Build and serve then both run from the folder that file is really in (after following symlinks). Relative database, index and argument paths start from there.

The server may also read settings from `config.ttl`. See [Server-wide settings](#server-wide-settings-and-the-query-timeout).

**The automatic `/ds` service:** after a successful build, the [loader](../docker/loader/default_service.py) writes `configuration/ds.ttl`. It only does this if you haven't customised the global settings and the database is in a clear local place. It won't overwrite your files, set up custom databases, or bring back a service you removed when you run maintenance. If you see `default_service_conflict`, leave the existing files alone and use your own assembler.

</details>

<details><summary>Commands and important folders</summary>

Put the command after the image name:

| Command | What it does |
| --- | --- |
| *(nothing)* or `serve` | Starts the server. Anything after `serve` is passed to Fuseki. |
| An option, such as `--port=3031` | Also starts the server, with that option. |
| `build` or `load` | Runs the [loader](loader.md), then exits. |
| `spatial-index --dataset PATH --index FILE [--srs URI]` | Rebuilds a location index. The server must be stopped. |
| Anything else, such as `bash` or `riot --validate FILE` | Runs that command. |

**Be careful with "anything else".** Those commands, including `tdb2.tdbquery`, get the image's default Java settings but **don't check whether the database is in use**. Never use them to write to a database that a server or build has open.

If you change the port or path **inside** the container, change the health check too. The [image](../docker/Dockerfile) checks `http://localhost:3030/$/ping`.

Old 6.2 commands that start with `/opt/fuseki/entrypoint.sh` still work. Using `--entrypoint` skips everything described here.

| Folder | What it's for |
|---|---|
| `/fuseki` (`FUSEKI_BASE`) | Your databases and settings. **Keep this in a volume.** |
| `/opt/fuseki` (`FUSEKI_HOME`) | The server program, scripts and original access rules |
| `/opt/jena` (`JENA_HOME`) | Jena's command-line tools, also on `PATH` |
| `/rdf` | Where the loader looks for files. It can be read-only. |

`FUSEKI_BASE` must be a full path that user and group 1000 can write to.

**What happens at startup**

- The first time you use an empty volume or folder without your own assembler, you get a `config.ttl` with a 30-second query limit. If you already have settings, they're left alone.
- The [entrypoint](../docker/entrypoint.sh) writes the access rules to `$FUSEKI_BASE/shiro.ini`, readable only by the owner.
- If you make your own image, files you add to `$FUSEKI_HOME/configuration/` or `$FUSEKI_HOME/templates/` are copied into `/fuseki` **on every start**, replacing files with the same name. If a file there is read-only, you get a warning and it's left alone. The `configuration/` folder itself must be writable.
- Copied templates don't change how the Admin UI creates datasets, because Fuseki 6.3 and later use their own built-in ones.

The [provenance page](dataset-info.md) is off unless you set `FUSEKI_DATASET_INFO=true`. You only need to set that on the server.

</details>

<details><summary>Server-wide settings and the query timeout</summary>

## Server-wide settings and the query timeout

**By default, a query that takes longer than 30 seconds is stopped.** This limit, and other settings for the whole server, are in `/fuseki/config.ttl`. To change them, edit that file and restart the server.

**The file isn't always used:**

| Your situation | Is `config.ttl` used? |
|---|---|
| You started fresh with version 6.3 or later | Yes |
| You upgraded from 6.2 and kept your data | **No**, so there's no 30-second limit from this file. The server prints a notice when it starts. |
| You use your own settings file (`ASSEMBLER`) | No. Put these settings in your own file. |
| You pass options to Fuseki, such as `--port=3031` | No. Add `--config=/fuseki/config.ttl` or `--timeout` yourself. |

Why the difference for upgrades? Version 6.2 included this file but ignored it. Suddenly using it could change how your server behaves.

**To start using it after an upgrade:**

1. Read through the file. It may have out-of-date settings, or repeat datasets that are already set up under `configuration/`.
2. As user 1000, create an empty file called `/fuseki/.apply-config-ttl`. For example, for a running container called `fuseki`: `docker exec fuseki touch /fuseki/.apply-config-ttl`.
3. Restart the server.

To stop using it, delete `.apply-config-ttl` and restart.

</details>

<details><summary>Change passwords or access rules</summary>

**To change the admin password,** recreate the server container with a new `ADMIN_PASSWORD`. Restarting the old container isn't enough. The password can't be empty, contain commas or line breaks, or start or end with a space.

**To let in people who aren't admins,** choose one of the [example policies](../examples/access/README.md). Mount your rules file read-only at `/opt/fuseki/shiro.ini`, using the [original](../docker/shiro.ini) as a guide.

**Don't edit `/fuseki/shiro.ini`.** It's replaced every time the server starts.

In your rules file, `${ADMIN_PASSWORD}` is the only placeholder that gets filled in. The password checks above only run if you use it.

</details>

<details><summary>Stop two programs using the same database</summary>

## Store ownership

**Stop the server before you run `build` or `spatial-index` on its database.**

As a safety net, `serve`, `build` and `spatial-index` each check whether something else is already using your data. If so, they stop straight away with an error. This only works if:

- every command uses the **same** volume or folder for `/fuseki`
- they all run on the same machine
- you use the image's normal entrypoint

It can't protect a database kept outside `/fuseki` that several servers share. TDB2 also has its own check, which stays on.

You can safely build a separate database in its own volume while a server is running.

</details>

<details><summary>Set memory, CPU or number of workers</summary>

## Resource defaults

**Leave these alone to begin with.** The image [works out sensible values](../docker/runtime-options.sh) from the memory and CPUs it can use. Setting Docker's own memory and CPU limits is a good idea, and the image respects them (cgroup v1 and v2).

**What you get by default**

| | Server | Loader |
| --- | --- | --- |
| Java memory (heap) | Half the available memory, up to 4 GiB | Half the available memory shared between workers, up to 4 GiB each |
| CPUs | All available | Shared between workers |
| Workers | – | Up to 4, but no more than the CPUs. Fewer if each would get less than about 256 MiB. |

Memory isn't reserved up front. The rest is left for the database files, which also need memory. If one of the loader's big single steps runs out, give it more heap rather than more workers.

**To set your own values**

| Setting | What it changes |
| --- | --- |
| `JAVA_OPTS` | Java options for the server. Also used by the loader if `JVM_ARGS` isn't set. |
| `JVM_ARGS` | Java options for the loader and Jena tools. Also used by the server if `JAVA_OPTS` isn't set. |
| `THREADS` | Number of loader workers, 1 to 256. Everything except `build` ignores it. |

- Your options **replace** the automatic ones; they aren't added to them.
- An empty value counts as not set.
- Separate options with spaces. Quotes and spaces inside an option don't work.
- **Each worker uses the full heap you set.** Two workers with `-Xmx768m` can use twice that.

For example: `-e THREADS=2 -e JVM_ARGS='-Xmx768m -XX:ActiveProcessorCount=2'`

**If you're coming from 6.2:** it always used 2 GiB (`-Xmx2048m -Xms2048m`). You may now get less (in a container with under 4 GiB) or more. To keep the old size, set `-e JAVA_OPTS='-Xmx2048m -Xms2048m'` and give the container more memory than that.

**If you build your own image** with `--build-arg JAVA_OPTS=...`, that value becomes the default every time, including for **each** loader worker. Leave it empty for automatic sizes, or set `JVM_ARGS` and `THREADS` when you run `build`. In such an image:

| Run with | Server uses | Loader and Jena tools use |
| --- | --- | --- |
| nothing | built-in value | built-in value |
| `-e JVM_ARGS=X` | built-in value (**not** `X`) | `X` |
| `-e JAVA_OPTS=Y` | `Y` | `Y`, or `JVM_ARGS` if also set |
| `-e JAVA_OPTS=` (empty) | automatic, or `JVM_ARGS` if set | automatic, or `JVM_ARGS` if set |

</details>

<details><summary>What's inside the image (for maintainers)</summary>

## Build inputs and spatial tooling

Build context: `docker/`. The Dockerfile uses the **Apache binary distributions**, not an independently patched Jena build. The 6.4.0 Fuseki release jar includes the GeoSPARQL assembler, Lucene text indexer and Shiro module. Downloaded archives are pinned by SHA-256. When upgrading, verify the new archives against Apache release checksums/signatures before replacing the pins and rerun the Shiro, GeoSPARQL and loader regression tests.

`docker/spatial/SpatialIndexer.java` adapts [Kurrawong/spatial-indexer](https://github.com/Kurrawong/spatial-indexer/tree/20295cd3a5c8d0c7dcc098d027a5cc4965e55a2c) under its included MIT license. It is compiled against the very same Fuseki release jar it uses at runtime, with no independent Jena dependency graph. The indexer uses Jena's rebuild API (not load-or-reuse), selects the dataset's predominant SRS or defaults to CRS84, and accepts an explicit SRS. The output's parent directory must exist and be writable. Its jar in `$FUSEKI_HOME/lib` includes the license.

</details>
