# THROWAWAY spike code (diffraction T0, 2026-10-07). Not runtime. numpy only.
"""T0 of the diffraction plan: the EXIF columns of every study frame and the diffraction terms derived from them.

Reads the metadata head of each CR3 read only (field/cr3.read_head, field/fastmeta.meta(extra=True), the crxfast reader)
and writes $DIFFR_OUT/meta_diffr.csv with: fnum (EXIF FNumber, already includes an extender), fl, lens, extender, style
(PictureStyle), sharpness, nr (HighISONoiseReduction), fd_mm, m (thin-lens magnification, 0 when unknown), m_flag (0 known,
1 unknown so m = 0, 2 known but m > 0.25), pitch_um (25400 / FocalPlaneXResolution for unit 2), n_eff = N (1 + m),
s_airy_px (Gaussian-equivalent Airy sigma, sensor px), delta_r2 (exact polychromatic shift of the RAW Detail band ratio),
diff_G (log10 of the fine-band mean MTF^2, the plan's covariate). Prints the checks: every f/10 row carries the
extender, rows per N, m flags. Usage: t0_meta.py"""

import csv
import os

import numpy as np

import dlib as DL
import v3lib as L
from field import cr3, fastmeta, meta, optics

say = DL.say


def main():
    D = L.load854()
    rows = []
    for p in D['path']:
        e = fastmeta.meta(cr3.read_head(p), extra=True)
        fd, _src = meta.focus_mm(e)
        fl = L.fnum(e.get('FocalLength'))
        mg = optics.magnification(dict(fl=fl, fd_mm=fd))
        m = mg['m']
        unit = optics.UNIT_MM.get(int(L.fnum(e.get('FocalPlaneResolutionUnit')) or 2), 25.4)
        rx = L.fnum(e.get('FocalPlaneXResolution'))
        pitch = 1000.0 * unit / rx if rx > 0 else float('nan')
        fn = L.fnum(e.get('FNumber'))
        flag = 1 if m is None else (2 if m > 0.25 else 0)
        m = 0.0 if m is None else m
        rows.append(
            dict(
                path=p,
                fnum=fn,
                fl=fl,
                lens=e.get('LensModel', ''),
                extender=e.get('Extender', ''),
                style=e.get('PictureStyle', ''),
                sharpness=e.get('Sharpness', ''),
                nr=e.get('HighISONoiseReduction', ''),
                fd_mm=fd,
                m=m,
                m_flag=flag,
                pitch_um=pitch,
                n_eff=fn * (1.0 + m),
            )
        )
    ne = np.array([r['n_eff'] for r in rows])
    pt = np.array([r['pitch_um'] for r in rows])
    dr, dg, sa = DL.delta_r2_of(ne, pt), DL.diff_g_of(ne, pt), DL.s_airy_of(ne, pt)
    for r, a, b, c in zip(rows, dr, dg, sa):
        r['delta_r2'], r['diff_G'], r['s_airy_px'] = a, b, c
    os.makedirs(DL.OUT, exist_ok=True)
    keys = list(rows[0])
    with open(DL.META, 'w', newline='') as f:
        w = csv.DictWriter(f, keys)
        w.writeheader()
        w.writerows(rows)
    say('# T0: EXIF columns and diffraction terms')
    say()
    say(f'{len(rows)} study frames (rows kept by v3lib.load854); table: meta_diffr.csv')
    fn = np.array([r['fnum'] for r in rows])
    say()
    say('- rows per EXIF FNumber: ' + ', '.join(f'f/{u:g}: {int((fn == u).sum())}' for u in np.unique(fn)))
    say(f'- pitch_um: min {pt.min():.3f}, median {np.median(pt):.3f}, max {pt.max():.3f}')
    fl = np.array([r['fl'] for r in rows])
    ext = np.array([r['extender'] for r in rows])
    lens = np.array([r['lens'] for r in rows])
    say(
        '- Extender tag values: '
        + ', '.join(f'{u!r}: {int((ext == u).sum())}' for u in [str(v) for v in np.unique(ext)])
    )
    for u in np.unique(fn):
        m = fn == u
        say(
            f'- f/{u:g} ({int(m.sum())} rows): Extender values '
            + ', '.join(f'{v!r} {int((ext[m] == v).sum())}' for v in [str(v) for v in np.unique(ext[m])])
            + '; lens '
            + ', '.join(f'{v!r} {int((lens[m] == v).sum())}' for v in [str(v) for v in np.unique(lens[m])])
            + f'; FocalLength {np.unique(fl[m]).tolist()[:8]}'
        )
    m10 = fn >= 10 - 1e-6
    carry = np.array([r['extender'] not in ('', 'None') for r in rows])
    say(
        f'- CHECK every f/10 row carries the extender (Extender tag not None): {int((carry & m10).sum())} of {int(m10.sum())}'
        + ('  PASS' if (carry & m10).sum() == m10.sum() else '  FAIL')
    )
    say(f'- Extender tag set on rows below f/10: {int((carry & ~m10).sum())}')
    mf = np.array([r['m_flag'] for r in rows])
    mm = np.array([r['m'] for r in rows])
    say(
        f'- magnification m: known {int((mf == 0).sum())}, unknown (m = 0, flag 1) {int((mf == 1).sum())}, m > 0.25 (flag 2) {int((mf == 2).sum())}'
    )
    say(
        f'  m of known rows: median {np.median(mm[mf == 0]):.4f}, p95 {np.percentile(mm[mf == 0], 95):.4f}, max {mm[mf == 0].max():.4f}'
    )
    say(f'- n_eff / N: median {np.median(ne / fn):.4f}, max {np.max(ne / fn):.4f}')
    say()
    say('| FNumber | rows | n_eff median | s_airy px | delta_r2 | diff_G |')
    say('|---|---|---|---|---|---|')
    for u in np.unique(fn):
        m = fn == u
        say(
            f'| {u:g} | {int(m.sum())} | {np.median(ne[m]):.3f} | {np.median(sa[m]):.3f} | {np.median(dr[m]):+.4f} | {np.median(dg[m]):+.4f} |'
        )
    DL.save('t0_meta.md')


if __name__ == '__main__':
    main()
