"""Offline generation: private validated inputs -> fresh TDB2 -> indexes -> receipt."""
import argparse
import concurrent.futures
import datetime
import gzip
import hashlib
import json
import os
import platform
import re
import shlex
import shutil
import subprocess as sp
import sys
import tempfile
import uuid
from pathlib import Path

from settings import inspect, require

ENV = os.environ
FORMATS = {'ttl': 'Turtle', 'nt': 'N-Triples', 'trig': 'TriG', 'nq': 'N-Quads', 'rdf': 'RDF/XML'}
CHUNK = 1024 * 1024


def flag(name, default=False):
    v = ENV.get(name, '').lower()
    if not v:
        return default
    require(v in ('true', 'false', 'yes', 'no', '1', '0'), f'invalid boolean {name}')
    return v in ('true', 'yes', '1')


def discover(root):
    def fail(error):
        raise error
    files = []
    for folder, _, names in os.walk(root, onerror=fail):
        for name in names:
            p = Path(folder, name)
            ext = name.lower().removesuffix('.gz').split('.')[-1]
            if '.' in name.lower().removesuffix('.gz') and ext in FORMATS and not p.is_symlink() and p.is_file():
                files.append((p, ext))
    require(files, f'no supported RDF files in {root}')
    return sorted(files)


def prepare(job, tmp, graph):
    i, (src, ext) = job
    decoded = tmp / f'{i}.raw'
    triple = ext not in ('trig', 'nq')
    out = tmp / (f'{i}.nt' if triple else f'{i}.nq')
    digest, count = hashlib.sha256(), 0
    opener = gzip.open if src.name.lower().endswith('.gz') else open
    with opener(src, 'rb') as source, decoded.open('wb') as dest:
        while block := source.read(CHUNK):
            require(b'\0' not in block, f'NUL in {src}')
            digest.update(block)
            count += len(block)
            dest.write(block)
    with decoded.open('rb') as source, out.open('wb') as dest:
        sp.run(['riot', '--strict', '--check', '--syntax='+FORMATS[ext], '--base='+src.as_uri(),
                '--stream='+out.suffix[1:], '-'], stdin=source, stdout=dest, check=True)
    decoded.unlink()
    if triple and graph:
        # RIOT streaming N-Triples has exactly one statement per line, with literal newlines escaped.
        quads = out.with_suffix('.nq')
        suffix = b' <'+graph.encode()+b'> .\n'
        with out.open('rb') as source, quads.open('wb') as dest:
            for line in source:
                require(line.endswith(b' .\n'), 'unexpected RIOT N-Triples serialization')
                dest.write(line[:-3]+suffix)
        out.unlink()
        out = quads
    return out, {'source': str(src), 'syntax': FORMATS[ext], 'decoded_bytes': count, 'sha256_decoded': digest.hexdigest()}


def atomic(path, writer):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as fp:
        tmp = Path(fp.name)
    try:
        writer(tmp)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def main():
    argparse.ArgumentParser(description='Offline TDB2 build, configured via environment (docs/loader.md).').parse_args()
    base = Path(ENV.get('FUSEKI_BASE', '/fuseki')).resolve()
    asm = Path(ENV.get('ASSEMBLER') or base/'config.ttl').resolve()
    cfg = inspect(asm) if asm.exists() or ENV.get('ASSEMBLER') else {}
    ds = Path(ENV.get('DATASET') or cfg.get('dataset') or base/'databases/ds').resolve()
    skip = flag('SKIP_LOAD')
    spatial = flag('SPATIAL', 'index' in cfg)
    text = flag('TEXT', 'text' in cfg)
    stats, compress, xloader = map(flag, ('STATS', 'COMPRESS', 'USE_XLOADER'))
    require(not flag('SKIP_VALIDATION'), 'SKIP_VALIDATION is unsafe and unsupported')
    threads = int(ENV.get('THREADS') or min(2, len(os.sched_getaffinity(0))))
    require(threads > 0, 'THREADS must be positive')
    graph = ENV.get('GRAPH', '')
    require(not graph or re.fullmatch(r'[a-zA-Z][a-zA-Z0-9+.-]*:[^\x00-\x20<>"{}|^`\\]+', graph), 'GRAPH must be an absolute IRI')
    mode = ENV.get('TDB2_MODE') or 'phased'
    require(mode in ('basic', 'phased', 'parallel', 'sequential', 'light'), 'invalid TDB2_MODE')
    index = Path(ENV.get('SPATIAL_INDEX_FILE') or cfg.get('index') or ds/'spatial.index').resolve()
    srs = ENV.get('SRS_URI') or cfg.get('srs')
    run = str(uuid.uuid4())
    backup = None
    if text:
        require(cfg.get('text') and ds == cfg.get('dataset'), 'text indexing requires the matching dataset assembler')
        lucene = cfg['text']
        require(ds not in lucene.parents or not lucene.relative_to(ds).parts[0].startswith('Data-'),
                'Lucene directory cannot be in active TDB2 files')
        owner = lucene/'.loader-owner.json'
        if lucene.exists() and any(lucene.iterdir()):
            require(skip and lucene != ds and lucene not in ds.parents and owner.is_file()
                    and json.loads(owner.read_text()) == {'dataset': str(ds), 'index': str(lucene)},
                    'unmanaged or co-located text index: move previous Lucene files aside offline before reindexing')
            backup = lucene.with_name(lucene.name+'.before-'+run)
            require(not backup.exists(), 'text backup already exists')
    if spatial:
        require(not (ds == index or index in ds.parents), 'spatial index overlaps the dataset directory')
        if ds in index.parents:
            require(not index.relative_to(ds).parts[0].startswith('Data-') and index.suffix == '.index',
                    'inside a dataset use a separate .index file outside Data-*')
        if cfg.get('dataset') not in (None, ds):
            require('SPATIAL_INDEX_FILE' in ENV and cfg['dataset'] not in index.parents,
                    'DATASET override also requires a separate SPATIAL_INDEX_FILE')
        require(not index.exists() or (skip and index.is_file() and index.name.endswith('.index')), 'refusing to overwrite spatial index')
    if skip:
        require(any(ds.glob('Data-[0-9]*/nodes.dat')), 'SKIP_LOAD requires an existing TDB2 store')
    else:
        require(not ds.exists() or (ds.is_dir() and not any(ds.iterdir())), 'refusing nonempty dataset; use a fresh directory')
        require(not xloader or not ds.exists(), 'xloader requires an absent dataset directory')
    version = sp.check_output(['riot', '--version'], stderr=sp.STDOUT, text=True).strip()
    records = []
    with tempfile.TemporaryDirectory(prefix='jena-', dir=ENV.get('TMP_DIR') or None) as work:
        tmp = Path(work).resolve()
        if not skip:
            inputs = discover(Path(ENV.get('RDF_DIR') or '/rdf').resolve())
            with concurrent.futures.ThreadPoolExecutor(max_workers=threads) as pool:
                prepared = list(pool.map(lambda j: prepare(j, tmp, graph), enumerate(inputs)))
            paths, records = zip(*prepared)
            if xloader:
                require(all(re.fullmatch(r'[/\w.-]+', str(p)) for p in (tmp, ds)), 'xloader requires shell-safe dataset and temporary paths')
            ds.parent.mkdir(exist_ok=True, parents=True)
            if xloader:
                sp.run(['tdb2.xloader', '--loc', ds, '--threads', str(threads), '--tmpdir', tmp, *paths], check=True)
            else:
                ds.mkdir(exist_ok=True)
                require(not any(ds.iterdir()), 'dataset no longer empty')
                for i in range(0, len(paths), 128):
                    sp.run(['tdb2.tdbloader', '--loc='+str(ds), '--loader='+mode, *paths[i:i+128]], check=True)
        if spatial:
            index.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=index.parent) as stage:
                new = Path(stage)/'spatial.index'
                sp.run(['spatial-index', '--dataset', ds, '--index', new, *(['--srs', srs] if srs else [])], check=True)
                require(skip or not index.exists(), 'spatial index destination no longer free')
                new.replace(index)
        if text:
            require(hashlib.sha256(asm.read_bytes()).hexdigest() == cfg['assembler_sha256'], 'assembler changed during build')
            if not backup and lucene != ds:
                require(not lucene.exists() or not any(lucene.iterdir()), 'Lucene directory no longer empty')
            if backup:
                lucene.rename(backup)
                print(f'Previous text index preserved at {backup}', flush=True)
            jar = Path(ENV.get('FUSEKI_HOME', '/opt/fuseki'))/'fuseki-server.jar'
            sp.run(['java', *shlex.split(ENV.get('JVM_ARGS', '')), '--add-modules', 'jdk.incubator.vector', '-cp', jar,
                    'org.apache.jena.query.text.cmd.textindexer', '--desc='+asm.as_uri()], check=True)
            require(any(lucene.glob('segments_*')), 'no Lucene segments created')
            if lucene != ds:
                atomic(owner, lambda p: p.write_text(json.dumps({'dataset': str(ds), 'index': str(lucene)})))
        if stats:
            active = max(p.parent for p in ds.glob('Data-[0-9]*/nodes.dat'))
            def write_stats(path):
                with path.open('wb') as dest:
                    sp.run(['tdb2.tdbstats', '--graph=urn:x-arq:UnionGraph', '--loc='+str(ds)], stdout=dest, check=True)
            atomic(active/'stats.opt', write_stats)
        if compress:
            def dump(path):
                cmd = ['tdb2.tdbdump', '--output=nquads', '--loc='+str(ds)]
                with gzip.open(path, 'wb') as dest, sp.Popen(cmd, stdout=sp.PIPE) as proc:
                    try:
                        shutil.copyfileobj(proc.stdout, dest, CHUNK)
                    finally:
                        proc.stdout.close()
                    if proc.wait():
                        raise sp.CalledProcessError(proc.returncode, cmd)
            atomic(ds/'export.nq.gz', dump)
    receipt = {'run_id': run, 'utc': datetime.datetime.now(datetime.UTC).isoformat(), 'dataset': str(ds),
               'assembler': str(asm) if cfg else None, **{k: str(v) for k,v in cfg.items() if k != 'dataset'},
               'inputs': records, 'jena': version, 'python': platform.python_version(), 'graph': graph,
               'loader_code_sha256': {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                                      for p in Path(__file__).parent.glob('*.py')},
               'skip_load': skip, 'loader': 'xloader' if xloader else mode, 'threads': threads,
               'text_enabled': text, 'spatial_index': str(index) if spatial else None, 'srs_uri': srs,
               'stats': stats, 'compressed_export': compress, 'text_backup': str(backup) if backup else None}
    name = ('maintenance-'+run if skip else 'generation')+'.json'
    atomic(ds/name, lambda p: p.write_text(json.dumps(receipt, indent=2)+'\n'))
    print(f'Completed: {ds/name}')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, EOFError, sp.CalledProcessError) as exc:
        sys.exit(f'build: {exc}')
