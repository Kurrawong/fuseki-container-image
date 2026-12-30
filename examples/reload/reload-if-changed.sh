#!/usr/bin/env bash
#
# Reload only if the files have changed. Run this every few minutes.
#
# It waits until the files look the same twice in a row, so it doesn't start
# loading while someone is still copying them.
set -euo pipefail

here=$(dirname "$(realpath "$0")")
export FILES=${FILES:-/srv/fuseki/files}

# Where to remember what the files looked like. This must survive a restart.
MEMORY=${MEMORY:-/var/lib/fuseki-reload}
mkdir -p "$MEMORY"

# If the last run is still going, leave it to finish.
exec 8>"$MEMORY/lock"
flock -n 8 || exit 0

# Make a short fingerprint from every file's name, size and time last changed.
# If any of those change, so does the fingerprint.
now=$(cd "$FILES" && find . -type f -printf '%p %s %T@\n' | LC_ALL=C sort | sha256sum)
last_look=$(cat "$MEMORY/last-look" 2>/dev/null || true)
last_try=$(cat "$MEMORY/last-try" 2>/dev/null || true)
echo "$now" > "$MEMORY/last-look"

# We've already loaded these files, or tried to. There's no point trying the same
# broken files again every few minutes. To force it, run reload.sh yourself.
if [[ $now == "$last_try" ]]; then exit 0; fi

# The files changed since the last look, so they may still be copying. Wait for
# the next run.
if [[ $now != "$last_look" ]]; then exit 0; fi

# Save this before loading. If the files change during the reload, the next run
# will notice.
echo "$now" > "$MEMORY/last-try"
# The 8>&- stops the new server holding on to the lock above.
"$here/reload.sh" 8>&-
