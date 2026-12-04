#!/usr/bin/env bash
# Local rootful Docker. No host systemd calls, tag changes or registry operations.
set -euo pipefail
umask 022
: "${FUSEKI_TEST_IMAGE:?select a prebuilt local image}"
repo=$(cd "$(dirname "$0")/../.." && pwd)
python3 -B "$repo/tests/systemd/test-recovery.py"
export manage=$repo/examples/systemd/manage
root=$(mktemp -d); site=$root/site; alt=''; seed=''; holder=''; realdocker=$(command -v docker)
export FUSEKI_RELEASE_ROOT=$root FUSEKI_SITE=$site FUSEKI_CONTAINER="fuseki-qa-${root##*.}" REAL_DOCKER=$realdocker
export FUSEKI_PORT=$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])')
export ADMIN_PASSWORD=test-admin PROBE_USER=probe PROBE_PASSWORD=test-reader FUSEKI_PROBE_PATH=/catalog/query
export BUILD_MEMORY_MIB=768 SERVE_MEMORY_MIB=512 HOST_HEADROOM_MIB=256 BUILD_SPACE_MIB=16 DISK_HEADROOM_MIB=16 PROBE_TIMEOUT_SEC=${TEST_PROBE_TIMEOUT_SEC:-30}
export IMAGE="reindex-test-${root##*.}"  # a private simulated mutable image reference, never tagged
cleanup() {
  rc=$?
  if ((rc)); then tail -20 "$root"/*.log >&2 || true; fi
  "$realdocker" rm -f "$FUSEKI_CONTAINER" >/dev/null 2>&1 || true
  [[ -z $holder ]] || "$realdocker" rm "$holder" >/dev/null
  if [[ -f $root/.managed-v1/owner ]]; then
    while read -r v; do [[ -z $v ]] || "$realdocker" volume rm "$v" >/dev/null; done < <("$realdocker" volume ls -q --filter "label=org.apache.jena.example.release-root=$(<"$root/.managed-v1/owner")")
  fi
  [[ -z $seed ]] || "$realdocker" rm "$seed" >/dev/null
  [[ -z $alt ]] || "$realdocker" image rm --no-prune "$alt" >/dev/null
  rm -rf "$root"
}
if docker inspect "$FUSEKI_CONTAINER" >/dev/null 2>&1; then echo 'name collision' >&2; exit 1; fi
trap cleanup EXIT
mkdir -p "$root"/{bin,site,releases,inputs/{batch,bad},foreign}
# Built data lives in private volumes; image UID needs read/traverse on input bind itself only.
chmod 755 "$root/inputs/"{batch,bad}
cp "$repo"/examples/rdf/* "$root/inputs/batch/"
printf '<broken> [\n' > "$root/inputs/bad/bad.ttl"
ln -s batch "$root/inputs/current"
sed 's/fuseki:name "ds"/fuseki:name "catalog"/' "$repo/examples/config.ttl" > "$site/config.ttl"
sed -e 's|@PROBE_PASSWORD@|test-reader|' -e 's|/ds/query|/catalog/query|' "$repo/examples/systemd/probe-shiro.ini" > "$site/shiro.ini"
ask() { printf 'ASK { <https://example.org/batch> <https://example.org/id> "%s" }\n' "$1"; }
write_batch() { printf '<https://example.org/batch> <https://example.org/id> "%s" .\n' "$1" > "$root/inputs/batch/id.ttl"; }
write_batch one; ask one > "$site/probe.rq"
"$realdocker" image inspect --format '{{.Id}}' "$FUSEKI_TEST_IMAGE" > "$root/image"
cat > "$root/bin/docker" <<'MOCK'
#!/usr/bin/env bash
set -eu
if [[ $1 == image && $2 == inspect && ${!#} == "$IMAGE" ]]; then
  exec "$REAL_DOCKER" image inspect --format '{{.Id}}' "$(<"$FUSEKI_RELEASE_ROOT/image")"
fi
if [[ $1 == run && ${!#} == build && -e $FUSEKI_RELEASE_ROOT/interrupt-build ]]; then
  rm "$FUSEKI_RELEASE_ROOT/interrupt-build"; kill -KILL "$PPID"; exit 1
fi
exec "$REAL_DOCKER" "$@"
MOCK
cat > "$root/bin/systemctl" <<'MOCK'
#!/usr/bin/env bash
set -eu
[[ $2 == fuseki-serve.service ]]
if [[ $1 == show ]]; then
  if [[ -f $FUSEKI_RELEASE_ROOT/foreign-unit ]] || docker inspect "$FUSEKI_CONTAINER" >/dev/null 2>&1; then echo active; else echo inactive; fi
  exit 0
fi
echo "$1" >> "$FUSEKI_RELEASE_ROOT/events"
case $1 in
 start)
   if [[ -f $FUSEKI_RELEASE_ROOT/crash ]]; then rm "$FUSEKI_RELEASE_ROOT/crash"; kill -KILL "$PPID"; exit 1; fi
   "$manage" check
   if ! docker inspect "$FUSEKI_CONTAINER" >/dev/null 2>&1; then "$manage" serve </dev/null >>"$FUSEKI_RELEASE_ROOT/server.log" 2>&1 & fi ;;
 stop) if docker inspect "$FUSEKI_CONTAINER" >/dev/null 2>&1; then "$manage" stop; fi ;;
 *) exit 2;;
esac
MOCK
chmod +x "$root/bin/"*; export PATH="$root/bin:$PATH"
reject() { if "$@"; then echo "unexpected success" >&2; exit 1; fi; }
reload() { "$manage" reload >> "$root/reload.log" 2>&1; }
current() { basename "$(readlink -e "$root/current")"; }
rollback() { basename "$(readlink -e "$root/rollback")"; }
query() { curl -qfsS --noproxy '*' -u probe:test-reader -G "http://127.0.0.1:$FUSEKI_PORT/catalog/query" --data-urlencode "query=$(ask "$1")" -H 'Accept: application/sparql-results+json' | jq -e '.boolean == true' >/dev/null; }
container() { docker inspect -f '{{.Id}}' "$FUSEKI_CONTAINER"; }
builder() { docker ps --filter 'name=fuseki-build-gen.' --filter "label=org.apache.jena.example.release-root=$(<"$root/.managed-v1/owner")" --format '{{.ID}}'; }
vols() { docker volume ls -q --filter "label=org.apache.jena.example.release-root=$(<"$root/.managed-v1/owner")" | wc -l; }
reject "$manage" check > "$root/check.log" 2>&1; grep -q 'no selected generation' "$root/check.log"
reject env DISK_HEADROOM_MIB=99999999 "$manage" reload > "$root/disk.log" 2>&1
grep -q 'disk headroom' "$root/disk.log"; [[ ! -e $root/current && $(vols) == 0 ]]
ln -s "$root/foreign" "$root/releases/gen.foreign"; touch "$root/foreign/untouched"
mkdir -p "$root/releases/gen.Old00001/base"; touch "$root/releases/gen.Old00001/complete"
touch "$root/foreign-unit"; reject reload; rm "$root/foreign-unit"
grep -q 'refusing to switch a foreign service' "$root/reload.log"; [[ ! -e $root/events && $(vols) == 0 ]]
reject env BUILD_SPACE_MIB=99999999 "$manage" reload >> "$root/disk.log" 2>&1
grep -q 'candidate/scratch disk' "$root/disk.log"; [[ $(vols) == 0 ]]
reject env HOST_HEADROOM_MIB=999999 "$manage" reload >> "$root/disk.log" 2>&1
grep -q 'memory budget' "$root/disk.log"
# Empty-deployment false ASK returns HTTP 200 yet must leave no selected server.
ask missing > "$site/probe.rq"; reject reload; [[ ! -L $root/current && $(vols) == 0 ]]; ask one > "$site/probe.rq"
reload & worker=$!
# Inspect the actual build cgroup setting, while the RDF/JVM build is running.
for ((i=0;i<240;i++)); do
  build=$(builder)
  [[ -z $build ]] || break; sleep .1
done
[[ -n $build && $(docker inspect -f '{{.HostConfig.Memory}}' "$build") == $((768*1024*1024)) ]]; wait "$worker"
first=$(current); live=$(container); query one; [[ $(vols) == 1 ]]
# Plans contain credentials. Single-file config/Shiro binds must be readable
# by the image user, but must not expose secrets through their host parent.
for private in "$root/.managed-v1" "$root/releases/$first"; do
  [[ $(stat -c '%u:%a' "$private") == "$(id -u):700" ]]
done
for secret in plan.json probe.rq; do
  [[ $(stat -c '%u:%a' "$root/releases/$first/$secret") == "$(id -u):600" ]]
done
for bind in config.ttl shiro.ini; do
  [[ $(stat -c '%u:%a' "$root/releases/$first/$bind") == "$(id -u):644" ]]
done
events=$(wc -l < "$root/events"); reject "$manage" rollback gen.Old00001 >> "$root/reload.log" 2>&1
[[ $(current) == "$first" && $(container) == "$live" && $(wc -l < "$root/events") == "$events" ]]
code=$(curl -qfsS --noproxy '*' -u probe:test-reader -G "http://127.0.0.1:$FUSEKI_PORT/catalog/query" --data-urlencode "query=$(ask missing)" -H 'Accept: application/sparql-results+json' -o "$root/false.json" -w '%{http_code}')
[[ $code == 200 ]]; jq -e '.boolean == false' "$root/false.json" >/dev/null
[[ $(docker inspect -f '{{.HostConfig.Memory}}' "$FUSEKI_CONTAINER") == $((512*1024*1024)) ]]
[[ $(curl -qs --noproxy '*' -u probe:test-reader -o /dev/null -w '%{http_code}' "http://127.0.0.1:$FUSEKI_PORT/\$/datasets") == 403 ]]
reload; [[ $(current) == "$first" && $(container) == "$live" ]]; grep -q 'Unchanged and healthy' "$root/reload.log"
cp -a "$root/inputs/batch" "$root/inputs/twin"; ln -sfn twin "$root/inputs/current"; reload
[[ $(current) == "$first" && $(container) == "$live" ]]; ln -sfn batch "$root/inputs/current"
# No blind skip: a selected generation without its service is an error.
systemctl stop fuseki-serve.service; reject reload; [[ $(current) == "$first" && $(vols) == 1 ]]
systemctl start fuseki-serve.service
for ((i=0;i<80;i++)); do if query one 2>/dev/null; then break; fi; sleep .25; done
query one; live=$(container)
reject env FUSEKI_PROBE_PATH='//other.example/query' "$manage" reload >> "$root/reload.log" 2>&1
reject env SERVE_MEMORY_MIB=0 "$manage" reload >> "$root/reload.log" 2>&1
ln -sfn bad "$root/inputs/current"; reject reload; ln -sfn batch "$root/inputs/current"
[[ $(current) == "$first" && $(container) == "$live" && $(vols) == 1 ]]; query one
jq -e '.stage == "build" and .generation != null' "$root/last-failure.json" >/dev/null
# Foreign input symlinks are rejected without opening or deleting their target.
ln -s "$root/foreign/untouched" "$root/inputs/batch/linked.ttl"; reject reload; rm "$root/inputs/batch/linked.ttl"; query one
# Same path, changed bytes. Keep the same ASK valid for both releases to isolate input invalidation.
printf '# content changed\n' >> "$root/inputs/batch/id.ttl"
reject env BUILD_SPACE_MIB=99999999 "$manage" reload >> "$root/disk.log" 2>&1
[[ $(current) == "$first" && $(container) == "$live" && $(vols) == 1 ]]; query one
touch "$root/interrupt-build"; reject reload
[[ $(vols) == 2 && $(current) == "$first" && $(container) == "$live" ]]
# An interrupted registered stage with a foreign entry is not a license for rm -rf.
for stalled in "$root/releases/"gen.*; do
  [[ ! -L $stalled && -f $stalled/plan.json && ! -e $stalled/complete ]] && break
done
ln -s "$root/foreign" "$stalled/foreign-link"; reject reload
[[ -L $stalled/foreign-link && -f $root/foreign/untouched && $(vols) == 2 ]]; query one
rm "$stalled/foreign-link"
# Even an inactive foreign container reference must make Docker refuse removal.
v=$(docker volume ls -q --filter "label=org.apache.jena.example.generation=${stalled##*/}")
holder=$(docker create --mount "type=volume,src=$v,dst=/held,readonly" "$(<"$root/image")")
reject reload; [[ $(vols) == 2 && $(container) == "$live" ]]; docker rm "$holder" >/dev/null; holder=''
reload & worker=$!
for ((i=0;i<240;i++)); do [[ -z $(builder) ]] || break; sleep .1; done
[[ -n $(builder) && $(container) == "$live" ]]; query one
reject "$manage" reload > "$root/concurrent.log" 2>&1; grep -q 'holds the switch lock' "$root/concurrent.log"
wait "$worker"; [[ ! -d $stalled ]]
second=$(current); [[ $second != "$first" && $(rollback) == "$first" ]]; query one
# Config-only changes and subsequent image-only change (same IMAGE string).
printf '\n# config revision\n' >> "$site/config.ttl"; reload
third=$(current); [[ $third != "$second" && $(rollback) == "$second" && $(vols) == 2 && ! -d $root/releases/$first ]]
seed=$(docker create "$(<"$root/image")"); alt=$(docker commit --change "LABEL qa=$FUSEKI_CONTAINER" "$seed"); echo "$alt" > "$root/image"
KEEP_EXTRA=1 reload; fourth=$(current); [[ $fourth != "$third" && $(rollback) == "$third" && $(docker inspect -f '{{.Image}}' "$FUSEKI_CONTAINER") == "$alt" && $(vols) == 3 ]]
# The second generation is now an extra. Lower retention and explicitly select it.
KEEP_EXTRA=0 "$manage" rollback "$second" >> "$root/reload.log" 2>&1
[[ $(current) == "$second" && $(rollback) == "$fourth" && $(vols) == 2 ]]; query one
"$manage" rollback "$fourth" >> "$root/reload.log" 2>&1
[[ $(current) == "$fourth" && $(vols) == 2 ]]
# Bad candidate credentials; serving old release uses its captured credentials, not the bad environment.
reject env PROBE_PASSWORD=wrong "$manage" reload >> "$root/reload.log" 2>&1
[[ $(current) == "$fourth" && $(rollback) == "$second" && $(vols) == 2 ]]; query one
# Different input and candidate-specific probe. Simulate interruption after pointer switch.
write_batch two; ask two > "$site/probe.rq"; touch "$root/crash"; reject reload
[[ -f $root/pending.json ]]; reject "$manage" check >> "$root/reload.log" 2>&1; reload; fifth=$(current); query two
[[ ! -e $root/pending.json && $(rollback) == "$fourth" && $(vols) == 2 ]]
# A previously verified rollback can now fail (lost/corrupt data). False ASK at the old backend.
printf 'ASK { FILTER(false) }\n' > "$root/releases/$fourth/probe.rq"
reject "$manage" rollback "$fourth" >> "$root/reload.log" 2>&1
[[ $(current) == "$fifth" && $(rollback) == "$fourth" ]]; query two
ask one > "$root/releases/$fourth/probe.rq"; "$manage" rollback "$fourth" >> "$root/reload.log" 2>&1
[[ $(current) == "$fourth" && $(rollback) == "$fifth" ]]; query one
[[ -f $root/foreign/untouched && -L $root/releases/gen.foreign && -f $root/releases/gen.Old00001/complete ]]
if grep -q 'ConditionPathExists' "$repo/examples/systemd/fuseki-serve.service"; then exit 1; fi
grep -q '^ExecStartPre=/usr/local/sbin/fuseki-manage check$' "$repo/examples/systemd/fuseki-serve.service"
echo 'Systemd lifecycle, fingerprint, resource budgets, retention, probes, interrupted switch and rollback passed.'
