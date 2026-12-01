#!/usr/bin/env bash
# Accept only the repository's Jena-version/image-revision convention, not SemVer aliases.
set -euo pipefail
version=${1:?expected Jena version} tag=${2:?expected release tag}
number='(0|[1-9][0-9]*)'
if (( ${#tag} > 128 )) || [[ ! $version =~ ^$number\.$number\.$number$ || $tag != "$version"-* || ! ${tag#"$version"-} =~ ^$number$ ]]; then
  echo 'Expected exactly JENA_VERSION-N (canonical decimal image revision)' >&2
  exit 1
fi
