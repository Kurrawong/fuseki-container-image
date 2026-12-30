#!/usr/bin/env bash
# Exercise the orchestration (not the server) on a simulated non-1000 runner.
set -euo pipefail
repo=$(cd "$(dirname "$0")/../.." && pwd)
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
cd "$work"; mkdir -p bin scripts tests/{reload,metrics,spatial,runtime,templates} examples/access
expected="sha256:$(printf 'a%.0s' {1..64})"
export PATH="$work/bin:$PATH" FUSEKI_TEST_IMAGE='ci:test' expected
cat > bin/docker <<'MOCK'
#!/usr/bin/env bash
set -eu
case "$1 $2" in
  'image inspect') [[ ${*: -1} == ci:test ]]; echo "$expected" ;;
  'inspect -f') echo "$expected" ;;
  'run --rm') [[ " $* " == *" $expected "* ]] ;;
  'compose -f')
    [[ $FUSEKI_TEST_IMAGE == ci:test ]]
    case " $* " in *' ps -q fuseki '*) echo mock;; *' port fuseki 3030 '*) echo '127.0.0.1:36363';; esac ;;
  *) exit 2 ;;
esac
MOCK
printf '#!/bin/bash\necho 1001\n' > bin/id
printf '#!/bin/bash\nexit 97\n' > bin/sudo  # must not require host privilege escalation
cat > bin/check <<'MOCK'
#!/usr/bin/env bash
set -eu
stage=${0##*/}; [[ $FUSEKI_TEST_IMAGE == "$expected" ]]
case $stage in
  smoke.sh|test-reload.sh|test-metrics.sh) [[ $IMAGE == "$expected" ]] ;;
  fuseki-smoke-test.sh) [[ $SMOKE_DYNAMIC_PORT == 1 ]] ;;
  build-serve-test.sh) stage=$stage:${USE_XLOADER:-unset} ;;
esac
echo "$stage" >> calls
[[ $stage != "${reject:-}" ]]
MOCK
chmod +x bin/*
for stage in bin/python3 scripts/{fuseki-shiro-test,fuseki-smoke-test,build-serve-test}.sh \
    tests/runtime/{test-default-service,test-entrypoint}.sh tests/templates/test-templates.sh tests/spatial/test-refresh.sh tests/reload/test-reload.sh tests/metrics/test-metrics.sh examples/access/smoke.sh; do
  cp bin/check "$stage"
done
critical=(test-default-service.sh test-entrypoint.sh test-templates.sh test-refresh.sh smoke.sh test-reload.sh test-metrics.sh)
# Survives inherited loader preferences; malformed/NUL cases depend on the unset path.
USE_XLOADER=true "$repo/scripts/verify-image.sh"
for stage in "${critical[@]}" build-serve-test.sh:unset build-serve-test.sh:true; do
  [[ $(grep -Fxc "$stage" calls) == 1 ]]
done
for stage in "${critical[@]}"; do
  if reject=$stage "$repo/scripts/verify-image.sh"; then echo "Ignored failure: $stage" >&2; exit 1; fi
done
echo 'Verifier dispatch and failure propagation passed.'
