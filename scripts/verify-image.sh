#!/usr/bin/env bash
# Run from repository root, against an already-built image.
set -euo pipefail
: "${FUSEKI_TEST_IMAGE:?set to the image to verify}"
export COMPOSE_PROJECT_NAME="fusekici$$" SMOKE_ADMIN_PASSWORD=ci-smoke-password SMOKE_JAVA_OPTS='-Xms128m -Xmx512m'
compose=(docker compose -f docker-compose.yml -f docker-compose.smoke.yml -f testdata/compose-ci.yml --profile fuseki)
cleanup() {
  "${compose[@]}" down -v
}
trap cleanup EXIT
docker run --rm --entrypoint python3 -v "$PWD:/src:ro" -w /src "$FUSEKI_TEST_IMAGE" \
  -B -m unittest discover -v -s tests/loader
docker run --rm --entrypoint python3 -v "$PWD:/src:ro" -w /src "$FUSEKI_TEST_IMAGE" \
  -B -m unittest discover -v -s tests/dataset-info
python3 -B scripts/dataset-info-test.py
scripts/fuseki-shiro-test.sh
"${compose[@]}" up --no-build --pull never -d
scripts/fuseki-smoke-test.sh
"${compose[@]}" down -v
scripts/build-serve-test.sh
USE_XLOADER=true scripts/build-serve-test.sh
