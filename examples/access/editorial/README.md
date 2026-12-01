# Editorial: publish changes without handing out admin access

[Start with `SITE=editorial`](../README.md). Give an analyst `reader`, a publishing job `writer`, and only the operator `admin`. A writer can **delete RDF**, but cannot manage the server. [Assembler](site.ttl) · [Shiro policy](shiro.ini).

| Routes | Required permission | Granted to |
|---|---|---|
| `/editorial/query`, `/editorial/graphs?graph=…` | `editorial:read` — query or read-only GSP | Reader, writer, admin |
| `/editorial/update`, `/editorial/data?graph=…` | `editorial:write` — SPARQL update or read/write GSP | Writer, admin |
| UI, `/$/datasets`, service root, unlisted paths | `admin` **role** | Admin only (except anonymous `/$/ping`) |

Use the same update as two different users. An authenticated reader is refused; a writer can publish:

```bash
publish() {
  as "$1" -o /dev/null -w '%{http_code}\n' -H 'Content-Type: application/sparql-update' \
    --data 'INSERT DATA { GRAPH <https://example.org/draft> { <https://example.org/article> <https://example.org/status> "ready" } }' \
    "$BASE/editorial/update"
}
publish reader   # 403
publish writer   # 204
as reader -f -G "$BASE/editorial/query" --data-urlencode \
  'query=ASK { GRAPH <https://example.org/draft> { <https://example.org/article> <https://example.org/status> "ready" } }' \
  -H 'Accept: application/sparql-results+json'  # boolean: true
as reader -f -H 'Accept: text/turtle' "$BASE/editorial/graphs?graph=https://example.org/draft"  # contains "ready"
```

Try the alternate routes rather than trusting a successful login:

```bash
as reader -o /dev/null -w '%{http_code}\n' -X DELETE "$BASE/editorial/graphs?graph=https://example.org/draft"  # 405: read-only operation
as reader -o /dev/null -w '%{http_code}\n' -X DELETE "$BASE/editorial/data?graph=https://example.org/draft"    # 403: write permission required
as writer -o /dev/null -w '%{http_code}\n' "$BASE/\$/datasets"                                                # 403: not admin
as admin -f "$BASE/\$/datasets"                                                                               # lists /editorial
```

The two GSP names are intentional. The `perms` filter checks a permission **on a URL**, not whether a `PUT` or `DELETE` would be safe. Readers can reach `graphs` because its Fuseki operation is `gsp-r`, never `gsp-rw`. Don't add a write operation at that same name or relax the admin-only fallback.
