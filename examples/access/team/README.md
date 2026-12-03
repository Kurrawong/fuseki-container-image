# Team: a private shared notebook

Use this when teammates trust each other to edit **all** the RDF, but only the operator should create or delete services. You'll replace a named graph as a member, read it back and confirm the same account cannot administer Fuseki. If some teammates must not write, use the [editorial policy](../editorial/README.md) instead.

[Start with `SITE=team`](../README.md); no seed build is needed. [Assembler](site.ttl) · [Shiro policy](shiro.ini).

| Path | Operation | Access |
|---|---|---|
| `/team/query` | SPARQL query (GET or POST) | Member or admin |
| `/team/update` | SPARQL update (POST) | Member or admin |
| `/team/data?graph=…` or `?default` | Graph Store Protocol (GSP): fetch, append, replace or delete a graph | Member or admin |
| `/$/ping` | Health check | Anyone |
| Remaining paths, including `/$/datasets` | Administration / fallback | Admin only |

On this **disposable** service, put an observation into a named graph, then read it two ways. `PUT` replaces the **whole** selected graph:

```bash
as member -f -X PUT -H 'Content-Type: text/turtle' \
  --data '<https://example.org/plot> <https://example.org/status> "checked" .' \
  "$BASE/team/data?graph=https://example.org/survey"  # creates or replaces the graph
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

For a selective edit, append with `POST` and Turtle, or send a SPARQL update to `/team/update`. This is not a per-graph access policy: any member can query other graphs and remove their data.
