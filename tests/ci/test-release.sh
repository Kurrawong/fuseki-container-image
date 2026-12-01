#!/usr/bin/env bash
# Offline release-policy and fail-closed promotion tests. Never contact a registry.
set -euo pipefail
cd "$(dirname "$0")/../.."
reject() { if "$@"; then printf 'unexpected success: %s\n' "$*" >&2; exit 1; fi; }
scripts/ci/release-tag.sh 6.3.0 6.3.0-0
scripts/ci/release-tag.sh 6.3.0 6.3.0-12
for tag in latest 6 6.3 6.3.0 6.3.0- 6.3.00-0 6.3.0-01 6.3.0--1 6.3.0-rc1 v6.3.0-0 6.2.0-0 '6.3.0-0 extra'; do
  reject scripts/ci/release-tag.sh 6.3.0 "$tag"
done
reject scripts/ci/release-tag.sh '6x3x0' '6x3x0-1'
reject scripts/ci/release-tag.sh 6.3.0 "6.3.0-1$(printf '%0130d' 0)"
python3 -B tests/ci/test_oci.py
work=$(mktemp -d); trap 'rm -rf "$work"' EXIT
cat > "$work/skopeo" <<'MOCK'
#!/usr/bin/env bash
set -euo pipefail
# Model a registry with immutable and moving tags so that a dangerous
# call (delete, other ref, nonrecursive copy, etc.) fails the test.
case "$*" in
  'list-tags docker://example.invalid/image')
    [[ ! -e $state/unreachable ]] && printf '%s\n' "$tags" ;;
  'inspect --raw oci:fixture') printf '%s' layout ;;
  'inspect --raw docker://example.invalid/image:6.3.0-0') cat "$state/registry" ;;
  'copy --all --preserve-digests --retry-times 2 oci:fixture docker://example.invalid/image:6.3.0-0')
    echo copy >> "$state/calls"; [[ ! -e $state/failcopy ]] && printf '%s' layout > "$state/registry" ;;
  *) exit 42 ;;
esac
MOCK
chmod +x "$work/skopeo"
export PATH="$work:$PATH" state=$work tags='{"Tags":[]}'
digest="sha256:$(printf '%s' layout | sha256sum | cut -d' ' -f1)"
promote=(scripts/ci/promote.sh fixture example.invalid/image 6.3.0-0 "$digest")
touch "$work/unreachable"; reject "${promote[@]}"; rm "$work/unreachable"
[[ ! -e $work/calls ]]
touch "$work/failcopy"; reject "${promote[@]}"; rm "$work/failcopy"
[[ ! -e $work/registry ]]
"${promote[@]}"
tags='{"Tags":["6.3.0-0"]}'
"${promote[@]}"  # identical rerun, no write
printf '%s' different > "$work/registry"
reject "${promote[@]}"  # never overwrite an existing different digest
[[ $(wc -l < "$work/calls") == 2 && $(<"$work/registry") == different ]]
echo 'Release guards passed.'
