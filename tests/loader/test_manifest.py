"""Production receipt publication without Java launches or 50,000 scratch files."""
import concurrent.futures
import hashlib
import json
import os
import sys
import tempfile
import threading
import unittest
import uuid
from contextlib import ExitStack
from pathlib import Path
from unittest.mock import Mock, patch

DOCKER = Path(__file__).resolve().parents[2] / 'docker'
sys.path[:0] = [str(DOCKER/'loader'), str(DOCKER/'dataset-info')]
import build
import default_service
import reader


class Manifest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(os.chdir, Path.cwd())
        self.base = Path(tmp.name)
        self.ds = self.base/'store'
        self.work = self.base/'work'
        self.work.mkdir()
        self.manifest = self.ds/'generation-inputs.jsonl'
        self.marker = self.ds/'generation.json'

    def run_build(self, sources, prepare, register=None, emit=None):
        env = {'FUSEKI_BASE': str(self.base), 'DATASET': str(self.ds), 'TMP_DIR': str(self.work), 'USE_XLOADER': '1', 'STATS': 'false'}
        log = Mock(detail='quiet', run_id=str(uuid.uuid4()))

        log.emit.side_effect = emit

        def load(argv, **kwargs):
            self.assertEqual(argv[0], 'tdb2.xloader')
            self.assertFalse(self.ds.exists())
            self.ds.mkdir()

        with ExitStack() as ctx:
            for obj, key, replacement in ((build, 'ENV', env), (sys, 'argv', ['build']),
                    (build, 'runtime_options', lambda _: {'THREADS': '2'}),
                    (build, 'discover', lambda *_: [(s, 'nt') for s in sources]),
                    (build, 'prepare', prepare), (build.sp, 'check_output', lambda *a, **k: 'unreported'),
                    (build.sp, 'run', load), (default_service, 'plan', lambda *a, **k: register)):
                ctx.enter_context(patch.object(obj, key, replacement))
            build.main(log, ctx)

    @staticmethod
    def prepared(job, tmp, graph, log, validate, check_nul, tolerate):
        i, (source, _) = job
        data = source.encode()
        return tmp/f'{i}.nt', {'input_id': i+1, 'source': source, 'syntax': 'N-Triples', 'decoded_bytes': len(data),
                               'sha256_decoded': hashlib.sha256(data).hexdigest()}

    def test_50000_inputs_ordered_and_bounded(self):
        sources = [f'/rdf/file-{i:05}.nt' for i in range(50_000)]
        later_finished = threading.Event()

        def prepare(job, *args):
            row = self.prepared(job, *args)
            if job[0] == 0:
                self.assertTrue(later_finished.wait(5), 'second worker never ran')
            elif job[0] == 1:
                later_finished.set()
            return row

        class CheckedPool(concurrent.futures.ThreadPoolExecutor):
            outstanding = 0

            def submit(pool, *args, **kwargs):
                pool.outstanding += 1
                self.assertLessEqual(pool.outstanding, 4, 'unconsumed work exceeds twice THREADS')
                future = super().submit(*args, **kwargs)
                result = future.result

                def consume(*a, **kw):
                    pool.outstanding -= 1
                    del future.result
                    return result(*a, **kw)

                future.result = consume
                return future

        with patch.object(concurrent.futures, 'ThreadPoolExecutor', CheckedPool):
            self.run_build(sources, prepare)
        summary = json.loads(self.marker.read_bytes())
        self.assertNotIn('inputs', summary)
        self.assertLess(self.marker.stat().st_size, reader.MAX_BYTES)
        self.assertEqual(summary['input_manifest'], self.manifest.name)
        self.assertGreater(self.manifest.stat().st_size, reader.MAX_BYTES)
        self.assertEqual(len(summary['input_preview']), 32)
        total = 0
        with self.manifest.open() as rows:
            for i, (src, line) in enumerate(zip(sources, rows, strict=True), start=1):
                row = json.loads(line)
                data = src.encode()
                self.assertEqual((row['input_id'], row['source'], row['decoded_bytes']), (i, src, len(data)))
                self.assertEqual(row['sha256_decoded'], hashlib.sha256(data).hexdigest())
                if i <= 32:
                    self.assertEqual(row, summary['input_preview'][i-1])
                total += len(data)
        self.assertEqual(summary['total_decoded_bytes'], total)
        self.assertEqual(summary['input_count'], len(sources))
        projected = reader.describe(str(self.ds), None)['generation']
        self.assertEqual((projected['input_count'], projected['total_decoded_bytes']), (len(sources), total))
        self.assertTrue(projected['inputs_truncated'])
        self.assertEqual([r['source_file'] for r in projected['inputs']], [Path(s).name for s in sources[:32]])

    def test_preview_stops_at_first_byte_overflow(self):
        # Either long escaped name fits alone, but the second overflows the prefix.
        sources = ['/rdf/a' + 'é' * 6000, '/rdf/b' + 'é' * 6000, '/rdf/z.nt']
        self.run_build(sources, self.prepared)
        rows = [json.loads(line) for line in self.manifest.read_bytes().splitlines()]
        self.assertEqual([r['source'] for r in rows], sources)
        self.assertEqual(json.loads(self.marker.read_bytes())['input_preview'], rows[:1])

    def test_receipt_event_failure_preserves_registered_generation(self):
        registration = self.base/'registration'

        def register():
            registration.write_text(str(self.ds))

        def emit(event, **kwargs):
            if event == 'receipt_written':
                self.assertEqual(registration.read_text(), str(self.ds))
                raise BrokenPipeError('receipt_written')

        source = '/rdf/a.nt'
        with self.assertRaisesRegex(BrokenPipeError, 'receipt_written'):
            self.run_build([source], self.prepared, register, emit)
        self.assertEqual(registration.read_text(), str(self.ds))
        row = json.loads(self.manifest.read_bytes())
        self.assertEqual(row['sha256_decoded'], hashlib.sha256(source.encode()).hexdigest())
        summary = json.loads(self.marker.read_bytes())
        self.assertEqual(summary['input_manifest'], self.manifest.name)
        self.assertEqual(summary['input_preview'], [row])
        self.assertEqual(reader.describe(str(self.ds), None)['generation']['input_count'], 1)

    def test_publication_rollback(self):
        replace = Path.replace
        for failure in ('marker', 'registration'):
            with self.subTest(failure=failure):
                def checked_replace(path, target, failure=failure):
                    if Path(target) == self.marker:
                        self.assertEqual(list(self.work.iterdir()), [])
                        self.assertEqual(json.loads(self.manifest.read_bytes())['input_id'], 1)
                        if failure == 'marker':
                            raise OSError('marker failed')
                    return replace(path, target)

                def register():
                    self.assertTrue(self.manifest.is_file() and self.marker.is_file())
                    raise OSError('registration failed')

                with patch.object(Path, 'replace', checked_replace), self.assertRaisesRegex(OSError, failure):
                    self.run_build(['/rdf/a.nt'], self.prepared, register)
                self.assertEqual(list(self.ds.iterdir()), [])
                self.ds.rmdir()
