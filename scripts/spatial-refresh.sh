#!/usr/bin/env bash
# Refresh *all* graph trees via an explicitly configured Fuseki spatial-indexer endpoint.
set -euo pipefail
: "${NETRC:?set NETRC to a private curl netrc file}"
endpoint=${1:?usage: spatial-refresh.sh URL}
if [[ $endpoint != https://* && ! $endpoint =~ ^http://(127\.0\.0\.1|localhost):[0-9]+/ ]]; then
  echo 'use HTTPS or loopback' >&2; exit 2
fi
[[ -f $NETRC && -O $NETRC && $(stat -c '%a' "$NETRC") =~ ^[46]00$ ]] || { echo 'NETRC must be an owner-only credentials file (0400/0600)' >&2; exit 2; }
request() { curl --disable --silent --show-error --fail --connect-timeout 5 --max-time 15 --netrc-file "$NETRC" "$@" "$endpoint"; }
status() { request -G --data-urlencode command=status; }
prior=$(status | jq -er 'select(.isIndexing == false) | .time | numbers') || { echo 'No idle index endpoint; not submitting' >&2; exit 1; }
# Omit graph, not graph=[]: replace the complete index with default + current named graphs.
request --data command=index --data replaceMode=true --data maxThreadCount=1
printf '\n'
deadline=$((SECONDS+300))
while ((SECONDS < deadline)); do
  result=$(status)
  if jq -e --argjson prior "$prior" '.isIndexing == false and .time > $prior' <<< "$result" >/dev/null; then
    jq -e 'if .error then error(.error) else . end' <<< "$result"
    exit 0
  fi
  sleep 1
done
echo 'Polling timed out; the server job may still be running. Inspect status before retrying.' >&2
exit 1
