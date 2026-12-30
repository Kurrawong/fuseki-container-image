#!/usr/bin/env bash
# Run only against disposable instances of the checked-out examples.
set -euo pipefail
cd "$(dirname "$0")"
root=$PWD
image=${IMAGE:?Set IMAGE to a local build of the 6.4.0-0 image}
umask 077
tmp=$(mktemp -d)
cid=''
vol=''
clean_instance() {
  if [[ -n $cid ]]; then docker rm -f "$cid" >/dev/null; cid=; fi
  if [[ -n $vol ]]; then docker volume rm "$vol" >/dev/null; vol=; fi
}
trap 'clean_instance; rm -rf "$tmp"' EXIT

# Expect an exact status or one of a small set. Do not follow redirects.
request() {
  local expected=$1 account=$2 path=$3 code
  shift 3
  local -a auth=()
  if [[ $account != anon ]]; then auth=(-u "$account:${secret[$account]}"); fi
  code=$(curl --max-time 8 -sS -o "$tmp/body" -w '%{http_code}' "${auth[@]}" "$@" "$base$path")
  if [[ " $expected " != *" $code "* ]]; then
    echo "$site: $account $path: expected $expected, got $code" >&2
    head -c 400 "$tmp/body" >&2; exit 1
  fi
}
ask() {
  local who=$1 pattern=$2 want=$3
  request 200 "$who" "/$site/query" -G --data-urlencode "query=ASK { $pattern }" -H 'Accept: application/sparql-results+json'
  jq -e ".boolean == $want" "$tmp/body" >/dev/null || { echo "Unexpected ASK result: $pattern ($who)" >&2; exit 1; }
}
triple='<https://example.org/test> <https://example.org/p> "marker" .'
graph='https://example.org/edition'
update=(-H 'Content-Type: application/sparql-update' --data "INSERT DATA { $triple }")
rdf=(-H 'Content-Type: text/turtle' --data "$triple")
# Use normal client requests on the service root, named endpoints and a directly named graph.
other_routes() {
  local who=$1 denied=$2 path
  for path in "/$site" "/$site/"; do
    request "$denied" "$who" "$path" "${update[@]}"
    request "$denied" "$who" "$path?default" -X PUT "${rdf[@]}"
    request "$denied" "$who" "$path" -X PUT -H 'Content-Type: application/trig' --data "<$graph> { $triple }"
  done
  request "$denied" "$who" "/$site/edition" -X PUT "${rdf[@]}"
  request "$denied" "$who" "/$site/upload" -F "file=@$root/../rdf/park.ttl;type=text/turtle"
  for path in '/' '/ds/query' '/$/server' '/$/datasets' '/$/datasets/' '/$/dataset-info'; do
    request "$denied" "$who" "$path"
  done
}

declare -A secret
for site in team catalogue editorial library; do
  accounts=(admin)
  case $site in team) accounts+=(member);; editorial) accounts+=(reader writer);; library) accounts+=(alice bob carol);; esac
  policy=$tmp/$site.ini
  cp "$site/shiro.ini" "$policy"
  for who in "${accounts[@]}"; do
    secret[$who]=$(openssl rand -hex 24)
    role=$who
    if [[ $site == library && $who != admin ]]; then role=member; fi
    printf '%s = %s, %s\n' "$who" "${secret[$who]}" "$role" >> "$policy"
  done
  # Only this disposable fixture: private 0700 parent, file directly mounted for UID 1000.
  chmod 444 "$policy"
  vol=$(docker volume create)
  mounts=(-v "$vol:/fuseki" -v "$root/$site/site.ttl:/site.ttl:ro" -e ASSEMBLER=/site.ttl)
  if [[ $site == catalogue ]]; then
    docker run --rm "${mounts[@]}" -v "$root/../rdf:/rdf:ro" "$image" build >/dev/null
  elif [[ $site == library ]]; then
    # As documented: build can't read graph rules, so name the store instead.
    mkdir "$tmp/rdf"
    printf '%s\n' '<https://example.org/a> <https://example.org/p> "public" <https://example.org/public> .' \
      '<https://example.org/a> <https://example.org/p> "staff" <https://example.org/staff> .' \
      '<https://example.org/a> <https://example.org/p> "default" .' > "$tmp/rdf/library.nq"
    chmod 755 "$tmp/rdf"; chmod 644 "$tmp/rdf/library.nq"
    docker run --rm -v "$vol:/fuseki" -v "$tmp/rdf:/rdf:ro" -e DATASET=/fuseki/databases/library "$image" build >/dev/null
  fi
  cid=$(docker run -d "${mounts[@]}" -v "$policy:/opt/fuseki/shiro.ini:ro" \
    -p 127.0.0.1::3030 -e FUSEKI_DATASET_INFO=true "$image")
  base=http://$(docker port "$cid" 3030/tcp)
  for ((i=0;i<60;i++)); do
    if curl -fsS --max-time 2 "$base/\$/ping" >/dev/null 2>&1; then break; fi
    sleep 1
  done
  request 200 anon '/$/ping'
  request 401 anon '/$/datasets' -u 'admin:not-the-provisioned-password'
  request 200 admin '/$/datasets'
  names="/$site"
  if [[ $site == library ]]; then names='/library /library-edit'; fi
  jq -e --arg names "$names" '[.datasets[]."ds.name"] | sort == ($names | split(" "))' "$tmp/body" >/dev/null
  request 200 admin '/$/dataset-info' -H 'Accept: application/json'
  other_routes anon 401
  if [[ $site == catalogue ]]; then
    ask anon 'GRAPH <https://example.org/catalog> { <https://example.org/park> <https://example.org/status> "open" }' true
    request 200 anon '/catalogue/query' -H 'Content-Type: application/sparql-query' --data 'ASK {}'
    for who in anon admin; do
      # Even the query URL is not a generic SPARQL/GSP write target.
      request 415 "$who" '/catalogue/query' "${update[@]}"
      request 405 "$who" '/catalogue/query?default' -X PUT "${rdf[@]}"
    done
    request 401 anon '/catalogue/update' "${update[@]}"
    request 401 anon '/catalogue/data?default' -X DELETE
    request 401 anon '/catalogue/update/' "${update[@]}"
    request 405 anon '/catalogue/query/' "${update[@]}"
    request 405 anon '/catalogue/query?default' -X DELETE
    request 400 admin '/catalogue' "${update[@]}"
    request 405 admin '/catalogue/data?default' -X PUT "${rdf[@]}"
    ask anon '<https://example.org/park> <http://www.w3.org/2000/01/rdf-schema#label> "Riverside park"' true
    ask anon "$triple" false
    ask anon "GRAPH <$graph> { $triple }" false
    ask anon 'GRAPH <https://example.org/catalog> { <https://example.org/park> <https://example.org/status> "open" }' true
  elif [[ $site == library ]]; then
    # Shiro admits every member; the assembler's lists decide who gets further.
    edit=(-H 'Content-Type: application/sparql-update' --data 'INSERT DATA { GRAPH <https://example.org/public> { <https://example.org/a> <https://example.org/p> "added" } }')
    for who in alice bob carol; do other_routes "$who" 403; done
    request 401 anon '/library/query' -G --data-urlencode 'query=ASK {}'
    request 401 anon '/library-edit/update' "${edit[@]}"
    for who in carol admin; do request 403 "$who" '/library/query' -G --data-urlencode 'query=ASK {}'; done
    for who in bob carol admin; do request 403 "$who" '/library-edit/update' "${edit[@]}"; done
    ask alice 'GRAPH <https://example.org/public> { ?s ?p "added" }' false
    request '200 204' alice '/library-edit/update' "${edit[@]}"
    ask bob 'GRAPH <https://example.org/public> { ?s ?p "added" }' true
    # What each person sees across the default graph, every named graph and their union.
    all='{ ?s ?p ?o } UNION { GRAPH ?g { ?s ?p ?o } } UNION { GRAPH <urn:x-arq:UnionGraph> { ?s ?p ?o } } UNION { GRAPH <urn:x-arq:DefaultGraph> { ?s ?p ?o } }'
    for check in 'alice added public staff' 'bob added public'; do
      who=${check%% *}
      request 200 "$who" '/library/query' -G --data-urlencode "query=SELECT DISTINCT ?o { $all }" -H 'Accept: application/sparql-results+json'
      jq -e --arg want "${check#* }" '[.results.bindings[].o.value] | sort == ($want | split(" "))' "$tmp/body" >/dev/null ||
        { echo "library: $who sees the wrong graphs" >&2; cat "$tmp/body" >&2; exit 1; }
    done
    ask bob 'GRAPH <https://example.org/staff> { ?s ?p ?o }' false
    request 200 bob '/library/query' -G --data-urlencode 'query=ASK FROM <https://example.org/staff> { ?s ?p ?o }' -H 'Accept: application/sparql-results+json'
    jq -e '.boolean == false' "$tmp/body" >/dev/null || { echo 'library: FROM exposed a hidden graph' >&2; exit 1; }
    for path in '/library-edit/query' '/library-edit'; do request 403 bob "$path" -G --data-urlencode 'query=ASK {}'; done
  else
    read_as=member; write_as=member
    if [[ $site == editorial ]]; then
      read_as=reader; write_as=writer
      for who in reader writer; do other_routes "$who" 403; done
      request 403 reader '/editorial/update' "${update[@]}"
      request 403 reader '/editorial/update/' "${update[@]}"
      request 403 reader '/editorial/data?default' -X PUT "${rdf[@]}"
      request 405 reader '/editorial/graphs?default' -X PUT "${rdf[@]}"
      request 415 reader '/editorial/query' "${update[@]}"
      request '403 404 405 415' reader '/editorial/query/' "${update[@]}"
      request '403 404 405' reader '/editorial/graphs/?default' -X PUT "${rdf[@]}"
      ask writer "$triple" false
    else
      other_routes member 403
    fi
    request 401 anon "/$site/query" -G --data-urlencode 'query=ASK {}'
    request 401 anon "/$site/update" "${update[@]}"
    request 401 anon "/$site/data?default" -X PUT "${rdf[@]}"
    ask "$read_as" "$triple" false
    request '200 204' "$write_as" "/$site/update" "${update[@]}"
    ask "$read_as" "$triple" true
    request '200 201 204' "$write_as" "/$site/data?graph=$graph" -X PUT "${rdf[@]}"
    ask "$read_as" "GRAPH <$graph> { $triple }" true
    gp=data; if [[ $site == editorial ]]; then gp=graphs; fi
    request 200 "$read_as" "/$site/$gp?graph=$graph" -H 'Accept: text/turtle'
    grep -q 'marker' "$tmp/body"
    request '200 204' admin "/$site/data?graph=$graph" -X DELETE
    ask "$read_as" "GRAPH <$graph> { $triple }" false
  fi
  clean_instance
  echo "$site: passed"
done
