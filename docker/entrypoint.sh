#!/bin/sh

set -efu

warn() { echo "entrypoint: warning: $*" >&2; }

# 6.2 images had no ENTRYPOINT, so deployments still pass the old script path
# as their command. Drop any leading self-references instead of re-executing.
self=$(realpath -e "$0" 2>/dev/null || :)
while [ "$#" -gt 0 ] && [ -n "$self" ]; do
    case "$1" in
        entrypoint.sh|*/entrypoint.sh) ;;
        *) break ;;
    esac
    target=$(command -v -- "$1" 2>/dev/null || :)
    [ -n "$target" ] && [ "$(realpath -e "$target" 2>/dev/null || :)" = "$self" ] || break
    shift
done

mode=serve
# Leading options are native Fuseki arguments for the default server.
if [ "$#" -gt 0 ]; then
    case "$1" in -*) ;; *) mode=$1; shift ;; esac
fi
case "$mode" in
  # The loader owns its JSONL lifecycle, runtime options and base lock.
  build|load) ;;
  serve|spatial-index) ;;
  *)
    # Any other command (shell, Jena CLI tool, ...) runs as given, with the
    # single-JVM defaults. It does not lock the base: never write a live store.
    FUSEKI_RUNTIME_ROLE=command
    . "$FUSEKI_HOME/runtime-options.sh"
    exec "$mode" "$@"
    ;;
esac

# 6.2 never applied $FUSEKI_BASE/config.ttl, so its query timeout only becomes
# active on bases initialized by this image. Record that once, before Fuseki or
# the loader populates the base; legacy bases keep running without it.
config_marker="$FUSEKI_BASE/.apply-config-ttl"
fresh=false
if [ -d "$FUSEKI_BASE" ] && [ -r "$FUSEKI_BASE" ]; then
    # A freshly formatted ext4 volume (e.g. a Kubernetes PVC) holds lost+found.
    entries=$(ls -A "$FUSEKI_BASE" | grep -vx 'lost+found' || :)
    if [ -z "$entries" ] || { [ "$entries" = config.ttl ] && cmp -s "$FUSEKI_BASE/config.ttl" "$FUSEKI_HOME/defaults/config.ttl"; }; then
        fresh=true
    fi
fi
mark_fresh() {
    [ "$fresh" = true ] && [ ! -e "$config_marker" ] || return 0
    { printf '%s\n' \
        '# Created by the image entrypoint on a fresh base. While present, a plain' \
        '# server start passes $FUSEKI_BASE/config.ttl to Fuseki as --config.' \
        > "$config_marker"; } 2>/dev/null || warn "cannot record $config_marker; config.ttl will not be applied"
}

if [ "$mode" = build ] || [ "$mode" = load ]; then
    mark_fresh
    exec "$FUSEKI_HOME/build.sh" "$@"
fi

# Lock the shared base inode, not a path inside the replaceable dataset. fd 9
# stays open across exec, so failed starts and killed containers release it.
exec 9<"$FUSEKI_BASE"
flock -n 9 || { echo "FUSEKI_BASE is in use: $FUSEKI_BASE" >&2; exit 1; }
if [ "$mode" = spatial-index ]; then exec "$FUSEKI_HOME/spatial-index" "$@"; fi
FUSEKI_RUNTIME_ROLE=serve
. "$FUSEKI_HOME/runtime-options.sh"
workdir=
if [ -n "${ASSEMBLER:-}" ]; then
    case "$ASSEMBLER" in /*) ;; *) ASSEMBLER="$FUSEKI_BASE/$ASSEMBLER" ;; esac
    ASSEMBLER=$(realpath -e "$ASSEMBLER")
    export ASSEMBLER
    # The loader runs from the (resolved) assembler's directory, so relative
    # store and index paths in it must resolve the same way when serving.
    workdir=${ASSEMBLER%/*}; workdir=${workdir:-/}
    mark_fresh  # keeps the base consistent if ASSEMBLER is later dropped
    set -- "--config=$ASSEMBLER" "$@"
else
    # Discovery mode keeps the caller's working directory (image default /, or
    # `docker run -w`): relative paths resolve exactly as they did in 6.2.
    # Empty bind mounts don't get Docker's named-volume copy of config.ttl.
    if [ ! -e "$FUSEKI_BASE/config.ttl" ]; then python3 -B "$FUSEKI_HOME/loader/default_service.py"; fi
    mark_fresh
    # Jena's Admin module discovers configuration/, not global settings in
    # config.ttl. Select it only on a plain start of a base that opted in;
    # never turn forwarded CLI options into a conflict.
    if [ "$#" -eq 0 ] && [ -e "$config_marker" ] && [ -f "$FUSEKI_BASE/config.ttl" ]; then
        set -- "--config=$FUSEKI_BASE/config.ttl"
    elif [ "$#" -eq 0 ] && [ -f "$FUSEKI_BASE/config.ttl" ]; then
        echo "entrypoint: not applying $FUSEKI_BASE/config.ttl (no $config_marker; 6.2 behaviour, see docs/runtime.md)" >&2
    fi
fi

# Materialize the runtime Shiro configuration from the application source on
# every start so source-managed credential and policy updates take effect.
if grep -Fq '${ADMIN_PASSWORD}' "${FUSEKI_HOME}/shiro.ini"; then
  if [ -z "${ADMIN_PASSWORD:-}" ]; then
    echo "ADMIN_PASSWORD must be set when the Shiro source uses its placeholder" >&2
    exit 1
  fi

  carriage_return="$(printf '\r')"
  line_feed='
'
  case "${ADMIN_PASSWORD}" in
    *","*|*"${carriage_return}"*|*"${line_feed}"*|[[:space:]]*|*[[:space:]])
      echo "ADMIN_PASSWORD must not contain commas, line breaks, or leading/trailing whitespace" >&2
      exit 1
      ;;
  esac
fi

shiro_tmp="$(umask 077 && mktemp "${FUSEKI_BASE}/shiro.ini.tmp.XXXXXX")"
trap 'rm -f "${shiro_tmp}"' 0 1 2 15
if ! envsubst '${ADMIN_PASSWORD}' < "${FUSEKI_HOME}/shiro.ini" > "${shiro_tmp}"; then
  exit 1
fi
chmod 600 "${shiro_tmp}"
mv "${shiro_tmp}" "${FUSEKI_BASE}/shiro.ini"
trap - 0 1 2 15

# Derived images may bundle service definitions or admin dataset templates
# under FUSEKI_HOME. Refresh them in the base (as 6.2 did for configuration/),
# but a read-only or operator-owned destination must not stop the server.
for tree in configuration templates; do
    [ -d "$FUSEKI_HOME/$tree" ] || continue
    [ -n "$(ls -A "$FUSEKI_HOME/$tree")" ] || continue
    if ! { mkdir -p "$FUSEKI_BASE/$tree" && cp -R "$FUSEKI_HOME/$tree/." "$FUSEKI_BASE/$tree/"; } 2>/dev/null; then
        warn "bundled $FUSEKI_HOME/$tree was not copied: $FUSEKI_BASE/$tree (or a file in it) is not writable"
    fi
done
[ -d "$FUSEKI_BASE/configuration" ] || mkdir -p "$FUSEKI_BASE/configuration" 2>/dev/null ||
    warn "cannot create $FUSEKI_BASE/configuration"

classpath="${FUSEKI_HOME}/fuseki-server.jar:${FUSEKI_HOME}/lib/*"
case "${FUSEKI_DATASET_INFO:-false}" in
  true) classpath="$classpath:${FUSEKI_HOME}/optional/dataset-info.jar" ;;
  false) ;;
  *) echo 'FUSEKI_DATASET_INFO must be true or false' >&2; exit 2 ;;
esac
if [ -n "$workdir" ]; then cd -- "$workdir"; fi

exec \
  "${JAVA_HOME}/bin/java" \
  ${JAVA_OPTS:-} \
  -Xshare:off \
  -Dlog4j.configurationFile="${FUSEKI_HOME}/log4j2.properties" \
  -cp "$classpath" \
  org.apache.jena.fuseki.main.cmds.FusekiServerCmd "$@"
