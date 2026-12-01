"""Inspect a single offline TDB2 assembler using ARQ (not Turtle text matching)."""
import hashlib
import json
import subprocess
from collections import defaultdict
from pathlib import Path
from urllib.parse import unquote, urlsplit

T = 'http://jena.apache.org/2016/tdb#'
X = 'http://jena.apache.org/text#'
G = 'http://jena.apache.org/geosparql#'
F = 'http://jena.apache.org/fuseki#'
A = 'http://www.w3.org/1999/02/22-rdf-syntax-ns#type'
PROPS = [T+'location', X+'directory', X+'index', G+'spatialIndexFile', G+'srsUri']
LINKS = [ns+'dataset' for ns in (F, X, G)]


def require(test, message):
    if not test:
        raise ValueError(message)


def filename(term):
    kind, value = term
    if kind == 'uri':
        u = urlsplit(value)
        require(u.scheme == 'file' and not (u.netloc or u.query or u.fragment), 'expected local file IRI')
        value = unquote(u.path)
    else:
        require(kind == 'literal', 'expected filename literal')
    require(value and value not in ('mem', ':memory:') and not value.startswith('--mem--'), 'expected persistent path')
    return Path(value).absolute().resolve()


def inspect(assembler):
    digest = hashlib.sha256(assembler.read_bytes()).hexdigest()
    predicates = ' '.join(f'<{p}>' for p in [A]+PROPS+LINKS)
    query = f'SELECT ?s ?p ?o WHERE {{ VALUES ?p {{ {predicates} }} ?s ?p ?o }}'
    result = subprocess.check_output(['sparql', '--data='+assembler.as_uri(), '--query=-', '--results=json'], input=query.encode())
    props = defaultdict(lambda: defaultdict(list))
    for row in json.loads(result)['results']['bindings']:
        s, p, o = (row[k] for k in 'spo')
        props[s['type'], s['value']][p['value']].append((o['type'], o['value']))

    def one(s, p, required=True):
        values = props[s].get(p, [])
        require(len(values) == 1 or (not required and not values), f'expected one {p} on {s}')
        return values[0] if values else None

    stores = [s for s in props if T+'location' in props[s]]
    wrappers = {s for s in props if any(p in props[s] for p in LINKS)}
    types = {s: {v for kind, v in props[s].get(A, []) if kind == 'uri'} for s in props}
    for s, ts in types.items():
        for ty, key in [(F+'Service', F+'dataset'), (X+'TextDataset', X+'dataset'),
                        (G+'GeosparqlDataset', G+'dataset'), (G+'geosparqlDataset', G+'dataset'),
                        (T+'DatasetTDB', T+'location'), (T+'DatasetTDB2', T+'location')]:
            if ty in ts:
                one(s, key)
    if not stores and not wrappers:
        require(all(('uri', F+'Service') not in v.get(A, []) for v in props.values()), 'missing service dataset')
        require(any(('uri', F+'Server') in v.get(A, []) for v in props.values()), 'not a server-only assembler or TDB2 store')
        return {'assembler_sha256': digest}
    require(len(stores) == 1, 'expected exactly one TDB2 store')
    store, = stores
    require(types[store] & {T+'DatasetTDB', T+'DatasetTDB2'}, 'location is not on a typed TDB2 dataset')
    require(store not in wrappers, 'TDB2 store cannot also wrap a dataset')
    config = {'assembler_sha256': digest, 'dataset': filename(one(store, T+'location'))}
    index_nodes = {s for s in wrappers if any(ns+'dataset' in props[s] for ns in (G, X))}
    paths = []
    for s in wrappers:
        service = F+'dataset' in props[s]
        seen = set()
        while s != store:
            require(s not in seen, 'cycle in dataset wrappers')
            seen.add(s)
            links = [p for p in LINKS if p in props[s]]
            require(len(links) == 1, 'ambiguous or unsupported dataset wrapper')
            s = one(s, links[0])
        paths.append(seen)
        require(not service or index_nodes <= seen, 'service dataset does not select all index wrappers')
    require(not index_nodes or any(index_nodes <= path for path in paths), 'ambiguous independent index wrappers')
    for ns in (X, G):
        nodes = [s for s in props if ns+'dataset' in props[s]]
        require(len(nodes) <= 1, 'ambiguous index assembler')
        if not nodes:
            continue
        node, = nodes
        if ns == X:
            index = one(node, X+'index')
            require(X+'TextDataset' in types[node] and X+'TextIndexLucene' in types.get(index, set()), 'expected a Lucene text dataset')
            config['text'] = filename(one(index, X+'directory'))
        else:
            config['geo'] = True
            term = one(node, G+'spatialIndexFile', False)
            if term:
                require(term[0] == 'literal', 'spatialIndexFile must be a filename literal')
                config['index'] = filename(term)
            term = one(node, G+'srsUri', False)
            if term:
                require(term[0] == 'uri', 'srsUri must be an IRI')
                config['srs'] = term[1]
    return config
