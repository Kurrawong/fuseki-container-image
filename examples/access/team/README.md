# Team: a private shared notebook

Choose this when everyone on the team can be trusted to edit **all** the data, but only the admin should manage the server. If some people should only read, use [editorial](../editorial/README.md) instead.

First, [set up and start the example](../README.md) with `SITE=team`. Then come back here.

The name `team` and the `example.org` addresses are only examples. To use your own, see [Use it for your own data](../README.md#4-use-it-for-your-own-data).

## Who can do what

| Address | What it's for | Who can use it |
|---|---|---|
| `/team/query` | Asking questions (SPARQL query) | Members and admin |
| `/team/update` | Changing data (SPARQL update) | Members and admin |
| `/team/data?graph=…` or `?default` | Fetching, adding to, replacing or deleting a whole graph | Members and admin |
| `/$/ping` | Health check | Anyone |
| Everything else, including `/$/datasets` | Managing the server | Admin only |

These rules cover the whole dataset. **Any member can read and delete anything in it**; you can't protect single graphs this way.

## Check what a member can do

This saves a fact, asks for it back, then downloads the graph. The second command should answer `true`.

**Careful:** `PUT` replaces the **whole** graph. Only try this on your test server.

```bash
as member -f -X PUT -H 'Content-Type: text/turtle' \
  --data '<https://example.org/plot> <https://example.org/status> "checked" .' \
  "$BASE/team/data?graph=https://example.org/survey"  # creates or replaces the graph
as member -f -G "$BASE/team/query" --data-urlencode \
  'query=ASK { GRAPH <https://example.org/survey> { <https://example.org/plot> <https://example.org/status> "checked" } }' \
  -H 'Accept: application/sparql-results+json'        # boolean: true
as member -f -H 'Accept: text/turtle' "$BASE/team/data?graph=https://example.org/survey"
```

To add data without replacing the graph, use `POST` instead of `PUT`, or send a SPARQL update to `/team/update`.

## Check what's blocked

```bash
curl -sS -o /dev/null -w '%{http_code}\n' -G "$BASE/team/query" --data-urlencode 'query=ASK {}'  # 401
as member -o /dev/null -w '%{http_code}\n' "$BASE/\$/datasets"  # 403
as admin -f "$BASE/\$/datasets"                                # lists /team
```

- **401** means "sign in first": strangers can't query.
- **403** means "you're signed in, but not allowed": members can't manage the server.

Files: [what the server can do](site.ttl) · [who can do it](shiro.ini)
