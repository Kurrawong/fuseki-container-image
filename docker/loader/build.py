"""Offline generation: private normalized inputs -> fresh TDB2 -> indexes -> receipt."""
import codecs
import concurrent.futures
import datetime
import fcntl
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
import zlib
from collections import deque
from contextlib import ExitStack
from itertools import islice
from pathlib import Path

from events import Events, Failure, require
from settings import inspect
from xloader_java import java_arg

ENV = os.environ
FORMATS = {'ttl': 'Turtle', 'nt': 'N-Triples', 'trig': 'TriG', 'nq': 'N-Quads', 'rdf': 'RDF/XML'}
CHUNK = 1024 * 1024
MANIFEST = 'generation-inputs.jsonl'
PREVIEW_ROWS, PREVIEW_BYTES = 32, 64 * 1024


def flag(name, default=False):
    v = ENV.get(name, '').lower()
    if not v:
        return default
    if v not in ('true', 'false', 'yes', 'no', '1', '0'):
        raise Failure('invalid_boolean', option=name)
    return v in ('true', 'yes', '1')


def discover(root, log):
    def fail(error):
        raise error
    files = []
    ignored = 0
    for folder, _, names in os.walk(root, onerror=fail):
        for name in names:
            p = Path(folder, name)
            ext = name.lower().removesuffix('.gz').split('.')[-1]
            if '.' in name.lower().removesuffix('.gz') and ext in FORMATS and not p.is_symlink() and p.is_file():
                files.append((p, ext))
            else:
                ignored += 1
    log.add('files_ignored', ignored)
    if not files:
        raise Failure('no_supported_inputs')
    return sorted(files)


def prepare(job, tmp, graph, log, validate, check_nul, tolerate):
    i, (src, ext) = job
    try:
        result = normalize(i, src, ext, tmp, graph, log, validate, check_nul, tolerate)
    except Failure as exc:
        if not tolerate or exc.fields['reason'] not in ('nul_byte', 'invalid_gzip', 'riot_rejected'):
            raise
        for suffix in ('raw', 'nt', 'nq'):
            (tmp/f'{i}.{suffix}').unlink(missing_ok=True)
        result = None, {'input_id': i+1, 'source': str(src), 'reason': exc.fields['reason']}
    except (ValueError, OSError, EOFError, zlib.error, sp.CalledProcessError) as exc:
        reason = 'riot_failed' if isinstance(exc, sp.CalledProcessError) else 'input_unreadable'
        raise Failure(reason, input_id=i+1, cause=exc) from exc
    log.add('files_done', 1)
    return result


def normalize(i, src, ext, tmp, graph, log, validate, check_nul, tolerate):
    decoded = tmp / f'{i}.raw'
    triple = ext not in ('trig', 'nq')
    out = tmp / (f'{i}.nt' if triple else f'{i}.nq')
    digest, count = hashlib.sha256(), 0
    # RDF/XML can declare an encoding other than UTF-8; let its XML parser handle it.
    decoder = codecs.getincrementaldecoder('utf-8')() if tolerate and ext != 'rdf' else None
    with ExitStack() as files:
        raw = files.enter_context(src.open('rb'))
        source = raw
        if src.name.lower().endswith('.gz'):
            # gzip treats an empty stream as EOF, but there must be at least one member.
            if not raw.peek(1):
                raise Failure('invalid_gzip', input_id=i+1)
            source = files.enter_context(gzip.GzipFile(fileobj=raw, mode='rb'))
        dest = files.enter_context(decoded.open('wb'))
        while True:
            try:
                block = source.read(CHUNK)
            except (gzip.BadGzipFile, EOFError, zlib.error) as exc:
                if not tolerate:
                    raise
                raise Failure('invalid_gzip', input_id=i+1) from exc
            if check_nul and b'\0' in block:
                raise Failure('nul_byte', input_id=i+1)
            if decoder is not None:
                try:
                    decoder.decode(block, final=not block)
                except UnicodeDecodeError as exc:
                    raise Failure('riot_rejected', input_id=i+1) from exc
            if not block:
                break
            log.add('decoded_bytes', len(block))
            digest.update(block)
            count += len(block)
            dest.write(block)
    if tolerate:
        home = ENV.get('JENA_HOME') or str(Path(shutil.which('riot')).resolve().parents[1])
        java = ENV.get('JAVA') or (str(Path(ENV['JAVA_HOME'])/'bin/java') if ENV.get('JAVA_HOME') else 'java')
        cmd = [java, *shlex.split(ENV['JVM_ARGS']), '-cp', f'{home}/lib/*',
               str(Path(__file__).with_name('NormalizeInput.java')), str(validate).lower(),
               FORMATS[ext], src.as_uri(), decoded, out, out.suffix[1:]]
        result = sp.run(cmd)
        if result.returncode == 42:
            raise Failure('riot_rejected', input_id=i+1)
        result.check_returncode()
    else:
        riot_checks = ['--strict', '--check'] if validate else ['--nocheck']
        with decoded.open('rb') as source, out.open('wb') as dest:
            sp.run(['riot', *riot_checks, '--syntax='+FORMATS[ext], '--base='+src.as_uri(),
                    '--stream='+out.suffix[1:], '-'], stdin=source, stdout=dest, check=True)
    decoded.unlink()
    if triple and graph:
        # RIOT streaming N-Triples has exactly one statement per line, with literal newlines escaped.
        quads = out.with_suffix('.nq')
        suffix = b' <'+graph.encode()+b'> .\n'
        with out.open('rb') as source, quads.open('wb') as dest:
            for line in source:
                if not line.endswith(b' .\n'):
                    raise Failure('unexpected_riot_output', input_id=i+1)
                dest.write(line[:-3]+suffix)
        out.unlink()
        out = quads
    return out, {'input_id': i+1, 'source': str(src), 'syntax': FORMATS[ext], 'decoded_bytes': count, 'sha256_decoded': digest.hexdigest()}


def ordered_prepare(inputs, tmp, graph, log, threads, validate, check_nul, tolerate):
    with concurrent.futures.ThreadPoolExecutor(max_workers=threads) as pool:
        jobs = (pool.submit(prepare, job, tmp, graph, log, validate, check_nul, tolerate)
                for job in enumerate(inputs))
        pending = deque(islice(jobs, 2 * threads))
        while pending:
            yield pending.popleft().result()
            pending.extend(islice(jobs, 1))


def prepare_inputs(inputs, tmp, graph, log, threads, manifest, *, validate, check_nul, rejection_report=None):
    paths, preview = [], []
    total = preview_bytes = rejected = 0
    report = None
    with ExitStack() as files:
        stream = files.enter_context(manifest.open('x', encoding='ascii'))
        for path, record in ordered_prepare(inputs, tmp, graph, log, threads, validate, check_nul, rejection_report is not None):
            if path is None:
                if report is None:
                    fd = os.open(rejection_report, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                    report = files.enter_context(os.fdopen(fd, 'w', encoding='ascii', buffering=1))
                print(json.dumps(record, ensure_ascii=True), file=report)
                rejected += 1
                log.emit('input_rejected', level='warning', input_id=record['input_id'], reason=record['reason'])
                continue
            # Accepted-input provenance uses dense ordinals, independently of discovery IDs.
            record['input_id'] = len(paths)+1
            line = json.dumps(record, ensure_ascii=True, separators=(',', ':'))
            stream.write(line + '\n')
            if len(paths) == len(preview) < PREVIEW_ROWS and preview_bytes + len(line) <= PREVIEW_BYTES:
                preview.append(record)
                preview_bytes += len(line)
            paths.append(path)
            total += record['decoded_bytes']
    summary = dict(input_count=len(paths), total_decoded_bytes=total, input_preview=preview, input_manifest=MANIFEST)
    if rejected:
        log.emit('inputs_rejected', level='warning', rejected_count=rejected, accepted_count=len(paths))
        require(paths, 'all_inputs_rejected')
        summary.update(rejected_input_count=rejected, rejected_input_report=rejection_report.name)
    return paths, summary


def bulk_load(paths, tmp, ds, mode):
    # A Java launcher argument file avoids exec's argv limit without joining RDF
    # documents (which would give repeated blank-node labels a shared scope).
    args = tmp/'tdbloader.args'
    with args.open('x', encoding='utf-8') as stream:
        stream.write(f'tdb2.tdbloader\n{java_arg("--loc="+str(ds))}\n--loader={mode}\n')
        for path in paths:
            print(java_arg(str(path)), file=stream)
    home = ENV.get('JENA_HOME') or str(Path(shutil.which('tdb2.tdbloader')).resolve().parents[1])
    classpath = os.pathsep.join(filter(None, (f'{home}/lib/*', ENV.get('CLASSPATH'))))
    logging = ENV.get('LOGGING') or f'-Dlog4j.configurationFile=file:{home}/log4j2.properties'
    java = ENV.get('JAVA') or (str(Path(ENV['JAVA_HOME'])/'bin/java') if ENV.get('JAVA_HOME') else 'java')
    sp.run([java, *shlex.split(ENV['JVM_ARGS']), logging, '-cp', classpath, '@'+str(args)], check=True)


def stage_manifest(source, dataset, resources):
    # Scratch may be on another filesystem. Keep only a private sibling across cleanup.
    with tempfile.NamedTemporaryFile(dir=dataset, delete=False) as dest:
        staged = Path(dest.name)
        resources.callback(staged.unlink, missing_ok=True)
        with source.open('rb') as stream:
            shutil.copyfileobj(stream, dest, CHUNK)
    return staged


def atomic(path, writer):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as fp:
        tmp = Path(fp.name)
    try:
        writer(tmp)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def owned_text_index(owner, ds, lucene):
    try:
        return owner.is_file() and json.loads(owner.read_text()) == {'dataset': str(ds), 'index': str(lucene)}
    except (OSError, ValueError):
        return False


def runtime_options(script):
    # Force the internal role even if an operator supplied a different one.
    # Only the script path is positional; NULs preserve the three option strings.
    values = sp.check_output(['sh', '-efu', '-c',
                              'FUSEKI_RUNTIME_ROLE=build; . "$1"; printf "%s\\0%s\\0%s" "$THREADS" "$JAVA_OPTS" "$JVM_ARGS"',
                              'runtime-options', str(script)]).decode().split('\0')
    return dict(zip(('THREADS', 'JAVA_OPTS', 'JVM_ARGS'), values, strict=True))


def main(log, resources):
    log.start('options')
    require(not sys.argv[1:], 'unexpected_arguments', 'build has no positional options; see docs/loader.md')
    require(log.detail in ('quiet', 'summary', 'raw'), 'invalid_diagnostics_mode')
    try:
        interval = int(ENV.get('BUILD_PROGRESS_SECONDS') or 15)
    except ValueError as exc:
        raise Failure('invalid_progress_interval') from exc
    require(5 <= interval <= 300, 'invalid_progress_interval', 'heartbeat must be 5..300 seconds')
    log.heartbeat(interval)
    ENV.update(runtime_options(Path(__file__).resolve().parents[1]/'runtime-options.sh'))
    log.start('lock')
    base = Path(ENV.get('FUSEKI_BASE', '/fuseki')).resolve(strict=True)
    fd = os.open(base, os.O_DIRECTORY | os.O_RDONLY)
    resources.callback(os.close, fd)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError as exc:
        raise Failure('base_busy') from exc
    log.start('configure')
    asm = (base/(ENV.get('ASSEMBLER') or 'config.ttl')).resolve()
    try:
        os.chdir(asm.parent if ENV.get('ASSEMBLER') else base)
    except OSError as exc:
        raise Failure('assembler_unreadable') from exc
    cfg = inspect(asm) if asm.exists() or ENV.get('ASSEMBLER') else {}
    ds = Path(ENV.get('DATASET') or cfg.get('dataset') or base/'databases/ds').resolve()
    skip = flag('SKIP_LOAD')
    spatial = flag('SPATIAL', 'index' in cfg)
    text = flag('TEXT', 'text' in cfg)
    stats = flag('STATS', True)
    compress, xloader = map(flag, ('COMPRESS', 'USE_XLOADER'))
    validate = not flag('SKIP_VALIDATION')
    check_nul = not flag('SKIP_NUL_CHECK')
    bad_inputs = ENV.get('BAD_INPUTS') or 'fail'
    require(bad_inputs in ('fail', 'skip'), 'invalid_bad_inputs_policy', 'BAD_INPUTS must be fail or skip')
    threads = int(ENV['THREADS'])  # validated by runtime-options.sh before any Java tool starts
    graph = ENV.get('GRAPH', '')
    iri = r'[a-zA-Z][a-zA-Z0-9+.-]*:[^\x00-\x20<>"{}|^`\\]+'
    require(not graph or re.fullmatch(iri, graph), 'invalid_graph', 'GRAPH must be an absolute IRI')
    stats_graphs = list(dict.fromkeys(ENV.get('STATS_GRAPH', '').split())) or ['combined']
    require(not stats or all(g in ('combined', 'default', 'union') or re.fullmatch(iri, g) for g in stats_graphs),
            'invalid_stats_graph', 'STATS_GRAPH must be a whitespace-separated list of combined, default, union, or absolute graph IRIs')
    mode = ENV.get('TDB2_MODE') or 'phased'
    require(mode in ('basic', 'phased', 'parallel', 'sequential', 'light'), 'invalid_loader_mode')
    configured_index = cfg.get('index')
    index_override = ENV.get('SPATIAL_INDEX_FILE')
    index = Path(index_override or configured_index or ds/'spatial.index').resolve()
    srs = ENV.get('SRS_URI') or cfg.get('srs')
    run = log.run_id
    backup = None
    if text:
        require(cfg.get('text'), 'text_not_configured')
        require(ds == cfg.get('dataset'), 'text_dataset_mismatch')
        lucene = cfg['text']
        # textindexer uses the original assembler even when the spatial stage is off.
        for spatial_path in (configured_index, index if spatial else None):
            if spatial_path is not None:
                require(spatial_path != lucene and spatial_path not in lucene.parents and lucene not in spatial_path.parents,
                        'overlapping_index_paths', 'spatial index and Lucene directory must be separate')
        require(lucene != ds and lucene not in ds.parents, 'text_index_colocated')
        require(ds not in lucene.parents or not lucene.relative_to(ds).parts[0].startswith('Data-'),
                'unsafe_text_index_path', 'Lucene directory cannot be in active TDB2 files')
        owner = lucene/'.loader-owner.json'
        require(not lucene.exists() or lucene.is_dir(), 'unsafe_text_index_path')
        if lucene.exists() and any(lucene.iterdir()):
            require(skip, 'text_index_exists')
            require(owned_text_index(owner, ds, lucene), 'text_index_unmanaged',
                    'move previous Lucene files aside offline before reindexing')
            backup = lucene.with_name(lucene.name+'.before-'+run)
            require(not backup.exists(), 'text_backup_exists')
    if spatial:
        require(not (ds == index or index in ds.parents), 'unsafe_spatial_index_path', 'spatial index overlaps the dataset directory')
        if ds in index.parents:
            require(not index.relative_to(ds).parts[0].startswith('Data-') and index.suffix == '.index',
                    'unsafe_spatial_index_path', 'inside a dataset use a separate .index file outside Data-*')
        if cfg.get('dataset') not in (None, ds):
            require(index_override and index != configured_index and cfg['dataset'] not in index.parents,
                    'spatial_dataset_mismatch', 'DATASET override also requires a separate SPATIAL_INDEX_FILE')
        require(not index.exists() or (skip and index.is_file() and index.name.endswith('.index')), 'spatial_index_exists', 'refusing to overwrite spatial index')
    if skip:
        if not any(ds.glob('Data-[0-9]*/nodes.dat')):
            raise Failure('store_missing')
    else:
        if ds.exists() and (not ds.is_dir() or any(ds.iterdir())):
            raise Failure('store_not_empty')
        require(not xloader or not ds.exists(), 'xloader_store_exists', 'xloader requires an absent dataset directory')
    version_output = sp.check_output(['riot', '--version'], stderr=sp.STDOUT, text=True)
    version_match = re.search(r'^Apache Jena RIOT version [\w.+-]+$', version_output, re.MULTILINE)
    version = version_match[0] if version_match else 'unreported'
    log.emit('plan', maintenance=skip, loader='xloader' if xloader else mode, workers=threads,
             spatial=spatial, text=text, stats=stats, export=compress, graph_targeted=bool(graph), bad_inputs=bad_inputs)
    from default_service import plan
    publish = plan(base, ds, cfg, skip=skip, spatial=spatial, text=text)
    summary = {'inputs': []}
    with tempfile.TemporaryDirectory(prefix='jena-', dir=ENV.get('TMP_DIR') or None) as work:
        tmp = Path(work).resolve()
        if not skip:
            log.start('discover')
            inputs = discover(Path(ENV.get('RDF_DIR') or '/rdf').resolve(), log)
            log.add('files_total', len(inputs))
            log.start('preflight', files_total=len(inputs), files_done=0, decoded_bytes=0, workers=threads,
                      riot_validation=validate, nul_check=check_nul)
            paths, summary = prepare_inputs(inputs, tmp, graph, log, threads, tmp/MANIFEST,
                                            validate=validate, check_nul=check_nul,
                                            rejection_report=base/f'input-rejections-{run}.jsonl' if bad_inputs == 'skip' else None)
            if xloader:
                require(all(re.fullmatch(r'[/\w.-]+', str(p)) for p in (tmp, ds)), 'unsafe_xloader_path', 'xloader requires shell-safe dataset and temporary paths')
            log.start('load', files_total=len(paths), files_done=0)
            ds.parent.mkdir(exist_ok=True, parents=True)
            if xloader:
                # Keep the shell invocation and both Java passes below exec's
                # argument limit. The shim moves the list before the main class.
                args = tmp/'xloader-inputs.args'
                with args.open('x', encoding='utf-8') as stream:
                    for path in paths:
                        print(path, file=stream)
                shim = tmp/'xloader-java'
                wrapper = Path(__file__).with_name('xloader_java.py')
                shim.write_text(f'#!/bin/sh\nexec {shlex.quote(sys.executable)} -B {shlex.quote(str(wrapper))} "$@"\n')
                shim.chmod(0o700)
                env = {**ENV, 'JAVA': str(shim), 'XLOADER_REAL_JAVA': ENV.get('JAVA') or 'java',
                       'XLOADER_INPUTS': str(args)}
                sp.run(['tdb2.xloader', '--loc', ds, '--threads', str(threads), '--tmpdir', tmp, '@'+str(args)],
                       env=env, check=True)
                log.add('files_done', len(paths))
            else:
                ds.mkdir(exist_ok=True)
                require(not any(ds.iterdir()), 'store_not_empty')
                bulk_load(paths, tmp, ds, mode)
                log.add('files_done', len(paths))
        else:
            for stage in ('discover', 'preflight', 'load'):
                log.skip(stage, 'skip_load')
        if text:
            log.start('text')
            require(hashlib.sha256(asm.read_bytes()).hexdigest() == cfg['assembler_sha256'], 'assembler_changed')
            if not backup and lucene != ds:
                require(not lucene.exists() or not any(lucene.iterdir()), 'text_index_exists')
            if backup:
                lucene.rename(backup)
                log.emit('index_backup_created')
            home = Path(ENV.get('FUSEKI_HOME', '/opt/fuseki'))
            classpath = f'{home}/fuseki-server.jar{os.pathsep}{home}/lib/*'
            sp.run(['java', *shlex.split(ENV.get('JVM_ARGS', '')), '--add-modules', 'jdk.incubator.vector', '-cp', classpath,
                    'org.apache.jena.query.text.cmd.textindexer', '--desc='+asm.as_uri()], check=True)
            require(any(lucene.glob('segments_*')), 'missing_text_segments')
            if lucene != ds:
                atomic(owner, lambda p: p.write_text(json.dumps({'dataset': str(ds), 'index': str(lucene)})))
        else:
            log.skip('text', 'disabled')
        if spatial:
            # textindexer may initialize a nested GeoSPARQL dataset and change RDF.
            # Always build the final spatial snapshot after those changes.
            log.start('spatial')
            index.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=index.parent) as stage:
                new = Path(stage)/'spatial.index'
                sp.run(['spatial-index', '--dataset', ds, '--index', new, *(['--srs', srs] if srs else [])], check=True)
                initialized_by_text = text and index == configured_index and index.is_file() and not index.is_symlink()
                require(skip or not index.exists() or initialized_by_text, 'spatial_index_exists')
                new.replace(index)
        else:
            log.skip('spatial', 'disabled')
        if stats:
            log.start('stats')
            active = max(p.parent for p in ds.glob('Data-[0-9]*/nodes.dat'))
            home = ENV.get('JENA_HOME') or str(Path(shutil.which('tdb2.tdbstats')).resolve().parents[1])
            def write_stats(path):
                with path.open('wb') as dest:
                    sp.run(['java', *shlex.split(ENV['JVM_ARGS']), '-cp', f'{home}/lib/*',
                            str(Path(__file__).with_name('BuildStats.java')), str(ds), *stats_graphs], stdout=dest, check=True)
            atomic(active/'stats.opt', write_stats)
        else:
            log.skip('stats', 'disabled')
        if compress:
            log.start('export')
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
            log.add('compressed_bytes', (ds/'export.nq.gz').stat().st_size)
        else:
            log.skip('export', 'disabled')
        if not skip:
            staged = stage_manifest(tmp/MANIFEST, ds, resources)
        log.start('cleanup')  # private scratch removal may take time or fail
    log.start('receipt')
    # Explicit public schema: do not spill assembler-internal keys into the receipt.
    receipt = {'receipt_version': 1 if skip else 2, 'run_id': run, 'utc': datetime.datetime.now(datetime.UTC).isoformat(), 'dataset': str(ds),
               'assembler': str(asm) if cfg else None, 'assembler_sha256': cfg.get('assembler_sha256'),
               'configured_text_directory': str(cfg['text']) if 'text' in cfg else None,
               **summary, 'jena': version, 'python': platform.python_version(), 'graph': graph if not skip and graph else None,
               'loader_code_sha256': {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                                      for p in Path(__file__).parent.iterdir() if p.suffix in ('.py', '.java') and p.is_file()},
               'skip_load': skip, 'loader': None if skip else ('xloader' if xloader else mode), 'threads': threads,
               'text_enabled': text, 'spatial_index': str(index) if spatial else None, 'srs_uri': srs if spatial else None,
               'stats': stats, 'stats_graph': ' '.join(stats_graphs) if stats else None,
               'compressed_export': compress, 'text_backup': str(backup) if backup else None}
    if not skip:
        receipt.update(riot_validation=validate, nul_check=check_nul, bad_inputs=bad_inputs)
    name = ('maintenance-'+run if skip else 'generation')+'.json'
    with ExitStack() as rollback:
        if not skip:
            staged.replace(ds/MANIFEST)
            rollback.callback((ds/MANIFEST).unlink, missing_ok=True)
        atomic(ds/name, lambda p: p.write_text(json.dumps(receipt, indent=2)+'\n'))
        rollback.callback((ds/name).unlink, missing_ok=True)
        if publish:
            publish()
        rollback.pop_all()
    log.emit('receipt_written', kind='maintenance' if skip else 'generation')
    if summary.get('rejected_input_count'):
        log.emit('completed_with_skips', level='warning', rejected_count=summary['rejected_input_count'],
                 accepted_count=summary['input_count'])


if __name__ == '__main__':
    log = Events()
    with ExitStack() as resources:
        try:
            main(log, resources)
        except Exception as exc:  # noqa: BLE001 - sanitize all errors at the process boundary
            sys.exit(log.end(exc))
        sys.exit(log.end())
