"""Run with python3 -m unittest discover -s tests/loader (requires Jena on PATH)."""
import datetime
import fcntl
import gzip
import hashlib
import json
import os
import shutil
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

    def build(self, ok=True, entry=None, **opts):
        env = {**os.environ, 'FUSEKI_BASE': str(self.base), 'RDF_DIR': str(self.rdf), 'THREADS': '2', **opts}
        cmd = [BUILD]
        if entry:
            env['FUSEKI_HOME'] = str(BUILD.parent)
            cmd = [BUILD.parent/'entrypoint.sh', entry]
        result = subprocess.run(cmd, cwd=self.base, env=env, capture_output=True, text=True, check=False)
        self.assertEqual(result.returncode == 0, ok, result.stderr+result.stdout)
        self.events = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertTrue(all(len(line.encode()) <= 4096 for line in result.stdout.splitlines()))
        self.assertEqual(len({e['run_id'] for e in self.events}), 1)
        self.assertEqual([e['seq'] for e in self.events], list(range(1, len(self.events)+1)))
        self.assertEqual(self.events[0]['event'], 'run_started')
        self.assertEqual(self.events[-1]['event'], 'run_finished')
        self.assertEqual(self.events[-1]['outcome'], 'success' if ok else 'failure')
        self.assertEqual(self.events[-1]['exit_code'], result.returncode)
        opened = None
        for event in self.events:
            self.assertEqual(event['v'], 1)
            self.assertEqual(datetime.datetime.fromisoformat(event['ts']).utcoffset(), datetime.timedelta())
            if event['event'] == 'stage_started':
                self.assertIsNone(opened)
                opened = event['stage']
            elif event['event'] in ('stage_finished', 'stage_failed'):
                self.assertEqual(opened, event['stage'])
                self.assertGreaterEqual(event['elapsed_ms'], 0)
                opened = None
            elif event['event'] == 'stage_skipped':
                self.assertIsNone(opened)
        self.assertIsNone(opened)
        return result

    def test_single_bulk_load_across_128_files(self):
        # Inputs 000 and 128 reuse a blank-node label in different documents.
        for i in range(128):
            (self.rdf/f'{i:03}.nt').write_text(f'_:same <{P}p> "{i}" .\n')
        (self.rdf/'128.nq').write_text(f'_:same <{P}p> "128" <{P}g> .\n')
        calls = self.base/'loader-calls'
        java = self.base/'java'
        java.write_text('#!/bin/sh\nfor arg do\n  case "$arg" in\n'
                        '    @*) if grep -qx tdb2.tdbloader "${arg#@}"; then echo load >> "$CALLS"; fi ;;\n'
                        '    tdb2.tdbloader) echo load >> "$CALLS" ;;\n  esac\ndone\nexec "$REAL_JAVA" "$@"\n')
        java.chmod(0o755)
        self.build(CALLS=str(calls), JAVA=str(java), REAL_JAVA=shutil.which('java'))
        self.assertEqual(calls.read_text().splitlines(), ['load'])
        query = f'ASK {{ ?a <{P}p> "0" . GRAPH <{P}g> {{ ?b <{P}p> "128" }} FILTER (?a != ?b) }}'
        result = subprocess.check_output(['tdb2.tdbquery', '--loc='+str(self.db), '--query=-', '--results=JSON'],
                                         input=query, text=True)
        self.assertTrue(json.loads(result)['boolean'])

    def test_mix(self):
        (self.rdf/"a #!' .ttl.gz").write_bytes(gzip.compress(b'<item> <http://example.org/p> "v" .'))
        (self.rdf/'a.nq').write_text(f'<{P}s> <{P}p> <{P}o> <{P}original> .\n<{P}s> <{P}p> "default" .')
        (self.rdf/'ignored.txt').write_bytes(b'\0bad')
        self.build(GRAPH=P+'target', STATS='1', COMPRESS='1')
        generation = (self.db/'generation.json').read_bytes()
        run = self.events[0]['run_id']
        receipt = json.loads(generation)
        self.assertEqual(receipt['run_id'], run)
        self.assertEqual(receipt['receipt_version'], 2)
        self.assertEqual(receipt['input_count'], 2)
        manifest = (self.db/'generation-inputs.jsonl').read_bytes()
        rows = [json.loads(line) for line in manifest.splitlines()]
        self.assertEqual(receipt['input_preview'], rows)
        for row, source in zip(rows, sorted(self.rdf.glob('a*')), strict=True):
            decoded = source.read_bytes()
            if source.suffix == '.gz':
                decoded = gzip.decompress(decoded)
            self.assertEqual(row['source'], str(source))
            self.assertEqual(row['decoded_bytes'], len(decoded))
            self.assertEqual(row['sha256_decoded'], hashlib.sha256(decoded).hexdigest())
        done = next(e for e in self.events if e.get('stage') == 'preflight' and e['event'] == 'stage_finished')
        self.assertEqual(done['files_done'], 2)
        self.assertEqual(done['decoded_bytes'], sum(r['decoded_bytes'] for r in rows))
        self.assertEqual(done['decoded_bytes'], receipt['total_decoded_bytes'])
        dump = gzip.decompress((self.db/'export.nq.gz').read_bytes()).decode()
        self.assertIn(f'<{P}original> .', dump)
        self.assertIn(f'"v" <{P}target> .', dump)
        self.assertIn('"default" .', dump)
        self.assertIn((self.rdf/'item').as_uri(), dump)
        self.assertTrue(list(self.db.glob('Data-*/stats.opt')))
        self.build(False)
        self.build(SKIP_LOAD='1', STATS='1')
        self.assertEqual(generation, (self.db/'generation.json').read_bytes())
        self.assertEqual(manifest, (self.db/'generation-inputs.jsonl').read_bytes())
        maintenance = self.events[0]['run_id']
        self.assertNotEqual(run, maintenance)
        maintained = json.loads((self.db/f'maintenance-{maintenance}.json').read_text())
        self.assertEqual(maintained['run_id'], maintenance)
        self.assertEqual(maintained['receipt_version'], 1)
        self.assertIsNone(maintained['loader'])
        self.assertIsNone(maintained['graph'])
        skipped = {e['stage']: e['reason'] for e in self.events if e['event'] == 'stage_skipped'}
        self.assertEqual(skipped['preflight'], 'skip_load')
        self.assertEqual(skipped['export'], 'disabled')

    def test_xloader(self):
        (self.rdf/'data.nt').write_text(f'<{P}s> <{P}p> "x" .')
        (self.rdf/'named.nq').write_text(f'<{P}n> <{P}p> "named" <{P}original> .\n')
        self.build(USE_XLOADER='1', GRAPH=P+'graph', COMPRESS='1')
        dump = gzip.decompress((self.db/'export.nq.gz').read_bytes()).decode()
        self.assertIn(f'<{P}graph> .', dump)
        self.assertIn(f'"named" <{P}original> .', dump)

    def test_stats_graph_selection(self):
        (self.rdf/'input.nq').write_text(
            f'<{P}s> <{P}defaultOnly> "d" .\n'
            f'<{P}s> <{P}shared> "d" .\n'
            f'<{P}s> <{P}shared> "d" <{P}g1> .\n'
            f'<{P}s> <{P}named1> "n1" <{P}g1> .\n'
            f'<{P}s> <{P}named1> "n1" <{P}g2> .\n'
            f'<{P}s> <{P}named2> "n2" <{P}g2> .\n')
        self.build()
        stats = next(self.db.glob('Data-*/stats.opt'))
        for graph, predicates, count in (
            ('combined', ('defaultOnly', 'shared', 'named1', 'named2'), 4),
            ('default', ('defaultOnly', 'shared'), 2),
            ('union', ('shared', 'named1', 'named2'), 3),
            (P+'g1', ('shared', 'named1'), 2),
            (f'{P}g1 {P}g2', ('shared', 'named1', 'named2'), 3),
            (f'default {P}g1', ('defaultOnly', 'shared', 'named1'), 3),
            (f'default union {P}g1', ('defaultOnly', 'shared', 'named1', 'named2'), 4),
        ):
            with self.subTest(graph=graph):
                if graph == 'combined':
                    receipt = self.db/'generation.json'
                else:
                    self.build(SKIP_LOAD='true', STATS='true', STATS_GRAPH=graph)
                    receipt = self.db/f"maintenance-{self.events[0]['run_id']}.json"
                text = stats.read_text()
                self.assertIn(f'(count {count})', text)
                self.assertEqual({p for p in ('defaultOnly', 'shared', 'named1', 'named2') if f'<{P}{p}>' in text},
                                 set(predicates))
                self.assertEqual(json.loads(receipt.read_text())['stats_graph'], graph)
        self.build(False, SKIP_LOAD='true', STATS_GRAPH=f'{P}g1 relative')
        self.assertEqual(self.events[-2]['reason'], 'invalid_stats_graph')

    def test_stats_opt_out(self):
        (self.rdf/'input.nt').write_text(f'<{P}s> <{P}p> "s" .\n')
        self.build(STATS='false', STATS_GRAPH='ignored')
        self.assertFalse(list(self.db.glob('Data-*/stats.opt')))
        receipt = json.loads((self.db/'generation.json').read_text())
        self.assertFalse(receipt['stats'])
        self.assertIsNone(receipt['stats_graph'])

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
        lucene = self.base/'lucene'
        for path in (lucene/'spatial.index', lucene, lucene.parent):
            self.build(False, SPATIAL_INDEX_FILE=str(path), **opts)
            self.assertEqual(self.events[-1]['reason'], 'overlapping_index_paths')
            self.assertFalse(list(self.db.glob('Data-*')))
            self.assertFalse(lucene.exists())
        self.build(**opts)
        self.assertTrue(list(lucene.glob('segments_*')))
        snapshot = {p.name: p.read_bytes() for p in lucene.iterdir()}
        self.build(False, SKIP_LOAD='true', SPATIAL_INDEX_FILE=str(lucene/'spatial.index'), **opts)
        self.assertEqual(self.events[-1]['reason'], 'overlapping_index_paths')
        self.assertEqual(snapshot, {p.name: p.read_bytes() for p in lucene.iterdir()})
        self.assertFalse(list(self.base.glob('lucene.before-*')))
        self.assertFalse(list(self.db.glob('maintenance-*.json')))
        assembler = self.asm.read_text()
        self.asm.write_text(assembler.replace('store/spatial.index', 'lucene/spatial.index'))
        (lucene/'spatial.index').write_bytes(b'configured index')
        self.build(False, SKIP_LOAD='true', TEXT='true', SPATIAL='false',
                   SPATIAL_INDEX_FILE=str(self.base/'elsewhere.index'), **opts)
        self.assertEqual(self.events[-1]['reason'], 'overlapping_index_paths')
        self.assertEqual((lucene/'spatial.index').read_bytes(), b'configured index')
        self.assertFalse(list(self.base.glob('lucene.before-*')))
        self.assertFalse(list(self.db.glob('maintenance-*.json')))
        self.asm.write_text(assembler)
        (lucene/'spatial.index').unlink()
        self.build(SKIP_LOAD='1', **opts)
        self.assertEqual((self.db/'spatial.index').read_text(), 'index\n')
        self.assertTrue(list(self.base.glob('lucene.before-*')))
        receipt = json.loads((self.db/'generation.json').read_text())
        self.assertEqual(receipt['receipt_version'], 2)
        self.assertEqual(receipt['spatial_index'], str(self.db/'spatial.index'))
        self.assertEqual(receipt['srs_uri'], P+'srs')
        self.assertEqual(receipt['configured_text_directory'], str(self.base/'lucene'))
        self.assertIs(receipt['text_enabled'], True)
        self.assertFalse({'geo', 'index', 'srs', 'text'}.intersection(receipt))
        ui = json.loads(subprocess.check_output(['python3', '-B', BUILD.parent/'dataset-info/reader.py'],
                        input=json.dumps([str(self.db), str(self.asm)]).encode()))
        for projected in (ui['generation'], ui['maintenance'][0]):
            self.assertEqual(projected['status'], 'recorded')
            self.assertEqual(projected['spatial_index'], 'spatial.index')
            self.assertEqual(projected['srs_uri'], P+'srs')
        (self.base/'lucene/.loader-owner.json').write_text('not JSON')
        self.build(False, SKIP_LOAD='true', **opts)
        self.assertEqual(self.events[-1]['reason'], 'text_index_unmanaged')
        self.build(False, DATASET=str(self.base/'another'), **opts)
        self.assertEqual(self.events[-1]['reason'], 'text_dataset_mismatch')

    @unittest.skipUnless((Path(os.environ.get('FUSEKI_HOME', '/opt/fuseki'))/'fuseki-server.jar').is_file(), 'requires Fuseki jar')
    def test_final_spatial_build_follows_nested_geo_initialization(self):
        example = BUILD.parent.parent/'examples/config.ttl'
        self.asm.write_text(example.read_text().replace('fuseki:dataset <#spatial>', 'fuseki:dataset <#text>')
                            .replace('text:dataset <#tdb>', 'text:dataset <#spatial>')
                            .replace('geo:dataset <#text>', 'geo:dataset <#tdb>')
                            .replace('file:/fuseki/lucene', (self.base/'lucene').as_uri())
                            .replace('/fuseki/spatial.index', 'store/spatial.index')
                            .replace('/fuseki/databases/ds', 'store'))
        geo = 'http://www.opengis.net/ont/geosparql#'
        (self.rdf/'input.ttl').write_text(f'<{P}s> <{geo}hasGeometry> <{P}g> .\n'
                                          f'<{P}g> <{geo}asWKT> "POINT (1 2)"^^<{geo}wktLiteral> .\n')
        # The standalone tool is exercised by the image tests. Here verify that
        # real textindexer initialized GeoSPARQL before the final spatial build.
        spatial = self.base/'spatial-index'
        spatial.write_text('#!/bin/sh\nset -eu\ntest -s "$PWD/store/spatial.index"\n'
                           'test -n "$(find "$PWD/lucene" -name "segments_*")"\necho final > "$4"\n')
        spatial.chmod(0o755)
        self.build(PATH=str(self.base)+':'+os.environ['PATH'])
        self.assertEqual((self.db/'spatial.index').read_text(), 'final\n')

    def test_dataset_override_requires_distinct_spatial_index(self):
        self.asm.write_text(self.asm.read_text().replace(
            'g:dataset [', 'g:spatialIndexFile "shared.index"; g:dataset ['))
        (self.rdf/'in.ttl').write_text(f'<{P}s> <{P}p> "v" .')
        self.build(SPATIAL='false')
        shared = self.base/'shared.index'
        shared.write_bytes(b'original index')
        alias = self.base/'alias.index'
        alias.symlink_to(shared)
        # The assembler's spatial index lives outside its dataset directory.
        other = self.base/'other'
        self.db.rename(other)
        for override in ('', str(shared), str(alias)):
            with self.subTest(override=override):
                self.build(False, DATASET=str(other), SKIP_LOAD='true', SPATIAL='true', SPATIAL_INDEX_FILE=override)
                self.assertEqual(self.events[-1]['reason'], 'spatial_dataset_mismatch')
                self.assertEqual(shared.read_bytes(), b'original index')
                self.assertFalse(list(other.glob('maintenance-*.json')))

    def test_text_index_colocated(self):
        for dataset in ('store', 'store/nested/db'):
            self.asm.write_text(f'''
                PREFIX t: <http://jena.apache.org/2016/tdb#>
                PREFIX x: <http://jena.apache.org/text#>
                [] a x:TextDataset; x:dataset [ a t:DatasetTDB2; t:location "{dataset}" ];
                   x:index [ a x:TextIndexLucene; x:directory "store" ] .''')
            for exists in (False, True):
                with self.subTest(dataset=dataset, index_exists=exists):
                    if exists:
                        self.db.mkdir()
                    self.build(False)
                    self.assertEqual(self.events[-1]['reason'], 'text_index_colocated')
                    self.assertEqual(self.db.exists(), exists)
                    if exists:
                        self.db.rmdir()  # Must still be empty.

    def test_invalid(self):
        for payload in (gzip.compress(b'# even in comments \0'), gzip.compress(b'bad turtle.'), b'not gzip'):
            (self.rdf/'input.ttl.gz').write_bytes(payload)
            self.build(False)
            self.assertFalse(self.db.exists())

    def test_skip_bad_inputs_loads_only_whole_valid_files(self):
        bad = self.rdf/'a-private-name.ttl'
        bad.write_text(f'<{P}rejected> <{P}p> <{P}o> .\nnot Turtle!')
        (self.rdf/'b.ttl.gz').write_bytes(b'not gzip')
        (self.rdf/'c.ttl').write_bytes(b'# NUL\0')
        # RIOT --strict --check warns about the lexical form but accepts the file.
        (self.rdf/'d.ttl').write_text(f'<{P}accepted> <{P}p> "bad integer"^^<http://www.w3.org/2001/XMLSchema#integer> .\n')
        (self.rdf/'e.trig').write_text(f'<{P}graph> {{ <{P}named> <{P}p> <{P}o> . }}\n')
        (self.rdf/'f.ttl').write_bytes(f'<{P}s> <{P}p> "café" .\n'.encode('latin-1'))
        result = self.build(BAD_INPUTS='skip', STATS='false')
        receipt = json.loads((self.db/'generation.json').read_text())
        report = self.base/receipt['rejected_input_report']
        self.assertEqual(report.stat().st_mode & 0o777, 0o600)
        rows = [json.loads(line) for line in report.read_text().splitlines()]
        self.assertEqual([r['reason'] for r in rows], ['riot_rejected', 'invalid_gzip', 'nul_byte', 'riot_rejected'])
        self.assertEqual(rows[0]['source'], str(bad))
        self.assertNotIn(bad.name, result.stdout)
        self.assertEqual(receipt['rejected_input_count'], 4)
        for stage, expected in (('preflight', 6), ('load', 2)):
            done, = [e for e in self.events if e.get('stage') == stage and e['event'] == 'stage_finished']
            self.assertEqual((done['files_done'], done['files_total']), (expected, expected))
        self.assertEqual(receipt['input_preview'][0]['input_id'], 1)
        self.assertEqual([e['input_id'] for e in self.events if e['event'] == 'input_rejected'], [1, 2, 3, 6])
        summary, = [e for e in self.events if e['event'] == 'completed_with_skips']
        self.assertEqual((summary['level'], summary['accepted_count'], summary['rejected_count']), ('warning', 2, 4))
        dump = subprocess.check_output(['tdb2.tdbdump', '--output=nquads', '--loc='+str(self.db)], text=True)
        self.assertIn(P+'accepted', dump)
        self.assertIn(f'<{P}named> <{P}p> <{P}o> <{P}graph>', dump)
        self.assertNotIn(P+'rejected', dump)

    def test_skip_bad_inputs_fails_if_all_are_rejected(self):
        (self.rdf/'broken.ttl').write_text('bad turtle.')
        (self.rdf/'empty.ttl.gz').touch()
        self.build(False, BAD_INPUTS='skip')
        end = self.events[-1]
        self.assertEqual(end['reason'], 'all_inputs_rejected')
        self.assertFalse(self.db.exists())
        report = self.base/f"input-rejections-{end['run_id']}.jsonl"
        self.assertEqual([json.loads(line)['reason'] for line in report.read_text().splitlines()],
                         ['riot_rejected', 'invalid_gzip'])
        self.assertFalse(any(e.get('stage') == 'load' and e['event'] == 'stage_started' for e in self.events))

    def test_skip_bad_inputs_accepts_empty_documents(self):
        (self.rdf/'empty.ttl').touch()
        (self.rdf/'empty.ttl.gz').write_bytes(gzip.compress(b''))
        self.build(BAD_INPUTS='skip', STATS='false')
        receipt = json.loads((self.db/'generation.json').read_text())
        self.assertEqual(receipt['input_count'], 2)
        self.assertEqual(receipt['total_decoded_bytes'], 0)
        self.assertNotIn('rejected_input_count', receipt)

    def test_empty_bad_inputs_policy_is_fail_fast(self):
        (self.rdf/'broken.ttl').write_text('bad turtle.')
        self.build(False, BAD_INPUTS='')
        self.assertEqual(self.events[-1]['reason'], 'riot_failed')
        self.assertFalse(list(self.base.glob('input-rejections-*.jsonl')))

    def test_skip_bad_inputs_does_not_mask_normalizer_failure(self):
        (self.rdf/'valid.ttl').write_text(f'<{P}s> <{P}p> <{P}o> .\n')
        java = self.base/'java'
        java.write_text('#!/bin/sh\nfor arg do\n  case "$arg" in */NormalizeInput.java) exit 70;; esac\ndone\nexec "$REAL_JAVA" "$@"\n')
        java.chmod(0o755)
        self.build(False, BAD_INPUTS='skip', JAVA=str(java), REAL_JAVA=shutil.which('java'))
        self.assertEqual(self.events[-1]['reason'], 'riot_failed')
        self.assertEqual(self.events[-1]['child_exit'], 70)
        self.assertFalse(list(self.base.glob('input-rejections-*.jsonl')))
        self.assertFalse(self.db.exists())

    def test_invalid_bad_inputs_policy(self):
        self.build(False, BAD_INPUTS='typo')
        self.assertEqual(self.events[-1]['reason'], 'invalid_bad_inputs_policy')

    def test_validation_opt_out_keeps_nul_check(self):
        rdf = f'<{P}s> <{P}p> "not-an-integer"^^<http://www.w3.org/2001/XMLSchema#integer> .\n'
        source = self.rdf/'input.ttl'
        source.write_text(rdf + '# NUL in a comment\0\n')
        self.build(False, SKIP_VALIDATION='true')
        self.assertEqual(self.events[-1]['reason'], 'nul_byte')
        source.write_text(rdf)
        result = self.build(SKIP_VALIDATION='true', BUILD_DIAGNOSTICS='raw')
        self.assertNotIn('not valid for datatype', result.stderr)
        receipt = json.loads((self.db/'generation.json').read_text())
        self.assertIs(receipt['riot_validation'], False)
        self.assertIs(receipt['nul_check'], True)

    def test_nul_opt_out_still_parses_rdf(self):
        source = self.rdf/'input.ttl.gz'
        source.write_bytes(gzip.compress(b'bad turtle.'))
        self.build(False, SKIP_VALIDATION='true', SKIP_NUL_CHECK='true')
        self.assertEqual(self.events[-1]['reason'], 'riot_failed')
        self.assertFalse(self.db.exists())
        rdf = f'<{P}s> <{P}p> "not-an-integer"^^<http://www.w3.org/2001/XMLSchema#integer> .\n'
        source.write_bytes(gzip.compress((rdf + '# NUL\0\n').encode()))
        self.build(False)
        self.assertEqual(self.events[-1]['reason'], 'nul_byte')
        result = self.build(SKIP_NUL_CHECK='true', BUILD_DIAGNOSTICS='raw')
        self.assertIn('not valid for datatype', result.stderr)
        receipt = json.loads((self.db/'generation.json').read_text())
        self.assertIs(receipt['riot_validation'], True)
        self.assertIs(receipt['nul_check'], False)

    def test_build_forces_runtime_role(self):
        options = self.base/'runtime options.sh'
        options.write_text('test "$FUSEKI_RUNTIME_ROLE" = build && test "$#" = 1 && test "$1" != build || exit 2\n'
                           'THREADS=3; JAVA_OPTS="two flags"; JVM_ARGS=""\n')
        output = subprocess.check_output(['python3', '-B', '-c',
                                          'import json,sys; from build import runtime_options; print(json.dumps(runtime_options(sys.argv[1])))',
                                          str(options)], cwd=BUILD.parent/'loader', env={**os.environ, 'FUSEKI_RUNTIME_ROLE': 'serve'})
        self.assertEqual(json.loads(output), {'THREADS': '3', 'JAVA_OPTS': 'two flags', 'JVM_ARGS': ''})

    def test_early_failure(self):
        fd = os.open(self.base, os.O_RDONLY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            self.build(False, entry='load')
            self.assertEqual(self.events[-1]['reason'], 'base_busy')
        finally:
            os.close(fd)
        self.build(False, entry='build', THREADS='SECRET-invalid')
        self.assertEqual(self.events[-1]['stage'], 'options')
        self.build(False, entry='build', ASSEMBLER='does-not-exist')
        self.assertEqual(self.events[-1]['stage'], 'configure')

    def test_long_index_failure(self):
        data = self.db/'Data-0001'
        data.mkdir(parents=True)
        (data/'nodes.dat').touch()  # wrapper will fail before touching this stand-in
        receipt = self.db/'generation.json'
        receipt.write_text('original')
        manifest = self.db/'generation-inputs.jsonl'
        manifest.write_bytes(b'original rows\n')
        shim = self.base/'spatial-index'
        shim.write_text('#!/bin/sh\nsleep 6\nkill -TERM $$\n')
        shim.chmod(0o755)
        self.build(False, PATH=str(self.base)+':'+os.environ['PATH'], SKIP_LOAD='true', SPATIAL='true', BUILD_PROGRESS_SECONDS='5')
        self.assertTrue(any(e['event'] == 'stage_progress' and e['stage'] == 'spatial' for e in self.events))
        self.assertEqual(self.events[-1]['stage'], 'spatial')
        self.assertEqual(self.events[-1]['child_signal'], 15)
        self.assertEqual(receipt.read_text(), 'original')
        self.assertEqual(manifest.read_bytes(), b'original rows\n')
        self.assertFalse(list(self.db.glob('maintenance-*.json')))

    def test_diagnostic_boundary(self):
        secret = 'RDF-or-credential-SECRET'
        (self.rdf/f'{secret}\\nforged.nt').write_text(secret)
        shim = self.base/'riot'
        shim.write_text('#!/bin/sh\nif [ "$1" = --version ]; then echo "Apache Jena RIOT version 6.3.0"; exit; fi\n'
                        'printf "%s\\n" "$CREDENTIAL"; printf "%s\\n" "$CREDENTIAL" >&2; head -c 100000 /dev/zero >&2; exit 17\n')
        shim.chmod(0o755)
        opts = {'PATH': str(self.base)+':'+os.environ['PATH'], 'CREDENTIAL': secret}
        result = self.build(False, **opts)
        self.assertNotIn(secret, result.stdout+result.stderr)
        self.assertLess(len(result.stderr), 256)
        self.assertEqual(self.events[-1]['input_id'], 1)
        self.assertEqual(self.events[-1]['child_exit'], 17)
        raw = self.build(False, BUILD_DIAGNOSTICS='raw', **opts)
        self.assertNotIn(secret, raw.stdout)
        self.assertIn(secret, raw.stderr)
        quiet = self.build(False, BUILD_DIAGNOSTICS='quiet', **opts)
        self.assertEqual(quiet.stderr, '')
        self.assertFalse(self.db.exists())

    def test_invalid_config_reasons(self):
        for variable, reason in [('TEXT', 'invalid_boolean'), ('GRAPH', 'invalid_graph'), ('TDB2_MODE', 'invalid_loader_mode')]:
            with self.subTest(variable=variable):
                result = self.build(False, **{variable: 'SECRET#not-valid'})
                self.assertEqual(self.events[-1]['reason'], reason)
                if variable == 'TEXT':
                    self.assertEqual(self.events[-1]['option'], variable)
                self.assertNotIn('SECRET', result.stdout+result.stderr)

    def test_unexpected_riot_output(self):
        (self.rdf/'in.ttl').touch()
        shim = self.base/'riot'
        shim.write_text('#!/bin/sh\necho UNEXPECTED-SECRET\n')
        shim.chmod(0o755)
        output = self.build(False, GRAPH=P+'g', PATH=str(self.base)+':'+os.environ['PATH'])
        self.assertEqual(self.events[-1]['reason'], 'unexpected_riot_output')
        self.assertEqual(self.events[-1]['input_id'], 1)
        self.assertNotIn('UNEXPECTED-SECRET', output.stdout+output.stderr)
        self.assertFalse(self.db.exists())

    def test_refuses_unsafe_index(self):
        (self.rdf/'safe.nt').touch()
        self.build(False, SPATIAL='1', SPATIAL_INDEX_FILE=str(self.db/'Data-0001/nodes.dat'))
        self.assertEqual(self.events[-1]['reason'], 'unsafe_spatial_index_path')
        occupied = self.base/'occupied.index'
        occupied.touch()
        self.build(False, SPATIAL='1', SPATIAL_INDEX_FILE=str(occupied))
        self.assertEqual(self.events[-1]['reason'], 'spatial_index_exists')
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
        self.assertEqual(self.events[-1]['reason'], 'assembler_ambiguous')
        self.assertFalse(self.db.exists())
