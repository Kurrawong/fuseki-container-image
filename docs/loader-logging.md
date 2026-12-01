# Recording a build

`build` and `load` write **JSON Lines to stdout** and **diagnostics to stderr**. Run attached, without `-t`. Capture on the host so the files survive `--rm`. For example, with `IMAGE` set and `base/config.ttl` and `input/` prepared:

```sh
umask 077
logs=$(mktemp -d ./build-log.XXXXXXXX) || exit 1
rc=0
docker run --rm -v "$PWD/base:/fuseki" -v "$PWD/input:/rdf:ro" \
  -e ASSEMBLER=config.ttl "$IMAGE" build >"$logs/events.jsonl" 2>"$logs/diagnostics.log" || rc=$?
printf '%s\n' "$rc" >"$logs/exit-code" || exit 1
printf 'Build status %s; logs: %s\n' "$rc" "$logs" >&2
exit "$rc"
```

**Success:** exit 0 and a final `run_finished` with `outcome:"success"`. Its `run_id` matches the generation or maintenance receipt. **Failure:** inspect the final `stage` and `reason`; do not promote the build. If the terminal event is missing, check the job supervisor—never infer success from an older receipt. Use `tail -F path/to/events.jsonl` for live progress.

<details><summary>Event schema, stages, and examples</summary>

Each UTF-8 line is one object. Version 1 fields common to all events: `v` (integer `1`), `ts` (UTC ISO 8601 with milliseconds), `run_id` (fresh UUID), `seq` (strictly increasing integer from 1), `level` (`info` or `error`), `event` (name). `stage` is present on stage-scoped events. `elapsed_ms` uses a monotonic clock, independent of wall-clock adjustments. Treat fields as named, not positional; tolerate additional fields and event names. Do not parse stderr as an API.

| Event | Meaning / additional fields |
|---|---|
| `run_started` | First event, before options, assembler resolution or the nonblocking store lock. |
| `stage_started`, `stage_finished` | Begin/end of a stage. Finish includes elapsed time and available aggregate counters. |
| `plan` | Effective `maintenance`, `loader`, `workers`, `spatial`, `text`, `stats`, `export`, `graph_targeted`;  not a promise of completion. |
| `stage_progress` | Heartbeat for the current stage, elapsed time and available counters. Not necessarily measurable forward progress. |
| `stage_skipped` | `reason:"skip_load"` for discovery/preflight/load during maintenance; `"disabled"` for unselected optional steps (whether default or explicit). No synthetic skips after a failure. |
| `index_backup_created`, `receipt_written` | Managed text backup made; receipt atomically installed (`kind:"generation"` or `"maintenance"`). No paths. |
| `stage_failed`, `run_finished` | Handled failure: `level:"error"`, stable `stage`/`reason`, and optional `input_id`, `child_exit` or `child_signal`. Terminal event includes `outcome`, `exit_code`, total elapsed time; failure is generally exit 1 regardless of child code. Success has no failure fields. |

Stage order: `options`, `lock`, `configure`, `discover`, `preflight`, `load`, `spatial`, `text`, `stats`, `export`, `cleanup`, `receipt`. Discovery counts selected regular files (`files_total`) and unselected file entries (`files_ignored`). Parallel preflight counts completed files and bytes scanned **after decompression**. A `files_done` increment during load means a loader invocation finished: batches for tdbloader, all files at once for xloader. No per-triple events or invented percentages during indexing. Export reports final compressed size. A receipt is success provenance, not an error log. Full input paths/hashes stay in the protected generation manifest and receipt preview, not in stdout; `input_id` is the 1-based ordinal of a supported file sorted by path for **this run only**. On failure there may be no receipt to look up that ordinal.

Illustrative nonconsecutive lines (shortened IDs):

```jsonl
{"v":1,"ts":"2026-05-01T12:00:00.001+00:00","run_id":"…","seq":1,"level":"info","event":"run_started"}
{"v":1,"ts":"2026-05-01T12:00:15.002+00:00","run_id":"…","seq":12,"level":"info","event":"stage_progress","stage":"preflight","elapsed_ms":13110,"files_done":7,"files_total":12,"workers":2,"decoded_bytes":56432397}
{"v":1,"ts":"2026-05-01T12:00:16.100+00:00","run_id":"…","seq":14,"level":"error","event":"run_finished","stage":"preflight","outcome":"failure","exit_code":1,"elapsed_ms":16099,"reason":"riot_failed","input_id":9,"child_exit":1}
```

Use the **stage and reason together**. Common configuration rejections now have distinct codes. The JSONL envelope remains v1; tolerate new reason codes. `configuration_failed`, `invalid_options` and `stage_failed` remain fallbacks.

* Options: `invalid_boolean` (includes the safe `option` name, never its value), `invalid_graph`, `invalid_loader_mode`, `validation_required`, `invalid_diagnostics_mode`, `invalid_progress_interval`, `unexpected_arguments`.
* Assembler: `assembler_unreadable`, `assembler_query_failed`, `assembler_ambiguous`, `assembler_incomplete`, `assembler_unsupported`, `assembler_cycle`, `assembler_path_invalid`, `assembler_srs_invalid`, `assembler_changed`.
* Store/lock: `base_busy`, `base_unavailable`, `store_missing`, `store_not_empty`, `xloader_store_exists`, `unsafe_xloader_path`.
* Indexes: `text_not_configured`, `text_dataset_mismatch`, `text_index_colocated`, `unsafe_text_index_path`, `text_index_unmanaged`, `text_index_exists`, `text_backup_exists`, `missing_text_segments`, `spatial_dataset_mismatch`, `unsafe_spatial_index_path`, `spatial_index_exists`.
* Inputs/output: `discovery_failed`, `no_supported_inputs`, `nul_byte`, `input_unreadable`, `riot_failed`, `unexpected_riot_output`, `validation_failed`, `receipt_failed`. `riot_failed` means the tool exited unsuccessfully, not necessarily that RDF was malformed. `unexpected_riot_output` means its successful NT serialization was not safe to rewrite. Parallel failures report one cause, not an exhaustive inventory.

**Receipt compatibility:** `receipt_version` is independent of the stdout event version. Fresh `generation.json` uses version 2: `input_count`, `total_decoded_bytes`, `input_preview` and fixed `input_manifest: "generation-inputs.jsonl"` replace inline `inputs`. The preview stops before exceeding 32 rows or 64 KiB of compact ASCII-escaped JSON row bytes (no newlines). The full manifest has one record per sorted input, with its decoded size and SHA-256. It is installed before the completion marker; a manifest left by an interrupted build is not a success signal. Handled marker or registration failures roll back newly installed provenance. Maintenance stays at version 1 and never replaces either generation file. Dataset-info also accepts earlier v1 generations with inline `inputs`. `spatial_index` and `srs_uri` are effective build arguments (null when not built; null SRS lets the tool choose). There is no inferred wrapper flag. `configured_text_directory` records the assembler path; `text_enabled` records whether text indexing ran. Maintenance has `skip_load:true`, `inputs:[]`, `loader:null`, and `graph:null`. The dataset-info reader still understands unversioned receipts, including maintenance receipts with a loader name and historical assembler hints `geo`, `index`, `srs`, `text`. It does not rewrite them or conflate those hints with effective settings.

</details>

<details><summary>Detail settings, redaction, size and metrics</summary>

* `BUILD_DIAGNOSTICS=summary` (default): discard raw tool chatter; write a short sanitized failure summary with the run ID to stderr. `quiet`: suppress that summary too. `raw`: explicitly opt into **unbounded, unredacted** child console output and exception details on stderr, useful for local diagnosis; restrict access and retention. Tools may print fragments of RDF, paths, credentials in JVM flags, or control characters. Parallel stderr can interleave. RDF normalization, statistics and export payloads are directed to their files, not the console, in all modes. Do not use shell tracing around secrets.
* Structured records are flushed individually under one writer lock, even when stdout is redirected. Only fixed names, controlled enums, a UUID, times, booleans and numeric counters are emitted; no exception strings, arbitrary command lines, graph IRIs, paths, environment or RDF. V1 records fit within 4 KiB; raw diagnostics and on-disk manifests do not have that bound.
* `BUILD_PROGRESS_SECONDS` (integer 5–300, default 15) controls the run-wide heartbeat tick. Extract durations from `stage_finished` or `stage_failed`; compute throughput from changes in `decoded_bytes` over elapsed time. Use `stage`, `reason`, `outcome` for bounded metric labels, **not** `run_id`, `seq` or `input_id`. No metrics endpoint or collector is required. Slow readers can backpressure the job; keep the capture sink writable.

</details>

<details><summary>systemd, Docker logging drivers and delivery limits</summary>

The supplied `fuseki-reload.service` starts Docker attached. With normal journal routing use `journalctl -u fuseki-reload.service -f -o cat` to follow, and `journalctl -u fuseki-reload.service --since today` for retained records. That unit also logs activation and service checks, so the journal is **not pure build JSONL**. `systemctl show fuseki-reload.service -p Result -p ExecMainStatus` reports the whole reload/activation job, not just the loader. To filter already-recorded application events across a unit: `journalctl -u fuseki-reload.service -o cat | jq -Rc 'fromjson? | objects | select(.v == 1 and has("run_id"))'` (a viewing filter, **not** a job exit-status check).

Configure and verify journal persistence, quotas and forwarding. A Docker `journald` or remote driver can record output externally too; configure retention/delivery and verify it in your deployment. A driver's envelope is separate from the application event. Don't rely on `docker logs` after `--rm`. Do not combine streams or pipe a build directly to `tee`/`jq` and then treat the last process's status as the build result. No server password is needed for offline loading.

Logging starts when the loader Python process runs. Docker startup failures, a broken output pipe, SIGKILL/OOM, host loss or a full logging disk can leave partial or missing logs, including a missing terminal event. Use Docker's attached status and your supervisor's job state, plus receipt/run-ID matching before promotion. If the supervisor must distinguish OOM from other kills, persist container/runtime events outside the ephemeral container. Neither JSONL nor `--rm` guarantees durable or exactly-once transport.

</details>
