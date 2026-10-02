"""By-eye check of lens excursion episodes on 1:1 crops, analyst-blind to which frame is the excursion peak.

SAMPLE RULE (fixed 2026-09-24 before any crop was looked at; written to lens/eyecheck_rule.txt by this script):
  population = lens/episodes.csv (lens_metrics.py) with kind 'exc1' (|o| >= 1 DOF from the phase median) or 'exc05'.
  S0 census : every exc1 episode in a perched phase (NT, JAY perch, TO pre) with |peak| >= 3 DOF (search-sweep check).
  S1 random : 20 exc1 episodes in perched phases with |peak| < 3 DOF (or all, if fewer).
  S2 random : 12 exc05 episodes in perched phases whose peak is < 1 DOF (the 0.5-1 DOF moves).
  S3 random : 8 exc1 episodes in TO post phases.
  Random draws: numpy default_rng(24092026) permutation of each pool (episodes sorted by (B, j0)), S1 then S2 then S3,
  taking the first k with a REF frame. No other selection. The display order of all selected episodes is shuffled.
Frames per episode: PEAK = the episode's peak frame; REF = the lens frame of the same phase (for S3: of the pre phase)
  with |o| < 0.25 nearest in time before the onset, else nearest after the episode; episodes with no REF are dropped
  and replaced by the next random draw of the same stratum.
Display: per episode a row [A 1:1 400 px][B 1:1 400 px][A 1/3 context][B 1/3 context], each crop centred on that frame's
  AF box centre (if a frame has no subject box: the other frame's box centre); the box is drawn on the context crops
  only. A/B order random per episode (same generator); no lens distance, offset, es or file name printed; label = 'E<k>'.
  Key (E<k> -> episode, which of A/B is PEAK) in lens/eyecheck_key.csv, not opened before labelling.
Labels (lens_eyecheck_labels.py), per E<k>: sharper = A / B / same / cant (bird's head, at 1:1), other = what is sharp
  at another distance in the frame where the bird is blurrier: FG (in front) / BG (behind) / none / cant; move = the bird
  visibly changed position / posture between A and B (y / n).
Usage: python3 lens_eyecheck.py [-j 8]   -> lens/eyecheck/sheet_<k>.jpg, eyecheck_key.csv, eyecheck_rule.txt"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import os, sys, time
from concurrent.futures import ProcessPoolExecutor
import numpy as np, pandas as pd
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, PATHS.REPO)
from core import af_bird  # noqa: E402
from field import tjdec  # noqa: E402
from lens_load import OUT, RAW  # noqa: E402

W, H = 8192, 5464
FONT = ImageFont.truetype('/usr/share/fonts/TTF/DejaVuSans-Bold.ttf', 16)
D = OUT + 'eyecheck/'


def clampbox(cx, cy, w, h):
    x0 = min(max(0, cx - w / 2), W - w)
    y0 = min(max(0, cy - h / 2), H - h)
    return int(x0), int(y0), int(x0 + w), int(y0 + h)


def crops(args):
    d, fn, cx, cy, box = args
    _, jpg = af_bird.read_cr3(os.path.join(RAW, d, fn))
    R1 = clampbox(cx, cy, 400, 400)
    a = Image.fromarray(np.ascontiguousarray(tjdec.decode(jpg, R1, 1, gray=False)))
    R3 = clampbox(cx, cy, 1200, 1200)
    b = Image.fromarray(
        np.ascontiguousarray(tjdec.decode(jpg, (R3[0] // 2, R3[1] // 2, R3[2] // 2, R3[3] // 2), 2, gray=False))
    )
    b = b.resize((400, 400), Image.LANCZOS)
    if box is not None:
        x, y, w, h = box
        s = 400 / 1200
        ImageDraw.Draw(b).rectangle(
            [(x - w / 2 - R3[0]) * s, (y - h / 2 - R3[1]) * s, (x + w / 2 - R3[0]) * s, (y + h / 2 - R3[1]) * s],
            outline=(255, 40, 40),
            width=2,
        )
    return a, b


def main():
    os.makedirs(D, exist_ok=True)
    nj = int(sys.argv[sys.argv.index('-j') + 1]) if '-j' in sys.argv else 8
    rule = __doc__.split('SAMPLE RULE')[1].split('Usage:')[0]
    if not os.path.exists(OUT + 'eyecheck_rule.txt'):
        open(OUT + 'eyecheck_rule.txt', 'w').write(f'written {time.strftime("%Y-%m-%d %H:%M:%S")}\nSAMPLE RULE{rule}')
    ep = pd.read_csv(OUT + 'episodes.csv').sort_values(['B', 'j0']).reset_index(drop=True)
    fr = pd.read_pickle(OUT + 'frames_lens.pkl')
    perched = ep.cls.isin(['NT', 'JAY']) | ((ep.cls == 'TO') & (ep.phase == 'pre'))
    S0 = ep[perched & (ep.kind == 'exc1') & (ep.peak.abs() >= 3)]
    pools = [
        ('S1', ep[perched & (ep.kind == 'exc1') & (ep.peak.abs() < 3)], 20),
        ('S2', ep[perched & (ep.kind == 'exc05') & (ep.peak.abs() < 1)], 12),
        ('S3', ep[(ep.cls == 'TO') & (ep.phase == 'post') & (ep.kind == 'exc1')], 8),
    ]
    rng = np.random.default_rng(24092026)

    def ref_frame(e):
        ph = 'pre' if e.phase == 'post' else e.phase
        g = fr[(fr.B == e.B) & (fr.phase == ph) & fr.fd2.notna()]
        if e.phase == 'post':
            g = g.assign(oo=(g.fd2 - g.ref) / g.dofref)
        else:
            g = g.assign(oo=g.o)
        c = g[g.oo.abs() < 0.25]
        before = c[c.j < e.j0]
        if len(before):
            return before.iloc[-1]
        after = c[c.j > e.j1]
        return after.iloc[0] if len(after) else None

    sel = []
    for _, e in S0.iterrows():
        sel.append(('S0', e))
    for name, pool, k in pools:
        order = rng.permutation(len(pool))
        got = 0
        for i in order:
            if got >= k:
                break
            e = pool.iloc[i]
            if ref_frame(e) is None:
                continue
            sel.append((name, e))
            got += 1
    sel = [sel[i] for i in rng.permutation(len(sel))]  # display order shuffled: E number does not reveal the stratum
    rows, jobs = [], []
    for k, (st, e) in enumerate(sel):
        r = ref_frame(e)
        if r is None:
            continue
        p = fr[(fr.B == e.B) & (fr.j == e.jpk)].iloc[0]
        flip = bool(rng.integers(0, 2))
        A, Bf = (p, r) if flip else (r, p)

        def ctr(q, other):
            if q.kind in ('head', 'body') and np.isfinite(q.box_cx):
                return q.box_cx, q.box_cy, (q.box_cx, q.box_cy, q.box_w, q.box_h)
            if other.kind in ('head', 'body') and np.isfinite(other.box_cx):
                return other.box_cx, other.box_cy, None
            return W / 2, H / 2, None

        ca, cb = ctr(A, Bf), ctr(Bf, A)
        jobs += [(A.dir, A.file, ca[0], ca[1], ca[2]), (Bf.dir, Bf.file, cb[0], cb[1], cb[2])]
        rows.append(
            dict(
                E=f'E{len(rows) + 1}',
                stratum=st,
                B=e.B,
                phase=e.phase,
                cls=e.cls,
                kind=e.kind,
                j0=e.j0,
                jpk=e.jpk,
                peak=e.peak,
                peak_mm=e.peak_mm,
                held=e.held,
                ret=e.ret,
                es_ratio=e.es_ratio,
                ring_ratio=e.ring_ratio,
                bg_rel=e.bg_rel,
                A_file=f'{A.dir}/{A.file}',
                B_file=f'{Bf.dir}/{Bf.file}',
                peak_is='A' if flip else 'B',
                ref_j=int(r.j),
                dof_mm=e.dof_mm,
                species=fr[fr.B == e.B].species.iloc[0],
                clutter=e.clutter,
                scene=e.scene,
                set=e.set,
                area=e.area,
            )
        )
    with ProcessPoolExecutor(nj) as ex:
        ims = list(ex.map(crops, jobs))
    key = pd.DataFrame(rows)
    key.to_csv(OUT + 'eyecheck_key.csv', index=False)
    per = 4
    for s0 in range(0, len(rows), per):
        sh = Image.new('RGB', (1606, per * 426), (30, 30, 30))
        dr = ImageDraw.Draw(sh)
        for i in range(s0, min(s0 + per, len(rows))):
            Y = (i - s0) * 426
            (a1, a3), (b1, b3) = ims[2 * i], ims[2 * i + 1]
            for kx, im in enumerate((a1, b1, a3, b3)):
                sh.paste(im, (kx * 402, Y + 22))
            dr.text((4, Y + 2), f'{rows[i]["E"]}   A 1:1 | B 1:1 | A 1/3 | B 1/3', fill=(255, 255, 0), font=FONT)
        sh.save(D + f'sheet_{s0 // per + 1}.jpg', quality=90)
    print(f'{len(rows)} episodes: {key.stratum.value_counts().to_dict()}; sheets {-(-len(rows) // per)}')


if __name__ == '__main__':
    main()
