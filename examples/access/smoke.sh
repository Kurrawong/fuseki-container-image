#!/usr/bin/env bash
# Run only against disposable instances of the checked-out examples.
# Tests every example, or just the ones named: smoke.sh team library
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
  request 200 "$who" "/$ds/query" -G --data-urlencode "query=ASK { $pattern }" -H 'Accept: application/sparql-results+json'
  jq -e ".boolean == $want" "$tmp/body" >/dev/null || { echo "Unexpected ASK result: $pattern ($who)" >&2; exit 1; }
}
# Nothing from a hidden graph may appear in an anonymous answer.
hidden() {
  request 200 anon "/$ds/query" -G --data-urlencode "query=$1"
  if grep -qE 'hidden|/staff|/new' "$tmp/body"; then echo "$site: hidden graph exposed by: $1" >&2; exit 1; fi
}
triple='<https://example.org/test> <https://example.org/p> "marker" .'
graph='https://example.org/edition'
update=(-H 'Content-Type: application/sparql-update' --data "INSERT DATA { $triple }")
rdf=(-H 'Content-Type: text/turtle' --data "$triple")
# Use normal client requests on the service root, named endpoints and a directly named graph.
other_routes() {
  local who=$1 denied=$2 path
  for path in "/$ds" "/$ds/"; do
    request "$denied" "$who" "$path" "${update[@]}"
    request "$denied" "$who" "$path?default" -X PUT "${rdf[@]}"
    request "$denied" "$who" "$path" -X PUT -H 'Content-Type: application/trig' --data "<$graph> { $triple }"
  done
  request "$denied" "$who" "/$ds/edition" -X PUT "${rdf[@]}"
  request "$denied" "$who" "/$ds/upload" -F "file=@$root/../rdf/park.ttl;type=text/turtle"
  for path in '/' '/ds/query' '/$/server' '/$/datasets' '/$/datasets/' '/$/dataset-info'; do
    request "$denied" "$who" "$path"
  done
}

declare -A secret
sites=("$@")
if ((${#sites[@]} == 0)); then sites=(team catalogue editorial multiple-datasets library); fi
for site in "${sites[@]}"; do
  # The dataset's name, where it differs from the example's folder.
  case $site in team|multiple-datasets) ds=projects;; editorial) ds=articles;; *) ds=$site;; esac
  accounts=(admin)
  case $site in team) accounts+=(member);; editorial) accounts+=(reader writer);; multiple-datasets) accounts+=(researcher editor);; library) accounts+=(member);; esac
  policy=$tmp/$site.ini
  cp "$site/shiro.ini" "$policy"
  for who in "${accounts[@]}"; do
    secret[$who]=$(openssl rand -hex 24)
    printf '%s = %s, %s\n' "$who" "${secret[$who]}" "$who" >> "$policy"
  done
  # Only this disposable fixture: private 0700 parent, file directly mounted for UID 1000.
  chmod 444 "$policy"
  vol=$(docker volume create)
  mounts=(-v "$vol:/fuseki" -v "$root/$site/site.ttl:/site.ttl:ro" -e ASSEMBLER=/site.ttl)
  if [[ $site == catalogue ]]; then
    docker run --rm "${mounts[@]}" -v "$root/../rdf:/rdf:ro" "$image" build >/dev/null
  elif [[ $site == library ]]; then
    # As documented: build can't read a list of public graphs, so name the store instead.
    mkdir "$tmp/rdf"
    cat > "$tmp/rdf/library.trig" <<'EOF'
PREFIX ex: <https://example.org/>
ex:a ex:p "hidden-default" .
ex:books { ex:a ex:p "book" ; ex:next ex:b . }
ex:events { ex:a ex:p "event" . }
ex:staff { ex:a ex:p "hidden-staff" ; ex:next ex:hidden-1 ; ex:items ( "hidden-item" ) . ex:hidden-1 ex:next ex:hidden-2 . }
EOF
    chmod 755 "$tmp/rdf"; chmod 644 "$tmp/rdf/library.trig"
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
  names="/$ds"
  case $site in library) names='/library /library-public';; multiple-datasets) names='/articles /projects';; esac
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
  elif [[ $site == multiple-datasets ]]; then
    for who in researcher editor; do other_routes "$who" 403; done
    for name in projects articles; do
      request 401 anon "/$name/query" -G --data-urlencode 'query=ASK {}'
      request 401 anon "/$name/update" "${update[@]}"
    done
    request 403 editor '/projects/query' -G --data-urlencode 'query=ASK {}'
    request 403 editor '/projects/update' "${update[@]}"
    request 403 researcher '/articles/update' "${update[@]}"
    # An edit to one dataset must not appear in the other.
    request '200 204' researcher '/projects/update' "${update[@]}"
    ask researcher "$triple" true
    ds=articles
    ask researcher "$triple" false
    request '200 204' editor '/articles/update' "${update[@]}"
    ask researcher "$triple" true
    ask editor "$triple" true
  elif [[ $site == library ]]; then
    other_routes member 403
    request 401 anon '/library/query' -G --data-urlencode 'query=ASK {}'
    request 401 anon '/library/update' "${update[@]}"
    request 403 member '/library/update' "${update[@]}"
    for path in /library-public /library-public/ /library-public/update /library-public/data; do
      request 401 anon "$path" "${update[@]}"
      request 401 anon "$path" -G --data-urlencode 'query=ASK {}'
    done
    request 415 anon '/library-public/query' "${update[@]}"
    request 405 anon '/library-public/query?default' -X PUT "${rdf[@]}"
    ask member 'GRAPH <https://example.org/staff> { ?s ?p "hidden-staff" }' true
    ds=library-public
    for name in book event; do ask anon "GRAPH ?g { ?s ?p \"$name\" }" true; done
    # Ask in many different ways: none may show a hidden graph.
    ex=https://example.org
    for pattern in '?s ?p ?o' "?s !<$ex/none> ?o" "?s <$ex/next>+ ?o" "<$ex/a> <$ex/next>* ?o" '?s <http://jena.apache.org/ARQ/list#member> ?o'; do
      for where in "$pattern" "GRAPH ?g { $pattern }" "GRAPH <$ex/staff> { $pattern }" "GRAPH <urn:x-arq:UnionGraph> { $pattern }" "GRAPH <urn:x-arq:DefaultGraph> { $pattern }"; do
        for from in '' "FROM <$ex/staff>" 'FROM <urn:x-arq:UnionGraph>'; do hidden "SELECT * $from { $where }"; done
      done
    done
    hidden "DESCRIBE <$ex/a>"
    hidden 'DESCRIBE ?s { GRAPH ?g { ?s ?p ?o } }'
    # Edits to a listed graph appear; a new graph stays private.
    request '200 204' admin '/library/update' -H 'Content-Type: application/sparql-update' \
      --data "INSERT DATA { GRAPH <$ex/books> { <$ex/a> <$ex/p> \"added\" } GRAPH <$ex/new> { <$ex/a> <$ex/p> \"hidden-new\" } }"
    ask anon "GRAPH <$ex/books> { ?s ?p \"added\" }" true
    hidden 'SELECT * { GRAPH ?g { ?s ?p ?o } }'
  else
    read_as=member; write_as=member
    if [[ $site == editorial ]]; then
      read_as=reader; write_as=writer
      for who in reader writer; do other_routes "$who" 403; done
      request 403 reader '/articles/update' "${update[@]}"
      request 403 reader '/articles/update/' "${update[@]}"
      request 403 reader '/articles/data?default' -X PUT "${rdf[@]}"
      request 405 reader '/articles/graphs?default' -X PUT "${rdf[@]}"
      request 415 reader '/articles/query' "${update[@]}"
      request '403 404 405 415' reader '/articles/query/' "${update[@]}"
      request '403 404 405' reader '/articles/graphs/?default' -X PUT "${rdf[@]}"
      ask writer "$triple" false
    else
      other_routes member 403
    fi
    request 401 anon "/$ds/query" -G --data-urlencode 'query=ASK {}'
    request 401 anon "/$ds/update" "${update[@]}"
    request 401 anon "/$ds/data?default" -X PUT "${rdf[@]}"
    ask "$read_as" "$triple" false
    request '200 204' "$write_as" "/$ds/update" "${update[@]}"
    ask "$read_as" "$triple" true
    request '200 201 204' "$write_as" "/$ds/data?graph=$graph" -X PUT "${rdf[@]}"
    ask "$read_as" "GRAPH <$graph> { $triple }" true
    gp=data; if [[ $site == editorial ]]; then gp=graphs; fi
    request 200 "$read_as" "/$ds/$gp?graph=$graph" -H 'Accept: text/turtle'
    grep -q 'marker' "$tmp/body"
    request '200 204' admin "/$ds/data?graph=$graph" -X DELETE
    ask "$read_as" "GRAPH <$graph> { $triple }" false
  fi
  clean_instance
  echo "$site: passed"
done
