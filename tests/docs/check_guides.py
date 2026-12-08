"""Offline guide check. From the repo root: python3 tests/docs/check_guides.py

Requires Git, Pandoc, bash and sh. Parses GitHub-flavored Markdown (including
nested examples); never executes guide commands or follows external URLs.
"""
import json
from pathlib import Path
import subprocess
from urllib.parse import unquote, urlsplit


def nodes(item):
    if isinstance(item, dict):
        if 't' in item:
            yield item
        yield from nodes(item.get('c'))
    elif isinstance(item, list):
        for child in item:
            yield from nodes(child)


def main():
    root = Path(__file__).resolve().parents[2]
    paths = subprocess.check_output(['git', 'ls-files', '-z', '*.md'], cwd=root).decode().split('\0')
    anchors, links = {}, []
    blocks = 0
    for path in filter(None, paths):
        source = root / path
        doc = json.loads(subprocess.check_output(['pandoc', '-f', 'gfm', '-t', 'json', source]))
        anchors[source] = set()
        for node in nodes(doc['blocks']):
            kind, content = node['t'], node.get('c')
            if kind == 'Header':
                anchors[source].add(content[1][0])
            elif kind in ('Link', 'Image'):
                links.append((source, content[-1][0]))
            elif kind == 'CodeBlock':
                for shell in set(content[0][1]) & {'bash', 'sh'}:
                    if subprocess.run([shell, '-n'], input=content[1], text=True).returncode:
                        raise SystemExit(f'{path}: invalid {shell} example')
                    blocks += 1

    local = 0
    for source, target in links:
        url = urlsplit(target)
        if url.scheme or url.netloc:
            continue
        dest = (source.parent / unquote(url.path)).resolve() if url.path else source
        if not dest.exists() or (url.fragment and unquote(url.fragment) not in anchors.get(dest, set())):
            raise SystemExit(f'{source.relative_to(root)}: broken link {target}')
        local += 1
    print(f'{len(anchors)} guides, {local} local links and {blocks} shell blocks checked')


if __name__ == '__main__':
    main()
