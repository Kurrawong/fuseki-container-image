# Team: a private shared notebook

[Start with `SITE=team`](../README.md). Use this when teammates trust each other to edit **all** the RDF, but should not be able to create or delete services. [Assembler](site.ttl) · [Shiro policy](shiro.ini).

| Path | Operation | Access |
|---|---|---|
| `/team/query` | SPARQL query (GET or POST) | Member or admin |
| `/team/update` | SPARQL update (POST) | Member or admin |
| `/team/data?graph=…` or `?default` | Graph Store Protocol (GSP): fetch, append, replace or delete a graph | Member or admin |
| `/$/ping` | Health check | Anyone |
| Remaining paths, including `/$/datasets` | Administration / fallback | Admin only |

Put a source observation into a **named graph**, then read it two ways:

```bash
as member -f -X PUT -H 'Content-Type: text/turtle' \
  --data '<https://example.org/plot> <https://example.org/status> "checked" .' \
  "$BASE/team/data?graph=https://example.org/survey"  # creates the graph (201 on first PUT)
as member -f -G "$BASE/team/query" --data-urlencode \
  'query=ASK { GRAPH <https://example.org/survey> { <https://example.org/plot> <https://example.org/status> "checked" } }' \
  -H 'Accept: application/sparql-results+json'        # boolean: true
as member -f -H 'Accept: text/turtle' "$BASE/team/data?graph=https://example.org/survey"
```

```bash
curl -sS -o /dev/null -w '%{http_code}\n' -G "$BASE/team/query" --data-urlencode 'query=ASK {}'  # 401
as member -o /dev/null -w '%{http_code}\n' "$BASE/\$/datasets"  # 403
as admin -f "$BASE/\$/datasets"                                # lists /team
```

`PUT` replaces the **whole selected graph**. Use `POST` with Turtle to append, or `POST` a SPARQL update to `/team/update` for a selective edit. This is not a graph-sharing ACL: any member can query other graphs and remove their data. Split read/write duties with the [editorial policy](../editorial/README.md) instead.
