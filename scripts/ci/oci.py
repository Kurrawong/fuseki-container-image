"""Inspect BuildKit's single-platform OCI export, or join two verified exports.

Neither operation transcodes an image. Preserve runtime and provenance manifest
bytes; the only new blob is the enclosing multi-platform index.
"""
import hashlib
import json
import os
from pathlib import Path
import re
import sys

INDEX = 'application/vnd.oci.image.index.v1+json'
MANIFEST = 'application/vnd.oci.image.manifest.v1+json'


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return 'sha256:' + hashlib.sha256(data).hexdigest()


def blob(root, desc):
    key = desc['digest']
    require(re.fullmatch(r'sha256:[a-f0-9]{64}', key), 'invalid blob digest')
    data = (root/'blobs'/'sha256'/key[7:]).read_bytes()
    require(digest(data) == key and len(data) == desc['size'], 'metadata blob mismatch')
    return json.loads(data)


def inspect(root, arch):
    top, = json.loads((root/'index.json').read_bytes())['manifests']
    require(top['mediaType'] == INDEX, 'expected an attested image index')
    entries = blob(root, top)['manifests']
    image, = [d for d in entries if d['platform']['architecture'] == arch]
    require(image['platform']['os'] == 'linux', 'not a Linux image')
    cfg = blob(root, image)['config']
    data = blob(root, cfg)
    require((data['os'], data['architecture']) == ('linux', arch), 'config platform mismatch')
    attest, = [d for d in entries if d != image]
    annotations = attest['annotations']
    require(all(d['mediaType'] == MANIFEST for d in entries)
            and annotations.get('vnd.docker.reference.type') == 'attestation-manifest'
            and annotations.get('vnd.docker.reference.digest') == image['digest'], 'unbound attestation')
    require(any(layer.get('annotations', {}).get('in-toto.io/predicate-type', '').startswith('https://slsa.dev/provenance/')
                for layer in blob(root, attest)['layers']), 'missing provenance')
    return top['digest'], cfg['digest'], entries


def combine(out, sources):
    blobs = out/'blobs'/'sha256'
    blobs.mkdir(parents=True, exist_ok=False)
    entries = []
    for root, arch, expected in sources:
        actual, _, manifests = inspect(root, arch)
        require(actual == expected, f'{arch} artifact differs from the verified index')
        entries.extend(manifests)
        # Actions downloads and the new layout share RUNNER_TEMP's filesystem.
        # Hard links avoid a second copy of large layers; skopeo checks content
        # digests when transferring the referenced blobs.
        for src in (root/'blobs'/'sha256').iterdir():
            dest = blobs/src.name
            if not dest.exists():
                os.link(src, dest)
    index = {'schemaVersion': 2, 'mediaType': INDEX, 'manifests': entries}
    raw = json.dumps(index, separators=(',', ':')).encode()
    key = digest(raw)
    (blobs/key[7:]).write_bytes(raw)
    index['manifests'] = [{'mediaType': INDEX, 'size': len(raw), 'digest': key}]
    (out/'index.json').write_text(json.dumps(index))
    (out/'oci-layout').write_text('{"imageLayoutVersion":"1.0.0"}')
    return key


if __name__ == '__main__':
    if sys.argv[1] == 'inspect':
        _, _, layout, arch = sys.argv
        key, config, _ = inspect(Path(layout), arch)
        print(f'digest={key}\nconfig={config}')
    elif sys.argv[1] == 'combine':
        _, _, output, amd, amd_digest, arm, arm_digest = sys.argv
        print(combine(Path(output), [(Path(amd), 'amd64', amd_digest), (Path(arm), 'arm64', arm_digest)]))
    else:
        sys.exit('expected inspect or combine')
