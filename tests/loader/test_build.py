"""Run with python3 -m unittest discover -s tests/loader (requires Jena on PATH)."""
import gzip
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

BUILD = Path(__file__).resolve().parents[2]/'docker/build.sh'
P = 'http://example.org/'


class OfflineBuild(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        self.rdf = self.base/'rdf'
        self.rdf.mkdir()
        self.db = self.base/'store'
        self.asm = self.base/'config.ttl'
        self.asm.write_text('@prefix t: <http://jena.apache.org/2016/tdb#> .\n'
                            '@prefix f: <http://jena.apache.org/fuseki#> .\n'
                            '@prefix g: <http://jena.apache.org/geosparql#> .\n'
                            '[] f:dataset [ g:dataset [ a t:DatasetTDB2; t:location "store" ] ] .')

    def build(self, ok=True, **opts):
        env = dict(os.environ, FUSEKI_BASE=str(self.base), RDF_DIR=str(self.rdf), THREADS='2', **opts)
        result = subprocess.run([BUILD], cwd=self.base, env=env, capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode == 0, ok, result.stderr+result.stdout)

    def test_mix(self):
        (self.rdf/"a #!' .ttl.gz").write_bytes(gzip.compress(b'<item> <http://example.org/p> "v" .'))
        (self.rdf/'a.nq').write_text(f'<{P}s> <{P}p> <{P}o> <{P}original> .\n<{P}s> <{P}p> "default" .')
        (self.rdf/'ignored.txt').write_bytes(b'\0bad')
        self.build(GRAPH=P+'target', STATS='1', COMPRESS='1')
        generation = (self.db/'generation.json').read_bytes()
        self.assertEqual(len(json.loads(generation)['inputs']), 2)
        dump = gzip.decompress((self.db/'export.nq.gz').read_bytes()).decode()
        self.assertIn(f'<{P}original> .', dump)
        self.assertIn(f'"v" <{P}target> .', dump)
        self.assertIn('"default" .', dump)
        self.assertIn((self.rdf/'item').as_uri(), dump)
        self.assertTrue(list(self.db.glob('Data-*/stats.opt')))
        self.build(False)
        self.build(SKIP_LOAD='1', STATS='1')
        self.assertEqual(generation, (self.db/'generation.json').read_bytes())
        self.assertTrue(list(self.db.glob('maintenance-*.json')))

    def test_xloader(self):
        (self.rdf/'data.nt').write_text(f'<{P}s> <{P}p> "x" .')
        self.build(USE_XLOADER='1', GRAPH=P+'graph', COMPRESS='1')
        self.assertIn(f'<{P}graph> .', gzip.decompress((self.db/'export.nq.gz').read_bytes()).decode())

    @unittest.skipUnless((Path(os.environ.get('FUSEKI_HOME', '/opt/fuseki'))/'fuseki-server.jar').is_file(), 'requires Fuseki jar')
    def test_text_and_spatial(self):
        self.asm.write_text('''
          PREFIX t: <http://jena.apache.org/2016/tdb#>
          PREFIX x: <http://jena.apache.org/text#>
          PREFIX g: <http://jena.apache.org/geosparql#>
          PREFIX f: <http://jena.apache.org/fuseki#>
          [] a f:Service; f:dataset [ a g:GeosparqlDataset; g:dataset <#text>;
               g:spatialIndexFile "store/spatial.index"; g:srsUri <http://example.org/srs> ] .
          <#text> a x:TextDataset; x:dataset [ a t:DatasetTDB2; t:location "store" ];
            x:index [ a x:TextIndexLucene; x:directory "lucene"; x:entityMap <#map> ] .\n          <#map> a x:EntityMap;
              x:entityField "uri"; x:defaultField "label"; x:map ([ x:field "label"; x:predicate <http://example.org/label> ]) .''')
        # Isolate the spatial wrapper, shipped/tested separately. Exercise the real Jena text indexer.
        spatial = self.base/'spatial-index'
        spatial.write_text('#!/bin/sh\nset -eu\ntest "$1" = --dataset; test "$2" = "$PWD/store"; test "$3" = --index\ntest "$5" = --srs; test "$6" = http://example.org/srs\necho index > "$4"\n')
        spatial.chmod(0o755)
        (self.rdf/'in.ttl').write_text(f'<{P}subject> <{P}label> "match me" .')
        opts = {'PATH': str(self.base)+':'+os.environ['PATH']}
        self.build(**opts)
        self.assertTrue(list((self.base/'lucene').glob('segments_*')))
        self.build(SKIP_LOAD='1', **opts)
        self.assertEqual((self.db/'spatial.index').read_text(), 'index\n')
        self.assertTrue(list(self.base.glob('lucene.before-*')))

    def test_invalid(self):
        for payload in (gzip.compress(b'# even in comments \0'), gzip.compress(b'bad turtle.'), b'not gzip'):
            (self.rdf/'input.ttl.gz').write_bytes(payload)
            self.build(False)
            self.assertFalse(self.db.exists())

    def test_refuses_unsafe_index(self):
        (self.rdf/'safe.nt').touch()
        self.build(False, SPATIAL='1', SPATIAL_INDEX_FILE=str(self.db/'Data-0001/nodes.dat'))
        self.assertFalse(self.db.exists())

    def test_invalid_after_valid_input(self):
        (self.rdf/'a.nt').write_text(f'<{P}s> <{P}p> "ok" .')
        (self.rdf/'z.trig').write_text('invalid document')
        self.build(False)
        self.assertFalse(self.db.exists())

    def test_ambiguous(self):
        (self.rdf/'a.ttl').touch()
        with self.asm.open('a') as fp:
            fp.write('\n [] t:location "another" .')
        self.build(False)
        self.assertFalse(self.db.exists())
