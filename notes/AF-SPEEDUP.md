# af_bird.py speed-up (2026-09-24)

Candidate: `<scratch>/speed/af_bird_fast.py`
(the repo's `af_bird.py` is unchanged). Patch: `.../scratchpad/speed/af_bird_speedup.diff`, reproduced at the end of this file.

## Result

| run (cold page cache, fresh --out) | wall | files/s |
|---|---|---|
| batch13 R52_5000..5199, original, -j16 | 56.8 s | 3.5 |
| same, original, -j8 (the original's best) | 50.7 s | 3.9 |
| same, fast, system python (PIL), -j16 | 7.6–8.5 s + 0.5 s post | ~24 |
| same, fast + simplejpeg (scratch venv), -j16 | 6.3 s + 0.5 s post (2 runs) | ~30 |
| batch12 R52_1000..1059, original / fast / fast+simplejpeg, -j16 | 16.0 / 3.7 / 3.0 s | 3.7 / 16 / 20 (60 files, start-up dominates) |

Expected for a 5100-file batch: ~27 min → ~3.5–4 min (PIL), ~3 min with simplejpeg. Not measured on a full batch.

**Identical output:** `bird_frames.csv`, `bird_summary.txt` and `bird_cache.json` are byte-identical (`cmp`) to the original's
on batch13 R52_5000..5199 (every -j tried, both decoders) and batch12 R52_1000..1059. No numerical diff was needed because nothing differs.
The cache format is unchanged (same `v4:` keys, same values), so the fast version can reuse the original's caches and the other way round.
Sample limits: all checked frames are status ok, code_fmt 5. The 'no screen', 'no code', ambiguous and older-format paths share the same code but were not exercised.

## Where the time went (original)

Per file, single thread (20 files):

| stage | ms/file |
|---|---|
| `exiftool -j` metadata (one serial call for all files before the pool starts) | 51 (serial) |
| `exiftool -b -JpgFromRaw` (spawn + perl) | 147 |
| PIL decode + `convert('RGB')` + `np.asarray` | 114 |
| analyse_image | 612, of which **~500 is `lum = full.mean(2)`** (a 360 MB float64 frame, memory-bound) and ~50 is the pure-Python union-find in `components()` |
| cache/JSON + resolve/refine/summary/plot | 0.45 s per run in total |
| process spawn: `exiftool -ver` | 10 ms (python `true` 0.2 ms) |

Phases of a -j16 run over 200 files: serial exif 12.5 s (CPU 6 % busy, **reads 5.2 GB = the whole of every CR3**), pool 29.9 s (CPU 91 % busy = CPU-bound),
post 0.4 s. The USB SSD's `read_ahead_kb` is 65532, so any sequential read pulls the whole 25 MB file. In a 5100-file run (127 GB, more than RAM)
the files get read twice: once by the up-front exif and again by the per-file `-JpgFromRaw`.
Scaling with -j (original): 4 → 72 s, 8 → 51 s, 16 → 57 s, 24 → 56 s. The CPU has 8 cores / 16 threads, and the memory-bound `mean(2)` stops scaling past 8.

## What the fast version changes (all winners, each checked bit-exact)

1. **CR3 read in Python** (`read_cr3`): parses ISO-BMFF moov → first trak → stsz/co64, then `pread`s the header (up to mdat, ~310 KB) and the
   full-size JPEG (~3.8 MB) with `POSIX_FADV_RANDOM`. This reads 4 MB/file instead of 25 MB (810 MB vs 5.2 GB for 200 files) and takes 8 ms cold.
   The JPEG bytes equal `exiftool -b -JpgFromRaw` for 400/400 files.
2. **Metadata**: one persistent `exiftool -stay_open` per worker, run on the header bytes only (written to /dev/shm, deleted right after):
   21 ms/file, run in parallel instead of 51 ms/file serially. The JSON equals the full-file `exiftool -j` for 400/400 files (SourceFile aside, which is unused).
   Gotcha: with `-q`, exiftool does not print `{ready}`, so a numbered `-execute1` / `{ready1}` is used.
3. **No whole-frame luminance**: `Lum` computes `full[crop].mean(2)` only for the crops that are read. Crops that would be strided views are
   returned strided, so `.mean()` sums in the same order. 0 mismatches in 20k random crops (values, shape and mean).
4. **`components_fast`**: run-length labelling (numpy runs + union-find over runs) takes 5.7 ms vs 36 ms. It returns the same pixel arrays in the same
   order. If two of the 5 largest components tie in size (the original breaks ties by union-find root order), it falls back to `components()`.
   400/400 masks were identical, with no fallbacks.
5. **Decode**: with simplejpeg installed (optional import), `decode_jpeg(jpg,'RGB')` gives the same libjpeg-turbo pixels as PIL (checked identical)
   in 67 ms vs 85 ms. Without it, a `Frame` wrapper keeps the PIL image and serves `full[::4, ::4]` through a NEAREST affine transform (5 ms,
   self-checked against an index image once per frame size) and crops through `im.crop`, which avoids the 134 MB `asarray` copy.
   `AF_BIRD_DECODER=pil` forces the PIL path.
6. `locate_screen` uses int16 instead of int64 channel copies (same mask, asserted).

After these changes (per file, single thread): read 8 ms, exif 21 ms, decode 67–77 ms, analyse 68–83 ms. The run is still CPU-bound (90 % busy at -j16), and IO is no longer a factor.
Fast version vs -j: 4 → 13.3 s, 8 → 9.0, 12 → 8.0, **16 → 7.6**, 24 → 8.4. Keep the default (cpu_count = 16).

## Tried / rejected

- `exiftool -fast2`: changes the output (drops maker-note tags). Rejected.
- `exiftool -fast`: same output, 2x faster on whole files, but unnecessary once exiftool only sees the header (0.56 s/40 files with or without it). Not used.
- JPEG draft/reduce and simplejpeg `fastdct`: pixels change (fastdct max diff 5 levels). Rejected; `small` needs exact pixels.
- -j 24: slower than 16. A read-ahead thread was not built: IO is now ~4 MB/file, far below the SSD's ~850 MB/s.
- Chunksize, and a repeated interleaved benchmark (planned: 3 reps × 9 configs): not run, stopped at the user's request. The figures above are 1–2 runs each,
  on a desktop with Chrome etc. running; expect ±10 %.

## Using it

- System python works as is (PIL path, ~24 files/s): `python3 <scratch>/af_bird_fast.py <ssd>/<batch> --out cr3/<batch>/bird > cr3/<batch>/run.log 2>&1`
- ~20 % faster with simplejpeg: a venv with system site-packages exists at `<scratch>/speed/venv` (`venv/bin/python af_bird_fast.py ...`).
- Needs /dev/shm (falls back to the default tmp dir) and Linux `posix_fadvise`.

## Patch to apply to af_bird.py

`patch -p1 < af_bird_speedup.diff` from the repo root. The unused `exif()` / `analyse_one()` stay in place.

```diff
--- a/af_bird.py
+++ b/af_bird.py
@@ -24,10 +24,14 @@
 
 Outputs PREFIX_frames.csv, PREFIX_summary.txt, PREFIX_timeline.png.
 """
-import argparse, csv, glob, io, json, os, subprocess, sys
+import argparse, atexit, csv, glob, io, json, multiprocessing.util, os, shutil, struct, subprocess, sys, tempfile
 from concurrent.futures import ProcessPoolExecutor
 import numpy as np
 from PIL import Image
+try:
+    import simplejpeg                   # optional, ~15 % faster than PIL here
+except ImportError:
+    simplejpeg = None
 
 # numeric values
 NUM_TAGS = ['ValidAFPoints', 'NumAFPoints', 'AFImageWidth', 'AFImageHeight', 'AFAreaWidths',
@@ -71,6 +75,188 @@
     return {os.path.basename(d['SourceFile']): d for d in json.loads(out)}
 
 
+def exif_args():
+    return ['-j', '-q'] + ['-' + t + '#' for t in NUM_TAGS] + ['-' + t for t in TEXT_TAGS]
+
+
+# ---- fast per-file input: CR3 header + embedded JPEG, read directly ----
+def read_cr3(path):
+    """-> (header bytes up to and including the mdat box header, full-size JPEG bytes).
+    CR3 is ISO-BMFF; the first 'trak' of 'moov' holds the full-size JPEG (what
+    exiftool calls JpgFromRaw) as a single sample: offset from co64/stco, size
+    from stsz. All maker notes are in 'moov' / the uuid boxes before 'mdat', so
+    exiftool on the header alone gives the same tags. POSIX_FADV_RANDOM stops the
+    kernel reading ahead the whole 25 MB file (only ~4 MB are needed)."""
+    fd = os.open(path, os.O_RDONLY)
+    try:
+        os.posix_fadvise(fd, 0, 0, os.POSIX_FADV_RANDOM)
+        head = os.pread(fd, 512 * 1024, 0)
+        pos, mdat, moov = 0, None, None
+        while pos + 8 <= len(head):
+            size, typ = struct.unpack_from('>I4s', head, pos)
+            hl = 8
+            if size == 1:
+                size, hl = struct.unpack_from('>Q', head, pos + 8)[0], 16
+            if typ == b'moov':
+                moov = (pos + hl, pos + size)
+            if typ == b'mdat':
+                mdat = pos + hl
+                break
+            if size < 8:
+                break
+            pos += size
+            if pos + 16 > len(head):
+                head += os.pread(fd, pos + 64 * 1024 - len(head), len(head))
+        if mdat is None or moov is None:
+            raise ValueError(f'{path}: no moov/mdat')
+        head = head[:mdat]
+
+        def kids(a, b):
+            while a + 8 <= b:
+                size, typ = struct.unpack_from('>I4s', head, a)
+                hl = 8
+                if size == 1:
+                    size, hl = struct.unpack_from('>Q', head, a + 8)[0], 16
+                yield typ, a + hl, a + size
+                a += size
+
+        def child(a, b, name):
+            return next(((x, y) for t, x, y in kids(a, b) if t == name), None)
+        trak = child(*moov, b'trak')
+        stbl = child(*child(*child(*trak, b'mdia'), b'minf'), b'stbl')
+        sz = child(*stbl, b'stsz')
+        size = struct.unpack_from('>I', head, sz[0] + 4)[0] or struct.unpack_from('>I', head, sz[0] + 12)[0]
+        co = child(*stbl, b'co64')
+        if co:
+            off = struct.unpack_from('>Q', head, co[0] + 8)[0]
+        else:
+            off = struct.unpack_from('>I', head, child(*stbl, b'stco')[0] + 8)[0]
+        jpg = os.pread(fd, size, off)
+        if len(jpg) != size or jpg[:2] != b'\xff\xd8':
+            raise ValueError(f'{path}: bad embedded JPEG')
+        return head, jpg
+    finally:
+        os.close(fd)
+
+
+class ExifTool:
+    """One persistent exiftool (-stay_open) per worker process."""
+    def __init__(self):
+        self.dir = tempfile.mkdtemp(prefix='af_bird_', dir='/dev/shm' if os.path.isdir('/dev/shm') else None)
+        self.p = subprocess.Popen(['exiftool', '-stay_open', 'True', '-@', '-'], stdin=subprocess.PIPE,
+                                  stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
+        atexit.register(self.close)                       # main process
+        multiprocessing.util.Finalize(self, self.close, exitpriority=10)   # pool workers skip atexit
+
+    def meta(self, name, head):
+        """exiftool -j on the CR3 header bytes, stored under the file's own name"""
+        tmp = os.path.join(self.dir, name)
+        with open(tmp, 'wb') as f:
+            f.write(head)
+        try:
+            # a numbered -execute: with -q, exiftool prints '{readyN}' but no plain '{ready}'
+            self.p.stdin.write(('\n'.join(exif_args() + [tmp, '-execute1']) + '\n').encode())
+            self.p.stdin.flush()
+            out = b''
+            while not out.endswith(b'{ready1}\n'):
+                line = self.p.stdout.readline()
+                if not line:
+                    raise RuntimeError('exiftool died')
+                out += line
+        finally:
+            os.unlink(tmp)
+        return json.loads(out[:-len(b'{ready1}\n')])[0]
+
+    def close(self):
+        if self.p.poll() is not None:
+            return shutil.rmtree(self.dir, ignore_errors=True)
+        try:
+            self.p.stdin.write(b'-stay_open\nFalse\n'); self.p.stdin.flush(); self.p.wait(5)
+        except Exception:
+            pass
+        shutil.rmtree(self.dir, ignore_errors=True)
+
+
+_ET = None
+
+
+def analyse_path(path):
+    global _ET
+    if _ET is None:
+        _ET = ExifTool()
+    name = os.path.basename(path)
+    head, jpg = read_cr3(path)
+    e = _ET.meta(name, head)
+    if simplejpeg is not None and os.environ.get('AF_BIRD_DECODER') != 'pil':
+        # same libjpeg-turbo decode as PIL (pixel-identical), straight into a numpy array
+        full = simplejpeg.decode_jpeg(jpg, 'RGB')
+    else:
+        im = Image.open(io.BytesIO(jpg))
+        full = Frame(im) if im.mode == 'RGB' else np.asarray(im.convert('RGB'))
+    return analyse_image(full, e, name)
+
+
+_SUB_OK = set()
+
+
+class Frame:
+    """The decoded RGB frame as far as analyse_image uses it (shape, full[::k, ::k],
+    crops), taken straight from the PIL image: np.asarray() of the whole frame
+    would copy all 134 MB. full[::k, ::k] = a nearest-neighbour affine transform
+    that samples input pixel (k*x, k*y) for output pixel (x, y); checked once per
+    frame size and k against an index image, else the numpy path is used."""
+    def __init__(self, im):
+        self.im = im
+        self.shape = (im.size[1], im.size[0], 3)
+        self._np = None
+
+    def array(self):
+        if self._np is None:
+            self._np = np.asarray(self.im)
+        return self._np
+
+    def _sub(self, im, k):
+        W, H = im.size
+        return im.transform(((W + k - 1) // k, (H + k - 1) // k), Image.AFFINE, (k, 0, 0.5 - k / 2, 0, k, 0.5 - k / 2),
+                            Image.NEAREST)
+
+    def __getitem__(self, key):
+        H, W = self.shape[:2]
+        ys, xs = key
+        (y0, y1, dy), (x0, x1, dx) = ys.indices(H), xs.indices(W)
+        if dy == dx == 1:
+            if y1 <= y0 or x1 <= x0:
+                return np.zeros((max(0, y1 - y0), max(0, x1 - x0), 3), np.uint8)   # empty, same shape as numpy's
+            return np.asarray(self.im.crop((x0, y0, x1, y1)))
+        if dy == dx and y0 == x0 == 0 and y1 == H and x1 == W and dy > 1:
+            if (W, H, dy) not in _SUB_OK:
+                idx = np.arange(W * H, dtype=np.int32).reshape(H, W)
+                got = np.asarray(self._sub(Image.fromarray(idx), dy))
+                if not np.array_equal(got, idx[::dy, ::dy]):
+                    return self.array()[key]
+                _SUB_OK.add((W, H, dy))
+            return np.asarray(self._sub(self.im, dy))
+        return self.array()[key]
+
+
+class Lum:
+    """full.mean(2) computed only for the crops that are read. Same values as
+    slicing the whole-frame luminance; a crop that would be a strided (non
+    C-contiguous) view of the whole frame is returned as a strided view too, so
+    that .mean() sums in the same order and gives bit-identical results."""
+    def __init__(self, full):
+        self.full, self.shape = full, full.shape[:2]
+
+    def __getitem__(self, key):
+        c = self.full[key].mean(2)
+        h, w = c.shape
+        if h > 1 and 0 < w < self.shape[1]:
+            buf = np.empty((h, w + 1))
+            buf[:, :w] = c
+            return buf[:, :w]
+        return c
+
+
 def settings_key(e):
     g = lambda k: str(e.get(k, '?'))
     if 'auto' in g('ServoAFCharacteristics').lower():
@@ -124,6 +310,64 @@
     return sorted(out, key=lambda c: -c[0])
 
 
+def components_fast(mask, top=5):
+    """components() via row runs: [(size, array of (row, col))], largest first,
+    each component's pixels in row-major order as np.argwhere gives them.
+    components() breaks size ties by union-find root order, which this doesn't
+    reproduce, so -> None when two of the `top` largest components (> 30 px,
+    the only ones locate_screen uses) have the same size; the caller then falls
+    back to components()."""
+    h, w = mask.shape
+    m = np.zeros((h, w + 2), np.int8)
+    m[:, 1:-1] = mask
+    d = np.diff(m, axis=1)
+    nz = np.flatnonzero(d)                       # run starts (+1) and ends (-1, exclusive), row-major
+    up = d.ravel()[nz] > 0
+    sr, sc = np.divmod(nz[up], w + 1)
+    ec = nz[~up] % (w + 1)
+    n = len(sr)
+    if not n:
+        return []
+    parent = list(range(n))
+
+    def find(i):
+        while parent[i] != i:
+            parent[i] = parent[parent[i]]
+            i = parent[i]
+        return i
+    rows = sr.tolist(); s0 = sc.tolist(); e0 = ec.tolist()
+    # runs of each row: index range
+    first = np.searchsorted(sr, np.arange(h + 1)).tolist()
+    ys = np.unique(sr)
+    for y in ys[1:][np.diff(ys) == 1].tolist():  # rows with runs right below a row with runs
+        a, a1 = first[y - 1], first[y]          # previous row's runs
+        b, b1 = first[y], first[y + 1]
+        while a < a1 and b < b1:                 # 4-connected: column ranges overlap
+            if e0[a] > s0[b] and e0[b] > s0[a]:
+                ra, rb = find(a), find(b)
+                if ra != rb:
+                    parent[ra] = rb
+            if e0[a] < e0[b]:
+                a += 1
+            else:
+                b += 1
+    lab = np.array([find(i) for i in range(n)])
+    ln = ec - sc
+    roots, inv = np.unique(lab, return_inverse=True)
+    sizes = np.bincount(inv, weights=ln).astype(int)
+    order = np.argsort(-sizes, kind='stable')
+    big = [int(sizes[k]) for k in order[:top] if sizes[k] > 30]
+    if len(set(big)) != len(big):
+        return None
+    out = []
+    for k in order[:8]:
+        idx = np.nonzero(inv == k)[0]
+        ys = np.repeat(sr[idx], ln[idx])
+        xs = np.concatenate([np.arange(sc[i], ec[i]) for i in idx])
+        out.append((int(sizes[k]), np.c_[ys, xs]))
+    return out
+
+
 def homography(src, dst):
     A = []
     for (x, y), (u, v) in zip(src, dst):
@@ -140,10 +384,11 @@
 def locate_screen(rgb):
     """-> (H canvas->image, aspect W/H) or None. Canvas coords: x in [0,1] of
     width, y in [0,1] of height."""
-    r, g, b = (rgb[..., k].astype(int) for k in range(3))
+    r, g, b = (rgb[..., k].astype(np.int16) for k in range(3))     # int16: same values, less memory traffic
     # relative test: markers on the far side of a turned screen are small, soft and dim
     mask = (np.minimum(r, b) > 55) & (g < 0.6 * np.minimum(r, b)) & (np.abs(r - b) < 0.5 * np.maximum(r, b))
-    comps = [c for c in components(mask)[:8] if c[0] > 30]
+    cs = components_fast(mask)
+    comps = [c for c in (components(mask) if cs is None else cs)[:8] if c[0] > 30]
     if len(comps) < 4:
         return None
     blobs = [c[1][:, ::-1].astype(float) for c in comps[:4]]      # (x, y)
@@ -362,7 +607,7 @@
         return row
     Hm, aspect = loc
     Hm = np.diag([k, k, 1]) @ Hm
-    lum = full.mean(2)
+    lum = Lum(full)
     cands = decode(lum, Hm, aspect)
     bh = cands[0]['band'] if cands else 0.10
     q = apply(Hm, [(0.1, 1 - bh + 0.003), (0.9, 1 - bh + 0.003), (0.1, 0.997), (0.9, 0.997)])
@@ -832,9 +1077,8 @@
     todo = [p for p in paths if sig(p) not in cache]
     if todo:
         print(f'processing {len(todo)} new files ({len(paths) - len(todo)} cached)', file=sys.stderr)
-        ex = exif(todo)
         with ProcessPoolExecutor(a.j) as pool:
-            for p, r in zip(todo, pool.map(analyse_one, [(p, ex[os.path.basename(p)]) for p in todo], chunksize=4)):
+            for p, r in zip(todo, pool.map(analyse_path, todo, chunksize=4)):
                 cache[sig(p)] = r
         json.dump(cache, open(cache_path, 'w'))
     rows = [json.loads(json.dumps(cache[sig(p)])) for p in paths]
```
