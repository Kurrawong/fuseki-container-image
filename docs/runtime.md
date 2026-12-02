# Configure a Fuseki server

With no command, the image starts Fuseki on port 3030. A fresh base opens the Admin UI without creating a dataset. Use the [server quickstart](../README.md#run-the-server) for local sign-in.

**Choose how Fuseki finds its services:**

- **Automatic discovery (no `ASSEMBLER`):** Fuseki discovers services under `configuration/`, including admin-managed datasets. The server keeps the container's working directory (`/` unless you use `docker run -w`), as 6.2 did. On a base this image initialized, a plain start (no extra arguments) also passes `config.ttl` as `--config`, so its server-wide timeout applies, including your edits. Bases created by 6.2 or earlier keep their 6.2 behaviour, which never applied this file; see [server-wide settings](#server-wide-settings-and-the-query-timeout). On a fresh base, `build` with no dataset or assembler override loads `/fuseki/databases/ds` and, **only on success**, registers a query service at `/ds/query` for the next no-command start. Merely starting the server or running maintenance never creates this service.
- **Explicit assembler:** For a custom service name, store, endpoint policy or text/spatial indexes, mount your service assembler and set **the same `ASSEMBLER` for build and serve**. A relative `ASSEMBLER` starts at `FUSEKI_BASE`. Both modes then run from the directory of the file (after resolving symlinks), so a relative store or index path names the same files for build and serve, whatever `docker run -w` says. Relative paths in forwarded server arguments resolve from there too. Absolute paths are still safest if you move the file. `DATASET` alone changes the loader destination, not the server registry. `serve` passes the selected file as `--config`. Put your server-global settings there, and don't duplicate its service names in `configuration/`, which Fuseki still discovers.

The automatic fallback is deliberately narrow: it writes `configuration/ds.ttl` only for the stock or absent global configuration and an unambiguous local destination. It never overwrites definitions, registers custom stores, or re-registers a removed service during `SKIP_LOAD` maintenance. `default_service_conflict` means a configuration tree, mount or existing service state prevents safe registration. Leave it intact and supply your own service assembler.

Only `/$/ping` is public by default. Set a strong `ADMIN_PASSWORD` and use HTTPS for remote access. **Stop the server before loading or indexing its database.**

<details><summary>Select a command or configuration file</summary>

`serve` explicitly starts the server and passes any following arguments to Fuseki. A command that starts with an option (for example `--port=3031`) is treated the same way. `build` (alias `load`) runs the [offline loader](loader.md) and exits. `spatial-index --dataset PATH --index FILE [--srs URI]` rebuilds a spatial index on a stopped TDB2 store.

Any other command runs as given, for example `bash`, `riot --validate FILE` or `tdb2.tdbquery`. Such commands get the image's single-JVM `JAVA_OPTS`/`JVM_ARGS` defaults, but they do **not** take the base lock. Don't use them to write to a store that a server or build is using. For compatibility with 6.2 command lines, a leading `/opt/fuseki/entrypoint.sh` (or `entrypoint.sh`) is ignored rather than re-run: `command: /opt/fuseki/entrypoint.sh` still starts the server. `--entrypoint` overrides bypass all of this.

| Path | Purpose |
|---|---|
| `/fuseki` (`FUSEKI_BASE`) | Writable shared base for configuration, databases and rendered Shiro policy |
| `/opt/fuseki` (`FUSEKI_HOME`) | Release server, application Shiro policy, `entrypoint.sh`, `build.sh`, `loader/` and `spatial-index` |
| `/opt/jena` (`JENA_HOME`) | Release command-line tools, also on `PATH` |
| `/rdf` | Default loader input mount; may be read-only |

Use an absolute `FUSEKI_BASE` writable by UID/GID 1000. Docker copies the image's global `config.ttl` (30-second query timeout) into a fresh named volume. A bind mount hides the image file: discovery-mode startup on a completely empty base, or a successful fresh fallback build there, installs the same settings. Existing settings are never replaced. See [when the file is applied](#server-wide-settings-and-the-query-timeout).

The entrypoint renders `$FUSEKI_HOME/shiro.ini` to `$FUSEKI_BASE/shiro.ini` (0600) and starts Fuseki as PID 1. A derived image can add `$FUSEKI_HOME/configuration/` (service definitions) or `$FUSEKI_HOME/templates/` trees. Each start copies them into the base, replacing files with the same name, as 6.2 did for `configuration/`. If a destination file is read-only (for example, a file you mounted with `:ro`), the entrypoint logs a warning, keeps that file and continues. Fuseki itself still requires a writable `configuration/` directory. Fuseki 6.3 creates admin datasets from its built-in templates, so copied templates don't change how new datasets are created. The compatibility password `admin` is not suitable for production.

The optional [Dataset provenance and status](dataset-info.md) Admin UI extension is disabled by default. Only `FUSEKI_DATASET_INFO=true` adds its module to the **server** classpath; the loader and base volume do not need modification.

</details>

<details><summary>Server-wide settings and the query timeout</summary>

## Server-wide settings and the query timeout

Fuseki reads `config.ttl` only when it is passed as `--config`. The 6.2 image never passed it, so its 30-second `arq:queryTimeout` (or an edited value) **was never applied**. This image keeps that behaviour for existing bases and applies the file only where it can be sure the base is new:

| Base at startup | Plain start (no `ASSEMBLER`, no arguments) |
|---|---|
| Fresh named volume (only Docker's copy of `config.ttl`) or empty bind mount (a `lost+found` directory is ignored) | The entrypoint creates `/fuseki/.apply-config-ttl`. From then on, each plain start passes `--config=/fuseki/config.ttl`, including after you edit it. |
| Created by 6.2 or earlier (`config.ttl` alongside Fuseki's directories) | No `--config`, and no timeout. A startup notice says the file isn't applied. |
| `build` on a fresh base | Creates the same marker, so the next plain start applies the settings. |

**To apply `config.ttl` on an upgraded base**, create the marker (`touch /fuseki/.apply-config-ttl`, as UID 1000) or start with `serve --config=/fuseki/config.ttl`. Check the file first: 6.2 ignored it, so it may hold stale settings or services that duplicate those in `configuration/`. **To stop applying it**, delete the marker. With `ASSEMBLER`, put server-wide settings in that file instead. If you forward any Fuseki arguments, the entrypoint adds nothing; pass `--config` or `--timeout` yourself.

</details>

<details><summary>Change passwords or access rules</summary>

Mount your [Shiro policy](../docker/shiro.ini) read-only at `/opt/fuseki/shiro.ini`. The server replaces `/fuseki/shiro.ini` at startup; don't edit that generated file. Only `${ADMIN_PASSWORD}` is substituted. With that placeholder, passwords must be nonempty, without commas, line breaks or leading/trailing whitespace. Recreate the server with the new environment to rotate its password.

</details>

<details><summary>Coordinate processes that share storage</summary>

## Store ownership

Stop the serving container before running `build` or indexing its active database. The entrypoint takes a non-blocking exclusive `flock` on the base directory for the command's entire lifetime. **Mount the same base volume** in commands that access the same store. This is not a cross-host distributed lock, nor does it coordinate different bases pointing into a common external store. Never bypass the entrypoint to write to a live store. Separate generation directories/volumes may be built independently. TDB2's own locking remains enabled.

</details>

<details><summary>Set CPU, memory or loader concurrency</summary>

## Resource defaults

The entrypoint measures available CPUs (`nproc`, bounded by the cgroup CPU quota rounded up) and memory (lower of host RAM and the container's finite cgroup limit). The conventional Linux cgroup v2 and v1 container mount layouts are supported. Set Docker CPU and memory limits where possible.

* **Server:** maximum heap is half available RAM, capped at 4 GiB. No fixed initial heap. Active processor count is set from the measured CPU budget.
* **Loader:** `THREADS` defaults to at most four workers and no more than available CPUs. On small containers it reduces concurrency until each worker has about 256 MiB of heap budget, or just one worker remains. Build JVMs share the CPU budget (rounded up per worker). Each build JVM defaults to half available memory divided by worker count, capped at 4 GiB; this leaves headroom for simultaneous validation JVMs, native memory and mapped files. For larger sequential stages, tune the heap explicitly rather than raising parallelism alone.
* **Overrides:** `JAVA_OPTS` sets server arguments; it also supplies loader `JVM_ARGS` unless the latter is explicitly set. If `JAVA_OPTS` is unset or empty (the stock image) and `JVM_ARGS` is set, `JVM_ARGS` supplies both. An empty value counts as unset for both variables. `THREADS` accepts 1–256 (decimal, no leading zero). Only `build` reads and validates it; the server and other commands ignore it, so a shared environment file can't stop the server. Options replace (rather than append to) automatic JVM flags. Use space-separated individual flags without shell quoting, expansion, or embedded spaces. E.g. `-e THREADS=2 -e JVM_ARGS='-Xmx768m -XX:ActiveProcessorCount=2'`. Size explicit per-JVM heaps for the number of simultaneous workers. Jena CLI tools, including `tdb2.xloader`, inherit `JVM_ARGS`.
* **Image build argument:** `docker build --build-arg JAVA_OPTS=...` bakes a default `JAVA_OPTS` into a custom image, as in 6.2. The baked value behaves exactly like `-e JAVA_OPTS=...` on every run, so a non-empty value replaces automatic sizing for the server, and for **every** loader JVM unless `JVM_ARGS` is set. A fixed `-Xms`/`-Xmx` there is multiplied by `THREADS` during builds. Set `JVM_ARGS` (and `THREADS`) for `build` runs, or leave the build argument empty. Precedence in such an image:

  | Run with | Server (`JAVA_OPTS`) | Loader and Jena tools (`JVM_ARGS`) |
  | --- | --- | --- |
  | nothing | baked value | baked value |
  | `-e JVM_ARGS=X` | baked value (`X` does **not** reach the server) | `X` |
  | `-e JAVA_OPTS=Y` | `Y` | `Y`, or `JVM_ARGS` if also set |
  | `-e JAVA_OPTS=` (empty) | automatic, or `JVM_ARGS` if set | automatic, or `JVM_ARGS` if set |
* **Coming from 6.2:** 6.2 ran the server with `-Xmx2048m -Xms2048m` unless you set `JAVA_OPTS`. The automatic heap can be smaller (in a container with less than 4 GiB) or larger (up to 4 GiB), and the heap is no longer preallocated. Native memory and TDB2's memory-mapped files come on top of the heap. To keep the old sizing, set `-e JAVA_OPTS='-Xmx2048m -Xms2048m'` and give the container enough memory for it.

</details>

<details><summary>Image contents and spatial indexer provenance</summary>

## Build inputs and spatial tooling

Build context: `docker/`. The Dockerfile uses the **Apache binary distributions**, not an independently patched Jena build. The 6.3.0 Fuseki release jar includes the GeoSPARQL assembler, Lucene text indexer and Shiro module. Downloaded archives are pinned by SHA-256. When upgrading, verify the new archives against Apache release checksums/signatures before replacing the pins and rerun the Shiro, GeoSPARQL and loader regression tests.

`docker/spatial/SpatialIndexer.java` adapts [Kurrawong/spatial-indexer](https://github.com/Kurrawong/spatial-indexer/tree/20295cd3a5c8d0c7dcc098d027a5cc4965e55a2c) under its included MIT license. It is compiled against the very same Fuseki release jar it uses at runtime, with no independent Jena dependency graph. The indexer uses Jena's rebuild API (not load-or-reuse), selects the dataset's predominant SRS or defaults to CRS84, and accepts an explicit SRS. The output's parent directory must exist and be writable. Its jar in `$FUSEKI_HOME/lib` includes the license.

</details>
