# SPDX-License-Identifier: GPL-3.0-or-later
"""Asynchronous Non-Blocking Culling Worker for Magpie Viewer (Subsystem 4).

Executes large batch file transfers asynchronously on a dedicated daemon background worker thread. Performs
8 MB buffered streaming copies with os.fdatasync() and atomic temporary file rename (.<file>.tmp.<task_id> -> <file>)
to eliminate UI freezes during multi-gigabyte RAW copying. Tracks live transfer telemetry (speed MB/s, ETA,
progress %), supports graceful cancellation, logs operations to SQLite state.db, and syncs culls.csv.
"""

import csv
import os
import queue
import shutil
import threading
import time
from typing import Any, Callable, Dict, List, Optional


CHUNK_SIZE = 8 * 1024 * 1024  # 8 MB buffer


class CullTask:
    """Execution state and live telemetry for a background culling batch."""

    def __init__(self, task_id: str, files: List[str], dest_dir: str):
        self.task_id = task_id
        self.files = [os.path.abspath(f) for f in files]
        self.dest_dir = os.path.abspath(dest_dir)
        self.status = 'queued'  # queued, running, completed, cancelled, failed
        self.total_files = len(files)
        self.done_files = 0
        self.total_bytes = 0
        self.copied_bytes = 0
        self.start_time = 0.0
        self.speed_mb_s = 0.0
        self.eta_s = 0.0
        self.progress_pct = 0.0
        self.error = ''
        self.cancel_requested = False


class CullWorker:
    """Non-blocking daemon worker thread processing asynchronous file copy batches."""

    def __init__(self, db: Any, csv_path: Optional[str] = None, progress_callback: Optional[Callable] = None):
        self.db = db
        self.csv_path = os.path.abspath(csv_path) if csv_path else None
        self.progress_callback = progress_callback
        self.queue: queue.Queue = queue.Queue()
        self.tasks: Dict[str, CullTask] = {}
        self.lock = threading.Lock()
        self._thread = threading.Thread(target=self._run, daemon=True, name='CullWorker')
        self._thread.start()

    def start_cull(self, files: List[str], dest_dir: str) -> str:
        """Enqueue a batch of files for background copying, returning task_id."""
        task_id = f'cull-{int(time.time() * 1000)}'
        task = CullTask(task_id, files, dest_dir)

        total = 0
        for p in task.files:
            try:
                total += os.path.getsize(p)
            except OSError:
                pass
        task.total_bytes = total

        with self.lock:
            self.tasks[task_id] = task

        if hasattr(self.db, '_get_conn'):
            conn = self.db._get_conn()
            with conn:
                for p in task.files:
                    fn = os.path.basename(p)
                    dest_path = os.path.join(task.dest_dir, fn)
                    sz = os.path.getsize(p) if os.path.exists(p) else 0
                    conn.execute(
                        """
                        INSERT INTO culls (
                            task_id, file, src_path, dest_path, dest_dir, status,
                            bytes_copied, total_bytes, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                        (task_id, fn, p, dest_path, task.dest_dir, 'queued', 0, sz, time.time()),
                    )

        self.queue.put(task)
        return task_id

    def submit(self, files: List[str], dest_dir: str) -> str:
        """Alias for start_cull."""
        return self.start_cull(files, dest_dir)

    def cancel_cull(self, task_id: str) -> bool:
        """Request immediate cancellation of an active or queued batch task."""
        with self.lock:
            task = self.tasks.get(task_id)
            if not task:
                return False
            task.cancel_requested = True
            if task.status == 'queued':
                task.status = 'cancelled'
                self._update_all_files_status(task_id, 'cancelled')
            return True

    def cancel(self, task_id: str) -> bool:
        """Alias for cancel_cull."""
        return self.cancel_cull(task_id)

    def get_status(self, task_id: str) -> Optional[Dict[str, Any]]:
        """Return live execution status and telemetry for task_id."""
        with self.lock:
            task = self.tasks.get(task_id)
            if not task:
                return None
            return {
                'task_id': task.task_id,
                'status': task.status,
                'total_files': task.total_files,
                'done_files': task.done_files,
                'total_bytes': task.total_bytes,
                'copied_bytes': task.copied_bytes,
                'progress_pct': round(task.progress_pct, 1),
                'speed_mb_s': round(task.speed_mb_s, 2),
                'eta_s': round(task.eta_s, 1),
                'dest_dir': task.dest_dir,
                'error': task.error,
            }

    def _run(self):
        """Worker thread processing queue jobs sequentially."""
        while True:
            task = self.queue.get()
            if task.cancel_requested:
                task.status = 'cancelled'
                self.queue.task_done()
                continue

            task.status = 'running'
            task.start_time = time.time()
            try:
                os.makedirs(task.dest_dir, exist_ok=True)
            except Exception as e:
                task.status = 'failed'
                task.error = f'Cannot create destination directory {task.dest_dir}: {e}'
                self.queue.task_done()
                continue

            for src in task.files:
                if task.cancel_requested:
                    task.status = 'cancelled'
                    break

                fn = os.path.basename(src)
                target = os.path.join(task.dest_dir, fn)
                temp_target = os.path.join(task.dest_dir, f'.{fn}.tmp.{task.task_id}')

                try:
                    s_stat = os.stat(src)
                    # Skip if identical file already exists at target
                    if os.path.exists(target):
                        t_stat = os.stat(target)
                        if t_stat.st_size == s_stat.st_size and abs(t_stat.st_mtime - s_stat.st_mtime) <= 2:
                            self._update_file_status(task.task_id, fn, 'already', s_stat.st_size)
                            self._log_csv(src, task.dest_dir, 'already')
                            task.done_files += 1
                            task.copied_bytes += s_stat.st_size
                            self._calc_telemetry(task)
                            continue

                    # Stream copy in 8 MB chunks
                    with open(src, 'rb') as fi, open(temp_target, 'wb') as fo:
                        while True:
                            if task.cancel_requested:
                                break
                            chunk = fi.read(CHUNK_SIZE)
                            if not chunk:
                                break
                            fo.write(chunk)
                            task.copied_bytes += len(chunk)
                            self._calc_telemetry(task)

                        fo.flush()
                        try:
                            os.fdatasync(fo.fileno())
                        except (AttributeError, OSError):
                            fo.flush()

                    if task.cancel_requested:
                        if os.path.exists(temp_target):
                            try:
                                os.unlink(temp_target)
                            except OSError:
                                pass
                        self._update_file_status(task.task_id, fn, 'cancelled', 0)
                        break

                    shutil.copystat(src, temp_target)
                    os.replace(temp_target, target)

                    self._update_file_status(task.task_id, fn, 'completed', s_stat.st_size)
                    self._log_csv(src, task.dest_dir, 'copied')
                    task.done_files += 1
                    self._calc_telemetry(task)

                except Exception as e:
                    if os.path.exists(temp_target):
                        try:
                            os.unlink(temp_target)
                        except OSError:
                            pass
                    task.error = f'Error copying {fn}: {e}'
                    self._update_file_status(task.task_id, fn, 'failed', 0, str(e))
                    self._log_csv(src, task.dest_dir, f'error: {e}')

            if not task.cancel_requested:
                task.status = 'completed' if not task.error else 'failed'
            self.queue.task_done()

    def _calc_telemetry(self, task: CullTask):
        elapsed = max(0.001, time.time() - task.start_time)
        task.speed_mb_s = (task.copied_bytes / (1024 * 1024)) / elapsed
        if task.total_bytes > 0:
            task.progress_pct = min(100.0, 100.0 * task.copied_bytes / task.total_bytes)
            remaining = max(0, task.total_bytes - task.copied_bytes)
            task.eta_s = (remaining / (1024 * 1024)) / max(0.1, task.speed_mb_s)
        else:
            task.progress_pct = 100.0 if task.done_files >= task.total_files else 0.0
            task.eta_s = 0.0

    def _update_file_status(self, task_id: str, file: str, status: str, bytes_done: int, error: str = ''):
        if not hasattr(self.db, '_get_conn'):
            return
        try:
            conn = self.db._get_conn()
            with conn:
                conn.execute(
                    """
                    UPDATE culls SET
                        status = ?,
                        bytes_copied = ?,
                        error = ?,
                        completed_at = ?
                    WHERE task_id = ? AND file = ?;
                """,
                    (status, bytes_done, error, time.time(), task_id, file),
                )
        except Exception:
            pass

    def _update_all_files_status(self, task_id: str, status: str):
        if not hasattr(self.db, '_get_conn'):
            return
        try:
            conn = self.db._get_conn()
            with conn:
                conn.execute(
                    """
                    UPDATE culls SET status = ?, completed_at = ?
                    WHERE task_id = ? AND status = 'queued';
                """,
                    (status, time.time(), task_id),
                )
        except Exception:
            pass

    def _log_csv(self, src: str, dest_dir: str, status: str):
        if not self.csv_path:
            return
        try:
            os.makedirs(os.path.dirname(self.csv_path), exist_ok=True)
            new = not os.path.exists(self.csv_path)
            with open(self.csv_path, 'a', newline='', encoding='utf-8') as f:
                w = csv.writer(f)
                if new:
                    w.writerow(['time', 'path', 'dest', 'status'])
                w.writerow([time.strftime('%Y-%m-%d %H:%M:%S'), src, dest_dir, status])
        except Exception:
            pass
