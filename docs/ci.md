# For maintainers

## Build and test

You need Linux, Docker with Compose, Bash, Python 3.11+, curl, jq and OpenSSL.

```sh
docker build -t fuseki-ci:local docker/
FUSEKI_TEST_IMAGE=fuseki-ci:local scripts/verify-image.sh
```

If you only changed the docs, run `python3 tests/docs/check_guides.py` (needs Pandoc). It checks links and shell syntax, but doesn't run the commands.

Pull requests are built and tested on amd64 and arm64, and scanned with Trivy.

## Release

1. For a new Jena version, update `JENA_VERSION` and the checksums in the [Dockerfile](../docker/Dockerfile). Check the new archives against Apache's own checksums and signatures.
2. Add notes under [docs/releases](releases/), and link to them from the README.
3. Update the image tag in the docs and examples. `git grep` the old tag to find them, but leave old release notes alone.
4. When the checks pass, publish a GitHub release tagged `JENA-N`, such as `6.4.0-0`. This publishes the image.
5. Check the release workflow succeeded and the tag is in GHCR.

If publishing fails, rerun it. If the image has changed, use a new number at the end of the tag. There's no `latest` tag.

The spatial indexer is adapted from [Kurrawong/spatial-indexer](https://github.com/Kurrawong/spatial-indexer/tree/20295cd3a5c8d0c7dcc098d027a5cc4965e55a2c), under its [MIT license](../docker/spatial/LICENSE).
