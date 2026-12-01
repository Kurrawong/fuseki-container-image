#!/bin/sh

set -efu

mode=${1:-serve}
if [ "$#" -gt 0 ]; then shift; fi
case "$mode" in
  # The loader owns its JSONL lifecycle, runtime options and base lock.
  build|load) exec "$FUSEKI_HOME/build.sh" "$@" ;;
  serve|spatial-index) ;;
  *) echo 'Usage: entrypoint.sh [serve|build|load|spatial-index]' >&2; exit 2 ;;
esac
# Lock the shared base inode, not a path inside the replaceable dataset. fd 9
# stays open across exec, so failed starts and killed containers release it.
exec 9<"$FUSEKI_BASE"
flock -n 9 || { echo "FUSEKI_BASE is in use: $FUSEKI_BASE" >&2; exit 1; }
if [ "$mode" = spatial-index ]; then exec "$FUSEKI_HOME/spatial-index" "$@"; fi
FUSEKI_RUNTIME_ROLE=serve
. "$FUSEKI_HOME/runtime-options.sh"
if [ -n "${ASSEMBLER:-}" ]; then
    case "$ASSEMBLER" in /*) ;; *) ASSEMBLER="$FUSEKI_BASE/$ASSEMBLER" ;; esac
    ASSEMBLER=$(realpath -e "$ASSEMBLER")
    export ASSEMBLER
    cd "$(dirname "$ASSEMBLER")"
    set -- "--config=$ASSEMBLER" "$@"
else
    cd "$FUSEKI_BASE"
    # Empty bind mounts don't get Docker's named-volume copy of config.ttl.
    if [ ! -e config.ttl ]; then python3 -B "$FUSEKI_HOME/loader/default_service.py"; fi
    # Jena's Admin module discovers configuration/, not global settings in
    # config.ttl. Load only the known *server-only* file on a plain start;
    # never turn a user's assembler or forwarded CLI options into a conflict.
    if [ "$#" -eq 0 ] && cmp -s config.ttl "$FUSEKI_HOME/defaults/config.ttl"; then
        set -- "--config=$FUSEKI_BASE/config.ttl"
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

# Create configuration directory if it doesn't exist
mkdir -p "${FUSEKI_BASE}/configuration"

# Copy any configs from /opt/fuseki/configuration to runtime location
if [ -d "${FUSEKI_HOME}/configuration" ]; then
    cp -r "${FUSEKI_HOME}/configuration/." "${FUSEKI_BASE}/configuration/"
fi

classpath="${FUSEKI_HOME}/fuseki-server.jar:${FUSEKI_HOME}/lib/*"
case "${FUSEKI_DATASET_INFO:-false}" in
  true) classpath="$classpath:${FUSEKI_HOME}/optional/dataset-info.jar" ;;
  false) ;;
  *) echo 'FUSEKI_DATASET_INFO must be true or false' >&2; exit 2 ;;
esac

exec \
  "${JAVA_HOME}/bin/java" \
  ${JAVA_OPTS:-} \
  -Xshare:off \
  -Dlog4j.configurationFile="${FUSEKI_HOME}/log4j2.properties" \
  -cp "$classpath" \
  org.apache.jena.fuseki.main.cmds.FusekiServerCmd "$@"
