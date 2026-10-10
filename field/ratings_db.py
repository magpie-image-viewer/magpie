# SPDX-License-Identifier: GPL-3.0-or-later
"""SQLite store behind the viewer's ratings file (ratings_user.csv).

The CSV stays the source of truth and an always-current export: `Ratings.add` appends to it exactly as before, and
this module mirrors every append, in one transaction, into a SQLite database that sits next to it
(ratings_user.sqlite). The database holds the file as a sequence of records, each record the original bytes of one
CSV record (a header line, a data row with its line ending, a row with fewer fields than the header, a row with a
quoted newline), so that joining the records in order gives the file back byte for byte. Beside the bytes every
record keeps its fields as exact strings (a JSON array) and the usual columns (path, t, rating, grade, ...) in
columns of their own, so the history of one frame is one query (`history`). Nothing is dropped: no column, no
older row of a re-rated frame, no header line (every header replacement is kept in `header_hist`).

Safety rules. The first start with a ratings file and no database copies the file to `<file>.bak-<time>`, imports
it into a temporary database, joins the records back and requires the result to equal the file byte for byte, and
only then moves the database into place. Every later start joins the records again and compares them with the
file: equal means go on; the file longer than the join (a start that followed a crash between the file append and
the commit, or rows added by another tool) means the missing tail is imported; anything else means the database is
renamed aside (`<db>.mismatch-<time>`), the file stays the source and the viewer runs in CSV mode with a warning.
A database that is corrupt is renamed aside the same way; one that is locked is left alone. The file is never
rewritten by this module. A file whose header line grew (columns added by a run whose mirror was off) is adopted:
record 0 is replaced and the old one kept in header_hist. Standard library only; the module imports nothing else of the repository."""

import contextlib
import csv
import io
import json
import os
import re
import shutil
import sqlite3
import sys
import time

SCHEMA_V = 1  # meta.schema: layout of the tables below
ENC = io.TextIOWrapper(io.BytesIO()).encoding  # the encoding open(path, 'a') uses, so mirrored bytes equal the file's
KEYS = (
    't',
    'path',
    'dir',
    'file',
    'rating',
    'shown',
    'model',
    'grade',
    'tags',
    'focus_x',
    'focus_y',
    'scale',
)  # columns of their own
TOK = re.compile(rb'["\r\n]')  # the bytes that matter to the record splitter

SCHEMA = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE records(
  seq INTEGER PRIMARY KEY,
  kind TEXT NOT NULL,
  raw BLOB NOT NULL,
  fields TEXT,
  t TEXT, path TEXT, dir TEXT, file TEXT, rating TEXT, shown TEXT, model TEXT,
  grade TEXT, tags TEXT, focus_x TEXT, focus_y TEXT, scale TEXT,
  src TEXT NOT NULL);
CREATE INDEX records_path ON records(path);
CREATE TABLE header_hist(id INTEGER PRIMARY KEY, ts TEXT NOT NULL, old_raw BLOB NOT NULL, new_raw BLOB NOT NULL);
"""


def log(msg):
    print(f'ratings: {msg}', file=sys.stderr)


def db_path(csv_path):
    """the database file next to a ratings file: ratings_user.csv -> ratings_user.sqlite; a name that does not end
    in .csv gets .sqlite appended"""
    b, e = os.path.splitext(csv_path)
    return b + '.sqlite' if e.lower() == '.csv' else csv_path + '.sqlite'


def stamp():
    return time.strftime('%Y%m%d-%H%M%S')


def segment(data):
    """split the bytes of a CSV file into records: each record keeps its own line ending (\\r\\n, \\n or a lone \\r),
    a quoted field (a quote at the start of a field, "" inside it) may hold line endings, and the last record may
    lack one. The join of the records is the input, whatever it holds. Returns a list of bytes."""
    out, start, inq, skip, n = [], 0, False, -1, len(data)
    for m in TOK.finditer(data):
        p = m.start()
        if p < skip:
            continue
        c = data[p]
        if c == 34:
            if inq:
                if p + 1 < n and data[p + 1] == 34:
                    skip = p + 2
                else:
                    inq = False
            elif p == 0 or data[p - 1] in b',\r\n':
                inq = True
            continue
        if inq:
            continue
        e = p + 1
        if c == 13 and e < n and data[e] == 10:
            e += 1
        out.append(data[start:e])
        start = skip = e
    if start < n:
        out.append(data[start:])
    return out


def parse(raw):
    """the fields of one record as csv.reader reads them (a list of str); a blank line gives []. Raises ValueError
    when the bytes are not exactly one CSV record."""
    rows = list(csv.reader(io.StringIO(raw.decode(ENC), newline='')))
    if len(rows) > 1:
        raise ValueError('record holds more than one CSV row')
    return rows[0] if rows else []


def extended_header(first, cols):
    """the header line that replaces `first` (the file's first line, ending included) when the header grows to
    cols: the columns written by csv.writer with the line ending `first` has (\\r\\n, else \\n). Returns bytes."""
    eol = '\r\n' if first.endswith(b'\r\n') else '\n'
    buf = io.StringIO()
    csv.writer(buf, lineterminator=eol).writerow(cols)
    return buf.getvalue().encode()


class Refused(Exception):
    """the file cannot be held in the database exactly; the message says why (CSV mode follows)"""


class RatingsDB:
    """one open database. All calls must run under the owner's lock (Ratings.lock); the connection is shared."""

    def __init__(self, path):
        self.path = path
        self.con = sqlite3.connect(path, timeout=3.0, check_same_thread=False, isolation_level=None)
        # WAL: a commit appends to the log, readers never block the writer. FULL: every commit is fsynced; a rating
        # takes a few milliseconds and a person rates a frame every second or more, so durability costs nothing here.
        self.mode = self.con.execute('PRAGMA journal_mode=WAL').fetchone()[0]
        self.con.execute('PRAGMA synchronous=FULL')
        self.cols = []
        self.last = None
        if self.con.execute("SELECT 1 FROM sqlite_master WHERE name='records'").fetchone():
            self.refresh()

    def close(self):
        try:
            self.con.close()
        except sqlite3.Error:
            pass

    @contextlib.contextmanager
    def txn(self):
        """one transaction: commit on exit, roll back (and re-read the cached header) on an exception"""
        self.con.execute('BEGIN IMMEDIATE')
        try:
            yield
            self.con.execute('COMMIT')
        except BaseException:
            self.rollback()
            raise

    def create(self):
        """make the tables of an empty database"""
        with self.txn():
            for s in SCHEMA.strip().split(';'):
                if s.strip():
                    self.con.execute(s)
            self.con.execute("INSERT INTO meta VALUES('schema', ?)", (str(SCHEMA_V),))
            self.con.execute("INSERT INTO meta VALUES('created', ?)", (time.strftime('%Y-%m-%d %H:%M:%S'),))

    def refresh(self):
        """re-read the header columns and the last record's tail state from the tables"""
        r = self.con.execute('SELECT raw FROM records WHERE seq=0').fetchone()
        self.cols = parse(bytes(r[0])) if r else []
        r = self.con.execute('SELECT seq, raw FROM records ORDER BY seq DESC LIMIT 1').fetchone()
        self.last = (r[0], bytes(r[1])) if r else None

    def export(self):
        """the file as the records say it: the join of every record in order (bytes)"""
        return b''.join(bytes(r[0]) for r in self.con.execute('SELECT raw FROM records ORDER BY seq'))

    def size(self):
        """bytes of the export, without building it"""
        return self.con.execute('SELECT COALESCE(SUM(LENGTH(raw)), 0) FROM records').fetchone()[0]

    def count(self):
        return self.con.execute('SELECT COUNT(*) FROM records').fetchone()[0]

    def _values(self, seq, raw, src):
        """the row of the records table for one record"""
        f = parse(raw)
        if seq == 0:
            kind, vals = 'header', [None] * len(KEYS)
        else:
            kind = 'row' if f else 'blank'
            ix = {c: i for i, c in enumerate(self.cols)}
            vals = [f[ix[k]] if k in ix and ix[k] < len(f) else None for k in KEYS] if f else [None] * len(KEYS)
        return (seq, kind, raw, json.dumps(f), *vals, src)

    INSERT = 'INSERT INTO records VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)'

    def _put(self, seq, raw, src):
        self.con.execute(self.INSERT, self._values(seq, raw, src))

    def _view(self):
        """(re)build the view rows_named: one column per header name over the fields array, for ad-hoc queries.
        Best effort: a SQLite without the JSON functions simply has no view."""
        try:
            seen, sel = set(), ['seq']
            for i, c in enumerate(self.cols):
                if c and c not in seen:
                    seen.add(c)
                    sel.append(f"json_extract(fields, '$[{i}]') AS \"{c.replace(chr(34), chr(34) * 2)}\"")
            self.con.execute('DROP VIEW IF EXISTS rows_named')
            self.con.execute(f"CREATE VIEW rows_named AS SELECT {', '.join(sel)} FROM records WHERE kind='row'")
        except sqlite3.Error:
            pass

    def import_bytes(self, data, src='import'):
        """store a whole file in an empty database, in one transaction, after checks that the records are exactly the
        CSV records. Raises Refused with the reason when the file cannot be held exactly."""
        segs = segment(data)
        if b''.join(segs) != data:
            raise Refused('record splitter lost bytes')
        if segs:
            h = segs[0]
            if b'\n' not in h and len(segs) > 1:
                raise Refused('the header line ends with a lone carriage return')
            if not parse(h):
                raise Refused('the file starts with a blank line')
        try:
            ref = list(csv.reader(io.StringIO(data.decode(ENC), newline='')))
            got = [parse(s) for s in segs]
        except (UnicodeError, ValueError, csv.Error) as e:
            raise Refused(f'file does not read as one CSV record per record: {e}')
        if ref != got:
            raise Refused('record splitter and the csv module disagree on the record boundaries')
        with self.txn():
            if segs:
                self.cols = parse(segs[0])
            for i, s in enumerate(segs):
                self._put(i, s, src)
            self._view()
        self.refresh()

    def compare(self, data):
        """how the file bytes stand against the records: 'same', 'ahead' (the file is the export plus more bytes) or
        'differs'"""
        ex = self.export()
        if ex == data:
            return 'same'
        return 'ahead' if len(data) > len(ex) and data.startswith(ex) else 'differs'

    def adopt_header(self, data):
        """the file's header line grew (a viewer run whose mirror was off added columns, so the file moved on while
        the old header stayed here): when the file's first line is the database header with columns appended and
        every other byte equals the export's, replace record 0 (the old one goes to header_hist). Returns True when
        the header was adopted, False when the file differs in some other way."""
        ex = self.export()
        r0 = self.con.execute('SELECT raw FROM records WHERE seq=0').fetchone()
        i = data.find(b'\n')
        if not r0 or i < 0:
            return False
        old, new = bytes(r0[0]), data[: i + 1]
        if new == old or data[len(new) :][: len(ex) - len(old)] != ex[len(old) :]:
            return False
        try:
            oc, nc = parse(old), parse(new)
        except ValueError:
            return False
        if nc[: len(oc)] != oc or len(nc) <= len(oc):
            return False
        with self.txn():
            self.con.execute(
                'INSERT INTO header_hist(ts, old_raw, new_raw) VALUES(?,?,?)',
                (time.strftime('%Y-%m-%d %H:%M:%S'), old, new),
            )
            self.con.execute('UPDATE records SET raw=?, fields=? WHERE seq=0', (new, json.dumps(nc)))
            self._view()
        self.refresh()
        return True

    def catch_up(self, data):
        """import the tail of a file that is longer than the export (after a crash between the file append and the
        commit, or rows another tool appended). The last record, when it lacks its line ending, is replaced by its
        longer form. Raises Refused when the tail is not whole CSV records."""
        ex = self.export()
        last = self.last
        start = len(ex) - (len(last[1]) if last and not last[1].endswith(b'\n') else 0)
        segs = segment(data[start:])
        if [parse(s) for s in segs] != list(csv.reader(io.StringIO(data[start:].decode(ENC), newline=''))):
            raise Refused('the tail of the file does not split into whole CSV records')
        with self.txn():
            seq = last[0] if last and start < len(ex) else (last[0] + 1 if last else 0)
            for i, s in enumerate(segs):
                if seq + i == 0:
                    self.cols = parse(s)
                if seq + i == (last[0] if last else -1):
                    self.con.execute('DELETE FROM records WHERE seq=?', (seq + i,))
                self._put(seq + i, s, 'catchup')
            self._view()
        self.refresh()
        return len(segs)

    def begin(self):
        self.con.execute('BEGIN IMMEDIATE')

    def rollback(self):
        try:
            self.con.execute('ROLLBACK')
            self.refresh()
        except sqlite3.Error:
            pass

    def commit(self):
        self.con.execute('COMMIT')

    def stage(self, new, extend_cols, header_text, row_text):
        """inside begin(): record one append the way Ratings.add writes it to the file. new: the file is new or
        empty, so header_text (bytes of the header line) comes first; extend_cols: the header grows to these columns
        before the append (old header kept in header_hist); a last line without a line ending gets \\r\\n first.
        row_text: the bytes of the new row, line ending included. Returns the new row's seq."""
        if extend_cols and not new:
            raw0 = bytes(self.con.execute('SELECT raw FROM records WHERE seq=0').fetchone()[0])
            i = raw0.find(b'\n')
            hdr = extended_header(raw0 if i < 0 else raw0[: i + 1], extend_cols)
            new0 = hdr + (raw0[i + 1 :] if i >= 0 else b'')
            self.con.execute(
                'INSERT INTO header_hist(ts, old_raw, new_raw) VALUES(?,?,?)',
                (time.strftime('%Y-%m-%d %H:%M:%S'), raw0, new0),
            )
            self.cols = parse(new0)
            self.con.execute('UPDATE records SET raw=?, fields=? WHERE seq=0', (new0, json.dumps(self.cols)))
        r = self.con.execute('SELECT seq, raw FROM records ORDER BY seq DESC LIMIT 1').fetchone()
        if r is None:
            seq = 0
        else:
            seq = r[0] + 1
            if not bytes(r[1]).endswith(b'\n'):
                self.con.execute('UPDATE records SET raw=? WHERE seq=?', (bytes(r[1]) + b'\r\n', r[0]))
        if new:
            self._put(seq, header_text, 'add')
            self.cols = parse(header_text)
            seq += 1
        self._put(seq, row_text, 'add')
        if (extend_cols and not new) or new:
            self._view()
        return seq

    def history(self, path):
        """every record of one frame in file order, the older ratings included: a list of dicts (seq, t, rating,
        grade, tags, focus_x, focus_y, scale, src). The last one is the rating in force."""
        q = 'SELECT seq, t, rating, grade, tags, focus_x, focus_y, scale, src FROM records WHERE path=? ORDER BY seq'
        names = ('seq', 't', 'rating', 'grade', 'tags', 'focus_x', 'focus_y', 'scale', 'src')
        return [dict(zip(names, r)) for r in self.con.execute(q, (path,))]


def aside(path, why):
    """rename a database (and its -wal and -shm files) to <path>.<why>-<time>; returns the new name or None"""
    to = f'{path}.{why}-{stamp()}'
    try:
        for suf in ('-wal', '-shm'):
            if os.path.exists(path + suf):
                os.replace(path + suf, to + suf)
        os.replace(path, to)
        return to
    except OSError as e:
        log(f'could not move {path} aside: {e}')
        return None


def read(path):
    """the file's bytes, b'' for a file that does not exist"""
    try:
        with open(path, 'rb') as f:
            return f.read()
    except FileNotFoundError:
        return b''


def backup(path):
    """copy a non-empty ratings file to <path>.bak-<time> (a counter keeps names unique); returns the name or None"""
    if not os.path.exists(path) or os.path.getsize(path) == 0:
        return None
    to = f'{path}.bak-{stamp()}'
    k = 1
    while os.path.exists(to):
        to = f'{path}.bak-{stamp()}-{k}'
        k += 1
    shutil.copy2(path, to)
    if read(to) != read(path):
        raise OSError(f'backup {to} differs from {path}')
    return to


def migrate(csv_path, dbp, data):
    """first start: back the file up, import it into <db>.new, join the records back and compare them with the file,
    move the database into place and compare once more. Returns the open RatingsDB, or None (with the reason
    logged) when the file stays in CSV mode."""
    tmp = dbp + '.new'
    for suf in ('', '-wal', '-shm'):
        if os.path.exists(tmp + suf):
            os.remove(tmp + suf)
    db = None
    try:
        bak = backup(csv_path)
        if bak:
            log(f'backup of the ratings file: {bak}')
        db = RatingsDB(tmp)
        db.create()
        db.import_bytes(data)
        if db.export() != data:
            raise Refused('round trip CSV -> database -> CSV is not byte-exact')
        db.close()
        os.replace(tmp, dbp)
        db = RatingsDB(dbp)
        if db.export() != data:
            raise Refused('round trip after the move is not byte-exact')
        log(f'imported {db.count()} records into {dbp}; round trip is byte-exact')
        return db
    except (Refused, OSError, sqlite3.Error, ValueError) as e:
        log(f'WARNING: no ratings database, the CSV stays the only store: {e}')
        if db:
            db.close()
        for suf in ('', '-wal', '-shm'):
            if os.path.exists(tmp + suf):
                try:
                    os.remove(tmp + suf)
                except OSError:
                    pass
        return None


def attach(csv_path):
    """the database of a ratings file, ready to mirror appends, or None for CSV mode. Imports the file on the first
    start, checks the invariant (export == file) on every later start, never rewrites the file. See the module
    docstring for the cases."""
    dbp = db_path(csv_path)
    try:
        data = read(csv_path)
    except OSError as e:
        log(f'WARNING: ratings file unreadable, CSV mode: {e}')
        return None
    if not os.path.exists(dbp):
        if not data:
            try:
                db = RatingsDB(dbp)
                db.create()
                return db
            except sqlite3.Error as e:
                log(f'WARNING: no ratings database ({e}), CSV mode')
                return None
        return migrate(csv_path, dbp, data)
    db = None
    try:
        db = RatingsDB(dbp)
        st = db.compare(data)
        if st == 'differs' and db.adopt_header(data):
            log(f'{dbp}: the CSV header had grown while the mirror was off; header adopted')
            st = db.compare(data)
        if st == 'ahead':
            n = db.catch_up(data)
            log(f'{dbp} was behind the CSV: imported {n} record(s) from its tail')
            st = db.compare(data)
        if st == 'same':
            return db
        raise Refused('the database export differs from the CSV file')
    except Refused as e:
        if db:
            db.close()
        to = aside(dbp, 'mismatch')
        log(
            f'WARNING: {e}; the CSV stays the source, database moved to {to}; it is rebuilt from the CSV at the next start'
        )
        return None
    except sqlite3.OperationalError as e:
        if db:
            db.close()
        if 'locked' in str(e) or 'busy' in str(e):
            log(f'WARNING: ratings database is locked ({e}); CSV mode')
            return None
        to = aside(dbp, 'corrupt')
        log(f'WARNING: ratings database unusable ({e}); moved to {to}; CSV mode')
        return None
    except (sqlite3.DatabaseError, ValueError, UnicodeError) as e:
        if db:
            db.close()
        to = aside(dbp, 'corrupt')
        log(f'WARNING: ratings database unusable ({e}); moved to {to}; CSV mode')
        return None
