"""Docker acceptance test for the exact release jar, stock UI, Shiro and generated receipts."""
import base64
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import time
import unittest
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
import uuid

ROOT = Path(__file__).resolve().parents[1]
IMAGE = os.environ['FUSEKI_TEST_IMAGE']
ROUTE = '/$/dataset-info'
ADMIN = 'admin:test-dataset-info'


def docker(*args, timeout=120):
    return subprocess.check_output(['docker', *map(str, args)], timeout=timeout, text=True).strip()


class DatasetInfo(unittest.TestCase):
    def setUp(self):
        self.name = 'dataset-info-' + uuid.uuid4().hex
        docker('volume', 'create', self.name)
        self.addCleanup(docker, 'volume', 'rm', self.name)
        self.addCleanup(self.stop)
        self.running = False
        self.mount = ['-v', self.name + ':/fuseki']
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)

    def start(self, flags=(), args=(), base=''):
        docker('run', '-d', '--name', self.name, '-p', '127.0.0.1::3030', *self.mount,
               '-e', 'ADMIN_PASSWORD=test-dataset-info', '-e', 'JAVA_OPTS=-Xmx512m', *flags, IMAGE, *args)
        self.running = True
        self.url = 'http://' + docker('port', self.name, '3030/tcp') + base
        for _ in range(100):
            try:
                if self.get('/$/ping')[0] == 200:
                    return
            except (URLError, ConnectionError):
                pass
            time.sleep(.2)
        self.fail('server did not become ready: ' + docker('logs', self.name)[-2000:])

    def stop(self):
        if self.running:
            docker('rm', '-f', self.name)
            self.running = False

    def get(self, path, user=ADMIN, method='GET', **headers):
        if user:
            headers['Authorization'] = 'Basic ' + base64.b64encode(user.encode()).decode()
        req = Request(self.url + path, headers=headers, method=method)
        try:
            with urlopen(req, timeout=8) as res:
                return res.status, res.read()
        except HTTPError as res:
            return res.code, res.read()

    def info(self, query=''):
        status, body = self.get(ROUTE + query, Accept='application/json')
        self.assertEqual(200, status)
        return json.loads(body)

    def test_lifecycle(self):
        self.start()  # No command and no switch: original binary UI/admin only.
        status, stock = self.get('/')
        self.assertEqual(200, status)
        self.assertNotIn(ROUTE.encode(), stock)
        self.assertEqual(404, self.get(ROUTE)[0])
        self.assertEqual(401, self.get('/$/datasets', None)[0])
        self.stop()

        cfg = self.tmp / 'site.ttl'
        cfg.write_text((ROOT/'examples/config.ttl').read_text().replace('/fuseki/databases/ds', '/fuseki/stores/actual'))
        site = ['-v', str(cfg)+':/site.ttl:ro', '-e', 'ASSEMBLER=/site.ttl']
        on = ['-e', 'FUSEKI_DATASET_INFO=true']
        # Real GeoSPARQL + Lucene + TDB2 generation at a location unrelated to service name.
        docker('run', '--rm', *self.mount, *site, *on, '-v', str(ROOT/'examples/rdf')+':/rdf:ro',
               '-e', 'GRAPH=https://example.org/test', '-e', 'STATS=true', '-e', 'COMPRESS=true', IMAGE, 'build')
        docker('run', '--rm', *self.mount, *site, '-e', 'SKIP_LOAD=true', '-e', 'TEXT=false', '-e', 'SPATIAL=false', IMAGE, 'build')
        extra = self.tmp / 'extra.ttl'
        extra.write_text('''PREFIX f: <http://jena.apache.org/fuseki#>
PREFIX t: <http://jena.apache.org/2016/tdb#>
PREFIX ja: <http://jena.hpl.hp.com/2005/11/Assembler#>
[] a f:Service ; f:name "other" ; f:dataset [ a t:DatasetTDB2 ; t:location "/fuseki/stores/no-receipts" ] .
[] a f:Service ; f:name "external" ; f:dataset [ a t:DatasetTDB2 ; t:location "/tmp/external-store" ] .
[] a f:Service ; f:name "memory" ; f:dataset [ a ja:MemoryDataset ] .
''')
        self.start([*site, *on, '-v', str(extra)+':/opt/fuseki/configuration/extra.ttl:ro'])
        for path in ('/', '/index.html'):
            status, home = self.get(path)
            self.assertEqual(200, status)
            self.assertIn(b'href="./$/dataset-info"', home)
            self.assertEqual(stock, re.sub(br'<!-- dataset-info navigation -->.*?<!-- end dataset-info navigation -->\n', b'', home, flags=re.S))
        asset = re.search(br'<script[^>]*src="\.(.*?)"', stock)[1].decode()
        self.assertEqual(200, self.get(asset)[0])
        self.assertEqual(200, self.get('/ds/query?query=ASK%7B%3Fs%20%3Fp%20%3Fo%7D')[0])
        self.assertEqual(401, self.get(ROUTE, None)[0])
        self.assertEqual(401, self.get(ROUTE+'?service=/ds', None, Accept='application/json')[0])
        self.assertEqual(403, self.get(ROUTE, Origin='https://other.example')[0])
        for method in ('POST', 'PUT', 'DELETE', 'PATCH', 'HEAD'):
            self.assertEqual(405, self.get(ROUTE+'?service=/ds', method=method)[0], method)
        self.assertEqual(404, self.get(ROUTE+'?service=/absent')[0])
        self.assertEqual(400, self.get(ROUTE+'?service=/../config.ttl')[0])
        self.assertEqual(400, self.get(ROUTE+'?path=/etc/passwd')[0])
        self.assertEqual(200, self.get('/$/datasets')[0])
        live = self.info()
        self.assertEqual({'/ds','/other','/external','/memory'}, {r['service'] for r in live['services']})
        self.assertEqual('6.3.0', live['fuseki_version'])
        def generation_sha():
            return docker('exec', self.name, 'sha256sum', '/fuseki/stores/actual/generation.json')
        before = generation_sha()
        detail = self.info('?service=/ds')
        self.assertTrue(detail['accepting_requests'])
        self.assertEqual('actual', detail['live_store_directory'])
        self.assertEqual('query', detail['endpoints'][0]['operation'])
        g = detail['generation']
        self.assertEqual('recorded', g['status'])
        self.assertEqual(2, g['receipt_version'])
        self.assertEqual(2, g['input_count'])
        self.assertEqual(sum(row['decoded_bytes'] for row in g['inputs']), g['total_decoded_bytes'])
        self.assertIsNotNone(g['spatial_index'])  # effective build result, not an inferred assembler wrapper
        for key in ('text_enabled', 'stats', 'compressed_export'):
            self.assertIs(True, g[key])
        self.assertEqual('same file hash', g['assembler_comparison'])
        self.assertEqual('https://example.org/test', g['triples_graph'])
        self.assertEqual({'catalog.nq','park.ttl'}, {r['source_file'] for r in g['inputs']})
        self.assertTrue(detail['maintenance'][0]['skip_load'])
        self.assertEqual(1, detail['maintenance'][0]['receipt_version'])
        self.assertNotEqual(g['run_id'], detail['maintenance'][0]['run_id'])
        html = self.get(ROUTE+'?service=/ds')[1]
        self.assertIn(g['run_id'].encode(), html)
        self.assertIn(b'<h1>Provenance: /ds</h1>', html)
        for redundant in (b'fuseki version', b'uptime seconds', b'registered count'):
            self.assertNotIn(redundant, html)
            self.assertNotIn(redundant, self.get(ROUTE)[1])
        self.assertNotIn(b'<form', html)
        self.assertNotIn(b'<script', html)
        with cfg.open('a') as f: f.write('\n# post-start edit; not the loaded model\n')
        self.assertEqual('different file hash', self.info('?service=/ds')['generation']['assembler_comparison'])
        other = self.info('?service=/other')
        self.assertIsNone(other['current_config_sha256'])
        self.assertEqual('no receipt', other['generation']['status'])
        self.assertEqual('outside permitted base', self.info('?service=/external')['receipt_status'])
        self.assertIn('unknown', self.info('?service=/memory')['receipt_status'])
        self.assertEqual(before, generation_sha())
        # Only substitute the fixture receipt, never touch TDB2 files. A matching
        # service name or assembler basename must not qualify an unrelated receipt.
        source = '/fuseki/stores/actual/generation.json'
        fake = '/fuseki/stores/no-receipts/generation.json'
        docker('exec', self.name, 'cp', source, fake)
        self.assertEqual({'status': 'recorded store does not match'}, self.info('?service=/other')['generation'])
        docker('exec', self.name, 'python3', '-c', 'import sys;open(sys.argv[1], "w").write("not-json SECRET")', fake)
        self.assertEqual({'status': 'invalid or unreadable receipt'}, self.info('?service=/other')['generation'])
        self.assertNotIn(b'SECRET', self.get(ROUTE+'?service=/other')[1])
        self.stop()
        self.start(site)  # same volume: no residual link/servlet even though receipts persist.
        self.assertEqual(stock, self.get('/')[1])
        self.assertEqual(404, self.get(ROUTE+'?service=/ds')[0])
        self.assertEqual(200, self.get('/$/datasets')[0])

    def test_custom_policy_and_ui(self):
        ini = self.tmp/'shiro.ini'
        ini.write_text((ROOT/'docker/shiro.ini').read_text().replace('${ADMIN_PASSWORD}', ADMIN.split(':')[1]).replace('[roles]', 'reader = pass,reviewer\nboth = pass,admin,reviewer\n\n[roles]').replace('/** = authcBasic,roles[admin]', '/$/dataset-info = authcBasic,roles[reviewer]\n/** = anon'))
        custom = self.tmp/'custom'
        custom.mkdir(mode=0o755)
        (custom/'index.html').write_text('downstream UI')
        flags = ['-e','FUSEKI_DATASET_INFO=true','-v',str(ini)+':/site.ini:ro','-v',str(custom)+':/custom:ro']
        self.start(flags, ('serve','--ui=/custom','--shiro=/site.ini','--contextPath=/mounted'), '/mounted')
        self.assertEqual(b'downstream UI', self.get('/', None)[1])
        self.assertEqual(401, self.get(ROUTE, None)[0])
        self.assertIn(self.get(ROUTE, ADMIN)[0], (401,403))  # admin role alone fails custom chain
        self.assertEqual(403, self.get(ROUTE, 'reader:pass')[0])  # reviewer alone fails module floor
        self.assertEqual(200, self.get(ROUTE, 'both:pass')[0])
        self.stop()
        # Don't authorize a sibling via a broader fallback than native admin. Use
        # the effective --shiro policy, not the rendered default under FUSEKI_BASE.
        ini.write_text(ini.read_text().replace('/$/dataset-info =', '/$/datasets =').replace('/** = anon', '/** = authcBasic'))
        self.start(flags, ('serve','--shiro=/site.ini','--contextPath=/mounted'), '/mounted')
        self.assertIn(self.get('/$/datasets', ADMIN)[0], (401,403))
        self.assertEqual(403, self.get(ROUTE, ADMIN)[0])
        self.assertEqual(200, self.get('/$/datasets', 'both:pass')[0])
        self.stop()
        ini.write_text('[urls]\n/** = anon\n')
        # Also respect the native persistent webapp selection (without --ui).
        self.start([*flags,'-v',str(custom)+':/fuseki/webapp:ro','-e','FUSEKI_SHIRO=/site.ini'])
        self.assertEqual(b'downstream UI', self.get('/', None)[1])
        self.assertEqual(403, self.get(ROUTE, None)[0])
        self.assertEqual(403, self.get(ROUTE, ADMIN, Accept='application/json')[0])


if __name__ == '__main__':
    unittest.main(verbosity=2)
