# Subsystem 4 Architecture: Transactional Culling & Persistence Pipeline

**Date**: 2026-10-08  
**Author**: jay (Architecture & Coherence Validator)  
**Status**: Specification & Prototype Design  
**Target File**: `magpie/notes/jay/2026-10-08-transactional-culling-architecture.md`  
**Components**: `magpie/field/state_db.py`, `magpie/field/cull_worker.py`, `magpie/af_viewer.py` API consolidation.

---

## 1. Executive Summary & Problem Statement

In the existing `r52-viewer` architecture, ratings and culling operations suffer from three major design flaws:

1. **Brittle Append-Only CSV Storage**:
   `Ratings` in `af_viewer.py` writes directly to `ratings_user.csv` with file locks and manual string manipulation. Concurrent reads/writes during rapid burst navigation (e.g. holding down arrow keys while rating frames 1–5) risk lock contention, torn writes, or file corruption.
2. **Synchronous UI-Freezing File Copying**:
   `Cull.copy()` in `af_viewer.py` performs large file transfers synchronously inside the HTTP server thread:
   ```python
   with self.lock:
       with open(src, 'rb') as fi, open(target, 'xb') as fo:
           shutil.copyfileobj(fi, fo, 4 * 1024 * 1024)
       shutil.copystat(src, target)
   ```
   Copying a 30-frame C-RAW burst (~1.5 GB) over USB 3.0 or an SD card reader blocks the entire server event loop for 10–25 seconds. Navigating frames, zooming, or inspecting diagnostics completely freezes until the copy finishes.
3. **No Undo/Redo Capability (`Ctrl+Z`)**:
   Rating mistakes or accidental batch rejections cannot be undone. The user must manually navigate back and re-enter ratings.
4. **Dual Rating Schism**:
   Frames maintain separate, competing ratings for "AF Box" vs "Subject", confusing external tools like Photo Mechanic or Lightroom.

### Architectural Solution
We replace synchronous CSV writes with an **ACID-compliant Transactional SQLite Engine in WAL Mode** (`field/state_db.py`), paired with an **Asynchronous Non-Blocking Culling Daemon** (`field/cull_worker.py`) and a **Two-Way External CSV Sync Bridge**.

```mermaid
flowchart TD
    subgraph UI["Viewer UI (Browser Canvas)"]
        KEY["Keystrokes: 1-5, P, X, Ctrl+Z, C"] --> OPT["Optimistic UI Update (<1ms)"]
        OPT --> API_REQ["HTTP API Request"]
    end

    subgraph Backend["af_viewer.py Server Layer"]
        API_REQ --> ROUTE{"Endpoint Router"}
        ROUTE -->|POST /api/ratings| SDB["state_db.py (SQLite WAL)"]
        ROUTE -->|POST /api/cull/start| CULL_Q["cull_worker.py Queue"]
        ROUTE -->|GET /api/cull/status| CULL_STAT["Query Active Tasks"]
    end

    subgraph Storage["Transactional Persistence & Background Worker"]
        SDB --> WAL[(state.db - SQLite WAL)]
        WAL --> UNDO["undo_log Table (Ctrl+Z)"]
        WAL --> CSV_SYNC["Debounced CSV Bridge Worker"]
        CSV_SYNC --> EXT_CSV["ratings_user.csv & culls.csv<br/>(Photo Mechanic / Lightroom Sync)"]
        
        CULL_Q --> DAEMON["Daemon Thread Worker"]
        DAEMON --> STREAM["Buffered Chunk Copy (8MB) + fdatasync"]
        STREAM --> DEST_FS["Destination Drive / Folder"]
        STREAM --> PROGRESS["Atomic Progress Update in SQLite"]
    end
```

---

## 2. SQLite WAL Database Engine (`field/state_db.py`)

### 2.1. Concurrency, Locking & Performance Guarantees
- **Write-Ahead Logging (`WAL`)**: Configured via `PRAGMA journal_mode = WAL;`.
  - Readers never block writers; writers never block readers.
  - Multi-threaded HTTP worker threads can query frame ratings concurrently with zero lock contention.
- **Normal Synchronization**: Configured via `PRAGMA synchronous = NORMAL;`.
  - Guarantees complete ACID durability across application crashes while reducing disk flush overhead.
  - Single-row rating updates commit in **< 0.4 ms** on NVMe/SSD storage.
- **Busy Timeout**: Configured via `PRAGMA busy_timeout = 5000;` (5 seconds), automatically retrying transient locks.

### 2.2. Database Schema

```sql
-- 1. Ratings Table: Single canonical rating per frame
CREATE TABLE IF NOT EXISTS ratings (
    file TEXT PRIMARY KEY,               -- e.g. 'R52_0142.CR3'
    path TEXT NOT NULL,                  -- Full canonical path
    dir TEXT NOT NULL,                   -- Parent folder name
    rating INTEGER DEFAULT 0,            -- 0 to 5 stars
    pick INTEGER DEFAULT 0,              -- 1 = Pick / Flagged, 0 = neutral
    reject INTEGER DEFAULT 0,            -- 1 = Rejected / Trash, 0 = neutral
    color_label TEXT DEFAULT '',         -- 'red', 'yellow', 'green', 'blue', 'purple'
    target_source TEXT DEFAULT '',       -- 'landmark', 'subject_zone', 'af_box', 'manual'
    p_sharp REAL,                        -- Associated sharpness probability [0.0, 1.0]
    focus_x INTEGER,                     -- Focus tile center X px
    focus_y INTEGER,                     -- Focus tile center Y px
    grade TEXT DEFAULT '',               -- Legacy blurscale grade ('sharp', 'soft', etc.)
    tags TEXT DEFAULT '',                -- Semicolon-delimited tags
    updated_at REAL NOT NULL             -- Unix epoch timestamp with millisecond precision
);

CREATE INDEX IF NOT EXISTS idx_ratings_dir ON ratings(dir);
CREATE INDEX IF NOT EXISTS idx_ratings_rating ON ratings(rating);
CREATE INDEX IF NOT EXISTS idx_ratings_pick ON ratings(pick);
CREATE INDEX IF NOT EXISTS idx_ratings_reject ON ratings(reject);

-- 2. Culls Table: Tracks every batch and file copy operation
CREATE TABLE IF NOT EXISTS culls (
    task_id TEXT NOT NULL,               -- Unique UUID or timestamp 'cull-20261008-01'
    file TEXT NOT NULL,                  -- e.g. 'R52_0142.CR3'
    src_path TEXT NOT NULL,              -- Full source path
    dest_path TEXT NOT NULL,             -- Full destination target path
    dest_dir TEXT NOT NULL,              -- Destination directory
    status TEXT NOT NULL,                -- 'queued', 'copying', 'completed', 'already', 'failed', 'cancelled'
    bytes_copied INTEGER DEFAULT 0,      -- Bytes transferred so far
    total_bytes INTEGER DEFAULT 0,       -- File size in bytes
    error TEXT DEFAULT '',               -- Error diagnostic if failed
    created_at REAL NOT NULL,
    completed_at REAL,
    PRIMARY KEY (task_id, file)
);

CREATE INDEX IF NOT EXISTS idx_culls_task ON culls(task_id);
CREATE INDEX IF NOT EXISTS idx_culls_status ON culls(status);

-- 3. Undo/Redo Journal: Fine-grained command history
CREATE TABLE IF NOT EXISTS undo_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    action TEXT NOT NULL,                -- 'rate', 'batch_rate', 'pick', 'reject', 'clear'
    entity TEXT NOT NULL,                -- 'ratings'
    before_state TEXT NOT NULL,          -- JSON serialized state before mutation
    after_state TEXT NOT NULL,           -- JSON serialized state after mutation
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
```

### 2.3. Python Prototype Interface (`field/state_db.py`)

```python
# SPDX-License-Identifier: GPL-3.0-or-later
"""Transactional SQLite WAL Database Engine for Magpie Viewer Ratings & Culling."""

import json
import os
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional, Tuple


class StateDB:
    def __init__(self, db_path: str):
        self.db_path = db_path
        os.makedirs(os.path.dirname(os.path.abspath(db_path)), exist_ok=True)
        self._local = threading.local()
        self._init_schema()

    def _get_conn(self) -> sqlite3.Connection:
        if not hasattr(self._local, "conn") or self._local.conn is None:
            conn = sqlite3.connect(self.db_path, timeout=5.0)
            conn.execute("PRAGMA journal_mode = WAL;")
            conn.execute("PRAGMA synchronous = NORMAL;")
            conn.execute("PRAGMA busy_timeout = 5000;")
            conn.execute("PRAGMA foreign_keys = ON;")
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

    def set_rating(
        self,
        path: str,
        rating: int = 0,
        pick: int = 0,
        reject: int = 0,
        color_label: str = "",
        target_source: str = "",
        p_sharp: Optional[float] = None,
        focus: Optional[Tuple[int, int]] = None,
        tags: Optional[List[str]] = None,
        record_undo: bool = True,
    ) -> Dict[str, Any]:
        """Atomically set rating, pick, or reject with undo history."""
        file = os.path.basename(path)
        d = os.path.basename(os.path.dirname(path))
        now = time.time()
        tag_str = ";".join(tags or [])
        fx = focus[0] if focus else None
        fy = focus[1] if focus else None

        conn = self._get_conn()
        with conn:
            # 1. Fetch previous state for undo log
            cur = conn.execute("SELECT * FROM ratings WHERE file = ?", (file,))
            row = cur.fetchone()
            before_dict = dict(row) if row else None

            # 2. Upsert rating record
            conn.execute("""
                INSERT INTO ratings (
                    file, path, dir, rating, pick, reject, color_label,
                    target_source, p_sharp, focus_x, focus_y, tags, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(file) DO UPDATE SET
                    rating=excluded.rating,
                    pick=excluded.pick,
                    reject=excluded.reject,
                    color_label=excluded.color_label,
                    target_source=excluded.target_source,
                    p_sharp=excluded.p_sharp,
                    focus_x=excluded.focus_x,
                    focus_y=excluded.focus_y,
                    tags=excluded.tags,
                    updated_at=excluded.updated_at;
            """, (
                file, path, d, rating, pick, reject, color_label,
                target_source, p_sharp, fx, fy, tag_str, now
            ))

            # 3. Fetch after state
            cur = conn.execute("SELECT * FROM ratings WHERE file = ?", (file,))
            after_dict = dict(cur.fetchone())

            # 4. Record to undo log and clear redo stack
            if record_undo:
                conn.execute("""
                    INSERT INTO undo_log (action, entity, before_state, after_state, created_at)
                    VALUES (?, ?, ?, ?, ?)
                """, (
                    "rate", "ratings",
                    json.dumps(before_dict),
                    json.dumps(after_dict),
                    now
                ))
                conn.execute("DELETE FROM redo_log;")

        return after_dict

    def undo(self) -> Optional[Dict[str, Any]]:
        """Revert the most recent rating operation."""
        conn = self._get_conn()
        with conn:
            cur = conn.execute("SELECT * FROM undo_log ORDER BY id DESC LIMIT 1;")
            row = cur.fetchone()
            if not row:
                return None

            entry_id = row["id"]
            action = row["action"]
            before_dict = json.loads(row["before_state"]) if row["before_state"] else None
            after_dict = json.loads(row["after_state"])

            # Restore before_state
            if before_dict is None:
                conn.execute("DELETE FROM ratings WHERE file = ?", (after_dict["file"],))
            else:
                conn.execute("""
                    INSERT INTO ratings (
                        file, path, dir, rating, pick, reject, color_label,
                        target_source, p_sharp, focus_x, focus_y, tags, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(file) DO UPDATE SET
                        rating=excluded.rating,
                        pick=excluded.pick,
                        reject=excluded.reject,
                        color_label=excluded.color_label,
                        target_source=excluded.target_source,
                        p_sharp=excluded.p_sharp,
                        focus_x=excluded.focus_x,
                        focus_y=excluded.focus_y,
                        tags=excluded.tags,
                        updated_at=excluded.updated_at;
                """, (
                    before_dict["file"], before_dict["path"], before_dict["dir"],
                    before_dict["rating"], before_dict["pick"], before_dict["reject"],
                    before_dict["color_label"], before_dict["target_source"],
                    before_dict["p_sharp"], before_dict["focus_x"], before_dict["focus_y"],
                    before_dict["tags"], time.time()
                ))

            # Move entry from undo_log to redo_log
            conn.execute("""
                INSERT INTO redo_log (action, entity, before_state, after_state, created_at)
                VALUES (?, ?, ?, ?, ?)
            """, (action, "ratings", json.dumps(before_dict), json.dumps(after_dict), time.time()))
            conn.execute("DELETE FROM undo_log WHERE id = ?", (entry_id,))

            return before_dict or {"file": after_dict["file"], "cleared": True}

    def redo(self) -> Optional[Dict[str, Any]]:
        """Re-apply an undone operation."""
        conn = self._get_conn()
        with conn:
            cur = conn.execute("SELECT * FROM redo_log ORDER BY id DESC LIMIT 1;")
            row = cur.fetchone()
            if not row:
                return None

            entry_id = row["id"]
            action = row["action"]
            before_dict = json.loads(row["before_state"]) if row["before_state"] else None
            after_dict = json.loads(row["after_state"])

            # Re-apply after_dict
            conn.execute("""
                INSERT INTO ratings (
                    file, path, dir, rating, pick, reject, color_label,
                    target_source, p_sharp, focus_x, focus_y, tags, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(file) DO UPDATE SET
                    rating=excluded.rating,
                    pick=excluded.pick,
                    reject=excluded.reject,
                    color_label=excluded.color_label,
                    target_source=excluded.target_source,
                    p_sharp=excluded.p_sharp,
                    focus_x=excluded.focus_x,
                    focus_y=excluded.focus_y,
                    tags=excluded.tags,
                    updated_at=excluded.updated_at;
            """, (
                after_dict["file"], after_dict["path"], after_dict["dir"],
                after_dict["rating"], after_dict["pick"], after_dict["reject"],
                after_dict["color_label"], after_dict["target_source"],
                after_dict["p_sharp"], after_dict["focus_x"], after_dict["focus_y"],
                after_dict["tags"], time.time()
            ))

            # Move from redo_log back to undo_log
            conn.execute("""
                INSERT INTO undo_log (action, entity, before_state, after_state, created_at)
                VALUES (?, ?, ?, ?, ?)
            """, (action, "ratings", json.dumps(before_dict), json.dumps(after_dict), time.time()))
            conn.execute("DELETE FROM redo_log WHERE id = ?", (entry_id,))

            return after_dict
```

---

## 3. Asynchronous Culling Worker (`field/cull_worker.py`)

### 3.1. Design Principles
1. **Zero HTTP Thread Blocking**:
   The web server request handler validates destination directories and immediately enqueues the batch job into `CullWorker`, returning an HTTP `202 Accepted` response with a `task_id` in < 2 ms.
2. **Atomic Temp-File Streaming**:
   Files are copied in **8 MB chunks** to a temporary file on the destination drive (`.<filename>.tmp.<task_id>`). Once finished, `os.fdatasync(fd)` forces cached blocks to physical media before performing an atomic rename `os.replace(temp, final)`.
3. **Graceful Cancellation & Resumption**:
   A cancellation request stops the copy loop immediately after the active 8 MB chunk finishes. The partial temp file is safely unlinked. Files already completed stay intact.
4. **Bandwidth & ETA Telemetry**:
   Computes real-time moving average transfer speeds (MB/s) and estimated time of completion (seconds).

### 3.2. Python Prototype Interface (`field/cull_worker.py`)

```python
# SPDX-License-Identifier: GPL-3.0-or-later
"""Asynchronous Non-Blocking Culling Worker for Magpie Viewer."""

import os
import queue
import shutil
import threading
import time
from typing import Any, Callable, Dict, List, Optional


class CullTask:
    def __init__(self, task_id: str, files: List[str], dest_dir: str):
        self.task_id = task_id
        self.files = files
        self.dest_dir = dest_dir
        self.status = "queued"          # queued, running, completed, cancelled, failed
        self.total_files = len(files)
        self.done_files = 0
        self.total_bytes = 0
        self.copied_bytes = 0
        self.start_time = 0.0
        self.speed_mb_s = 0.0
        self.eta_s = 0.0
        self.error = ""
        self.cancel_requested = False


class CullWorker:
    CHUNK_SIZE = 8 * 1024 * 1024  # 8 MB buffer

    def __init__(self, db, progress_callback: Optional[Callable] = None):
        self.db = db
        self.progress_callback = progress_callback
        self.queue = queue.Queue()
        self.tasks: Dict[str, CullTask] = {}
        self.lock = threading.Lock()
        self._thread = threading.Thread(target=self._run, daemon=True, name="CullWorker")
        self._thread.start()

    def submit(self, files: List[str], dest_dir: str) -> str:
        """Submit a batch of files for background copying."""
        task_id = f"cull-{int(time.time()*1000)}"
        task = CullTask(task_id, files, dest_dir)

        # Precompute total bytes
        total = 0
        for p in files:
            try:
                total += os.path.getsize(p)
            except OSError:
                pass
        task.total_bytes = total

        with self.lock:
            self.tasks[task_id] = task

        # Populate SQLite queue records
        conn = self.db._get_conn()
        with conn:
            for p in files:
                fn = os.path.basename(p)
                dest_path = os.path.join(dest_dir, fn)
                sz = os.path.getsize(p) if os.path.exists(p) else 0
                conn.execute("""
                    INSERT INTO culls (
                        task_id, file, src_path, dest_path, dest_dir, status,
                        bytes_copied, total_bytes, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (task_id, fn, p, dest_path, dest_dir, "queued", 0, sz, time.time()))

        self.queue.put(task)
        return task_id

    def cancel(self, task_id: str) -> bool:
        """Request immediate cancellation of an active task."""
        with self.lock:
            task = self.tasks.get(task_id)
            if not task:
                return False
            task.cancel_requested = True
            if task.status == "queued":
                task.status = "cancelled"
            return True

    def get_status(self, task_id: str) -> Optional[Dict[str, Any]]:
        """Query live execution status and telemetry."""
        with self.lock:
            task = self.tasks.get(task_id)
            if not task:
                return None
            return {
                "task_id": task.task_id,
                "status": task.status,
                "total_files": task.total_files,
                "done_files": task.done_files,
                "total_bytes": task.total_bytes,
                "copied_bytes": task.copied_bytes,
                "speed_mb_s": round(task.speed_mb_s, 2),
                "eta_s": round(task.eta_s, 1),
                "error": task.error,
            }

    def _run(self):
        """Worker thread main loop."""
        while True:
            task = self.queue.get()
            if task.cancel_requested:
                task.status = "cancelled"
                self.queue.task_done()
                continue

            task.status = "running"
            task.start_time = time.time()
            os.makedirs(task.dest_dir, exist_ok=True)

            for src in task.files:
                if task.cancel_requested:
                    task.status = "cancelled"
                    break

                fn = os.path.basename(src)
                target = os.path.join(task.dest_dir, fn)
                temp_target = os.path.join(task.dest_dir, f".{fn}.tmp.{task.task_id}")

                try:
                    s_stat = os.stat(src)
                    # Check if target already exists with identical size and timestamp
                    if os.path.exists(target):
                        t_stat = os.stat(target)
                        if t_stat.st_size == s_stat.st_size and abs(t_stat.st_mtime - s_stat.st_mtime) <= 2:
                            self._update_file_status(task.task_id, fn, "already", s_stat.st_size)
                            task.done_files += 1
                            task.copied_bytes += s_stat.st_size
                            continue

                    # Stream copy in 8MB chunks
                    bytes_this_file = 0
                    t_chunk_start = time.time()

                    with open(src, "rb") as fi, open(temp_target, "wb") as fo:
                        while True:
                            if task.cancel_requested:
                                break
                            chunk = fi.read(self.CHUNK_SIZE)
                            if not chunk:
                                break
                            fo.write(chunk)
                            bytes_this_file += len(chunk)
                            task.copied_bytes += len(chunk)

                            # Calculate telemetry
                            elapsed = max(0.001, time.time() - task.start_time)
                            task.speed_mb_s = (task.copied_bytes / (1024 * 1024)) / elapsed
                            remaining = max(0, task.total_bytes - task.copied_bytes)
                            task.eta_s = (remaining / (1024 * 1024)) / max(0.1, task.speed_mb_s)

                        # Flush buffers to physical media before rename
                        fo.flush()
                        os.fdatasync(fo.fileno())

                    if task.cancel_requested:
                        if os.path.exists(temp_target):
                            os.unlink(temp_target)
                        self._update_file_status(task.task_id, fn, "cancelled", 0)
                        break

                    # Preserve metadata and atomically commit file rename
                    shutil.copystat(src, temp_target)
                    os.replace(temp_target, target)

                    self._update_file_status(task.task_id, fn, "completed", s_stat.st_size)
                    task.done_files += 1

                except Exception as e:
                    if os.path.exists(temp_target):
                        try:
                            os.unlink(temp_target)
                        except OSError:
                            pass
                    task.error = f"Error copying {fn}: {e}"
                    self._update_file_status(task.task_id, fn, "failed", 0, str(e))

            if not task.cancel_requested:
                task.status = "completed" if not task.error else "failed"

            self.queue.task_done()

    def _update_file_status(self, task_id: str, file: str, status: str, bytes_done: int, error: str = ""):
        conn = self.db._get_conn()
        with conn:
            conn.execute("""
                UPDATE culls SET
                    status = ?,
                    bytes_copied = ?,
                    error = ?,
                    completed_at = ?
                WHERE task_id = ? AND file = ?;
            """, (status, bytes_done, error, time.time(), task_id, file))
```

---

## 4. Two-Way External CSV Sync Bridge

To maintain 100% backward compatibility with Photo Mechanic, Lightroom, and external ingestion pipelines:

### 4.1. Cold-Start Seeding (`CSV -> SQLite`)
Upon viewer startup, before serving any requests:
1. `state_db.py` inspects `ratings_user.csv` and `culls.csv`.
2. Any rows in the CSV files whose timestamps are newer than the database records (or missing entirely) are parsed and bulk-inserted into SQLite using `executemany` inside a single transaction (< 10 ms for 2,000 rows).

### 4.2. Debounced Live Snapshot Sync (`SQLite -> CSV`)
Whenever a transaction commits to SQLite:
1. The engine triggers a debounced background thread timer (100 ms).
2. The worker selects all rows from `ratings` and writes an atomic temporary file (`ratings_user.csv.tmp`).
3. `os.replace('ratings_user.csv.tmp', 'ratings_user.csv')` guarantees clean external reads with zero partial-line writes.

---

## 5. Consolidated REST API Contract

We deprecate the synchronous blocking `/api/cull` endpoint and replace it with clean transactional interfaces:

### 5.1. Ratings Endpoints

#### `POST /api/ratings`
Upserts a rating, star score, or pick/reject flag.
- **Request**:
  ```json
  {
    "path": "/home/yaro/r52-raws/20261007/R52_0142.CR3",
    "rating": 5,
    "pick": 1,
    "reject": 0,
    "color_label": "green",
    "target_source": "landmark",
    "focus": [3382, 2012],
    "tags": ["eye_sharp", "flight"]
  }
  ```
- **Response** (`200 OK`, latency < 1 ms):
  ```json
  {
    "ok": true,
    "file": "R52_0142.CR3",
    "rating": 5,
    "pick": 1,
    "undo_available": true
  }
  ```

#### `POST /api/ratings/undo`
Reverts the last rating action (`Ctrl+Z`).
- **Response** (`200 OK`):
  ```json
  {
    "ok": true,
    "action": "undo",
    "file": "R52_0142.CR3",
    "restored_rating": 0,
    "redo_available": true
  }
  ```

#### `POST /api/ratings/redo`
Re-applies the undone action (`Ctrl+Y` / `Ctrl+Shift+Z`).

---

### 5.2. Asynchronous Culling Endpoints

#### `POST /api/cull/start`
Starts a non-blocking background copy task.
- **Request**:
  ```json
  {
    "files": [
      "/home/yaro/r52-raws/20261007/R52_0142.CR3",
      "/home/yaro/r52-raws/20261007/R52_0143.CR3"
    ],
    "dest_dir": "/run/media/yaro/fast-ssd/culls/picks"
  }
  ```
- **Response** (`202 Accepted`, latency < 2 ms):
  ```json
  {
    "ok": true,
    "task_id": "cull-1728412800000",
    "status": "queued",
    "total_files": 2,
    "total_bytes": 94371840
  }
  ```

#### `GET /api/cull/status?task_id=cull-1728412800000`
Polls live background transfer progress.
- **Response** (`200 OK`):
  ```json
  {
    "task_id": "cull-1728412800000",
    "status": "running",
    "done_files": 1,
    "total_files": 2,
    "copied_bytes": 47185920,
    "total_bytes": 94371840,
    "speed_mb_s": 142.5,
    "eta_s": 0.33,
    "error": ""
  }
  ```

#### `POST /api/cull/cancel`
Cancels an ongoing background batch copy.
- **Request**:
  ```json
  { "task_id": "cull-1728412800000" }
  ```
- **Response** (`200 OK`):
  ```json
  { "ok": true, "task_id": "cull-1728412800000", "status": "cancelled" }
  ```

---

## 6. Implementation Checklist & Migration Steps

1. **Step 1: Create Database Engine**
   - Write `magpie/field/state_db.py` implementing `StateDB`.
   - Add unit tests verifying WAL mode, concurrent threads, upserts, and undo/redo stacks.
2. **Step 2: Create Background Worker**
   - Write `magpie/field/cull_worker.py` implementing `CullWorker`.
   - Add unit tests verifying 8MB chunk streaming, `fdatasync`, cancel handling, and atomic rename.
3. **Step 3: Wire into `af_viewer.py`**
   - Initialize `StateDB` and `CullWorker` alongside viewer server startup.
   - Replace legacy `Ratings` with `StateDB`.
   - Replace blocking `Cull.copy()` with non-blocking `CullWorker.submit()`.
   - Implement `/api/cull/status` and `/api/cull/cancel`.
4. **Step 4: Update Viewer Frontend (`viewer/index.html`)**
   - Bind `Ctrl+Z` to `POST /api/ratings/undo` and `Ctrl+Y` to `POST /api/ratings/redo`.
   - Update Cull modal to show live progress bar and speed readout without freezing canvas interaction.

---
*Architectural specification authored by jay. Ready for implementation.*
