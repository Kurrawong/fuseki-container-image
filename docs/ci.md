# Verify an image

If you maintain this image, use the local verifier after changing the Dockerfile, loader, entrypoint or packaged modules. It tells you whether that **specific local image** passes the repository's behavior checks; it doesn't publish anything or certify your deployment. If you're just starting a released image, use the [server quickstart](../README.md#run-the-server) and check a known answer on your own data instead.

## Run the behavior checks locally

From the repository root, use Linux with rootful local Docker (bridge networking, loopback port publishing and memory limits), Compose ≥2.24.4, Bash, Python 3.11+, coreutils, curl, jq and OpenSSL. If you already have the image to test, skip the build and substitute its local tag on the second line.

```sh
docker build -t fuseki-ci:local docker/
FUSEKI_TEST_IMAGE=fuseki-ci:local scripts/verify-image.sh
```

The [verifier](../scripts/verify-image.sh) resolves the tag to a local image ID and checks Compose started that image. Expect exit zero only after loader and dataset-info tests, blank/default-built server startup, authentication and Shiro checks, GeoSPARQL after restart, and queries over data loaded with both `tdbloader` and `xloader`. It also checks the three access policies, spatial refresh, and VM promotion/rollback. These tests use disposable stores. The VM helper test uses real Docker volumes and a `systemctl` stand-in, **not** installed host units. The verifier does not run Trivy.

**Documentation-only edits:** From the same directory, run `python3 tests/docs/check_guides.py` (Git, Pandoc, Bash and sh). It checks local Markdown links/anchors and shell-block **syntax**; it doesn't execute examples or check external sites. Exercise changed commands against a disposable instance too.

## What hosted CI adds

For a PR or a scheduled/manual check, the [image workflow](../.github/workflows/image.yml) builds once per native Linux architecture (amd64 and arm64) and loads the OCI artifact into Docker for testing. Trivy scans that image; HIGH/CRITICAL vulnerabilities (including unfixed ones), scan errors or a missing scan are not passes. Behavior checks are still attempted if the scan fails. Configure both architecture checks in branch protection; the workflow can't verify your repository settings. Dependabot is configured for weekly base image and Actions updates. Scheduled/manual [CI](../.github/workflows/ci.yml) also checks stable Jena releases in Maven Central; review version and checksum changes in a PR.

## Release policy

Only release maintainers need this step. A branch, PR, local build or passing verifier does **not** publish a tag. The [release workflow](../.github/workflows/release.yml) runs on a published GitHub release whose tag must match the built `JENA_VERSION` plus a canonical numeric image revision (e.g. `6.3.0-0`). On success the tag points to **one verified two-architecture index** in GHCR. Use the full version or pin the digest; the workflow creates no `latest`, major or minor aliases and doesn't remove old tags.

Both native jobs must pass tag validation, scanning and tests. Each transfers its full tested OCI layout, including BuildKit provenance (two-day artifact retention). Only promotion can write packages. It combines the layouts without rebuilding, copies the images and attestations, and verifies the published index digest. There are no staging tags. Check the **remote workflow result and resulting digest** for a specific tag; neither a checkout nor local tests establish publication or current CVE status.

**If promotion fails:** it refuses an existing different digest or a failed registry tag listing. An identical published digest can be verified on a rerun; use a new revision for different content. Retry using the same artifacts before they expire, or rerun both architecture jobs. Restrict registry writers to prevent outside tag races; same-tag workflow runs are serialized. Interrupted copies can leave untagged blobs/manifests. The [offline release guards](../tests/ci/test-release.sh) do not exercise real GHCR permissions, artifact transfer or registry publication.
