#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the ratings SQLite mirror (field/ratings_db.py, Ratings in af_viewer.py). Never imported by the runtime.

usage: python3 tools/ratings_roundtrip.py --scratch DIR --csv RATINGS_COPY.csv [--crash-runs 20]

Works only on copies inside --scratch; --csv is read, never changed. Parts:
  1. round trip CSV -> database -> CSV on synthetic edge cases and on --csv: byte-exact, sha256 before and after;
  2. start-up cases: file changed (database moved aside), file longer (caught up), corrupt database, locked database,
     database missing again (re-imported, new backup);
  3. 50 simulated ratings through Ratings.add in database mode against a control copy in CSV mode: the two files
     must be byte-identical and export(database) == file after every rating; once from the full header, once from
     a shortened header (header extension) and once from a file without a trailing newline;
  4. crash safety: a child process rates in a loop and is killed with SIGKILL; three deterministic kill points
     (after staging, before the commit, after the commit) and --crash-runs random kills. After each restart the
     invariant must hold (or the mismatch path must keep the file) and every acknowledged rating must be in the file.
Exit status 1 on the first failed check."""

import argparse, contextlib, csv, hashlib, io, os, random, shutil, signal, sqlite3, subprocess, sys, tempfile, time, types

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.environ.setdefault('MAGPIE_SHARPLIB', os.path.join(os.path.dirname(ROOT), 'sharplib', 'build'))

from field import ratings_db  # noqa: E402

FAILS = []


def sha(b):
    return hashlib.sha256(b).hexdigest()


def check(ok, what):
    print(('  ok   ' if ok else '  FAIL ') + what)
    if not ok:
        FAILS.append(what)
    return ok


def fresh(d):
    shutil.rmtree(d, ignore_errors=True)
    os.makedirs(d)
    return d


def rows_csv(rows, eol='\r\n'):
    buf = io.StringIO()
    csv.writer(buf, lineterminator=eol).writerows(rows)
    return buf.getvalue().encode()


H = ['t', 'path', 'dir', 'file', 'rating', 'shown', 'model', 'grade', 'tags', 'focus_x', 'focus_y', 'scale']


def cases():
    """name -> (bytes, expected: 'ok' imports exactly, 'refused' stays in CSV mode)"""
    h = rows_csv([H])
    r1 = ['2026-10-01 10:00:00', '/a/b/IMG_1.CR3', 'b', 'IMG_1.CR3', 'sharp', '1', 'm1', 'sharp', '', '10', '20', 'v2']
    r2 = ['2026-10-01 10:00:05', '/a/b/IMG_2.CR3', 'b', 'IMG_2.CR3', 'soft', '0', 'm1', 'soft', 'motion', '', '', 'v2']
    r3 = ['2026-10-01 10:00:09', '/a/c/IMG_1.CR3', 'c', 'IMG_1.CR3', '', '1', 'm1', '', '', '', '', 'v2']
    r1b = [
        '2026-10-01 10:01:00',
        '/a/b/IMG_1.CR3',
        'b',
        'IMG_1.CR3',
        'slight',
        '1',
        'm1',
        'slight',
        '',
        '1.50',
        '-0.0',
        'v2',
    ]
    out = {
        'empty': (b'', 'ok'),
        'header only, CRLF': (rows_csv([H]), 'ok'),
        'header only, LF': (rows_csv([H], '\n'), 'ok'),
        'header only, no newline': (rows_csv([H]).rstrip(b'\r\n'), 'ok'),
        'rows, CRLF': (rows_csv([H, r1, r2, r3]), 'ok'),
        'rows, LF': (rows_csv([H, r1, r2, r3], '\n'), 'ok'),
        'rows, no trailing newline': (rows_csv([H, r1, r2, r3]).rstrip(b'\r\n'), 'ok'),
        'rows, mixed line endings': (rows_csv([H, r1], '\r\n') + rows_csv([r2], '\n') + rows_csv([r3], '\r\n'), 'ok'),
        'rows, blank lines inside and at the end': (rows_csv([H, r1]) + b'\r\n\r\n' + rows_csv([r2]) + b'\n\n', 'ok'),
        'legacy short rows': (rows_csv([H, r1[:5], r2[:7], r3[:2] + [''] * 3, r1b]), 'ok'),
        'long rows (header extended later by hand)': (rows_csv([H, r1, r2 + ['x', 'y'], r3]), 'ok'),
        'quoted commas, quotes and newlines': (
            rows_csv(
                [
                    H,
                    r1[:8] + ['a,b;c', '1', '2', 'v2'],
                    r2[:8] + ['line1\nline2', '', '', 'v2'],
                    r3[:8] + ['crlf\r\ninside "quoted" text', '', '', 'v2'],
                    ['t', '/x,y/IMG "3".CR3', 'x,y', 'IMG "3".CR3'],
                ]
            ),
            'ok',
        ),
        'quote in the middle of a field (literal)': (h + b'a,b"c,d\r\n', 'ok'),
        'duplicate paths': (rows_csv([H, r1, r1b, r1, r2, r1b]), 'ok'),
        'same file names in different folders': (
            rows_csv(
                [H, r1, r3, ['t', '/q/IMG_1.CR3', 'q', 'IMG_1.CR3', 'soft'], ['t', '/r/IMG_1.CR3', 'r', 'IMG_1.CR3']]
            ),
            'ok',
        ),
        'float text kept as written': (
            rows_csv([H, r1[:9] + ['1.50', '2.0e-05', 'nan', 'v2'], r2[:9] + ['0.10', '-0.0', 'inf', 'v2']]),
            'ok',
        ),
        'non-ASCII path': (rows_csv([H, ['t', '/fotos/Vogel_äöü_☃.CR3', 'fotos', 'Vogel_äöü_☃.CR3', 'sharp']]), 'ok'),
        'byte order mark': (b'\xef\xbb\xbf' + rows_csv([H, r1, r2]), 'ok'),
        'unterminated quote at the end': (h + b't,"/a/b/IMG_9.CR3,b\r\nnext,row\r\n', 'ok'),
        'lone CR as row ending': (h + rows_csv([r1], '\r') + rows_csv([r2], '\r'), 'ok'),
        'lone CR after the header': (h.replace(b'\r\n', b'\r') + rows_csv([r1], '\r'), 'refused'),
        'file starts with a blank line': (b'\r\n' + h + rows_csv([r1]), 'refused'),
        'invalid UTF-8 byte': (h + b't,/a/\xff\xfe.CR3\r\n', 'refused'),
    }
    return out


def part1(scratch, real):
    print('1. round trip CSV -> database -> CSV')
    todo = cases()
    todo['REAL COPY of the user ratings (' + os.path.basename(real) + ')'] = (open(real, 'rb').read(), 'ok')
    print(f'  {"case":55} {"rows":>5} {"bytes":>8}  sha256 before / after (first 16 hex)')
    for name, (data, want) in todo.items():
        d = fresh(os.path.join(scratch, 'p1'))
        p = os.path.join(d, 'ratings.csv')
        open(p, 'wb').write(data)
        db = ratings_db.attach(p)
        if want == 'refused':
            check(db is None and open(p, 'rb').read() == data, f'{name}: refused, file untouched, CSV mode')
            continue
        if not check(db is not None, f'{name}: imported'):
            continue
        ex = db.export()
        out = os.path.join(d, 'export.csv')
        open(out, 'wb').write(ex)
        n = db.count()
        check(ex == data and open(out, 'rb').read() == data, f'{name}: byte-exact, {n} records, {len(data)} bytes')
        print(f'  {"":55} {n:>5} {len(data):>8}  {sha(data)[:16]} / {sha(ex)[:16]}')
        # reopen: second start finds the invariant
        db.close()
        db2 = ratings_db.attach(p)
        check(db2 is not None and db2.export() == data, f'{name}: second start sees export == file')
        if db2:
            db2.close()
        baks = [f for f in os.listdir(d) if '.bak-' in f]
        check(
            (len(baks) == 1) == (len(data) > 0), f'{name}: backup {"made" if data else "not needed for an empty file"}'
        )
        if baks:
            check(open(os.path.join(d, baks[0]), 'rb').read() == data, f'{name}: backup equals the file')
    # queryable columns of the real copy
    d = os.path.join(scratch, 'p1')
    p = os.path.join(d, 'ratings.csv')
    open(p, 'wb').write(open(real, 'rb').read())
    for f in os.listdir(d):
        if f != 'ratings.csv':
            os.remove(os.path.join(d, f))
    db = ratings_db.attach(p)
    c = db.con
    n_path = c.execute("SELECT COUNT(DISTINCT path) FROM records WHERE kind='row'").fetchone()[0]
    ref = {}
    rd = list(csv.DictReader(open(real, newline='')))
    for r in rd:
        ref[r['path']] = ref.get(r['path'], 0) + 1
    check(n_path == len(ref), f'real copy: {n_path} distinct paths in SQL == {len(ref)} from csv.DictReader')
    pth = max(ref, key=ref.get)
    hist = db.history(pth)
    check(len(hist) == ref[pth], f'real copy: history of the most re-rated frame has {len(hist)} rows == {ref[pth]}')
    check(
        [h['rating'] for h in hist] == [r['rating'] for r in rd if r['path'] == pth],
        'real copy: history ratings in file order equal csv.DictReader',
    )
    nv = c.execute('SELECT COUNT(*) FROM rows_named').fetchone()[0]
    check(nv == len(rd), f'real copy: view rows_named has {nv} rows == {len(rd)}')
    check(
        c.execute("SELECT COUNT(*) FROM records WHERE kind='row' AND json_array_length(fields) < 174").fetchone()[0]
        == sum(1 for r in csv.reader(open(real, newline='')) if 0 < len(r) < 174),
        'real copy: short legacy rows keep their short field lists',
    )
    db.close()


def part2(scratch, real):
    print('2. start-up cases')
    base = open(real, 'rb').read()
    d = fresh(os.path.join(scratch, 'p2'))
    p = os.path.join(d, 'r.csv')
    dbp = ratings_db.db_path(p)

    def setup(data=base):
        for f in os.listdir(d):
            os.remove(os.path.join(d, f))
        open(p, 'wb').write(data)
        x = ratings_db.attach(p)
        x.close()

    setup()
    open(p, 'wb').write(base[:100] + b'X' + base[101:])  # one byte changed
    changed = open(p, 'rb').read()
    db = ratings_db.attach(p)
    asides = [f for f in os.listdir(d) if '.mismatch-' in f]
    check(
        db is None and len(asides) == 1 and not os.path.exists(dbp),
        'changed file: CSV mode, database moved aside (mismatch)',
    )
    check(open(p, 'rb').read() == changed, 'changed file: the CSV is untouched')
    db = ratings_db.attach(p)  # no database: imports the changed file again
    check(db is not None and db.export() == changed, 'after the mismatch the next start re-imports from the CSV')
    db.close()

    setup()
    extra = rows_csv([['t', '/z/IMG_X.CR3', 'z', 'IMG_X.CR3', 'sharp']])
    open(p, 'ab').write(extra)  # another tool appended a row
    db = ratings_db.attach(p)
    check(
        db is not None and db.export() == base + extra, 'file longer than the export: tail caught up, invariant holds'
    )
    db.close()

    setup(base.rstrip(b'\r\n'))
    open(p, 'ab').write(b'\r\n' + extra)  # last row lacked its newline, then a crash left the append in the file only
    db = ratings_db.attach(p)
    check(
        db is not None and db.export() == open(p, 'rb').read(), 'last record without newline + longer file: caught up'
    )
    db.close()

    setup()  # a crash in the middle of the file write leaves half a row; the next rating completes it like CSV mode does
    open(p, 'ab').write(b'2026-10-01 10:00:00,/x/PART')
    av = load_viewer()
    R = av.Ratings(p)
    C = os.path.join(d, 'control.csv')
    shutil.copyfile(p, C)
    rate(av, R, 5)
    rate(av, av.Ratings(C, use_db=False), 5)
    check(
        R.db is not None and R.db.export() == open(p, 'rb').read() == open(C, 'rb').read(),
        'half a row in the file: database caught up, next rating equals the CSV-mode result',
    )
    R.db.close()

    setup()
    open(dbp, 'wb').write(b'this is not a database' * 100)
    db = ratings_db.attach(p)
    check(
        db is None and any('.corrupt-' in f for f in os.listdir(d)) and open(p, 'rb').read() == base,
        'corrupt database: moved aside, CSV mode, CSV untouched',
    )

    setup()
    lock = sqlite3.connect(dbp, isolation_level=None)  # holds the whole database (exclusive locking mode)
    lock.execute('PRAGMA locking_mode=EXCLUSIVE')
    lock.execute('SELECT COUNT(*) FROM records').fetchone()
    t0 = time.time()
    db = ratings_db.attach(p)
    check(
        db is None and os.path.exists(dbp) and open(p, 'rb').read() == base,
        f'locked database: CSV mode, database left in place ({time.time() - t0:.1f} s)',
    )
    lock.close()
    db = ratings_db.attach(p)
    check(db is not None and db.export() == base, 'after the lock is gone the same database is used again')
    db.close()

    setup()  # a writer lock held by someone else at rating time: the rating still reaches the file
    av = load_viewer()
    R = av.Ratings(p)
    lock = sqlite3.connect(dbp, isolation_level=None)
    lock.execute('BEGIN IMMEDIATE')
    t0 = time.time()
    rate(av, R, 1)
    lock.execute('ROLLBACK')
    lock.close()
    now = open(p, 'rb').read()
    check(
        R.db is None
        and len(now) > len(base)
        and now[now.find(b'\n') :].startswith(base[base.find(b'\n') :]),  # a grown header is the one change allowed
        f'database write lock at rating time: rating in the file, mirror switched off ({time.time() - t0:.1f} s)',
    )
    R2 = av.Ratings(p)
    check(R2.db is not None and R2.db.export() == now, 'next start catches the database up')
    R2.db.close()

    setup()
    os.remove(dbp)
    for s in ('-wal', '-shm'):
        if os.path.exists(dbp + s):
            os.remove(dbp + s)
    db = ratings_db.attach(p)
    check(
        db is not None and db.export() == base and len([f for f in os.listdir(d) if '.bak-' in f]) >= 1,
        'database deleted: re-imported, backup present',
    )
    db.close()

    setup()
    os.remove(p)
    db = ratings_db.attach(p)
    check(
        db is None and any('.mismatch-' in f for f in os.listdir(d)),
        'CSV deleted while a database exists: mismatch path, nothing recreated',
    )


FAKE = '2026-10-10 12:00:00'


class Clock(types.SimpleNamespace):
    """the time module with a frozen strftime (rows of both stores must carry the same t)"""

    def __getattr__(self, k):
        return getattr(time, k)

    def strftime(self, fmt, *a):
        return FAKE if fmt == '%Y-%m-%d %H:%M:%S' else time.strftime(fmt, *a)


def load_viewer():
    import af_viewer

    return af_viewer


def frame(av, i):
    r = random.Random(i)
    return {k: round(r.random() * 100, 3) for k in av.RATE_COLS[7:30] if k not in av.SCALE_COLS} | {
        'iso': 800,
        'box_kind': 'af',
    }


def rate(av, R, i, n_paths=18):
    """one rating through the real Ratings.add; every few ratings re-rate an older frame or clear one"""
    r = random.Random(1000 + i)
    path = f'/scratch/folder{i % 3}/IMG_{r.randrange(n_paths):04d}.CR3'
    kind = r.random()
    if kind < 0.12:
        return R.add(path, '', (), None, True, frame(av, i))
    grade = r.choice(list(av.blurscale.GRADE_KEYS))
    tags = r.sample(list(av.blurscale.TAGS), r.randrange(0, 2)) if hasattr(av.blurscale, 'TAGS') else ()
    focus = (r.random() * 5000, r.random() * 3000) if r.random() < 0.5 else None
    return R.add(path, grade, tags, focus, r.random() < 0.5, frame(av, i))


def sim(scratch, name, av, data, n=50):
    """n ratings in database mode and in CSV mode (control) from the same start bytes"""
    d = fresh(os.path.join(scratch, 'p3-' + name.split()[0]))
    pa, pb = os.path.join(d, 'db.csv'), os.path.join(d, 'ctl.csv')
    for p in (pa, pb):
        if data is not None:
            open(p, 'wb').write(data)
    A = av.Ratings(pa)
    B = av.Ratings(pb, use_db=False)
    check(A.db is not None and B.db is None, f'{name}: database mode / CSV mode instances')
    s0 = sha(open(pa, 'rb').read()) if data is not None else '-'
    inv = 0
    for i in range(n):
        rate(av, A, i)
        rate(av, B, i)
        inv += A.db is not None and A.db.export() == open(pa, 'rb').read()
    a, b = open(pa, 'rb').read(), open(pb, 'rb').read()
    check(inv == n, f'{name}: export(database) == file after each of {n} ratings ({inv}/{n})')
    check(a == b, f'{name}: database-mode file == control file byte for byte ({len(a)} bytes)')
    rows = len(list(csv.reader(io.StringIO(a.decode(), newline=''))))
    print(
        f'  {name}: start {len(data) if data is not None else 0} bytes sha {s0[:16]}; after {n} ratings: {len(a)} bytes, {rows} CSV records'
    )
    print(
        f'    db-mode file sha256 {sha(a)}\n    control file sha256 {sha(b)}\n    export(db)  sha256 {sha(A.db.export())}'
    )
    check(A.cur == B.cur, f'{name}: in-memory current ratings equal')
    hist = A.history('/scratch/folder0/IMG_0000.CR3')
    check(hist is not None, f'{name}: history query works ({len(hist or [])} rows for one frame)')
    A.db.close()
    # a new instance (restart) keeps the invariant and sees the same ratings
    A2 = av.Ratings(pa)
    B2 = av.Ratings(pb, use_db=False)
    check(
        A2.db is not None and A2.db.export() == a and A2.cur == B2.cur,
        f'{name}: restart keeps the invariant and the ratings (same as a CSV-mode restart)',
    )
    A2.db.close()
    return d


def part3(scratch, real):
    print('3. simulated ratings through Ratings.add: database mode against CSV mode')
    av = load_viewer()
    av.time = Clock()
    base = open(real, 'rb').read()
    sim(scratch, 'full header', av, base)
    # shortened header: the first add extends it (the older rows keep their bytes)
    rd = list(csv.reader(io.StringIO(base.decode(), newline='')))
    cut = rows_csv([r[:100] for r in rd[:40]])
    d = sim(scratch, 'short header (header extension)', av, cut)
    db = ratings_db.attach(os.path.join(d, 'db.csv'))
    hh = db.con.execute('SELECT COUNT(*) FROM header_hist').fetchone()[0]
    check(hh == 1, f'short header: header history holds {hh} replacement')
    db.close()
    sim(scratch, 'no trailing newline', av, base.rstrip(b'\r\n'))
    sim(scratch, 'LF file', av, base.replace(b'\r\n', b'\n'))
    sim(scratch, 'new file (no file at all)', av, None)


CHILD = r"""
import os, signal, sys, time
sys.path.insert(0, {root!r})
os.environ.setdefault('MAGPIE_SHARPLIB', {sharp!r})
import af_viewer as av
sys.path.insert(0, {tools!r})
import ratings_roundtrip as rt
R = av.Ratings({path!r})
print('START', 'db' if R.db else 'csv', flush=True)
die = {die!r}
if R.db and die:
    d = R.db
    if die == 'stage':
        orig = d.stage
        def f(*a, **k):
            r = orig(*a, **k); os.kill(os.getpid(), signal.SIGKILL); return r
        d.stage = f
    elif die == 'commit':
        def f(*a, **k):
            os.kill(os.getpid(), signal.SIGKILL)
        d.commit = f
    elif die == 'aftercommit':
        orig = d.commit
        def f(*a, **k):
            orig(*a, **k); os.kill(os.getpid(), signal.SIGKILL)
        d.commit = f
i = {first}
while True:
    rt.rate(av, R, i)
    print('ACK', i, flush=True)
    i += 1
"""


def paths_in(csv_path):
    return [r['t'] for r in csv.DictReader(open(csv_path, newline=''))]


def part4(scratch, real, runs):
    print('4. crash safety: SIGKILL of a rating process')
    d = fresh(os.path.join(scratch, 'p4'))
    p = os.path.join(d, 'r.csv')
    open(p, 'wb').write(open(real, 'rb').read())
    ratings_db.attach(p).close()
    script = os.path.join(d, 'child.py')
    acked = 0
    first = 0
    stats = dict(same=0, caughtup=0, mismatch=0)
    plan = ['stage', 'commit', 'aftercommit'] + [None] * runs
    for k, die in enumerate(plan):
        open(script, 'w').write(
            CHILD.format(
                root=ROOT,
                sharp=os.environ['MAGPIE_SHARPLIB'],
                tools=os.path.join(ROOT, 'tools'),
                path=p,
                die=die,
                first=first,
            )
        )
        before = open(p, 'rb').read()
        pr = subprocess.Popen([sys.executable, script], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            t0 = time.time()
            pr.stdout.readline()  # START line
            n_ack = 0
            if die is None:
                time.sleep(random.uniform(0.0, 0.6))
                pr.send_signal(signal.SIGKILL)
            out, err = pr.communicate(timeout=60)
            lines = [x for x in out.split('\n') if x.startswith('ACK')]
            n_ack = len(lines)
        except subprocess.TimeoutExpired:
            pr.kill()
            raise
        first += n_ack + 1
        # restart
        av = load_viewer()
        pre = ratings_db.read(p)
        files_before = set(os.listdir(d))
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            R = av.Ratings(p)
        new_files = set(os.listdir(d)) - files_before
        now = ratings_db.read(p)
        outcome = 'mismatch' if any('.mismatch-' in f for f in new_files) else 'same'
        ok_inv = R.db is not None and R.db.export() == now
        # the restart never writes the file, and the old content stays a prefix of it
        check(
            (ok_inv or outcome == 'mismatch')
            and now == pre
            and now[now.find(b'\n') :].startswith(
                before[before.find(b'\n') :]
            ),  # a grown header is the one change allowed
            f'run {k:2d} kill {die or "random":11}: {n_ack} acked, file {len(before)} -> {len(now)} bytes, restart {"invariant holds" if ok_inv else "mismatch path (file kept, database aside)"}',
        )
        got = len(list(csv.DictReader(io.StringIO(now.decode(), newline=''))))
        was = len(list(csv.DictReader(io.StringIO(before.decode(), newline=''))))
        check(
            got - was >= n_ack,
            f'run {k:2d}: every acknowledged rating is in the file ({got - was} new rows >= {n_ack} acked)',
        )
        stats[
            'mismatch' if outcome == 'mismatch' else 'caughtup' if 'was behind the CSV' in err.getvalue() else 'same'
        ] += 1
        if R.db:
            R.db.close()
        if outcome == 'mismatch':
            # the next start rebuilds the database from the file
            R = av.Ratings(p)
            check(
                R.db is not None and R.db.export() == ratings_db.read(p),
                f'run {k:2d}: next start re-imported the file after the mismatch',
            )
            if R.db:
                R.db.close()
    print(f'  restarts: {stats}')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--scratch', required=True)
    ap.add_argument('--csv', required=True)
    ap.add_argument('--crash-runs', type=int, default=20)
    ap.add_argument('--only', default='1234')
    a = ap.parse_args()
    scratch = os.path.abspath(a.scratch)
    os.makedirs(scratch, exist_ok=True)
    real = os.path.join(scratch, 'real_copy.csv')
    shutil.copyfile(a.csv, real)
    print(f'real copy {real}: {os.path.getsize(real)} bytes, sha256 {sha(open(real, "rb").read())}')
    for k, f in (
        ('1', lambda: part1(scratch, real)),
        ('2', lambda: part2(scratch, real)),
        ('3', lambda: part3(scratch, real)),
        ('4', lambda: part4(scratch, real, a.crash_runs)),
    ):
        if k in a.only:
            f()
    print('RESULT:', 'ALL OK' if not FAILS else f'{len(FAILS)} FAILED: {FAILS}')
    return 1 if FAILS else 0


if __name__ == '__main__':
    sys.exit(main())
