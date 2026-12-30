# Catalogue: public data that nobody can edit online

Choose this when **anyone** may read your data and you update it by loading new files. If the data is private, or people need to edit it online, choose [team or editorial](../README.md) instead.

**Anyone will be able to download everything in this dataset, including every named graph.** Only put public data in it.

First, [set up and start the example](../README.md) with `SITE=catalogue`. This is the only example that loads data first: it uses the [sample park records](../../rdf/) unless you set `INPUT`. Then come back here.

The name `catalogue` and the `example.org` addresses are only examples. To use your own, see [Use it for your own data](../README.md#4-use-it-for-your-own-data).

## Who can do what

- **Anyone** can query `/catalogue/query` and use the health check at `/$/ping`.
- **Only the admin** can reach anything else.
- The published service has no way to change data at all.

## Check that anyone can read

No password needed. With the park sample, this should answer `true`. With your own files, ask about [a fact you know is in them](../../../docs/loader.md#ask-your-own-questions).

```bash
curl -fsS -G "$BASE/catalogue/query" -H 'Accept: application/sparql-results+json' \
  --data-urlencode 'query=ASK { GRAPH <https://example.org/catalog> { <https://example.org/park> <https://example.org/status> "open" } }'
# boolean: true. POST with Content-Type: application/sparql-query also works.
```

## Check that nobody can write

The number at the end of each line is the reply you should get:

```bash
curl -sS -o /dev/null -w '%{http_code}\n' -H 'Content-Type: application/sparql-update' \
  --data 'INSERT DATA { <https://example.org/s> <https://example.org/p> "new" }' "$BASE/catalogue/query"  # 415
curl -sS -o /dev/null -w '%{http_code}\n' -X PUT -H 'Content-Type: text/turtle' \
  --data '<https://example.org/s> <https://example.org/p> "new" .' "$BASE/catalogue?default"             # 401
curl -sS -o /dev/null -w '%{http_code}\n' "$BASE/\$/datasets"                                          # 401
```

- **415** means the query address doesn't accept changes.
- **401** means "sign in first".

Files: [what the server can do](site.ttl) · [who can do it](shiro.ini)

<details>
<summary>Before you make it public</summary>

At your web proxy:

- Allow only `GET` and `POST` to exactly `/catalogue/query`.
- Don't pass on `/$/…` (which includes the provenance page), everything under `/catalogue/`, or the web interface. Keep the health check internal.
- Limit how often people can ask, how big requests can be and how many run at once. Limit what the server can connect to.
- Keep admin access on a separate private route.

The server already stops queries after 10 seconds and blocks queries that call other servers (`SERVICE`). That helps, but isn't full protection.

</details>

<details>
<summary>Updating the data</summary>

1. Load the new data into a **separate database** (a new Docker volume), using this same `site.ttl` and the [loader](../../../docs/loader.md).
2. Check the new version.
3. Switch the proxy over to it.

Never write to a database that a running server is using. "Read-only" here means over the web: anyone who administers the machine or Fuseki can still change it.

</details>
