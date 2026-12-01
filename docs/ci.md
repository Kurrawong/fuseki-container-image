# Image checks and updates

On pull requests CI builds `docker/` once on a native Linux amd64 runner. The same image is scanned with Trivy (OS and language-package vulnerabilities; HIGH and CRITICAL fail the job, including unfixed findings), and used for the Shiro lifecycle, GeoSPARQL smoke, and offline loader tests even when the scan fails. Treat a scan database/network error as a failed check, not a clean scan. Require the image job in branch protection if it must block merges. Review the reported package, installed and fixed versions; update the base image or Jena and rerun rather than disabling the gate.

To run the behavioral tests locally from the repository root, with Docker Compose v2+, Bash, Python 3, curl, jq and host port 3030 free:

```sh
docker build -t fuseki-ci:local docker/
FUSEKI_TEST_IMAGE=fuseki-ci:local scripts/verify-image.sh
```

`task fuseki:verify` wraps these two commands. The verifier itself does not build. It runs the loader regression suite inside the image so that the real Fuseki jar is available. It exercises the no-command server, credentials and JVM overrides, endpoint queries after restart, and `build` followed by `serve` in separate containers sharing a disposable volume. It uses a relative assembler path in both modes, mixes Turtle with gzipped N-Quads, and checks the generation receipt, persisted named graphs, prebuilt Lucene and spatial indexes, and indexed query results. Malformed Turtle and a NUL in a Turtle comment must fail before a TDB2 store is created. The loader test is repeated with `USE_XLOADER=true`. It also tests the optional [dataset info module](dataset-info.md) with the real release UI, Shiro filter chain, generated receipts and enable/disable lifecycle. Cleanup is confined to test resources.

The weekly and manual CI runs also compare `ARG JENA_VERSION` with the newest numeric `major.minor.patch` Fuseki version in Maven Central (`python3 scripts/check-jena.py`). A failed upstream check names the newer version; review the release notes, change the version and distribution checksum pins, and run the full image checks in a PR. Dependabot proposes separate weekly updates for Docker base images and SHA-pinned GitHub Actions. GitHub runs scheduled workflows on the default branch; feature branches can be verified by PR or manual dispatch once the workflow is enabled. No scheduled job publishes an image.

The release workflow runs only for published GitHub releases. Native amd64 and arm64 runners build, scan and test each image independently. Each runner checks that the release tag matches the image's `JENA_VERSION` followed by a hyphen and a numeric image revision. Each verified image is staged under a run-specific registry tag; only after both jobs succeed does the published multi-platform manifest reference their digests. Pull requests do not have package-write permission.
