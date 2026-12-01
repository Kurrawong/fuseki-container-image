# Configure a Fuseki server

Use the [server quickstart](../README.md#run-the-server) for a persistent volume and a local sign-in. For a host directory instead, mount it at `/fuseki` and make it writable by UID/GID `1000:1000`. Leave `ASSEMBLER` unset for automatic configuration discovery.

Only `/$/ping` is public by default. Set a strong `ADMIN_PASSWORD` and use HTTPS for remote access. **Stop the server before loading or indexing its database.**

<details><summary>Select a command or configuration file</summary>

No command starts Fuseki on port 3030; `serve` does the same and passes any following arguments to Fuseki. `build` (alias `load`) runs the [offline loader](loader.md) and exits. `spatial-index --dataset PATH --index FILE [--srs URI]` rebuilds a spatial index on a stopped TDB2 store.

| Path | Purpose |
|---|---|
| `/fuseki` (`FUSEKI_BASE`) | Writable shared base for configuration, databases and rendered Shiro policy |
| `/opt/fuseki` (`FUSEKI_HOME`) | Release server, application Shiro policy, `entrypoint.sh`, `build.sh`, `loader/` and `spatial-index` |
| `/opt/jena` (`JENA_HOME`) | Release command-line tools, also on `PATH` |
| `/rdf` | Default loader input mount; may be read-only |

The runtime user is 1000:1000. Use an absolute `FUSEKI_BASE` and ensure this user can write it. To preserve automatic configuration discovery, **leave `ASSEMBLER` unset** when starting a normal server. It renders `$FUSEKI_HOME/shiro.ini` to `$FUSEKI_BASE/shiro.ini` mode 0600, copies the optional application `configuration/` tree and starts Fuseki as PID 1. Keep using the `ADMIN_PASSWORD` override for the bundled Shiro policy (the compatibility default `admin` is not suitable for production).

An explicit `ASSEMBLER` selects `serve --config` or the loader assembler; a relative `ASSEMBLER` is resolved against `FUSEKI_BASE`. Both commands then run from the selected assembler's directory, so relative filesystem settings have a consistent working directory. Without `ASSEMBLER` both run from `FUSEKI_BASE`; `build` looks for `config.ttl` there. Use absolute paths for external mounts. The bundled config contains server-wide settings, not a dataset definition.

The optional [Dataset provenance and status](dataset-info.md) Admin UI extension is disabled by default. Only `FUSEKI_DATASET_INFO=true` adds its module to the **server** classpath; the loader and base volume do not need modification.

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
* **Overrides:** `JAVA_OPTS` sets server arguments; it also supplies loader `JVM_ARGS` unless the latter is explicitly set. If only `JVM_ARGS` is set it supplies both. `THREADS` accepts a positive decimal integer. Options replace (rather than append to) automatic JVM flags. Use space-separated individual flags without shell quoting, expansion, or embedded spaces. E.g. `-e THREADS=2 -e JVM_ARGS='-Xmx768m -XX:ActiveProcessorCount=2'`. Size explicit per-JVM heaps for the number of simultaneous workers. Jena CLI tools, including `tdb2.xloader`, inherit `JVM_ARGS`.

</details>

<details><summary>Image contents and spatial indexer provenance</summary>

## Build inputs and spatial tooling

Build context: `docker/`. The Dockerfile uses the **Apache binary distributions**, not an independently patched Jena build. The 6.3.0 Fuseki release jar includes the GeoSPARQL assembler, Lucene text indexer and Shiro module. Downloaded archives are pinned by SHA-256. When upgrading, verify the new archives against Apache release checksums/signatures before replacing the pins and rerun the Shiro, GeoSPARQL and loader regression tests.

`docker/spatial/SpatialIndexer.java` adapts [Kurrawong/spatial-indexer](https://github.com/Kurrawong/spatial-indexer/tree/20295cd3a5c8d0c7dcc098d027a5cc4965e55a2c) under its included MIT license. It is compiled against the very same Fuseki release jar it uses at runtime, with no independent Jena dependency graph. The indexer uses Jena's rebuild API (not load-or-reuse), selects the dataset's predominant SRS or defaults to CRS84, and accepts an explicit SRS. The output's parent directory must exist and be writable. Its jar in `$FUSEKI_HOME/lib` includes the license.

</details>
