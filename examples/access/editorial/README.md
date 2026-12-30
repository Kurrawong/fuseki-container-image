# Editorial: some people publish, others only read

Choose this when some people should only read the data and others, or an automated job, should change it. If everyone can edit, use [team](../team/README.md). If nobody should edit online, use [catalogue](../catalogue/README.md).

First, [set up and start the example](../README.md) with `SITE=editorial`. Then come back here.

The name `editorial` and the `example.org` addresses are only examples. To use your own, see [Use it for your own data](../README.md#4-use-it-for-your-own-data).

## Who can do what

Give `reader` to people who only look, `writer` to whoever publishes, and `admin` only to the person running the server.

| Address | What it's for | Who can use it |
|---|---|---|
| `/editorial/query`, `/editorial/graphs?graph=…` | Reading | Reader, writer, admin |
| `/editorial/update`, `/editorial/data?graph=…` | Reading and changing data | Writer, admin |
| `/$/ping` | Health check | Anyone |
| Everything else, including `/$/datasets` and the web interface | Managing the server | Admin only |

**A writer can delete data**, but can't manage the server.

## Check that writers can publish and readers can't

This tries the same change as both people. The reader should be refused (403) and the writer should succeed (a number starting with 2). The reader should then be able to see the change.

```bash
publish() {
  as "$1" -o /dev/null -w '%{http_code}\n' -H 'Content-Type: application/sparql-update' \
    --data 'INSERT DATA { GRAPH <https://example.org/draft> { <https://example.org/article> <https://example.org/status> "ready" } }' \
    "$BASE/editorial/update"
}
publish reader   # 403
publish writer   # 2xx; the ASK below checks the effect
as reader -f -G "$BASE/editorial/query" --data-urlencode \
  'query=ASK { GRAPH <https://example.org/draft> { <https://example.org/article> <https://example.org/status> "ready" } }' \
  -H 'Accept: application/sparql-results+json'  # boolean: true
as reader -f -H 'Accept: text/turtle' "$BASE/editorial/graphs?graph=https://example.org/draft"  # contains "ready"
```

## Check the other ways in

Someone might be blocked at one address but not another, so test them all:

```bash
as reader -o /dev/null -w '%{http_code}\n' -X DELETE "$BASE/editorial/graphs?graph=https://example.org/draft"  # 405: read-only operation
as reader -o /dev/null -w '%{http_code}\n' -X DELETE "$BASE/editorial/data?graph=https://example.org/draft"    # 403: write permission required
as writer -o /dev/null -w '%{http_code}\n' "$BASE/\$/datasets"                                                # 403: not admin
as admin -f "$BASE/\$/datasets"                                                                               # lists /editorial
```

- **403** means "you're signed in, but not allowed".
- **405** means that address can't do this for anyone.

## If you change these rules

`graphs` and `data` look alike, but the difference matters: `graphs` can only read, while `data` can also write. The access rules only look at the **address**, not at whether a request would delete something. So:

- Never add anything that writes to the `graphs` address.
- Keep the last rule, which makes everything else admin-only.

In the rules file, the permissions are called `editorial:read` and `editorial:write`.

Files: [what the server can do](site.ttl) · [who can do it](shiro.ini)
