#!/usr/bin/env bash
# Run from repository root. No builds, registry pulls or global cleanup.
set -euo pipefail
: "${FUSEKI_TEST_IMAGE:?set to the local image to verify}"
compose_image=$FUSEKI_TEST_IMAGE
# Bind all standalone invocations to one immutable local image ID. Compose
# needs the named image; check the running container before testing its URL.
FUSEKI_TEST_IMAGE=$(docker image inspect --format '{{.Id}}' "$compose_image")
export FUSEKI_TEST_IMAGE
export COMPOSE_PROJECT_NAME="fusekici$$" SMOKE_ADMIN_PASSWORD=ci-smoke-password SMOKE_JAVA_OPTS='-Xms128m -Xmx512m'
compose() {
  FUSEKI_TEST_IMAGE=$compose_image docker compose -f docker-compose.yml -f docker-compose.smoke.yml -f testdata/compose-ci.yml --profile fuseki "$@"
}
trap 'compose down -v' EXIT
docker run --rm --entrypoint python3 -v "$PWD:/src:ro" -w /src "$FUSEKI_TEST_IMAGE" \
  -B -m unittest discover -v -s tests/loader
docker run --rm --entrypoint python3 -v "$PWD:/src:ro" -w /src "$FUSEKI_TEST_IMAGE" \
  -B -m unittest discover -v -s tests/dataset-info
python3 -B scripts/dataset-info-test.py
scripts/fuseki-shiro-test.sh
timeout -k 30s 15m bash tests/runtime/test-default-service.sh
timeout -k 30s 15m bash tests/runtime/test-entrypoint.sh
compose up --no-build --pull never -d
[[ $(docker inspect -f '{{.Image}}' "$(compose ps -q fuseki)") == "$FUSEKI_TEST_IMAGE" ]]
SMOKE_DYNAMIC_PORT=1 scripts/fuseki-smoke-test.sh
compose down -v
env -u USE_XLOADER scripts/build-serve-test.sh
USE_XLOADER=true scripts/build-serve-test.sh
timeout -k 30s 15m bash tests/templates/test-templates.sh
timeout -k 30s 15m bash tests/spatial/test-refresh.sh
IMAGE="$FUSEKI_TEST_IMAGE" timeout -k 30s 15m bash examples/access/smoke.sh
IMAGE="$FUSEKI_TEST_IMAGE" timeout -k 30s 10m bash tests/reload/test-reload.sh
# The VM helper puts stores in owned Docker volumes. Its private operator
# metadata belongs to this caller; do not mask permission regressions with sudo.
timeout -k 30s 20m bash tests/systemd/test-manage.sh
