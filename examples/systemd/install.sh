#!/usr/bin/env bash
# Install the nightly reload on a fresh server. See README.md.
# Optional: INPUT, PROBE_QUERY, CONFIG, SERVICE, IMAGE.
set -euo pipefail; umask 077
[[ $(id -u) == 0 ]] || { echo "Run this with sudo" >&2; exit 1; }
here=$(dirname "$(realpath "$0")")
input=$(realpath "${INPUT:-$here/../rdf}") config=$(realpath "${CONFIG:-$here/../config.ttl}") service=${SERVICE:-ds}
if [[ -n ${INPUT:-} && -z ${PROBE_QUERY:-} ]]; then echo "Set PROBE_QUERY for your own data" >&2; exit 1; fi
query=${PROBE_QUERY:-'ASK { <https://example.org/park> <http://www.w3.org/2000/01/rdf-schema#label> "Riverside park" }'}
[[ -d $input && -f $config && $service =~ ^[A-Za-z0-9_-]+$ ]] || { echo "Check INPUT, CONFIG and SERVICE" >&2; exit 1; }
cd "$here"
root=/srv/fuseki site=/etc/fuseki-site
units=(fuseki-reload.service fuseki-serve.service fuseki-reload.timer)
for path in "$root" "$site" /usr/local/sbin/fuseki-manage; do
  [[ ! -e $path && ! -L $path ]] || { echo "Refusing to replace $path" >&2; exit 1; }
done
for unit in "${units[@]}"; do
  path=/etc/systemd/system/$unit
  [[ ! -e $path && ! -L $path && $(systemctl show -p LoadState --value "$unit") == not-found ]] || {
    echo "Refusing to replace unit: $unit" >&2; exit 1;
  }
done
image=${IMAGE:-ghcr.io/kurrawong/fuseki:6.4.0-0}
docker image inspect "$image" >/dev/null 2>&1 || docker pull "$image"
install -d -m 700 "$site" "$root" "$root/releases" "$root/inputs"
install -d -m 755 "$root/inputs/initial" # bind-mounted as /rdf for UID 1000
cp -R "$input/." "$root/inputs/initial/"
chmod -R u=rwX,go=rX "$root/inputs/initial"
ln -s initial "$root/inputs/current"
install -m 600 "$config" "$site/config.ttl"
probe=$(openssl rand -hex 24); admin=$(openssl rand -hex 24)
sed "s/@PROBE_PASSWORD@/$probe/; s#^/ds/query#/$service/query#" probe-shiro.ini > "$site/shiro.ini"
printf '%s\n' "$query" > "$site/probe.rq"
printf '%s\n' "IMAGE=$image" "ADMIN_PASSWORD=$admin" PROBE_USER=probe "PROBE_PASSWORD=$probe" \
  "FUSEKI_RELEASE_ROOT=$root" "FUSEKI_SITE=$site" "FUSEKI_PROBE_PATH=/$service/query" \
  SERVE_MEMORY_MIB=2048 BUILD_MEMORY_MIB=2048 HOST_HEADROOM_MIB=1024 \
  BUILD_SPACE_MIB=2048 DISK_HEADROOM_MIB=2048 > "$site/site.env"
install -m 755 manage /usr/local/sbin/fuseki-manage
install -m 644 "${units[@]}" /etc/systemd/system/
systemctl daemon-reload
systemctl start fuseki-reload.service
systemctl enable fuseki-serve.service
systemctl enable --now fuseki-reload.timer
