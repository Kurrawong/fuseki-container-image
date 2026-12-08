"""Bridge only the stock, fresh offline fallback to Fuseki's service discovery."""
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path

from events import Failure


def seed_settings(base, home):
    """Copy the image settings across mounts atomically; never overwrite a site file."""
    with tempfile.NamedTemporaryFile(dir=base) as tmp:
        tmp.write((home/'defaults/config.ttl').read_bytes())
        tmp.flush()
        os.link(tmp.name, base/'config.ttl')


def plan(base, store, cfg, *, skip, spatial, text):
    """Return a final publication step, or None for operator-managed builds."""
    if (skip or spatial or text or cfg.get('dataset') or os.getenv('ASSEMBLER') or os.getenv('DATASET')):
        return None
    home = Path(os.environ.get('FUSEKI_HOME', '/opt/fuseki'))
    settings = base/'config.ttl'
    digest = cfg.get('assembler_sha256')
    if digest and digest != hashlib.sha256((home/'defaults/config.ttl').read_bytes()).hexdigest():
        return None  # Never guess how a custom server config should expose the store.

    def mounted(p):
        # Unlike st_dev comparisons, mountpoint also recognizes same-device bind mounts.
        if not p.exists():
            return False
        code = subprocess.run(['mountpoint', '-q', p]).returncode
        if code not in (0, 32):  # util-linux: 32 means definitely not a mountpoint
            raise Failure('default_service_conflict')
        return code == 0

    if settings.is_symlink() or mounted(settings):
        return None
    directory = base/'configuration'

    def check():
        if ((hashlib.sha256(settings.read_bytes()).hexdigest() if settings.exists() else None) != digest
            or settings.is_symlink() or store != base/'databases/ds'
            or any(p.is_symlink() or mounted(p) for p in (directory, store.parent, store))
            or any(p.is_symlink() or (p.exists() and (not p.is_dir() or any(p.iterdir())))
                   for p in (directory, home/'configuration', base/'system_files'))
            or not os.access(directory if directory.exists() else base, os.W_OK | os.X_OK)):
            raise Failure('default_service_conflict')

    check()  # Refuse ambiguous services and external config directories before loading.

    def publish():
        check()  # Still under the base lock; never replace a concurrent operator edit.
        if digest is None:
            seed_settings(base, home)
        directory.mkdir(exist_ok=True)
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=base) as tmp:
            tmp.write('PREFIX f: <http://jena.apache.org/fuseki#>\n'
                      'PREFIX t: <http://jena.apache.org/2016/tdb#>\n'
                      '[] a f:Service; f:name "ds";\n'
                      '   f:endpoint [ f:name "query"; f:operation f:query ];\n'
                      '   f:dataset [ a t:DatasetTDB2; t:location '
                      + json.dumps(str(store), ensure_ascii=False) + ' ] .\n')
            tmp.flush()
            fd = os.open(directory, os.O_DIRECTORY | os.O_NOFOLLOW)
            try:
                os.link(tmp.name, 'ds.ttl', dst_dir_fd=fd)  # atomic, no replace
            except FileExistsError as exc:
                raise Failure('default_service_conflict') from exc
            finally:
                os.close(fd)

    return publish


if __name__ == '__main__':
    # Discovery-only server startup, under the exclusive base lock. Don't add
    # a timeout to an established deployment that intentionally has no file.
    # Like the entrypoint, ignore the lost+found of a freshly formatted volume.
    base = Path(os.environ['FUSEKI_BASE'])
    if all(p.name == 'lost+found' for p in base.iterdir()):
        seed_settings(base, Path(os.environ['FUSEKI_HOME']))
