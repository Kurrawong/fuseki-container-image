# Verify an image before deploying it

From the repository root, use Docker Compose v2+, Bash, Python 3, curl, jq and a free port 3030:

```sh
docker build -t fuseki-ci:local docker/
FUSEKI_TEST_IMAGE=fuseki-ci:local scripts/verify-image.sh
```

A zero exit means the behavioral tests passed. This local command does not run the vulnerability scan.

<details><summary>Tests included and how to run the loader suite alone</summary>

`task fuseki:verify` wraps these two commands. The verifier itself does not build. It runs the loader regression suite inside the image so that the real Fuseki jar is available. It exercises the no-command server, credentials and JVM overrides, endpoint queries after restart, and `build` followed by `serve` in separate containers sharing a disposable volume. It uses a relative assembler path in both modes, mixes Turtle with gzipped N-Quads, and checks the generation receipt, persisted named graphs, prebuilt Lucene and spatial indexes, and indexed query results. Malformed Turtle and a NUL in a Turtle comment must fail before a TDB2 store is created. The loader test is repeated with `USE_XLOADER=true`. It also tests the optional [dataset info module](dataset-info.md) with the real release UI, Shiro filter chain, generated receipts and enable/disable lifecycle. Cleanup is confined to test resources.

For loader-only development, put Jena 6.3.0 `bin` on `PATH`, set `FUSEKI_HOME` to the directory with the matching `fuseki-server.jar`, and run `python3 -m unittest discover -v -s tests/loader`. It uses disposable directories and real loader/text tools, with a stub at the spatial command boundary.

</details>

<details><summary>Vulnerability checks and dependency updates</summary>

On pull requests CI builds `docker/` once on native Linux amd64. Trivy scans OS and language packages; HIGH and CRITICAL findings fail the job, including unfixed findings. Behavior tests still run against the same image. A scan database/network error is not a clean scan. Require the image job in branch protection to block merges; review package and fixed versions and update the base image or Jena rather than disabling the gate.

The weekly and manual CI runs also compare `ARG JENA_VERSION` with the newest numeric `major.minor.patch` Fuseki version in Maven Central (`python3 scripts/check-jena.py`). A failed upstream check names the newer version; review the release notes, change the version and distribution checksum pins, and run the full image checks in a PR. Dependabot proposes separate weekly updates for Docker base images and SHA-pinned GitHub Actions. GitHub runs scheduled workflows on the default branch; feature branches can be verified by PR or manual dispatch once the workflow is enabled. No scheduled job publishes an image.

</details>

<details><summary>How release images are published</summary>

The [release workflow](../.github/workflows/release.yml) runs only for published GitHub releases. Native amd64 and arm64 runners build, scan and test each image independently. Each runner checks that the release tag matches the image's `JENA_VERSION` followed by a hyphen and a numeric image revision. Each verified image is staged under a run-specific registry tag; only after both jobs succeed does the published multi-platform manifest reference their digests. Pull requests do not have package-write permission.

</details>
