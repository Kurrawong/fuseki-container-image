# Verify an image

From the repository root on Linux with rootful local Docker, Compose ≥2.24.4, Bash, Python 3, coreutils, curl, jq and openssl:

```sh
docker build -t fuseki-ci:local docker/
FUSEKI_TEST_IMAGE=fuseki-ci:local scripts/verify-image.sh
```

The verifier does not build, publish or run Trivy. It pins the local image ID and uses disposable stores and loopback ports. The systemd helper test uses private Docker volumes without `sudo`; its metadata belongs to the user running the test. It simulates systemctl, not a host service installation.

**Behavior gates:** loader and dataset-info unit/HTTP tests; default no-command server on blank storage and after a default build; auth, overrides and Shiro lifecycle; GeoSPARQL smoke after restart; `build` and xloader followed by authenticated queries against persisted triples, quads, text and spatial indexes. CI also exercises the systemd promotion/rollback, spatial refresh, and three access-policy examples against the same image. Any failure or timeout blocks release.

**Security and upgrades:** PR, scheduled and manual CI build `docker/` once per native Linux architecture (amd64 and arm64). Trivy scans the built image; HIGH or CRITICAL findings (including unfixed ones), database errors and missing scans are not passes. Tests still run on a scan failure. Require both architecture checks in branch protection. Dependabot proposes weekly base image and Actions updates. Scheduled/manual CI also runs `python3 scripts/check-jena.py` against stable Jena releases in Maven Central; review version and checksum pins in a PR.

## Release policy

Only a published GitHub release matching the built `JENA_VERSION` plus a canonical numeric image revision (e.g. `6.3.0-0`) may publish. Use that full tag or pin the digest. There are **no moving major, minor or `latest` tags**; existing aliases are not updated or deleted. Use a new revision for changed content.

Both read-only build jobs scan/test the native image loaded from their OCI artifact, then transfer the full layout, including BuildKit provenance, as a workflow-local artifact (two-day retention). Only the promotion job can write packages. It checks the two tested digests, assembles the index without rebuilding, copies both images and attestations into GHCR, then verifies the final index digest. There are no staging tags. An interrupted copy can leave untagged blobs/manifests, never a deliberately partial release tag; the workflow does not delete registry content.

Promotion lists tags in the existing GHCR repository and fails closed on errors. A rerun with an identical digest is safe; an existing different digest is rejected. Rerun promptly if promotion failed before publication, or rebuild both architectures if the artifacts expired. Restrict registry writers to prevent external tag races; same-tag workflow runs are serialized. `tests/ci/test-release.sh` checks the promotion guards offline. Actual hosted runner permissions, artifact handoff, CVE DB and GHCR publication are exercised only by their respective remote workflows.
