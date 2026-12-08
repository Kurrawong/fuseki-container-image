import copy
import json
import os
from pathlib import Path
import tempfile
import sys
import unittest
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'docker/dataset-info'))
import reader


class Projection(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.store = self.root / 'store'
        self.store.mkdir()
        self.file = self.store / 'generation.json'
        self.config = self.root / 'site.ttl'
        self.config.write_text('private assembler contents')
        self.sha = '1' * 64
        self.record = dict(dataset=str(self.store), run_id=str(uuid.uuid4()), utc='2026-11-17T11:22:33+00:00',
                           skip_load=False, assembler=str(self.config), assembler_sha256=self.sha, loader='basic',
                           threads=1, jena='Apache Jena RIOT version 6.3.0', python='3.12.16', graph='urn:test',
                           loader_code_sha256={'build.py': self.sha, 'settings.py': self.sha}, text_backup=None,
                           text_enabled=False, stats=True, compressed_export=True, spatial_index=None, srs_uri=None,
                           inputs=[dict(source='/rdf/a.ttl', decoded_bytes=42, syntax='Turtle', sha256_decoded=self.sha)])

    def snapshot(self):
        return reader.describe(str(self.store), str(self.config))

    def install(self, **changes):
        self.file.write_text(json.dumps({**self.record, **changes}))
        return self.snapshot()['generation']

    def test_schema_and_comparability(self):
        g = self.install()
        self.assertEqual('different file hash', g['assembler_comparison'])
        self.assertEqual('a.ttl', g['inputs'][0]['source_file'])
        self.assertEqual('not comparable', self.install(assembler='/other/site.ttl')['assembler_comparison'])
        self.assertEqual('recorded store does not match', self.install(dataset='/other/store')['status'])
        self.assertEqual('invalid or unreadable receipt', self.install(skip_load=True)['status'])

    def test_legacy_and_v1_generation_and_maintenance(self):
        def history(**fields):
            run = str(uuid.uuid4())
            path = self.store / f'maintenance-{run}.json'
            path.write_text(json.dumps({**self.record, **fields, 'run_id': run, 'skip_load': True, 'inputs': []}))
            try:
                return self.snapshot()['maintenance'][0]
            finally:
                path.unlink()

        legacy = dict(geo='True', index='/private/configured.index', spatial_index='/private/effective.index',
                      srs='urn:configured', srs_uri='urn:effective')
        for projected in (self.install(**legacy), history(**legacy)):
            self.assertIs(projected['geo_configured'], True)
            self.assertEqual(projected['configured_spatial_index'], 'configured.index')
            self.assertEqual(projected['spatial_index'], 'effective.index')
            self.assertEqual(projected['configured_srs'], 'urn:configured')
            self.assertEqual(projected['srs_uri'], 'urn:effective')
        v1 = dict(receipt_version=1, configured_text_directory=None, spatial_index='/private/effective.index')
        for projected in (self.install(**v1), history(**v1, loader=None, graph=None)):
            self.assertEqual(projected['receipt_version'], 1)
            self.assertEqual(projected['spatial_index'], 'effective.index')
            self.assertNotIn('geo_configured', projected)  # an explicit SPATIAL override need not have a wrapper
            self.assertNotIn('configured_srs', projected)
        self.assertEqual(history(**v1)['status'], 'invalid or unreadable receipt')  # legacy maintenance shape in v1
        for invalid in ({'receipt_version': True}, {'receipt_version': 2}, {'receipt_version': None},
                        {'geo': True}, {'index': '/legacy'}, {'text_enabled': 'True'}, {'spatial_index': False},
                        {'spatial_index': None, 'srs_uri': 'urn:srs'}):
            with self.subTest(invalid=invalid):
                self.assertEqual(self.install(**{**v1, **invalid})['status'], 'invalid or unreadable receipt')

    def test_v2_summary_without_manifest_access(self):
        row = dict(self.record.pop('inputs')[0], input_id=1, source='/private/<SECRET>')
        fields = {'receipt_version': 2, 'configured_text_directory': None, 'input_count': 50_000,
                  'total_decoded_bytes': 90_000, 'input_manifest': 'generation-inputs.jsonl', 'input_preview': [row]}
        manifest = self.store / fields['input_manifest']
        for kind in ('absent', 'malformed', 'oversized', 'symlink'):
            with self.subTest(kind=kind):
                if kind == 'malformed':
                    manifest.write_bytes(b'not json')
                elif kind == 'oversized':
                    manifest.write_bytes(b'x' * (reader.MAX_BYTES + 1))
                elif kind == 'symlink':
                    manifest.unlink()
                    manifest.symlink_to(self.config)
                g = self.install(**fields)
                self.assertEqual((g['status'], g['input_count'], g['total_decoded_bytes']), ('recorded', 50_000, 90_000))
                self.assertTrue(g['inputs_truncated'])
                self.assertEqual(g['inputs'][0]['source_file'], '[redacted]')
                self.assertNotIn('SECRET', json.dumps(g))
        for invalid in ({'input_manifest': '../manifest'}, {'inputs': []}, {'input_count': True},
                        {'input_count': 0}, {'total_decoded_bytes': -1}, {'total_decoded_bytes': 41},
                        {'input_count': 1, 'total_decoded_bytes': 43}, {'input_preview': [dict(row, input_id=2)]},
                        {'input_preview': [dict(row, sha256_decoded='bad')]},
                        {'input_preview': [dict(row, source='/' + 'é' * 12_000)]},
                        {'input_preview': [dict(row, input_id=i+1) for i in range(33)]}):
            with self.subTest(fields=list(invalid)):
                self.assertEqual(self.install(**{**fields, **invalid})['status'], 'invalid or unreadable receipt')
        history = self.store / f"maintenance-{self.record['run_id']}.json"
        history.write_text(json.dumps({**self.record, **fields, 'skip_load': True, 'loader': None, 'graph': None}))
        self.assertEqual(self.snapshot()['maintenance'][0]['status'], 'invalid or unreadable receipt')

    def test_missing_invalid_large(self):
        self.assertEqual('no receipt', self.snapshot()['generation']['status'])
        for data in (b'not JSON', b'{}', b'\xff', b'[' * 5000):
            self.file.write_bytes(data)
            self.assertEqual('invalid or unreadable receipt', self.snapshot()['generation']['status'])
        self.file.write_bytes(b'x' * (reader.MAX_BYTES + 1))
        self.assertTrue(self.snapshot()['generation']['truncated'])
        row = self.record['inputs'][0]
        g = self.install(inputs=[row] * 90)
        self.assertEqual(90, g['input_count'])
        self.assertEqual(reader.MAX_INPUTS, len(g['inputs']))
        self.assertTrue(g['inputs_truncated'])

    def test_no_raw_paths_credentials_html_or_extra_keys(self):
        bad = 'INJECTED-SECRET'
        row = dict(self.record['inputs'][0], source='/rdf/bad<'+bad+'>', extra=bad)
        self.install(extra=bad, graph='https://u:'+bad+'@example/path', inputs=[row],
                     srs_uri='https://example.org/?token='+bad, text='/'+bad+'/safe',
                     loader_code_sha256={**self.record['loader_code_sha256'], 'untrusted': bad})
        result = json.dumps(self.snapshot())
        for s in (bad, str(self.root), self.config.read_text()):
            self.assertNotIn(s, result)
        self.assertIn('[redacted]', result)

    def test_nofollow_and_regular_files(self):
        self.install()
        outside = self.root / 'outside'
        self.file.rename(outside)
        self.file.symlink_to(outside)
        self.assertNotEqual('recorded', self.snapshot()['generation']['status'])
        self.file.unlink()
        os.mkfifo(self.file)
        self.assertNotEqual('recorded', self.snapshot()['generation']['status'])
        self.config.unlink()
        self.config.symlink_to(outside)
        self.assertIsNone(self.snapshot()['current_config_sha256'])
        # Even a recognized store/assembler parent may have been replaced since startup.
        moved = self.root / 'moved'
        self.store.rename(moved)
        self.store.symlink_to(moved, target_is_directory=True)
        self.assertEqual('store directory unavailable', self.snapshot()['receipt_status'])

    def test_history_bounded_and_id_checked(self):
        row = copy.deepcopy(self.record)
        row.update(skip_load=True, inputs=[])
        def write(run):
            (self.store / ('maintenance-'+run+'.json')).write_text(json.dumps(row))
        write(str(uuid.uuid4()))
        self.assertEqual('invalid or unreadable receipt', self.snapshot()['maintenance'][0]['status'])
        for _ in range(reader.MAX_HISTORY + 1):
            row['run_id'] = str(uuid.uuid4())
            write(row['run_id'])
        result = self.snapshot()
        self.assertEqual(reader.MAX_HISTORY, len(result['maintenance']))
        self.assertTrue(result['maintenance_truncated'])
        for entry in self.store.iterdir():
            entry.unlink()
        for i in range(reader.MAX_ENTRIES + 1):
            (self.store / str(i)).touch()
        self.assertTrue(self.snapshot()['maintenance_truncated'])
