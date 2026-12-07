"""Build-only event stream. Never serialize exception text, argv, paths, or child output."""
import datetime
import json
import os
import subprocess
import threading
import time
import uuid


class Failure(Exception):
    def __init__(self, reason, *, input_id=None, cause=None, detail=None, option=None):
        super().__init__(detail or reason)
        self.fields = {'reason': reason}
        if option in ('SKIP_LOAD', 'SKIP_VALIDATION', 'SKIP_NUL_CHECK', 'TEXT', 'SPATIAL', 'STATS', 'COMPRESS', 'USE_XLOADER'):
            self.fields['option'] = option  # name only, never the supplied value
        if input_id is not None:
            self.fields['input_id'] = input_id
        if isinstance(cause, subprocess.CalledProcessError):
            rc = cause.returncode
            self.fields['child_exit' if rc >= 0 else 'child_signal'] = abs(rc)


def require(condition, reason, detail=None):
    """Only literal, bounded reason codes go on the event stream; detail is raw stderr only."""
    if not condition:
        raise Failure(reason, detail=detail)


class Events:
    def __init__(self):
        self.run_id = str(uuid.uuid4())
        self.lock = threading.RLock()
        self.done = threading.Event()
        self.seq = 0
        self.stage = None
        self.origin = time.monotonic()
        self.counts = {}
        # Save the attached stdout exclusively for events. Even grandchildren/Java
        # native logs cannot accidentally put non-JSON bytes on that stream.
        self.output = os.fdopen(os.dup(1), 'w', encoding='utf-8')
        self.stderr = os.fdopen(os.dup(2), 'w', encoding='utf-8')
        self.detail = os.getenv('BUILD_DIAGNOSTICS', 'summary')
        if self.detail != 'raw':
            with open(os.devnull, 'wb') as sink:
                os.dup2(sink.fileno(), 2)
        os.dup2(2, 1)
        self.emit('run_started')
        self.thread = None

    def heartbeat(self, interval):
        self.thread = threading.Thread(target=self._heartbeat, args=(interval,), daemon=True)
        self.thread.start()

    def _heartbeat(self, interval):
        while not self.done.wait(interval):
            with self.lock:
                if self.stage:
                    self.emit('stage_progress', **self.metrics())

    def metrics(self):
        return dict(elapsed_ms=int((time.monotonic()-self.start_time)*1000), **self.counts)

    def emit(self, event, level='info', **fields):
        with self.lock:
            record = dict(v=1, ts=datetime.datetime.now(datetime.UTC).isoformat(timespec='milliseconds'),
                          seq=self.seq+1, run_id=self.run_id, level=level, event=event, **fields)
            if self.stage:
                record['stage'] = self.stage
            line = json.dumps(record, ensure_ascii=True, separators=(',', ':'))+'\n'
            if len(line) > 4096:
                raise Failure('event_too_large')
            self.seq += 1
            self.output.write(line)
            self.output.flush()

    def add(self, key, amount):
        with self.lock:
            self.counts[key] = self.counts.get(key, 0)+amount

    def finish_stage(self):
        if self.stage:
            self.emit('stage_finished', **self.metrics())
            self.stage = None

    def start(self, stage, **counts):
        with self.lock:
            self.finish_stage()
            self.stage, self.start_time, self.counts = stage, time.monotonic(), counts
            self.emit('stage_started', **counts)

    def skip(self, stage, reason):
        with self.lock:
            self.finish_stage()
            self.emit('stage_skipped', stage=stage, reason=reason)

    def end(self, exc=None):
        self.done.set()
        if self.thread:
            self.thread.join()
        elapsed = int((time.monotonic()-self.origin)*1000)
        if exc is None:
            self.finish_stage()
            self.emit('run_finished', outcome='success', exit_code=0, elapsed_ms=elapsed)
            return 0
        failure = exc if isinstance(exc, Failure) else Failure({
            'options': 'invalid_options', 'configure': 'configuration_failed', 'lock': 'base_unavailable',
            'discover': 'discovery_failed', 'preflight': 'validation_failed', 'receipt': 'receipt_failed',
        }.get(self.stage, 'stage_failed'), cause=exc)
        self.emit('stage_failed', 'error', **failure.fields, **self.metrics())
        self.emit('run_finished', 'error', outcome='failure', exit_code=1, elapsed_ms=elapsed, **failure.fields)
        if self.detail != 'quiet':
            print(f"build: {self.stage}: {failure.fields['reason']} (run {self.run_id})", file=self.stderr, flush=True)
        if self.detail == 'raw':
            print(exc.__cause__ or exc, file=self.stderr, flush=True)
        return 1
