#!/usr/bin/env bash
# Check the metrics example against a real server. By default this needs only the
# Fuseki image. FULL=1 also starts Prometheus and Grafana from the example.
set -euo pipefail
export IMAGE=${IMAGE:?Set IMAGE to a local image}
example=$(cd "$(dirname "$0")/../../examples/metrics" && pwd)
tmp=$(mktemp -d); name=metricstest$$
compose=(docker compose -p "$name" -f "$example/compose.yaml" -f "$tmp/override.yaml")
cleanup() {
  docker rm -f "$name" >/dev/null 2>&1 || true
  if [[ ${FULL:-} == 1 ]]; then "${compose[@]}" down -v >/dev/null 2>&1 || true; fi
  rm -rf "$tmp"
}
trap cleanup EXIT
fail() { echo "metrics test: $1" >&2; exit 1; }
password=change-this-password
grep -q "^metrics = $password," "$example/shiro.ini" && grep -q "password: $password\$" "$example/prometheus.yml" || fail 'passwords differ'
status() { curl -s -o "$tmp/body" -m 10 -w '%{http_code}' "$@"; }
wait_for() { for _ in {1..60}; do if "$@" >/dev/null 2>&1; then return 0; fi; sleep 1; done; fail "timed out: $*"; }

# The file is mounted for UID 1000, so give it a readable copy.
cp "$example/shiro.ini" "$tmp/shiro.ini"; chmod 755 "$tmp"; chmod 644 "$tmp/shiro.ini"
docker run -d --name "$name" -p 127.0.0.1::3030 -e ADMIN_PASSWORD=admin \
  -v "$tmp/shiro.ini:/opt/fuseki/shiro.ini:ro" "$IMAGE" >/dev/null
base=http://$(docker port "$name" 3030/tcp)
wait_for curl -fs "$base/\$/ping"
[[ $(status -u admin:admin "$base/\$/datasets" -d dbName=ds -d dbType=mem) == 200 ]] || fail 'could not make a dataset'
status -u admin:admin "$base/ds/query" --data-urlencode 'query=ASK {}' >/dev/null
[[ $(status -u admin:admin "$base/ds/query" --data-urlencode 'query=BAD') == 400 ]] || fail 'expected a bad query'

# The monitoring user can read metrics and nothing else.
for path in '/$/datasets' '/$/server' '/ds/query?query=ASK%7B%7D' '/'; do
  [[ $(status -u "metrics:$password" "$base$path") == 403 ]] || fail "monitoring user reached $path"
done
[[ $(status "$base/\$/metrics") == 401 ]] || fail 'metrics are public'
[[ $(status -u "metrics:$password" "$base/\$/metrics") == 200 ]] || fail 'monitoring user refused'
cp "$tmp/body" "$tmp/metrics"
grep -Eq '^fuseki_requests_bad\{.*dataset="/ds".*operation="query"\} 1' "$tmp/metrics" || fail 'bad query not counted'
# Every metric named in the guide, alerts and dashboard must exist.
for metric in $(cat "$example"/{alerts.yml,dashboard.json} "$example/../../docs/metrics.md" |
  grep -oE '\b(fuseki_requests|disk|jvm|process)(_[a-z0-9]+)*' | grep -E '^fuseki_requests|_.*_' | sort -u); do
  grep -q "^$metric{" "$tmp/metrics" || fail "no such metric: $metric"
done
echo 'Metrics page and monitoring user passed.'
[[ ${FULL:-} == 1 ]] || exit 0

docker rm -f "$name" >/dev/null
# Same files on random ports, collecting more often so the test is quick.
sed 's/15s$/2s/' "$example/prometheus.yml" > "$tmp/prometheus.yml"
sed 's/for: .*/for: 4s/' "$example/alerts.yml" > "$tmp/alerts.yml"; chmod 644 "$tmp"/*.yml
cat > "$tmp/override.yaml" <<EOF
services:
  fuseki: {image: "$IMAGE", ports: !override ["127.0.0.1::3030"]}
  prometheus:
    ports: !override ["127.0.0.1::9090"]
    volumes:
      - $tmp/prometheus.yml:/etc/prometheus/prometheus.yml:ro
      - $tmp/alerts.yml:/etc/prometheus/alerts.yml:ro
  grafana: {ports: !override ["127.0.0.1::3000"]}
EOF
"${compose[@]}" up -d --pull never >/dev/null 2>&1 || fail 'example did not start'
address() { echo "http://$("${compose[@]}" port "$1" "$2")"; }
base=$(address fuseki 3030) prom=$(address prometheus 9090) grafana=$(address grafana 3000)
wait_for curl -fs "$base/\$/ping"
status -u admin:admin "$base/\$/datasets" -d dbName=ds -d dbType=tdb2 >/dev/null
query() { curl -fs -m 10 "$prom/api/v1/query" --data-urlencode "query=$1"; }
value() { query "$1" | jq -re '.data.result[0].value[1]'; }
is() { [[ $(value "$1") == "$2" ]]; }
wait_for is 'up{job="fuseki"}' 1
for _ in {1..15}; do
  for q in 'ASK {}' BAD; do status -u admin:admin "$base/ds/query" --data-urlencode "query=$q" >/dev/null; done
  sleep 0.7
done
# Every chart and every alert must be able to find data.
jq -r '.panels[].targets[].expr' "$example/dashboard.json" | while read -r expr; do
  value "${expr//\$__rate_interval/30s}" >/dev/null || fail "chart has no data: $expr"
done
alert() { curl -fs "$prom/api/v1/alerts" | jq -e --arg n "$1" '.data.alerts[] | select(.labels.alertname==$n and .state=="firing")'; }
[[ $(curl -fs "$prom/api/v1/rules" | jq '[.data.groups[].rules[] | select(.health=="ok")] | length') == 4 ]] || fail 'an alert rule is broken'
wait_for alert FusekiManyFailedRequests
wait_for curl -fs -u admin:admin "$grafana/api/dashboards/uid/fuseki"
curl -fs -u admin:admin "$grafana/api/datasources/uid/prometheus/health" | jq -e '.status=="OK"' >/dev/null || fail 'Grafana cannot reach Prometheus'
# Fetch every chart the way the dashboard page does.
jq '{from:"now-1m",to:"now",queries:[.panels[] as $p | $p.targets[] | {refId:"\($p.id)\(.refId)",datasource,expr,intervalMs:2000,maxDataPoints:100}]}' \
  "$example/dashboard.json" > "$tmp/charts.json"
curl -fs -u admin:admin -H 'Content-Type: application/json' --data-binary @"$tmp/charts.json" "$grafana/api/ds/query" > "$tmp/body" || fail 'Grafana could not run the charts'
jq -e '[.results[] | select(.error or ((.frames[0].data.values[1] // []) | length) == 0)] | length == 0' "$tmp/body" >/dev/null || fail 'a Grafana chart is empty'
if [[ -n ${PAUSE:-} ]]; then echo "$grafana"; sleep "$PAUSE"; fi
"${compose[@]}" stop -t 5 fuseki >/dev/null 2>&1
wait_for alert FusekiDown
echo 'Prometheus, alerts and Grafana passed.'
