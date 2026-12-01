#!/usr/bin/env bash
# Only called after both architectures pass. No registry deletion or temporary tags.
set -euo pipefail
layout=${1:?OCI layout} repo=${2:?registry/repository} tag=${3:?explicit tag} digest=${4:?expected index digest}
"$(dirname "$0")/release-tag.sh" "${tag%-*}" "$tag"
[[ $digest =~ ^sha256:[0-9a-f]{64}$ ]]
raw_digest() { skopeo inspect --raw "$1" | sha256sum | cut -d' ' -f1; }
local_digest=$(raw_digest "oci:$layout")
[[ sha256:$local_digest == "$digest" ]]
# A failed API request is not proof that a tag is unused. GHCR repository
# must already exist. Release workflow serializes writers to a version tag.
tags=$(skopeo list-tags "docker://$repo")
exists=$(jq -er --arg tag "$tag" '.Tags | if type != "array" then error("invalid tag list") else index($tag) != null | tostring end' <<< "$tags")
ref="docker://$repo:$tag"
if [[ $exists == false ]]; then
  skopeo copy --all --preserve-digests --retry-times 2 "oci:$layout" "$ref"
fi
published=$(raw_digest "$ref")
[[ sha256:$published == "$digest" ]] || { echo 'Refusing to replace a different release digest' >&2; exit 1; }
printf 'Verified %s:%s at %s\n' "$repo" "$tag" "$digest"
