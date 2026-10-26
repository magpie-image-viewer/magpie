# SPDX-License-Identifier: GPL-3.0-or-later
"""The session log: one JSON-lines file per viewer process, for the owner to review what the viewer did and showed.

start(state_dir) opens <state_dir>/logs/session-<YYYYmmdd-HHMMSS>-<pid>.jsonl and keeps the newest KEEP files of that
folder (older session files there are deleted, nothing else). Every record is one line {t: ISO local time of the event, ms: monotonic
milliseconds since the process start, src: 'server' or 'client', kind, ...fields}. The server writes startup, stop, http
(errors and slow requests), ratemode and roi records; the page posts its own (POST /api/sessionlog, batched). Appends are
thread-safe and flushed per line, and nothing here raises into a caller: a log that cannot be written is dropped silently.

Readers: files() lists the session files, read(name, since, limit) returns records from line number `since` on. A name must be
a session file's own name, so a request cannot leave the logs folder. The log file lives in the (untracked) state folder and
holds paths and frame names of the owner's machine; it is never committed.

Trace mode: with MAGPIE_TRACE=<file> set, every record is also appended to that file (outside the state folder, so a reader
needs no access to it), every HTTP request is logged with its duration (kind 'http') and trace(kind, **fields) records the
loader's phases (kind names start with 'tr_'). Without the variable none of that runs and nothing changes.
"""

import json
import os
import re
import threading
import time
from datetime import datetime

KEEP = 30  # session files kept in the logs folder (the newest by modified time)
SLOW_MS = 500  # a request slower than this is logged (kind 'http', slow)
TRACE_QUIET = ('/api/status', '/api/sessionlog')  # polls and the log's own posts: traced only when slow or failed
READ_MAX = 5000  # records one read() returns at most
BATCH_MAX = 2000  # records one client batch may hold (the rest is dropped)
NAME_RE = re.compile(r'^session-\d{8}-\d{6}-\d+\.jsonl$')  # the only file names the readers accept

_LOCK = threading.Lock()
_F = None  # the open file of this process
_PATH = ''  # its path
_T0 = time.monotonic()
TRACE = os.environ.get('MAGPIE_TRACE', '').strip()  # '' = off; else the file the trace is appended to
_TF = None  # the open trace file


def _clean(v):
    """a JSON-safe copy of v (numpy values, NaN and anything odd become plain values or text)"""
    if isinstance(v, dict):
        return {str(k): _clean(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_clean(x) for x in v]
    if isinstance(v, (str, bool)) or v is None:
        return v
    if isinstance(v, int):
        return v
    try:
        f = float(v)
    except (TypeError, ValueError):
        return str(v)
    return f if f == f and f not in (float('inf'), float('-inf')) else None


def _local(iso):
    """the client's ISO time text (UTC, 'Z') as the server's local ISO text with milliseconds ('' when it does not parse)"""
    try:
        d = datetime.fromisoformat(str(iso).replace('Z', '+00:00'))
        if d.tzinfo is None:
            return d.isoformat(timespec='milliseconds')
        return d.astimezone().replace(tzinfo=None).isoformat(timespec='milliseconds')
    except ValueError:
        return ''


def _line(src, kind, fields):
    rec = {
        't': fields.pop('_t', '') or datetime.now().isoformat(timespec='milliseconds'),
        'ms': round(1e3 * (time.monotonic() - _T0), 1),
    }
    rec['src'] = src
    rec['kind'] = str(kind)[:40]
    for k, v in fields.items():
        if k not in rec:
            rec[k] = _clean(v)
    return json.dumps(rec, ensure_ascii=False, allow_nan=False, separators=(',', ':'))


def start(state_dir, **startup):
    """open this process's log file in <state_dir>/logs, prune the folder to the newest KEEP files and write the startup
    record with the given fields -> the file's path ('' when it could not be opened)"""
    global _F, _PATH
    try:
        d = os.path.join(os.path.abspath(state_dir), 'logs')
        os.makedirs(d, exist_ok=True)
        name = f'session-{datetime.now().strftime("%Y%m%d-%H%M%S")}-{os.getpid()}.jsonl'
        with _LOCK:
            _F = open(os.path.join(d, name), 'a', encoding='utf-8', buffering=1)
            _PATH = os.path.join(d, name)
        _prune(d)
    except OSError:
        _F, _PATH = None, ''
        return ''
    _open_trace()
    event('startup', pid=os.getpid(), trace=bool(_TF), **startup)
    return _PATH


def _open_trace():
    """open the MAGPIE_TRACE file (append); on failure the trace stays off"""
    global _TF
    if not TRACE:
        return
    try:
        with _LOCK:
            _TF = open(TRACE, 'a', encoding='utf-8', buffering=1)
    except OSError:
        _TF = None


def trace_on():
    """True when MAGPIE_TRACE is set and its file is open"""
    return _TF is not None


def trace(kind, **fields):
    """append one 'tr_<kind>' server record, only in trace mode (the loader's phases and image timings)"""
    if _TF is not None:
        event('tr_' + kind, **fields)


def _prune(d):
    """delete the oldest session files of folder d beyond KEEP (only names that match NAME_RE)"""
    try:
        fs = [(os.path.getmtime(os.path.join(d, n)), n) for n in os.listdir(d) if NAME_RE.match(n)]
        for _, n in sorted(fs)[: max(0, len(fs) - KEEP)]:
            if os.path.join(d, n) != _PATH:
                os.remove(os.path.join(d, n))
    except OSError:
        pass


def path():
    """the path of this process's log file ('' before start() or when it could not be opened)"""
    return _PATH


def _write(lines):
    if not lines or (_F is None and _TF is None):
        return
    try:
        with _LOCK:
            for f in (_F, _TF):
                if f is not None:
                    f.write('\n'.join(lines) + '\n')
                    f.flush()
    except (OSError, ValueError):
        pass


def event(kind, **fields):
    """append one server record"""
    try:
        _write([_line('server', kind, fields)])
    except Exception:  # noqa: BLE001 - the log never breaks the caller
        pass


def events(kind, rows):
    """append one server record per dict in rows, in one write"""
    try:
        _write([_line('server', kind, r) for r in rows])
    except Exception:  # noqa: BLE001
        pass


def client(batch):
    """append the page's records: batch is a list of dicts {kind, ...}; each is written with src 'client'. Its `t` is the page's own event time
    converted to the server's local time (the page's original text stays in `ct`), `at` is the arrival time. Returns the number written"""
    n = 0
    try:
        lines = []
        for r in (batch if isinstance(batch, list) else [])[:BATCH_MAX]:
            if isinstance(r, dict) and r.get('kind'):
                f = {k: v for k, v in r.items() if k not in ('kind', 't', 'ms', 'src', 'at')}
                f['at'] = datetime.now().isoformat(timespec='milliseconds')  # arrival at the server
                if 't' in r:
                    f['ct'] = r['t']
                    ev = _local(r['t'])
                    if ev:
                        f['_t'] = ev
                lines.append(_line('client', r['kind'], f))
        _write(lines)
        n = len(lines)
    except Exception:  # noqa: BLE001
        pass
    return n


def http_done(method, url, status, ms, tb=None):
    """log a finished request when it failed (status 400 and above, with the traceback when there is one) or ran longer than
    SLOW_MS; the endpoint is the URL without its query"""
    try:
        bad = status is not None and status >= 400
        slow = ms > SLOW_MS
        ep = url.split('?', 1)[0]
        if not (bad or slow or (_TF is not None and ep not in TRACE_QUIET)):
            return
        f = dict(method=method, endpoint=ep, status=status, dur_ms=round(ms, 1), slow=slow)
        if tb:
            f['error'] = tb[-1500:]
        event('http', **f)
    except Exception:  # noqa: BLE001
        pass


def _dir():
    return os.path.dirname(_PATH) if _PATH else ''


def files():
    """the session files of this process's logs folder, newest first -> [{name, size, mtime, current}]"""
    d = _dir()
    out = []
    try:
        for n in os.listdir(d):
            if NAME_RE.match(n):
                st = os.stat(os.path.join(d, n))
                out.append(dict(name=n, size=st.st_size, mtime=st.st_mtime, current=os.path.join(d, n) == _PATH))
    except OSError:
        pass
    return sorted(out, key=lambda x: -x['mtime'])


def read(name, since=0, limit=READ_MAX):
    """the records of session file `name` from line number `since` (0-based) on, at most `limit` (READ_MAX at most) ->
    dict(file, records [each with its line number as n], next the line number to ask for next, size). None when the name is
    not a session file of the logs folder"""
    d = _dir()
    if not d or not isinstance(name, str) or not NAME_RE.match(name) or not os.path.isfile(os.path.join(d, name)):
        return None
    since = max(0, int(since or 0))
    limit = max(0, min(READ_MAX, int(READ_MAX if limit is None else limit)))
    recs, i = [], 0
    try:
        with open(os.path.join(d, name), encoding='utf-8', errors='replace') as f:
            for i, ln in enumerate(f):
                if i < since:
                    continue
                if len(recs) >= limit:
                    break
                try:
                    r = json.loads(ln)
                except ValueError:
                    continue
                if isinstance(r, dict):
                    r['n'] = i
                    recs.append(r)
            else:
                i += 1
    except OSError:
        pass
    return dict(file=name, records=recs, next=max(since, i), size=os.path.getsize(os.path.join(d, name)))
