# SPDX-License-Identifier: GPL-3.0-or-later
"""web/tests/ref_scale.py - the native numbers of the Blur scale for web/tests/scale_check.mjs: af_viewer.BlurScale's
info (the panel's JSON, swatches aside) and record (the ratings columns, SCALE_COLS) of every frame of a native
/api/folder reply (the fixture folder.json of DIR), blind and not, under four settings: no ratings; frames rated Sharp
(with a tagged Sharp, a v1 row and a row of another file of that name); your references per burst; a pattern. Then
generated cases: the optics of 4000 made-up rows (blurscale.optics, BlurScale.pitch, blurscale.snapshot) and the
reference choice of 3000 made-up folders (BlurScale.choose, pin_for and the pins rule of POST /api/scale/ref).

    python web/tests/ref_scale.py DIR FOLDER_JSON OUT.json
    python web/tests/ref_scale.py --gen OUT.json

Nothing of the viewer's state is read or written: load_config answers the scenario's settings, STORE the fixture rows,
RATES is a ratings file in a temporary folder (removed), sig is constant (it only names swatch URLs, not compared) and
subject_ref finds none (no tracker in the browser)."""

import json
import math
import os
import random
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
import af_viewer as av
from field import blurscale

CFG = {}
av.load_config = lambda: CFG
av.sig = lambda p: ''
av.BlurScale.subject_ref = staticmethod(lambda *a: None)


class Store:
    def __init__(self, d, frames):
        self.st = dict(frames=frames, fmap={f['file']: f for f in frames})
        self.folders = {d: self.st}

    def loaded(self, d):
        return self.folders.get(d) or {}


def fl(v):
    """a float for JSON: 'inf', '-inf' or None for NaN"""
    if v is None:
        return None
    v = float(v)
    return 'inf' if v == math.inf else '-inf' if v == -math.inf else None if math.isnan(v) else v


def web_cfg():
    """the scenario's settings in the browser's form (localStorage magpie-web-blurscale)"""
    return dict(
        source=CFG.get('blur_source'),
        pattern=CFG.get('blur_pattern'),
        noise=CFG.get('blur_noise'),
        override=CFG.get('blur_ref'),
    )


def frames_of(d, frames, size=96):
    out = {}
    for f in frames:
        p = os.path.join(d, f['file'])
        e = {}
        for b in (0, 1):
            i = av.SCALE.info(p, bool(b), size)
            for g in i['grades']:
                g.pop('swatch')
            e[f'info{b}'] = i
            e[f'rec{b}'] = {k: str(v) for k, v in av.SCALE.record(p, f, bool(b)).items()}
        out[f['file']] = e
    return out


def rows_of():
    return {p: {k: str(v) for k, v in r.items()} for p, r in av.RATES.cur.items()}


def real(d, fx):
    with open(fx, encoding='utf-8') as f:
        frames = json.load(f)['frames']
    av.STORE = Store(d, frames)
    files = {}
    for f in frames:
        try:
            s = os.stat(os.path.join(d, f['file']))
            files[f['file']] = [s.st_size, s.st_mtime]
        except OSError:
            pass
    usable = [f for f in frames if f.get('af_mode') == 'single' and f.get('af_boxes') and not f.get('error')]
    bursts = {}
    for f in usable:
        bursts.setdefault(f.get('burst'), []).append(f)
    scen = []
    with tempfile.TemporaryDirectory() as tmp:
        av.RATES = av.Ratings(os.path.join(tmp, 'ratings.csv'), use_db=False)
        CFG.clear()
        scen.append(dict(name='none', cfg=web_cfg(), rows=rows_of(), out=frames_of(d, frames)))
        # rated: the second usable frame of every third burst Sharp; one Sharp with a tag; a v1 row; another file's row
        bl = sorted(bursts.items(), key=lambda kv: str(kv[0]))
        for j, (_, fs) in enumerate(bl):
            f = fs[min(1, len(fs) - 1)]
            p = os.path.join(d, f['file'])
            if j % 3 == 0:
                av.RATES.add(p, 'sharp', (), None, 1, f, None)
            elif j % 3 == 1 and j % 2 == 0:
                av.RATES.add(p, 'sharp', ('wrongpart',), None, 1, f, None)
            elif j % 7 == 2:
                s = files.get(f['file'])
                av.RATES.cur[p] = dict(
                    path=p, rating='sharp', scale='', size=str(s[0]) if s else '', mtime=f'{s[1]:.6f}' if s else ''
                )
            elif j % 7 == 5:
                s = files.get(f['file'])
                av.RATES.cur[p] = dict(
                    path=p,
                    rating='sharp',
                    scale='v2',
                    grade='sharp',
                    tags='',
                    size=str(s[0] + 1) if s else '1',
                    mtime='',
                )
        scen.append(dict(name='rated', cfg=web_cfg(), rows=rows_of(), out=frames_of(d, frames)))
        # your references: the last usable frame of every second burst; an unusable frame for one burst; a pin of another folder
        pins = [os.path.join(d, fs[-1]['file']) for j, (_, fs) in enumerate(bl) if j % 2 == 0]
        bad = [f for f in frames if f.get('af_mode') != 'single']
        if bad:
            pins.append(os.path.join(d, bad[0]['file']))
        pins.append(os.path.join(d + '-other', frames[0]['file']))
        CFG['blur_ref'] = {d: pins}
        scen.append(dict(name='pins', cfg=web_cfg(), rows=rows_of(), out=frames_of(d, frames)))
        CFG.update(
            blur_source='pattern', blur_pattern='lines', blur_noise='clean', blur_ref={d: pins[0]} if pins else {}
        )
        scen.append(dict(name='pattern', cfg=web_cfg(), rows=rows_of(), out=frames_of(d, frames, 128)))
        CFG.update(blur_source='auto', blur_pattern='nope')
        scen.append(dict(name='pin-str', cfg=web_cfg(), rows=rows_of(), out=frames_of(d, frames, 64)))
    return dict(d=d, files=files, scenarios=scen)


# ---- generated ----
def gen_row(r, i):
    pick = lambda *xs: xs[r.randrange(len(xs))]
    fl_ = pick(None, 0, '', r.uniform(8, 800), r.uniform(8, 800), 12.25, 35.75, 100.125, 50, '85', r.uniform(14, 70))
    fn = pick(None, 0, r.uniform(1.0, 32), r.uniform(1.0, 11), 5.6, 6.3, 2.8, 4.0, 8.0, 16.0, 4.5)
    f0 = fl_ if isinstance(fl_, float) and fl_ > 0 else 100.0
    fd = lambda: pick(
        None, r.uniform(0.5 * f0, 4.5 * f0), r.uniform(4 * f0, 50 * f0), r.uniform(1e3, 1e6), 1e7, 4 * f0, 3000.0
    )
    sd = pick(None, 0, 43.2666, math.hypot(36, 24), 28.3, 26.8, r.uniform(5, 55), 43.0, 21.6, 17.3)
    wh = pick((6000, 4000), (8192, 5464), (3600, 2400), (5464, 5464), (6000, 3376), (0, 0), (None, None), (4000, 3000))
    return dict(file=f'g{i}.nope', fl=fl_, fnum=fn, fd_img=fd(), fd_mm=fd(), sensor_diag=sd, img_w=wh[0], img_h=wh[1])


def gen_optics(n=4000):
    r = random.Random(7)
    out = []
    for i in range(n):
        fr = gen_row(r, i)
        lim = blurscale.LIMITS_PX
        pitch, psrc = av.SCALE.pitch(f'/nonexistent/{i}.nope', fr)
        op = blurscale.optics(fr, lim, pitch)
        snap = {k: str(v) for k, v in blurscale.snapshot(lim, pitch, psrc, op, 'pattern:star').items()}
        raw = dict(
            pitch=fl(pitch),
            psrc=psrc,
            airy=fl(op['airy_px']),
            eff=[fl(x) for x in op['eff_px']],
            fd_mm=fl(op['fd_mm']),
            miss=[[fl(a), fl(b)] for a, b in op['miss']] if op['miss'] else None,
            reason=op['reason'],
            fd_src=op['fd_src'],
            mag=fl(op['mag']),
            n_eff=fl(op['n_eff']),
            diffraction=op['diffraction'],
        )
        out.append(dict(fr=fr, raw=raw, snap=snap))
    return out


def gen_choose(n=3000):
    r = random.Random(11)
    out = []
    d = '/g/folder'
    for i in range(n):
        k = r.randrange(1, 12)
        frames = []
        for j in range(k):
            frames.append(
                dict(
                    file=f'F{j}.CR3',
                    burst=r.choice([0, 1, 2, None]) if r.random() < 0.9 else r.choice([3, None]),
                    level=r.choice(['sharp', 'sharp', 'likely', 'soft', 'unsure', None]),
                    af_mode=r.choice(['single', 'single', 'single', 'zone', None]),
                    af_boxes=r.choice(['[[1,2,3,4]]', '[[1,2,3,4]]', '', None]),
                    fa_p=r.choice([None, round(r.random(), 3), r.random(), 0.5, 0.5]),
                    fl=r.choice([None, 100, 105, 125, 400, 600, '400', 0]),
                    **({'error': 'x'} if r.random() < 0.05 else {}),
                )
            )
        av.STORE = Store(d, frames)
        sizes = {f['file']: 1000 + j for j, f in enumerate(frames)}
        av.RATES = type('R', (), {})()
        av.RATES.lock = av.threading.Lock()
        av.RATES.rate_same = lambda p, row: row.get('size') == str(sizes.get(os.path.basename(p)))
        av.RATES.cur = {}
        for f in frames:
            if r.random() < 0.3:
                p = os.path.join(r.choice([d, d, d, '/g/other']), f['file'])
                v1 = r.random() < 0.2
                tags = r.choice(['', '', 'wrongpart', 'motion'])
                av.RATES.cur[p] = dict(
                    path=p,
                    rating=r.choice(['sharp', 'sharp', 'soft']) if not tags else tags,
                    scale='' if v1 else 'v2',
                    grade='sharp' if not v1 else '',
                    tags='' if v1 else tags,
                    size=str(sizes[f['file']] + (1 if r.random() < 0.15 else 0)),
                    mtime='100.000000',
                )
        pins = [os.path.join(d, f['file']) for f in frames if r.random() < 0.2] + (
            ['/g/other/F0.CR3'] if r.random() < 0.2 else []
        )
        ov = {d: pins if r.random() < 0.8 else (pins[0] if pins else 7)} if pins or r.random() < 0.3 else {}
        CFG.clear()
        CFG.update(blur_ref=ov, blur_source='pattern' if r.random() < 0.05 else 'auto')
        cfg = av.SCALE.settings()
        name = r.choice(frames)['file'] if r.random() < 0.95 else 'none.CR3'
        blind = r.random() < 0.4
        ref = av.SCALE.choose(d, av.STORE.loaded(d), name, blind, cfg)
        pf = av.SCALE.pin_for(cfg['override'], d, av.STORE.st['fmap'], name)
        # POST /api/scale/ref's rule: p chosen, or back to automatic for cur
        p = os.path.join(d, r.choice(frames)['file']) if r.random() < 0.6 else None
        cur = None if p else os.path.join(d, name)
        old = av.SCALE.pin_for(cfg['override'], d, av.STORE.st['fmap'], os.path.basename(p or cur))
        nov = dict(cfg['override'])
        pl = [x for x in av.SCALE.pins(nov, d) if x != old and x != p] + ([p] if p else [])
        if pl:
            nov[d] = pl
        else:
            nov.pop(d, None)
        out.append(
            dict(
                d=d,
                frames=frames,
                rows=av.RATES.cur,
                sizes=sizes,
                cfg=web_cfg(),
                name=name,
                blind=blind,
                ref=ref,
                pin=pf,
                post=dict(p=p, cur=cur, override=nov),
            )
        )
    return out


def main():
    if sys.argv[1] == '--gen':
        res = dict(optics=gen_optics(), choose=gen_choose())
        out = sys.argv[2]
    else:
        d, fx, out = os.path.abspath(sys.argv[1]), sys.argv[2], sys.argv[3]
        res = real(d, fx)
    with open(out, 'w', encoding='utf-8') as f:
        json.dump(res, f)
    print('written', out)


if __name__ == '__main__':
    main()
