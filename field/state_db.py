# SPDX-License-Identifier: GPL-3.0-or-later
"""Transactional SQLite WAL Database Engine for Magpie Viewer Ratings & Culling (Subsystem 4).

Replaces fragile append-only CSV writes with an ACID-compliant SQLite engine running in Write-Ahead Logging
(WAL) mode with normal synchronous durability. Concurrently accessible across web server threads with zero lock
contention. Provides atomic per-frame and batch ratings, full undo/redo action journaling (Ctrl+Z / Ctrl+Y),
cold-start seeding from legacy ratings_user.csv, and debounced atomic background exports back to CSV for external
tools (Photo Mechanic, Lightroom).
"""

import csv
import json
import os
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional, Tuple, Union


CSV_COLS = [
    't',
    'path',
    'dir',
    'file',
    'rating',
    'pick',
    'reject',
    'color_label',
    'target_source',
    'p_sharp',
    'focus_x',
    'focus_y',
    'grade',
    'tags',
    'updated_at',
]


class StateDB:
    """ACID-compliant SQLite WAL database engine managing frame ratings, culls, and undo/redo stacks."""

    def __init__(self, db_path: str, csv_path: Optional[str] = None):
        self.db_path = os.path.abspath(db_path)
        self.csv_path = os.path.abspath(csv_path) if csv_path else None
        os.makedirs(os.path.dirname(self.db_path), exist_ok=True)
        self._local = threading.local()
        self._sync_lock = threading.Lock()
        self._sync_timer: Optional[threading.Timer] = None
        self._init_schema()
        if self.csv_path and os.path.exists(self.csv_path):
            self._seed_from_csv()

    def _get_conn(self) -> sqlite3.Connection:
        if not hasattr(self._local, 'conn') or self._local.conn is None:
            conn = sqlite3.connect(self.db_path, timeout=5.0)
            conn.execute('PRAGMA journal_mode = WAL;')
            conn.execute('PRAGMA synchronous = NORMAL;')
            conn.execute('PRAGMA busy_timeout = 5000;')
            conn.execute('PRAGMA foreign_keys = ON;')
            conn.row_factory = sqlite3.Row
            self._local.conn = conn
        return self._local.conn

    def _init_schema(self):
        conn = self._get_conn()
        with conn:
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS ratings (
                    file TEXT PRIMARY KEY,
                    path TEXT NOT NULL,
                    dir TEXT NOT NULL,
                    rating INTEGER DEFAULT 0,
                    pick INTEGER DEFAULT 0,
                    reject INTEGER DEFAULT 0,
                    color_label TEXT DEFAULT '',
                    target_source TEXT DEFAULT '',
                    p_sharp REAL,
                    focus_x INTEGER,
                    focus_y INTEGER,
                    grade TEXT DEFAULT '',
                    tags TEXT DEFAULT '',
                    updated_at REAL NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_ratings_dir ON ratings(dir);
                CREATE INDEX IF NOT EXISTS idx_ratings_rating ON ratings(rating);
                CREATE INDEX IF NOT EXISTS idx_ratings_pick ON ratings(pick);
                CREATE INDEX IF NOT EXISTS idx_ratings_reject ON ratings(reject);

                CREATE TABLE IF NOT EXISTS culls (
                    task_id TEXT NOT NULL,
                    file TEXT NOT NULL,
                    src_path TEXT NOT NULL,
                    dest_path TEXT NOT NULL,
                    dest_dir TEXT NOT NULL,
                    status TEXT NOT NULL,
                    bytes_copied INTEGER DEFAULT 0,
                    total_bytes INTEGER DEFAULT 0,
                    error TEXT DEFAULT '',
                    created_at REAL NOT NULL,
                    completed_at REAL,
                    PRIMARY KEY (task_id, file)
                );

                CREATE INDEX IF NOT EXISTS idx_culls_task ON culls(task_id);
                CREATE INDEX IF NOT EXISTS idx_culls_status ON culls(status);

                CREATE TABLE IF NOT EXISTS undo_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    action TEXT NOT NULL,
                    entity TEXT NOT NULL,
                    before_state TEXT NOT NULL,
                    after_state TEXT NOT NULL,
                    created_at REAL NOT NULL
                );

                CREATE TABLE IF NOT EXISTS redo_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    action TEXT NOT NULL,
                    entity TEXT NOT NULL,
                    before_state TEXT NOT NULL,
                    after_state TEXT NOT NULL,
                    created_at REAL NOT NULL
                );
            """)

    def _seed_from_csv(self):
        """Seed SQLite database from legacy ratings_user.csv on initial startup."""
        if not self.csv_path or not os.path.exists(self.csv_path):
            return
        conn = self._get_conn()
        try:
            with open(self.csv_path, newline='', encoding='utf-8') as f:
                reader = csv.DictReader(f)
                rows = list(reader)
        except Exception:
            return
        if not rows:
            return

        with conn:
            for r in rows:
                p = r.get('path') or ''
                fn = r.get('file') or os.path.basename(p)
                if not fn:
                    continue
                d = r.get('dir') or (os.path.basename(os.path.dirname(p)) if p else '')
                raw_rating = str(r.get('rating') or '').strip()
                rating_num = int(raw_rating) if raw_rating.isdigit() else 0
                pick = int(r.get('pick') or 0)
                reject = int(r.get('reject') or 0)
                if raw_rating.lower() in ('pick', 'flagged'):
                    pick = 1
                elif raw_rating.lower() in ('reject', 'rejected', 'trash'):
                    reject = 1
                grade = r.get('grade') or ''
                if not rating_num and not grade and raw_rating in ('sharp', 'slight', 'soft', 'verysoft'):
                    grade = raw_rating
                tags = r.get('tags') or ''
                color_label = r.get('color_label') or ''
                target_source = r.get('target_source') or ''
                p_sharp = float(r['p_sharp']) if r.get('p_sharp') else None
                fx = int(float(r['focus_x'])) if r.get('focus_x') else None
                fy = int(float(r['focus_y'])) if r.get('focus_y') else None

                up_at = None
                if r.get('updated_at'):
                    try:
                        up_at = float(r['updated_at'])
                    except (ValueError, TypeError):
                        pass
                if up_at is None and r.get('t'):
                    try:
                        up_at = time.mktime(time.strptime(r['t'], '%Y-%m-%d %H:%M:%S'))
                    except Exception:
                        pass
                if up_at is None:
                    up_at = os.path.getmtime(self.csv_path)

                conn.execute(
                    """
                    INSERT INTO ratings (
                        file, path, dir, rating, pick, reject, color_label,
                        target_source, p_sharp, focus_x, focus_y, grade, tags, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(file) DO UPDATE SET
                        rating=excluded.rating,
                        pick=excluded.pick,
                        reject=excluded.reject,
                        color_label=excluded.color_label,
                        target_source=excluded.target_source,
                        p_sharp=excluded.p_sharp,
                        focus_x=excluded.focus_x,
                        focus_y=excluded.focus_y,
                        grade=excluded.grade,
                        tags=excluded.tags,
                        updated_at=excluded.updated_at
                    WHERE excluded.updated_at >= ratings.updated_at;
                """,
                    (
                        fn,
                        p,
                        d,
                        rating_num,
                        pick,
                        reject,
                        color_label,
                        target_source,
                        p_sharp,
                        fx,
                        fy,
                        grade,
                        tags,
                        up_at,
                    ),
                )

    def rate_frame(
        self,
        path: str,
        rating: int = 0,
        pick: int = 0,
        reject: int = 0,
        color_label: str = '',
        target_source: str = '',
        p_sharp: Optional[float] = None,
        focus: Optional[Union[Tuple[int, int], List[int]]] = None,
        grade: str = '',
        tags: Optional[Union[List[str], Tuple[str, ...], str]] = None,
        record_undo: bool = True,
    ) -> Dict[str, Any]:
        """Atomically set rating, star score, or pick/reject flag with undo journaling."""
        file = os.path.basename(path)
        d = os.path.basename(os.path.dirname(path))
        now = time.time()
        if isinstance(tags, (list, tuple)):
            tag_str = ';'.join(str(t) for t in tags if t)
        else:
            tag_str = str(tags or '')

        fx = int(round(focus[0])) if focus and len(focus) >= 2 and focus[0] is not None else None
        fy = int(round(focus[1])) if focus and len(focus) >= 2 and focus[1] is not None else None

        conn = self._get_conn()
        with conn:
            cur = conn.execute('SELECT * FROM ratings WHERE file = ?', (file,))
            row = cur.fetchone()
            before_dict = dict(row) if row else None

            conn.execute(
                """
                INSERT INTO ratings (
                    file, path, dir, rating, pick, reject, color_label,
                    target_source, p_sharp, focus_x, focus_y, grade, tags, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(file) DO UPDATE SET
                    path=excluded.path,
                    dir=excluded.dir,
                    rating=excluded.rating,
                    pick=excluded.pick,
                    reject=excluded.reject,
                    color_label=excluded.color_label,
                    target_source=excluded.target_source,
                    p_sharp=excluded.p_sharp,
                    focus_x=excluded.focus_x,
                    focus_y=excluded.focus_y,
                    grade=excluded.grade,
                    tags=excluded.tags,
                    updated_at=excluded.updated_at;
            """,
                (
                    file,
                    path,
                    d,
                    int(rating),
                    int(pick),
                    int(reject),
                    color_label,
                    target_source,
                    p_sharp,
                    fx,
                    fy,
                    grade,
                    tag_str,
                    now,
                ),
            )

            cur = conn.execute('SELECT * FROM ratings WHERE file = ?', (file,))
            after_dict = dict(cur.fetchone())

            if record_undo:
                conn.execute(
                    """
                    INSERT INTO undo_log (action, entity, before_state, after_state, created_at)
                    VALUES (?, ?, ?, ?, ?)
                """,
                    ('rate', 'ratings', json.dumps(before_dict), json.dumps(after_dict), now),
                )
                conn.execute('DELETE FROM redo_log;')

        self._trigger_csv_sync()
        return after_dict

    def set_rating(self, *args, **kwargs) -> Dict[str, Any]:
        """Alias for rate_frame."""
        return self.rate_frame(*args, **kwargs)

    def bulk_rate(self, items: List[Dict[str, Any]], record_undo: bool = True) -> List[Dict[str, Any]]:
        """Atomically set multiple ratings in a single transaction."""
        now = time.time()
        conn = self._get_conn()
        before_list = []
        after_list = []

        with conn:
            for item in items:
                path = item['path']
                file = os.path.basename(path)
                d = os.path.basename(os.path.dirname(path))
                rating = int(item.get('rating') or 0)
                pick = int(item.get('pick') or 0)
                reject = int(item.get('reject') or 0)
                color_label = str(item.get('color_label') or '')
                target_source = str(item.get('target_source') or '')
                p_sharp = float(item['p_sharp']) if item.get('p_sharp') is not None else None
                focus = item.get('focus')
                fx = int(round(focus[0])) if focus and len(focus) >= 2 and focus[0] is not None else None
                fy = int(round(focus[1])) if focus and len(focus) >= 2 and focus[1] is not None else None
                grade = str(item.get('grade') or '')
                tags = item.get('tags')
                tag_str = ';'.join(tags) if isinstance(tags, (list, tuple)) else str(tags or '')

                cur = conn.execute('SELECT * FROM ratings WHERE file = ?', (file,))
                row = cur.fetchone()
                before_list.append(dict(row) if row else None)

                conn.execute(
                    """
                    INSERT INTO ratings (
                        file, path, dir, rating, pick, reject, color_label,
                        target_source, p_sharp, focus_x, focus_y, grade, tags, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(file) DO UPDATE SET
                        path=excluded.path,
                        dir=excluded.dir,
                        rating=excluded.rating,
                        pick=excluded.pick,
                        reject=excluded.reject,
                        color_label=excluded.color_label,
                        target_source=excluded.target_source,
                        p_sharp=excluded.p_sharp,
                        focus_x=excluded.focus_x,
                        focus_y=excluded.focus_y,
                        grade=excluded.grade,
                        tags=excluded.tags,
                        updated_at=excluded.updated_at;
                """,
                    (
                        file,
                        path,
                        d,
                        rating,
                        pick,
                        reject,
                        color_label,
                        target_source,
                        p_sharp,
                        fx,
                        fy,
                        grade,
                        tag_str,
                        now,
                    ),
                )

                cur = conn.execute('SELECT * FROM ratings WHERE file = ?', (file,))
                after_list.append(dict(cur.fetchone()))

            if record_undo and after_list:
                conn.execute(
                    """
                    INSERT INTO undo_log (action, entity, before_state, after_state, created_at)
                    VALUES (?, ?, ?, ?, ?)
                """,
                    ('batch_rate', 'ratings', json.dumps(before_list), json.dumps(after_list), now),
                )
                conn.execute('DELETE FROM redo_log;')

        self._trigger_csv_sync()
        return after_list

    def get_ratings(self, d: Optional[str] = None) -> Dict[str, Dict[str, Any]]:
        """Query stored ratings for a folder directory name or path (all if d is None)."""
        conn = self._get_conn()
        target_dir = os.path.basename(d) if d else None
        if target_dir:
            cur = conn.execute('SELECT * FROM ratings WHERE dir = ?', (target_dir,))
        else:
            cur = conn.execute('SELECT * FROM ratings')

        out = {}
        for row in cur.fetchall():
            rd = dict(row)
            fx, fy = rd.get('focus_x'), rd.get('focus_y')
            rd['focus'] = [fx, fy] if fx is not None and fy is not None else None
            rd['tags_list'] = [t for t in rd.get('tags', '').split(';') if t]
            out[rd['file']] = rd
        return out

    def get_rating(self, file_or_path: str) -> Optional[Dict[str, Any]]:
        """Fetch rating dictionary for a specific file name or path."""
        fn = os.path.basename(file_or_path)
        conn = self._get_conn()
        cur = conn.execute('SELECT * FROM ratings WHERE file = ?', (fn,))
        row = cur.fetchone()
        if not row:
            return None
        rd = dict(row)
        fx, fy = rd.get('focus_x'), rd.get('focus_y')
        rd['focus'] = [fx, fy] if fx is not None and fy is not None else None
        rd['tags_list'] = [t for t in rd.get('tags', '').split(';') if t]
        return rd

    def can_undo(self) -> bool:
        conn = self._get_conn()
        cur = conn.execute('SELECT 1 FROM undo_log LIMIT 1;')
        return cur.fetchone() is not None

    def can_redo(self) -> bool:
        conn = self._get_conn()
        cur = conn.execute('SELECT 1 FROM redo_log LIMIT 1;')
        return cur.fetchone() is not None

    def undo(self) -> Optional[Dict[str, Any]]:
        """Revert the most recent rating operation."""
        conn = self._get_conn()
        with conn:
            cur = conn.execute('SELECT * FROM undo_log ORDER BY id DESC LIMIT 1;')
            row = cur.fetchone()
            if not row:
                return None

            entry_id = row['id']
            action = row['action']
            before_val = json.loads(row['before_state']) if row['before_state'] else None
            after_val = json.loads(row['after_state'])
            now = time.time()

            if action == 'batch_rate' and isinstance(after_val, list):
                for before_dict, after_dict in zip(before_val or [None] * len(after_val), after_val):
                    self._restore_entry(conn, before_dict, after_dict, now)
                result = dict(action='batch_undo', count=len(after_val))
            else:
                before_dict = before_val
                after_dict = after_val
                self._restore_entry(conn, before_dict, after_dict, now)
                result = before_dict or dict(file=after_dict['file'], cleared=True)

            conn.execute(
                """
                INSERT INTO redo_log (action, entity, before_state, after_state, created_at)
                VALUES (?, ?, ?, ?, ?)
            """,
                (action, 'ratings', row['before_state'], row['after_state'], now),
            )
            conn.execute('DELETE FROM undo_log WHERE id = ?', (entry_id,))

        self._trigger_csv_sync()
        return result

    def redo(self) -> Optional[Dict[str, Any]]:
        """Re-apply an undone operation."""
        conn = self._get_conn()
        with conn:
            cur = conn.execute('SELECT * FROM redo_log ORDER BY id DESC LIMIT 1;')
            row = cur.fetchone()
            if not row:
                return None

            entry_id = row['id']
            action = row['action']
            before_val = json.loads(row['before_state']) if row['before_state'] else None
            after_val = json.loads(row['after_state'])
            now = time.time()

            if action == 'batch_rate' and isinstance(after_val, list):
                for after_dict in after_val:
                    self._apply_entry(conn, after_dict, now)
                result = dict(action='batch_redo', count=len(after_val))
            else:
                after_dict = after_val
                self._apply_entry(conn, after_dict, now)
                result = after_dict

            conn.execute(
                """
                INSERT INTO undo_log (action, entity, before_state, after_state, created_at)
                VALUES (?, ?, ?, ?, ?)
            """,
                (action, 'ratings', row['before_state'], row['after_state'], now),
            )
            conn.execute('DELETE FROM redo_log WHERE id = ?', (entry_id,))

        self._trigger_csv_sync()
        return result

    def _restore_entry(self, conn, before_dict, after_dict, now):
        if before_dict is None:
            conn.execute('DELETE FROM ratings WHERE file = ?', (after_dict['file'],))
        else:
            self._apply_entry(conn, before_dict, now)

    def _apply_entry(self, conn, entry_dict, now):
        conn.execute(
            """
            INSERT INTO ratings (
                file, path, dir, rating, pick, reject, color_label,
                target_source, p_sharp, focus_x, focus_y, grade, tags, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(file) DO UPDATE SET
                path=excluded.path,
                dir=excluded.dir,
                rating=excluded.rating,
                pick=excluded.pick,
                reject=excluded.reject,
                color_label=excluded.color_label,
                target_source=excluded.target_source,
                p_sharp=excluded.p_sharp,
                focus_x=excluded.focus_x,
                focus_y=excluded.focus_y,
                grade=excluded.grade,
                tags=excluded.tags,
                updated_at=excluded.updated_at;
        """,
            (
                entry_dict['file'],
                entry_dict['path'],
                entry_dict['dir'],
                entry_dict['rating'],
                entry_dict['pick'],
                entry_dict['reject'],
                entry_dict['color_label'],
                entry_dict['target_source'],
                entry_dict.get('p_sharp'),
                entry_dict.get('focus_x'),
                entry_dict.get('focus_y'),
                entry_dict.get('grade', ''),
                entry_dict.get('tags', ''),
                now,
            ),
        )

    def _trigger_csv_sync(self):
        """Schedule debounced background CSV export (100 ms debounce)."""
        if not self.csv_path:
            return
        with self._sync_lock:
            if self._sync_timer is not None:
                self._sync_timer.cancel()
            self._sync_timer = threading.Timer(0.1, self._sync_to_csv)
            self._sync_timer.daemon = True
            self._sync_timer.start()

    def _sync_to_csv(self):
        """Write atomic snapshot of ratings table to ratings_user.csv."""
        if not self.csv_path:
            return
        tmp_path = self.csv_path + '.tmp'
        try:
            conn = self._get_conn()
            cur = conn.execute('SELECT * FROM ratings ORDER BY updated_at ASC')
            rows = cur.fetchall()
            os.makedirs(os.path.dirname(self.csv_path), exist_ok=True)
            with open(tmp_path, 'w', newline='', encoding='utf-8') as f:
                writer = csv.DictWriter(f, fieldnames=CSV_COLS, restval='')
                writer.writeheader()
                for r in rows:
                    rd = dict(r)
                    rd['t'] = time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(rd['updated_at']))
                    writer.writerow({k: rd.get(k, '') for k in CSV_COLS})
            os.replace(tmp_path, self.csv_path)
        except Exception:
            if os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
