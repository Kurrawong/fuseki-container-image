"""Tiny OCI metadata fixtures; exercises promotion without a registry or Docker build."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'scripts'/'ci'))
import oci


def fixture(root, arch, bound=True, provenance=True):
    blobs = root/'blobs'/'sha256'
    blobs.mkdir(parents=True)

    def add(data, media, **fields):
        raw = json.dumps(data).encode()
        key = oci.digest(raw)
        (blobs/key[7:]).write_bytes(raw)
        return dict(mediaType=media, digest=key, size=len(raw), **fields)

    config = add({'os': 'linux', 'architecture': arch}, 'application/vnd.oci.image.config.v1+json')
    image = add({'config': config, 'layers': []}, oci.MANIFEST, platform={'os': 'linux', 'architecture': arch})
    layer = {'annotations': {'in-toto.io/predicate-type': 'https://slsa.dev/provenance/v0.2'}}
    attest = add({'layers': [layer] if provenance else []}, oci.MANIFEST, platform={'architecture': 'unknown', 'os': 'unknown'},
                 annotations={'vnd.docker.reference.type': 'attestation-manifest',
                              'vnd.docker.reference.digest': image['digest'] if bound else config['digest']})
    top = add({'manifests': [image, attest]}, oci.INDEX)
    (root/'index.json').write_text(json.dumps({'manifests': [top]}))
    return top['digest']


class ReleaseLayout(unittest.TestCase):
    def test_combine(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = [(root/a, a, fixture(root/a, a)) for a in ('amd64', 'arm64')]
            expected = [m for path, arch, _ in src for m in oci.inspect(path, arch)[2]]
            out = root/'out'
            key = oci.combine(out, src)
            top, = json.loads((out/'index.json').read_bytes())['manifests']
            self.assertEqual(key, top['digest'])
            self.assertEqual(expected, oci.blob(out, top)['manifests'])
            for d in expected:
                oci.blob(out, d)  # Native and attestation manifest bytes available independently of sources.
            with self.assertRaises(ValueError):
                oci.combine(root/'bad', [(src[0][0], 'amd64', src[1][2])])

    def test_reject_wrong_arch_or_attestation(self):
        for arch, bound, provenance in [('arm64', True, True), ('amd64', False, True), ('amd64', True, False)]:
            with self.subTest(arch=arch, bound=bound, provenance=provenance), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                fixture(root, arch, bound, provenance)
                with self.assertRaises(ValueError):
                    oci.inspect(root, 'amd64')

    def test_reject_damaged_metadata(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            key = fixture(root, 'amd64')
            (root/'blobs'/'sha256'/key[7:]).write_bytes(b'{}')
            with self.assertRaises(ValueError):
                oci.inspect(root, 'amd64')


if __name__ == '__main__':
    unittest.main()
