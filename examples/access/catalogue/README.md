# Catalogue: publish a snapshot, not a write API

Choose this if you publish RDF snapshots that **anyone may read**, but nobody should update through the public service. Expect an anonymous query to find the published park and a write to be refused. If data is private or contributors need to edit it online, choose [team or editorial](../README.md) instead.

[Start with `SITE=catalogue`](../README.md). Only this policy example runs the offline build: it loads [the park records](../../rdf/) into `/fuseki/databases/catalogue`. The [assembler](site.ttl) defines only SPARQL query. The [Shiro policy](shiro.ini) admits anonymous requests to `/catalogue/query` and `/$/ping`, not to the dataset root, GSP, upload, UI or admin APIs.

Ask about the named graph in the input. No credentials needed:

```bash
curl -fsS -G "$BASE/catalogue/query" -H 'Accept: application/sparql-results+json' \
  --data-urlencode 'query=ASK { GRAPH <https://example.org/catalog> { <https://example.org/park> <https://example.org/status> "open" } }'
# boolean: true. POST with Content-Type: application/sparql-query also works.
```

Check both layers. A valid SPARQL update at the **public query URL** isn't accepted; a GSP write at the **service root** is challenged before dispatch:

```bash
curl -sS -o /dev/null -w '%{http_code}\n' -H 'Content-Type: application/sparql-update' \
  --data 'INSERT DATA { <https://example.org/s> <https://example.org/p> "new" }' "$BASE/catalogue/query"  # 415
curl -sS -o /dev/null -w '%{http_code}\n' -X PUT -H 'Content-Type: text/turtle' \
  --data '<https://example.org/s> <https://example.org/p> "new" .' "$BASE/catalogue?default"             # 401
curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/\$/datasets"                                          # 401
```

<details>
<summary>Refresh and expose it safely</summary>

Only publish data fit for anonymous download (including **every named graph**). A server-wide 10-second query timeout and disabled federated `SERVICE` are useful limits, not a sandbox. At the public proxy allow only canonical `GET`/`POST /catalogue/query`; keep the health check internal. Limit request rates/sizes, query concurrency and network egress. Don't forward `/$/*` (including the optional dataset-info view), a generic `/catalogue/*`, or the UI. Keep a separate private admin ingress.

Build new generations into **fresh volumes** with this same assembler and the [offline loader](../../../docs/loader.md). Check the new snapshot, then switch the proxy over. Never write a live TDB2 store from another container. The service is read-only over its data API, **not** immutable to machine or Fuseki administrators.

</details>
