# THROWAWAY research code (RAW noise spike, reading picker, 2026-10-06). Not runtime code: nothing under field/, the
# viewer or sharplib imports it. Raw files are opened read only.
"""Disagreement grid of the picker: the three readings of every 256 px tile of a frame, from the same functions as a
point box (measure.Measurer.measure_box with the tile as the box).

Tiles: TILE px squares laid over the embedded JPEG, the grid centred (the partial strip at each edge is dropped).
Per tile: the ranks of JPEG (J5), RAW v1 and RAW v2, their verdict letters (S SHARP, M MID, L SOFT, - none), the RAW v2
state and a content flag. Content = RAW v2 state 'detail' and the JPEG tile has an edge tile (fa_tile75 finite) and
both ranks of d are finite. Disagreement d = rank_J - rank_v1 (d2 = rank_J - rank_v2); null for a tile without
content. Positive d: the JPEG reading is the sharper one, negative: the RAW reading is.

The server (picker_server.py) runs row jobs in a process pool: one job = one row of tiles of one frame, so every worker
helps the frame the user is looking at. Job 0 of a frame also saves the whole-frame overview JPEG the page draws the map
on. Workers run at a lower priority than the server.
"""

import io
import math
import os

TILE = 256  # tile side, embedded-JPEG px
OVERVIEW = 1400  # longest side of the overview JPEG
LETTER = {'SHARP': 'S', 'MID': 'M', 'SOFT': 'L', 'n/a': '-'}

_M = None  # the worker's Measurer


def geometry(W, H):
    """tile grid of a W x H frame -> (nx, ny, x0, y0): columns, rows and the pixel origin of the centred grid"""
    nx, ny = W // TILE, H // TILE
    return nx, ny, (W - nx * TILE) // 2, (H - ny * TILE) // 2


def init_worker(pick_dir, base_dir, nice=10):
    """pool initializer: lower priority, one Measurer per worker process, a short frame cache"""
    global _M
    try:
        os.nice(nice)
    except (AttributeError, OSError):
        pass
    import measure

    measure.KEEP = 2
    _M = measure.Measurer(pick_dir, base_dir)


def overview(jpg, W, H, path):
    """save the whole-frame overview JPEG (longest side OVERVIEW px) of the embedded JPEG bytes jpg"""
    from PIL import Image

    im = Image.open(io.BytesIO(jpg))
    im.draft('RGB', (OVERVIEW, OVERVIEW))
    im = im.convert('RGB')
    s = OVERVIEW / max(W, H)
    im = im.resize((max(1, round(W * s)), max(1, round(H * s))), Image.LANCZOS)
    tmp = path + '.tmp'
    im.save(tmp, format='JPEG', quality=85)
    os.replace(tmp, path)


def tile_record(r):
    """reduce a measure_box result to one tile record dict(rj, r1, r2, st, c, vj, v1, v2, d, d2)"""
    rj, r1, r2 = (x['rank'] for x in r['readings'])
    fin = lambda v: v is not None and math.isfinite(v)
    st = r['readings'][2].get('state')
    content = st == 'detail' and fin(r['fa_tile75']) and fin(rj) and fin(r1)
    rnd = lambda v: round(v, 4) if fin(v) else None
    return dict(
        rj=rnd(rj), r1=rnd(r1), r2=rnd(r2), st=st or '', c=1 if content else 0,
        vj=LETTER[r['readings'][0]['verdict']], v1=LETTER[r['readings'][1]['verdict']], v2=LETTER[r['readings'][2]['verdict']],
        d=rnd(rj - r1) if content else None, d2=rnd(rj - r2) if content and fin(r2) else None,
    )  # fmt: skip


def row_job(rel, idx, row, gdir):
    """measure the tiles of tile row `row` of frame rel (list index idx) -> dict(idx, row, tiles, ms)"""
    import time

    t0 = time.perf_counter()
    p = _M.prep(rel)
    nx, ny, x0, y0 = geometry(p['W'], p['H'])
    if row == 0:
        overview(p['jpg'], p['W'], p['H'], os.path.join(gdir, f'{idx}_w.jpg'))
    tiles = []
    for c in range(nx):
        bx, by = x0 + c * TILE, y0 + row * TILE
        tiles.append(tile_record(_M.measure_box(rel, (bx, by, bx + TILE, by + TILE))))
    return dict(idx=idx, row=row, tiles=tiles, ms=round(1e3 * (time.perf_counter() - t0), 1))


def assemble(idx, W, H, rows):
    """frame JSON of the row results (a list of tile lists, top row first): column arrays in row-major order"""
    nx, ny, x0, y0 = geometry(W, H)
    flat = [t for row in rows for t in row]
    out = dict(state='ready', idx=idx, W=W, H=H, tile=TILE, nx=nx, ny=ny, x0=x0, y0=y0, ov=OVERVIEW)
    for k in ('rj', 'r1', 'r2', 'st', 'c', 'd', 'd2'):
        out[k] = [t[k] for t in flat]
    for k in ('vj', 'v1', 'v2'):
        out[k] = ''.join(t[k] for t in flat)
    return out


class Scheduler:
    """Background grid computation of the server: a process pool of row jobs. Order: the frames the page asked for
    (bump), then the frames with no row in picks.csv in picking order, then the rest. A frame is cached as
    <pick folder>/grid/<idx>.json when its last row arrives, so a restart resumes where it stopped."""

    ORDER_TTL = 5.0  # seconds a computed frame order is reused

    def __init__(self, items, pick_dir, base_dir, recorded, jobs=12):
        import threading

        self.items, self.pick_dir, self.base_dir, self.recorded, self.jobs = items, pick_dir, base_dir, recorded, jobs
        self.gdir = os.path.join(pick_dir, 'grid')
        os.makedirs(self.gdir, exist_ok=True)
        self.cv = threading.Condition()
        self.done = {int(f[:-5]) for f in os.listdir(self.gdir) if f[:-5].isdigit() and f.endswith('.json')}
        self.rows, self.nxt, self.failed, self.want = {}, {}, {}, []
        self.inflight, self.stop, self.order, self.order_t = 0, False, [], 0.0
        self.pool = None
        self.t_frame = []  # wall seconds per frame finished since the start (first row sent to last row back)
        self.t_first = {}
        self.thread = threading.Thread(target=self.loop, daemon=True, name='grid-scheduler')

    def ny(self, idx):
        W, H = self.items[idx]['crop']['jpeg_size']
        return geometry(W, H)[1]

    def start(self):
        import multiprocessing as mp

        self.pool = mp.get_context('spawn').Pool(self.jobs, init_worker, (self.pick_dir, self.base_dir))
        self.thread.start()

    def close(self):
        with self.cv:
            self.stop = True
            self.cv.notify_all()
        if self.pool is not None:
            self.pool.terminate()

    def bump(self, idx):
        """the page shows frame idx: compute it and the next few first"""
        with self.cv:
            want = list(range(idx, min(idx + 4, len(self.items))))
            if want != self.want:
                self.want = want
                self.cv.notify_all()

    def status(self):
        with self.cv:
            return dict(done=len(self.done), total=len(self.items), inflight=self.inflight, failed=len(self.failed))

    def frame_order(self):
        import time

        if time.time() - self.order_t > self.ORDER_TTL:
            rec = self.recorded()
            idx = list(range(len(self.items)))
            self.order = [i for i in idx if self.items[i]['rel'] not in rec] + [
                i for i in idx if self.items[i]['rel'] in rec
            ]
            self.order_t = time.time()
        return self.want + self.order

    def next_job(self):
        for i in self.frame_order():
            if i in self.done or i in self.failed:
                continue
            r = self.nxt.get(i, 0)
            if r < self.ny(i):
                self.nxt[i] = r + 1
                return i, r
        return None

    def loop(self):
        import time

        while True:
            with self.cv:
                while not self.stop and self.inflight >= self.jobs:
                    self.cv.wait(1.0)
                if self.stop:
                    return
                job = self.next_job()
                if job is None:
                    self.cv.wait(2.0)
                    continue
                i, r = job
                self.inflight += 1
                self.t_first.setdefault(i, time.time())
            self.pool.apply_async(row_job, (self.items[i]['rel'], i, r, self.gdir), callback=self.on_row,
                                  error_callback=lambda e, i=i: self.on_error(i, e))  # fmt: skip

    def on_row(self, res):
        import json
        import time

        i = res['idx']
        with self.cv:
            self.inflight -= 1
            rows = self.rows.setdefault(i, {})
            rows[res['row']] = res['tiles']
            if len(rows) == self.ny(i):
                W, H = self.items[i]['crop']['jpeg_size']
                out = assemble(i, W, H, [rows[k] for k in range(len(rows))])
                tmp = os.path.join(self.gdir, f'{i}.json.tmp')
                with open(tmp, 'w') as f:
                    json.dump(out, f, separators=(',', ':'))
                os.replace(tmp, os.path.join(self.gdir, f'{i}.json'))
                self.done.add(i)
                del self.rows[i]
                self.t_frame.append(time.time() - self.t_first.pop(i, time.time()))
            self.cv.notify_all()

    def on_error(self, i, e):
        with self.cv:
            self.inflight -= 1
            self.failed[i] = f'{type(e).__name__}: {e}'
            self.cv.notify_all()
        print(f'grid frame {i} failed: {self.failed[i]}', flush=True)
