"""Project local, bounded loader snapshots. No file or URI named by a receipt is opened."""
import datetime
import hashlib
import json
import os
import re
import stat
import sys
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit

MAX_BYTES = 256 * 1024
MAX_ENTRIES, MAX_HISTORY, MAX_INPUTS = 256, 8, 32
PREVIEW_BYTES = 64 * 1024
V2_INPUT_FIELDS = ('input_count', 'total_decoded_bytes', 'input_preview', 'input_manifest')
UUID = r'[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}'
HASH = r'[0-9a-f]{64}'
READ = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK


@contextmanager
def directory(path):
    """Walk from / with pinned dirfds; no check-then-open of symlinks."""
    parts = Path(path).parts
    if not parts or parts[0] != '/' or '..' in parts:
        raise ValueError()
    fd = os.open('/', READ | os.O_DIRECTORY)
    try:
        for part in parts[1:]:
            child = os.open(part, READ | os.O_DIRECTORY, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


class TooLarge(ValueError):
    pass


def read(fd, name, limit):
    if name in ('', '.', '..') or '/' in name:
        raise ValueError()
    # O_PATH pins the inode without opening a FIFO/device for reading. Reopen
    # only the checked regular inode, not the possibly replaced directory entry.
    handle = os.open(name, os.O_PATH | os.O_NOFOLLOW, dir_fd=fd)
    try:
        attrs = os.fstat(handle)
        if not stat.S_ISREG(attrs.st_mode):
            raise ValueError()
        if attrs.st_size > limit:
            raise TooLarge()
        with open(f'/proc/self/fd/{handle}', 'rb') as f:
            data = f.read(limit + 1)
        if len(data) > limit:
            raise TooLarge()
        return data
    finally:
        os.close(handle)


def filename(value):
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError()
    if len(value) > 1024 or not re.fullmatch(r'/(?:[\w .-]+/)*[\w .-]{1,128}', value, re.ASCII):
        return '[redacted]'
    return value.rsplit('/', 1)[1]


def iri(value):
    if value is None or value == '':
        return None
    if not isinstance(value, str):
        raise ValueError()
    if len(value) <= 256 and re.fullmatch(r'[A-Za-z0-9:/._~-]+', value):
        uri = urlsplit(value)
        if (uri.scheme in ('https', 'http') and uri.hostname) or uri.scheme == 'urn':
            return value
    return '[redacted]'


def checked(value, pattern):
    if type(value) is not str or len(value) > 128 or not re.fullmatch(pattern, value):
        raise ValueError()
    return value


def integer(value):
    if type(value) is not int or not 0 <= value < 2**63:
        raise ValueError()
    return value


def boolean(value):
    if type(value) is not bool:
        raise ValueError()
    return value


def index_settings(r, version):
    # Legacy receipts stored assembler hints separately from effective arguments.
    # Only project those historical facts for an actual unversioned receipt.
    out = dict(text_enabled=boolean(r['text_enabled']), text_backup=filename(r['text_backup']),
               spatial_index=filename(r['spatial_index']), srs_uri=iri(r['srs_uri']))
    if version is None:
        geo = r.get('geo', 'False')
        if geo not in ('True', 'False'):
            raise ValueError()
        out.update(text_directory=filename(r.get('text')), geo_configured=geo == 'True',
                   configured_spatial_index=filename(r.get('index')), configured_srs=iri(r.get('srs')))
    else:
        if any(k in r for k in ('geo', 'text', 'index', 'srs')):
            raise ValueError()  # mixed legacy/current schemas are ambiguous
        out['text_directory'] = filename(r['configured_text_directory'])
        if (out['text_enabled'] and out['text_directory'] is None or
                out['text_backup'] is not None and not (out['text_enabled'] and r['skip_load']) or
                out['spatial_index'] is None and r['srs_uri'] is not None):
            raise ValueError()
    return out


def project_row(row):
    return {'source_file': filename(row['source']), 'decoded_bytes': integer(row['decoded_bytes']),
            'syntax': checked(row['syntax'], r'Turtle|TriG|N-Quads|N-Triples|RDF/XML'),
            'sha256_decoded': checked(row['sha256_decoded'], HASH)}


def project_v2_inputs(r):
    if r['skip_load'] or 'inputs' in r or r['input_manifest'] != 'generation-inputs.jsonl':
        raise ValueError()
    count, total = integer(r['input_count']), integer(r['total_decoded_bytes'])
    preview = r['input_preview']
    if not count or type(preview) is not list or len(preview) > min(count, MAX_INPUTS):
        raise ValueError()
    size = 0
    for ordinal, row in enumerate(preview, 1):
        if integer(row['input_id']) != ordinal or type(row['source']) is not str:
            raise ValueError()
        size += len(json.dumps(row, ensure_ascii=True, separators=(',', ':')))
    rows = [project_row(row) for row in preview]
    subtotal = sum(row['decoded_bytes'] for row in rows)
    truncated = count > len(rows)
    if size > PREVIEW_BYTES or subtotal > total or (not truncated and subtotal != total):
        raise ValueError()
    return dict(input_count=count, total_decoded_bytes=total, inputs=rows, inputs_truncated=truncated)


def project(r, store, config, current_hash, maintenance_id):
    version = integer(r['receipt_version']) if 'receipt_version' in r else None
    if version not in (None, 1, 2) or (version != 2 and any(k in r for k in V2_INPUT_FIELDS)):
        raise ValueError()
    if r['dataset'] != store:
        return {'status': 'recorded store does not match'}
    run = checked(r['run_id'], UUID)
    skip = boolean(r['skip_load'])
    if skip != (maintenance_id is not None) or (skip and maintenance_id != run):
        raise ValueError()
    utc = datetime.datetime.fromisoformat(r['utc'])
    if utc.utcoffset() != datetime.timedelta(0):
        raise ValueError()
    out = {'status': 'recorded', 'run_id': run, 'utc': utc.isoformat(), 'skip_load': skip}
    if version is not None:
        out['receipt_version'] = version
        if ((r['assembler'] is None and r['assembler_sha256'] is not None) or
                (skip and (r['loader'] is not None or r['graph'] is not None))):
            raise ValueError()
    assembler = r['assembler']
    out['assembler_file'] = filename(assembler)
    if assembler is not None:
        digest = checked(r['assembler_sha256'], HASH)
        out['assembler_sha256'] = digest
        out['assembler_comparison'] = ('not comparable' if config != assembler or not current_hash else
                                       'same file hash' if current_hash == digest else 'different file hash')
    loader = None if version is not None and skip else checked(r['loader'], r'basic|sequential|parallel|phased|light|xloader')
    out.update(loader=loader, threads=integer(r['threads']),
               jena=checked(r['jena'], r'unreported|Apache Jena RIOT version [0-9.]+(?:-SNAPSHOT)?'),
               python=checked(r['python'], r'[0-9.]+'), triples_graph=iri(r['graph']),
               loader_code_sha256={k: checked(r['loader_code_sha256'][k], HASH) for k in ('build.py', 'settings.py')})
    for key in ('stats', 'compressed_export'):
        out[key] = boolean(r[key])
    out.update(index_settings(r, version))
    if not out['threads']:
        raise ValueError()
    if version == 2:
        out.update(project_v2_inputs(r))
        return out
    inputs = r['inputs']
    if type(inputs) is not list or (skip and inputs) or (not skip and not inputs):
        raise ValueError()
    out['input_count'] = len(inputs)
    out['inputs'] = [project_row(row) for row in inputs[:MAX_INPUTS]]
    if len(inputs) > MAX_INPUTS:
        out['inputs_truncated'] = True
    return out


def unique_keys(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError()
    return obj


def invalid_constant(_):
    raise ValueError()


def receipt(fd, name, store, config, digest, maintenance_id=None):
    try:
        record = json.loads(read(fd, name, MAX_BYTES).decode('utf-8'), object_pairs_hook=unique_keys, parse_constant=invalid_constant)
        return project(record, store, config, digest, maintenance_id)
    except FileNotFoundError:
        return {'status': 'no receipt'}
    except TooLarge:
        return {'status': 'receipt exceeds limit', 'truncated': True}
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError, AttributeError):
        return {'status': 'invalid or unreadable receipt'}


def describe(store, config):
    # Both arguments come from Fuseki startup/live objects, NEVER HTTP or a receipt.
    digest = None
    if config:
        path = Path(config)
        try:
            with directory(path.parent) as fd:
                digest = hashlib.sha256(read(fd, path.name, 1024 * 1024)).hexdigest()
        except (OSError, ValueError):
            pass
    out = {'current_config_file': filename(config), 'current_config_sha256': digest}
    if not store:
        return out
    out['live_store_directory'] = filename(store)
    try:
        with directory(store) as fd:
            out['generation'] = receipt(fd, 'generation.json', store, config, digest)
            history = out['maintenance'] = []
            with os.scandir(fd) as entries:
                for n, entry in enumerate(entries):
                    if n >= MAX_ENTRIES:
                        out['maintenance_truncated'] = True
                        break
                    match = re.fullmatch(r'maintenance-(' + UUID + r')\.json', entry.name)
                    if match:
                        if len(history) >= MAX_HISTORY:
                            out['maintenance_truncated'] = True
                            break
                        history.append(receipt(fd, entry.name, store, config, digest, match[1]))
    except (ValueError, OSError):
        out['receipt_status'] = 'store directory unavailable'
    return out


if __name__ == '__main__':
    store, config = json.load(sys.stdin)
    print(json.dumps(describe(store, config), allow_nan=False))
