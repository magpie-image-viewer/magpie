#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Scratch viewers and the browser (skill magpie-harness): start a viewer from a tree on an agent port, wait until a folder is fully
done, read its frame rows, call the API, take headless-Chrome screenshots with key presses, stop everything by PID, prepare a grading
folder for the owner.

  mh_viewer.py start FOLDER... --port P [--tree T] [--owner-facing] [-j N]   (taskset 0-3, scratch state, --owner agent)
  mh_viewer.py wait FOLDER --port P [--timeout 900]                         pass 1, box pass and Burst Registration done
  mh_viewer.py rows FOLDER --port P [--json OUT] [--fields f1,f2]           the frame rows of /api/folder
  mh_viewer.py api PATH --port P [--post JSON]                              GET (or POST) any /api/... path, prints JSON
  mh_viewer.py shot --port P --out PNG [--hash '#d=..&f=..'] [--keys a,b] [--eval JS] [--size 1920x1080] [--wait-js EXPR]
  mh_viewer.py stop --port P                                                the viewer and every worker it started, by PID
  mh_viewer.py list                                                         viewers this harness started (and whether alive)
  mh_viewer.py grading SRC... --dst DIR                                     a folder of symbolic links (never copies) for the owner

Rules enforced: the owner's ports 8052-8054 and 8060-8061 are refused; agents use 8101-8119; 8120/8121 only with --owner-facing (the
owner asked for a grading viewer). A viewer is never started from the main checkout's state: always a scratch --state-dir and --ratings
under <data>/harness-viewers/<port>. At most two agent viewers at once (RAM); stop them when done. Chrome: google-chrome-stable headless,
its own profile and DevTools port (9380 + port - 8100), stopped by PID."""

import argparse
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.parse
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _mh  # noqa: E402

FIELDS = ('file', 'burst', 'level', 'mg_p', 'rank', 'n_ranked', 'mg_why', 'af_mode', 'error', 'note')
CHROME = shutil.which('google-chrome-stable') or shutil.which('chromium') or 'google-chrome-stable'


def vdir(port):
    return os.path.join(_mh.data_dir(), 'harness-viewers', str(port))


def http(port, path, data=None, timeout=30):
    """JSON of GET (or POST with data) http://127.0.0.1:port/path"""
    _mh.check_port(port, owner=True)
    req = urllib.request.Request(
        f'http://127.0.0.1:{port}{path}',
        data=None if data is None else json.dumps(data).encode(),
        headers={'Content-Type': 'application/json'} if data is not None else {},
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read() or b'null')


def q(folder):
    return urllib.parse.quote(os.path.abspath(folder), safe='')


def cmd_start(a):
    _mh.check_port(a.port, a.owner_facing)
    tree = _mh.use_tree(a.tree)
    rec_p = os.path.join(vdir(a.port), 'viewer.json')
    if os.path.exists(rec_p) and _mh.alive(json.load(open(rec_p))['pid']):
        raise SystemExit(f'a harness viewer already runs on {a.port}: stop it first')
    running = [r for r in list_records() if r['alive'] and r['port'] in _mh.AGENT_PORTS]
    if len(running) >= 2 and not a.owner_facing:
        raise SystemExit(f'two agent viewers already run ({[r["port"] for r in running]}): stop one (RAM rule)')
    d = vdir(a.port)
    shutil.rmtree(os.path.join(d, 'state'), ignore_errors=True)
    os.makedirs(os.path.join(d, 'state'), exist_ok=True)
    cmd = [
        'taskset',
        '-c',
        a.cpus,
        sys.executable,
        os.path.join(tree, 'af_viewer.py'),
        *[os.path.abspath(f) for f in a.folders],
        '--host',
        '127.0.0.1',
        '--port',
        str(a.port),
        '--owner',
        'user-grading' if a.owner_facing else 'agent',
        '--state-dir',
        os.path.join(d, 'state'),
        '--ratings',
        os.path.join(d, 'ratings.csv'),
    ] + (['-j', str(a.j)] if a.j else [])
    log = os.path.join(d, 'viewer.log')
    with open(log, 'ab') as f:
        p = subprocess.Popen(
            cmd,
            cwd=tree,
            stdout=f,
            stderr=subprocess.STDOUT,
            start_new_session=True,
            env=dict(os.environ, PYTHONDONTWRITEBYTECODE='1'),
        )
    _mh.write_json(
        rec_p, dict(pid=p.pid, port=a.port, tree=tree, folders=a.folders, log=log, started=time.strftime('%F %T'))
    )
    end = time.monotonic() + 120
    while time.monotonic() < end:
        if p.poll() is not None:
            raise SystemExit(f'viewer exited at start (code {p.returncode}); log tail:\n' + open(log).read()[-2000:])
        try:
            http(a.port, '/api/engines', timeout=5)
            print(f'http://127.0.0.1:{a.port}/  pid {p.pid}  log {log}')
            return 0
        except OSError:
            time.sleep(0.5)
    _mh.stop_tree(p.pid)
    raise SystemExit(f'viewer not ready after 120 s; log {log}')


def done(st):
    """the full-done rule (tools/check_target_rows.py): pass 1 done, the box pass done or idle, Burst Registration finished or off"""
    if st.get('state') != 'done':
        return False
    box, rgd = st.get('box') or {}, st.get('rgd') or {}
    rs = rgd.get('state')
    return box.get('state') in (None, 'done', 'idle') and (
        rs in (None, 'done', 'off', 'error', 'cancelled') or (rs == 'idle' and not rgd.get('total'))
    )


def cmd_wait(a):
    http(a.port, f'/api/folder?d={q(a.folder)}')
    end = time.monotonic() + a.timeout
    rec = (
        json.load(open(os.path.join(vdir(a.port), 'viewer.json')))
        if os.path.exists(os.path.join(vdir(a.port), 'viewer.json'))
        else None
    )
    st = {}
    while time.monotonic() < end:
        if rec and not _mh.alive(rec['pid']):
            raise SystemExit(f'viewer {rec["pid"]} died; log {rec["log"]}')
        st = http(a.port, f'/api/status?d={q(a.folder)}')
        if st.get('state') in ('error', 'cancelled'):
            print(json.dumps(st))
            return 1
        if done(st):
            n_tb = open(rec['log']).read().count('Traceback') if rec else '?'
            print(f'done {st.get("done")}/{st.get("total")} err={st.get("err")} tracebacks={n_tb}')
            return 0
        time.sleep(1)
    print(f'TIMEOUT after {a.timeout} s: {json.dumps(st)[:400]}')
    return 1


def cmd_rows(a):
    f = http(a.port, f'/api/folder?d={q(a.folder)}', timeout=120)
    fields = a.fields.split(',') if a.fields else FIELDS
    rows = f.get('frames') or []
    if a.json:
        _mh.write_json(a.json, rows)
    print(_mh.table([{k: r.get(k) for k in fields} for r in rows], fields, 3))
    print(f'{len(rows)} frames; state {f.get("state")} {f.get("done")}/{f.get("total")}')
    return 0


def cmd_api(a):
    print(json.dumps(http(a.port, a.path, json.loads(a.post) if a.post else None, 120), indent=1)[:20000])
    return 0


def _cdp(tree):
    """the stdlib DevTools client of tools/bench_browse_page.py (CDP, ev, press) of the tree"""
    spec = importlib.util.spec_from_file_location('bbp', os.path.join(tree, 'tools', 'bench_browse_page.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def cmd_shot(a):
    _mh.check_port(a.port, owner=True)
    tree = _mh.use_tree(a.tree)
    bb = _cdp(tree)
    dport = 9380 + (a.port - 8100)
    prof = os.path.join(vdir(a.port), 'chrome')
    shutil.rmtree(prof, ignore_errors=True)
    w, h = (int(v) for v in a.size.split('x'))
    cmd = [
        CHROME,
        '--headless=new',
        '--no-first-run',
        '--no-default-browser-check',
        '--disable-gpu',
        f'--user-data-dir={prof}',
        f'--remote-debugging-port={dport}',
        f'--window-size={w},{h}',
        'about:blank',
    ]
    with open(os.path.join(vdir(a.port), 'chrome.log'), 'ab') as f:
        ch = subprocess.Popen(cmd, stdout=f, stderr=subprocess.STDOUT, start_new_session=True)
    try:
        ws, end = None, time.monotonic() + 30
        while ws is None and time.monotonic() < end:
            try:
                ws = next(
                    (
                        t['webSocketDebuggerUrl']
                        for t in json.loads(urllib.request.urlopen(f'http://127.0.0.1:{dport}/json', timeout=3).read())
                        if t.get('type') == 'page'
                    ),
                    None,
                )
            except OSError:
                time.sleep(0.3)
        if ws is None:
            raise SystemExit('chrome DevTools did not come up')
        c = bb.CDP(ws)
        c.call('Emulation.setDeviceMetricsOverride', dict(width=w, height=h, deviceScaleFactor=1, mobile=False))
        c.call('Page.enable')
        c.call('Page.navigate', dict(url=f'http://127.0.0.1:{a.port}/{a.hash or ""}'))
        end = time.monotonic() + a.timeout
        while time.monotonic() < end:
            try:
                if bb.ev(c, a.wait_js):
                    break
            except RuntimeError:
                pass
            time.sleep(0.5)
        time.sleep(a.settle)
        for k in a.keys.split(',') if a.keys else []:
            bb.press(c, dict(key=k, text=k) if len(k) == 1 else dict(key=k))
            time.sleep(a.settle)
        if a.eval:
            print(json.dumps(bb.ev(c, a.eval)))
        import base64

        png = c.call('Page.captureScreenshot', dict(format='png'))['data']
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        open(a.out, 'wb').write(base64.b64decode(png))
        print(a.out)
        c.close()
    finally:
        _mh.stop_tree(ch.pid, (5, 5))
        shutil.rmtree(prof, ignore_errors=True)
    return 0


def list_records():
    root = os.path.join(_mh.data_dir(), 'harness-viewers')
    out = []
    for p in sorted(os.listdir(root)) if os.path.isdir(root) else []:
        f = os.path.join(root, p, 'viewer.json')
        if os.path.exists(f):
            r = json.load(open(f))
            r['alive'] = _mh.alive(r['pid'])
            out.append(r)
    return out


def cmd_list(a):
    for r in list_records():
        print(
            f'port {r["port"]} pid {r["pid"]} {"ALIVE" if r["alive"] else "gone"} tree {r["tree"]} started {r["started"]}'
        )
    return 0


def cmd_stop(a):
    _mh.check_port(a.port, owner=True)
    f = os.path.join(vdir(a.port), 'viewer.json')
    if not os.path.exists(f):
        raise SystemExit(f'no harness viewer recorded on {a.port} (this tool stops only viewers it started)')
    r = json.load(open(f))
    left = _mh.stop_tree(r['pid']) if _mh.alive(r['pid']) else 0
    print(f'stopped pid {r["pid"]} on {a.port}; workers left alive: {left}')
    os.remove(f)
    return 1 if left else 0


def cmd_grading(a):
    """a folder of symbolic links to the source CR3s (never copies; the raws stay read only), for a grading viewer the owner opens"""
    os.makedirs(a.dst, exist_ok=True)
    tree = _mh.use_tree(a.tree)
    n = 0
    for t in _mh.targets(a.src, tree):
        link = os.path.join(a.dst, os.path.basename(t['path']))
        if os.path.lexists(link):
            if os.path.realpath(link) != os.path.realpath(t['path']):
                raise SystemExit(f'{link} already links elsewhere: names repeat across cards; use separate folders')
            continue
        os.symlink(t['path'], link)
        n += 1
    print(f'{n} links in {a.dst}; start it for the owner with: mh_viewer.py start {a.dst} --port 8120 --owner-facing')
    return 0


def main():
    _mh.load_env()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--tree')
    sp = ap.add_subparsers(dest='cmd', required=True)
    s = sp.add_parser('start')
    s.add_argument('folders', nargs='+')
    s.add_argument('--port', type=int, required=True)
    s.add_argument('--owner-facing', action='store_true')
    s.add_argument('--cpus', default='0-3')
    s.add_argument('-j', type=int)
    s = sp.add_parser('wait')
    s.add_argument('folder')
    s.add_argument('--port', type=int, required=True)
    s.add_argument('--timeout', type=int, default=900)
    s = sp.add_parser('rows')
    s.add_argument('folder')
    s.add_argument('--port', type=int, required=True)
    s.add_argument('--json')
    s.add_argument('--fields')
    s = sp.add_parser('api')
    s.add_argument('path')
    s.add_argument('--port', type=int, required=True)
    s.add_argument('--post')
    s = sp.add_parser('shot')
    s.add_argument('--port', type=int, required=True)
    s.add_argument('--out', required=True)
    s.add_argument('--hash')
    s.add_argument('--keys')
    s.add_argument('--eval')
    s.add_argument('--size', default='1920x1080')
    s.add_argument('--wait-js', default="typeof S !== 'undefined' && document.readyState === 'complete'")
    s.add_argument('--timeout', type=int, default=60)
    s.add_argument('--settle', type=float, default=1.5)
    sp.add_parser('list')
    s = sp.add_parser('stop')
    s.add_argument('--port', type=int, required=True)
    s = sp.add_parser('grading')
    s.add_argument('src', nargs='+')
    s.add_argument('--dst', required=True)
    a = ap.parse_args()
    fn = dict(
        start=cmd_start,
        wait=cmd_wait,
        rows=cmd_rows,
        api=cmd_api,
        shot=cmd_shot,
        list=cmd_list,
        stop=cmd_stop,
        grading=cmd_grading,
    )[a.cmd]
    sys.exit(fn(a))


if __name__ == '__main__':
    main()
