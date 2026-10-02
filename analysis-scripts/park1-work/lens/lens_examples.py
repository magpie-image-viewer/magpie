"""Illustrative bursts for FIELD-PARK1-LENS.md §13: per burst a lens timeline (PNG) and a 1:1 crop strip of key frames (JPG).

Bursts (chosen before this script was written, report §13): B17, B126, B0, B60, B93 (perched, NT) and B145 (takeoff, TO).
Timeline: lens offset o = (fd2 - ref) / DOF_ref per lens frame (lens_metrics.py; ref = phase median for perched phases,
  the pre-takeoff median for post; + = lens farther than the reference = behind), with the +-0.5 / +-1 DOF bands, the exc1
  episodes of lens_metrics.py shaded, the box class (head / body / lost) per frame, t0 for the takeoff burst and, for TO,
  the main blind rater's box_on_bird for frames t0-2 .. t0+14. Key frames are marked A, B, C ... on the timeline.
Key frames (rule fixed before any crop was viewed; from the lens trace only): the first frame (j = 0); each exc1 episode's
  peak frame and the last lens frame before its onset; the convergence frame conv_j of a burst that starts >= 1 DOF off;
  t0 - 1 and t0 for the takeoff burst; the lens frame with the smallest |o|; the last lens frame. If that gives fewer than
  6, evenly spaced lens frames are added up to 6. If more than 8, pre-onset frames are dropped first, then the smallest-|o|
  frame, keeping 8.
Crop strip: per key frame a 1:1 crop (400 x 400 px of the 8192 x 5464 embedded JPEG) centred on the AF box (on the last
  single box of the burst when the frame has none), and under it the 1/3-scale context (1200 x 1200 px -> 400 px) with the
  AF box drawn in red. Labelled with the key letter, frame j, file, o and box class. Crops follow the box, not the bird:
  where the box has left the bird the crop shows what the box holds.
All-frame sheet: for bursts of <= 25 frames also every frame's central 200 x 200 px of the 1:1 box crop (ex_B<B>_all.jpg),
  so that frames between the key frames (e.g. the lens passing through the bird) can be seen too. This sheet was added
  after the first key-frame strips had been viewed: the B126 key frames missed the two frames where the lens passes
  through the head (j8, j15).
Outputs: lens/examples/ex_B<B>_timeline.png, ex_B<B>_crops.jpg, ex_B<B>_all.jpg, examples.txt (key-frame table).
Usage: python3 lens_examples.py [-j 6] > examples/examples.txt"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import os, sys
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.ticker
from matplotlib.patches import Patch
from matplotlib.lines import Line2D
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, PATHS.REPO)
from core import af_bird  # noqa: E402
from field import tjdec  # noqa: E402
from lens_load import OUT, RAW  # noqa: E402

BURSTS = [17, 126, 0, 60, 93, 145]
W, H = 8192, 5464
D = OUT + 'examples/'
FONT = ImageFont.truetype('/usr/share/fonts/TTF/DejaVuSans-Bold.ttf', 15)
COL = {'head': '#2a78d6', 'body': '#eb6834', 'lost': '#1baf7a'}  # validated categorical slots 1-3
MRK = {'head': 'o', 'body': 's', 'lost': 'X'}
INK, INK2, GRID = '#0b0b0b', '#52514e', '#e4e3df'


def keyframes(d, eps, ph):
    L = d[d.fd2.notna()]
    lens_j = L.j.values.astype(int)
    pri = {}  # j -> priority (lower = keep first)
    pri[int(d.j.min())] = 0
    for _, e in eps.iterrows():
        pri[int(e.jpk)] = min(pri.get(int(e.jpk), 9), 0)
        before = lens_j[lens_j < e.j0]
        if len(before):
            pri.setdefault(int(before.max()), 3)
    for _, p in ph.iterrows():
        if p.phase in ('perch', 'pre') and bool(p.start_off) and np.isfinite(p.conv_j):
            pri[int(p.conv_j)] = min(pri.get(int(p.conv_j), 9), 1)
    t0 = d.t0.iloc[0]
    if np.isfinite(t0):
        for j in (int(t0) - 1, int(t0)):
            pri[j] = min(pri.get(j, 9), 1)
    if len(L):
        jm = int(L.j.values[np.nanargmin(np.abs(L.o.values))])
        pri.setdefault(jm, 2)
        pri[int(lens_j.max())] = min(pri.get(int(lens_j.max()), 9), 0)
    if len(pri) < 6:
        for j in np.linspace(lens_j.min(), lens_j.max(), 6).round().astype(int):
            if len(pri) >= 6:
                break
            jj = int(lens_j[np.argmin(np.abs(lens_j - j))])
            pri.setdefault(jj, 4)
    ks = sorted(pri, key=lambda j: (pri[j], j))
    while len(ks) > 8:  # priority 3 (pre-onset) goes first, then 2 (smallest |o|); 4 only exists when < 6
        ks.remove(max(ks, key=lambda j: (pri[j], j)))
    return sorted(ks)


def crop(args):
    dd, fn, cx, cy, box = args
    _, jpg = af_bird.read_cr3(os.path.join(RAW, dd, fn))

    def clamp(w):
        x0 = min(max(0, cx - w / 2), W - w)
        y0 = min(max(0, cy - w / 2), H - w)
        return int(x0), int(y0), int(x0 + w), int(y0 + w)

    R1 = clamp(400)
    a = Image.fromarray(np.ascontiguousarray(tjdec.decode(jpg, R1, 1, gray=False)))
    R3 = clamp(1200)
    b = Image.fromarray(
        np.ascontiguousarray(tjdec.decode(jpg, (R3[0] // 2, R3[1] // 2, R3[2] // 2, R3[3] // 2), 2, gray=False))
    )
    b = b.resize((400, 400), Image.LANCZOS)
    dr = ImageDraw.Draw(b)
    s = 400 / 1200
    dr.rectangle(
        [(R1[0] - R3[0]) * s, (R1[1] - R3[1]) * s, (R1[2] - R3[0]) * s, (R1[3] - R3[1]) * s],
        outline=(255, 255, 0),
        width=1,
    )
    if box is not None:
        x, y, w, h = box
        dr.rectangle(
            [(x - w / 2 - R3[0]) * s, (y - h / 2 - R3[1]) * s, (x + w / 2 - R3[0]) * s, (y + h / 2 - R3[1]) * s],
            outline=(255, 40, 40),
            width=2,
        )
    return a, b


def timeline(B, d, eps, keys, info):
    fig = plt.figure(figsize=(10.5, 4.6), dpi=120)
    gs = fig.add_gridspec(2, 1, height_ratios=[5, 1 if not np.isfinite(d.t0.iloc[0]) else 1.6], hspace=0.08)
    ax = fig.add_subplot(gs[0])
    bx = fig.add_subplot(gs[1], sharex=ax)
    L = d[d.fd2.notna()]
    for lo, hi, a in ((-1, 1, 0.10), (-0.5, 0.5, 0.16)):
        ax.axhspan(lo, hi, color='#86b6ef', alpha=a, lw=0)
    ax.axhline(0, color=INK2, lw=0.8)
    for _, e in eps.iterrows():
        ax.axvspan(e.j0 - 0.5, e.j1 + 0.5, color='#e34948', alpha=0.08, lw=0)
    ax.plot(L.j, L.o, color=INK2, lw=1.2, zorder=2)
    for k, g in L.groupby('kind'):
        ax.scatter(
            g.j, g.o, s=34, marker=MRK[k], color=COL[k], edgecolor='white', linewidth=0.8, zorder=3, label=f'box: {k}'
        )
    t0 = d.t0.iloc[0]
    if np.isfinite(t0):
        ax.axvline(t0 - 0.5, color=INK, lw=1.2, ls='--')
    ymin, ymax = ax.get_ylim()
    pad = 0.12 * (ymax - ymin)
    ax.set_ylim(ymin - pad, ymax + pad)
    for i, j in enumerate(keys):
        q = d[d.j == j].iloc[0]
        y = q.o if np.isfinite(q.o) else 0
        ax.annotate(
            chr(65 + i),
            (j, y),
            xytext=(0, 9 if y >= 0 else -14),
            textcoords='offset points',
            ha='center',
            fontsize=9,
            fontweight='bold',
            color=INK,
        )
    ax.set_ylabel('lens offset o (DOF)\n+ behind, − in front', color=INK)
    ax.grid(axis='y', color=GRID, lw=0.6)
    ax.set_axisbelow(True)
    for s in ('top', 'right'):
        ax.spines[s].set_visible(False)
    ax.tick_params(labelbottom=False, colors=INK2)
    hand = [
        Line2D([], [], marker=MRK[k], ls='', color=COL[k], markeredgecolor='white', markersize=7, label=f'box: {k}')
        for k in ('head', 'body', 'lost')
    ] + [
        Patch(color='#e34948', alpha=0.15, label='exc1 episode'),
        Patch(color='#86b6ef', alpha=0.3, label='±0.5 / ±1 DOF'),
    ]
    ax.legend(handles=hand, loc='best', fontsize=8, frameon=False, ncol=2)
    if np.isfinite(t0):
        ax.text(t0 - 0.35, ax.get_ylim()[1], ' t0 (takeoff)', va='top', ha='left', color=INK, fontsize=9)
    ax.set_title(info, fontsize=10, color=INK, loc='left', pad=10)
    ax.xaxis.set_major_locator(matplotlib.ticker.MaxNLocator(integer=True))
    # lower strip: box class per frame (all frames, lens or not) and, for TO, the rater's box_on_bird
    rows = [('box', d.kind.values)]
    if np.isfinite(t0):
        rows.append(('rater: box on bird', d.box_on_bird.fillna('').values))
    cm = {
        'head': COL['head'],
        'body': COL['body'],
        'lost': COL['lost'],
        'yes': '#2a78d6',
        'no': '#e34948',
        'none': '#b0afab',
        '': '#ffffff',
    }
    for r, (name, vals) in enumerate(rows):
        for j, v in zip(d.j.values, vals):
            bx.add_patch(plt.Rectangle((j - 0.45, r - 0.4), 0.9, 0.8, color=cm.get(v, '#ffffff'), lw=0))
            if name.startswith('rater') and v:
                bx.text(j, r, v[0], ha='center', va='center', fontsize=7, color='white')
    bx.set_ylim(-0.6, len(rows) - 0.4)
    bx.set_yticks(range(len(rows)))
    bx.set_yticklabels([r[0] for r in rows], fontsize=8)
    bx.invert_yaxis()
    bx.set_xlabel('frame j in burst (30 fps; lens trace = tag 0x4058 two stills later)', color=INK2, fontsize=9)
    for s in ('top', 'right', 'left'):
        bx.spines[s].set_visible(False)
    bx.tick_params(colors=INK2)
    ax.set_xlim(d.j.min() - 0.8, d.j.max() + 0.8)
    fig.savefig(D + f'ex_B{B}_timeline.png', bbox_inches='tight')
    plt.close(fig)


def main():
    os.makedirs(D, exist_ok=True)
    nj = int(sys.argv[sys.argv.index('-j') + 1]) if '-j' in sys.argv else 6
    fr = pd.read_pickle(OUT + 'frames_lens.pkl')
    ep = pd.read_csv(OUT + 'episodes.csv')
    ph = pd.read_csv(OUT + 'phases.csv')
    jobs, meta, tl, alljobs = [], [], [], {}
    for B in BURSTS:
        d = fr[fr.B == B].sort_values('j').reset_index(drop=True)
        e = ep[(ep.B == B) & (ep.kind == 'exc1')]
        p = ph[ph.B == B]
        keys = keyframes(d, e, p)
        pp = p[p.phase.isin(['perch', 'pre'])].iloc[0]
        info = (
            f'B{B} ({d.cls.iloc[0]}) {d.dir.iloc[0]}/{d.file.iloc[0][:-4]}–{d.file.iloc[-1][4:-4]}, {len(d)} frames; '
            f'{d.species.iloc[0]}, {d.scene.iloc[0]}, clutter {d.clutter.iloc[0]}; {d.set.iloc[0]}, {d.AFAreaMode.iloc[0]}; '
            f'{d.fl.median():.0f} mm f/{d.fnum.median():g}\nref {pp.ref_m:.2f} m, DOF {pp.dof_mm:.0f} mm; '
            f'SD {pp.sd:.2f} DOF, exc1 episodes {int(e.shape[0])}'
            + (f'; t0 = {int(d.t0.iloc[0])}' if np.isfinite(d.t0.iloc[0]) else '')
        )
        tl.append((B, d, e, keys, info))
        if len(d) <= 25:
            last, aj = None, []
            for q in d.itertuples():
                if q.kind in ('head', 'body') and np.isfinite(q.box_cx):
                    last = (q.box_cx, q.box_cy)
                if last is None:
                    r = d[d.kind.isin(['head', 'body']) & d.box_cx.notna()].iloc[0]
                    last = (r.box_cx, r.box_cy)
                aj.append((q.dir, q.file, last[0], last[1], None))
            alljobs[B] = (d, aj)
        last_box = None
        for i, j in enumerate(keys):
            q = d[d.j == j].iloc[0]
            if q.kind in ('head', 'body') and np.isfinite(q.box_cx):
                box = (q.box_cx, q.box_cy, q.box_w, q.box_h)
                cx, cy = q.box_cx, q.box_cy
            else:
                prev = d[(d.j <= j) & d.kind.isin(['head', 'body']) & d.box_cx.notna()]
                prev = prev if len(prev) else d[d.kind.isin(['head', 'body']) & d.box_cx.notna()]
                r = prev.iloc[-1]
                box = None
                cx, cy = r.box_cx, r.box_cy
            jobs.append((q.dir, q.file, cx, cy, box))
            meta.append(
                dict(
                    B=B,
                    key=chr(65 + i),
                    j=int(j),
                    file=f'{q.dir}/{q.file}',
                    o=q.o,
                    lens_m=q.fd2 / 1000,
                    kind=q.kind,
                    box_on_bird=q.box_on_bird,
                    phase=q.phase,
                    es_rel=q.es_rel,
                )
            )
    for args in tl:
        timeline(*args)
    with ProcessPoolExecutor(nj) as ex:
        ims = list(ex.map(crop, jobs))
        for B, (d, aj) in alljobs.items():
            ai = list(ex.map(crop, aj))
            cols, w = 10, 200
            sh = Image.new('RGB', (cols * (w + 4), -(-len(d) // cols) * (w + 24)), (20, 20, 20))
            dr = ImageDraw.Draw(sh)
            for i, (q, (a, _)) in enumerate(zip(d.itertuples(), ai)):
                x = (i % cols) * (w + 4)
                y = (i // cols) * (w + 24)
                sh.paste(a.crop((100, 100, 300, 300)), (x, y + 22))
                lab = f'j{q.j} o {q.o:+.1f} {q.kind}' if np.isfinite(q.o) else f'j{q.j} (no tag) {q.kind}'
                dr.text((x + 3, y + 2), lab, fill=(255, 255, 0), font=FONT)
            sh.save(D + f'ex_B{B}_all.jpg', quality=90)
    M = pd.DataFrame(meta)
    for B in BURSTS:
        ix = M.index[M.B == B].tolist()
        sh = Image.new('RGB', (len(ix) * 404, 2 * 404 + 44), (28, 28, 28))
        dr = ImageDraw.Draw(sh)
        for c, i in enumerate(ix):
            a, b = ims[i]
            m = M.loc[i]
            sh.paste(a, (c * 404, 44))
            sh.paste(b, (c * 404, 44 + 404))
            o = f'{m.o:+.1f} DOF' if np.isfinite(m.o) else 'no lens tag'
            dr.text((c * 404 + 4, 2), f'{m.key}  j{m.j}  {m.file.split("/")[1][:-4]}', fill=(255, 255, 0), font=FONT)
            dr.text(
                (c * 404 + 4, 22),
                f'o {o}  box {m.kind}' + (f'  on bird: {m.box_on_bird}' if isinstance(m.box_on_bird, str) else ''),
                fill=(255, 255, 255),
                font=FONT,
            )
        sh.save(D + f'ex_B{B}_crops.jpg', quality=90)
    pd.set_option('display.width', 200)
    print(
        'Key frames (top row of each strip = 1:1 crop at the AF box; bottom = 1/3-scale context, red = AF box, '
        'yellow = the 1:1 crop)'
    )
    print(M.round(2).to_string(index=False))


if __name__ == '__main__':
    main()
