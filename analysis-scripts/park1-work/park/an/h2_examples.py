"""Example timelines + contact strips of lens back-and-forth with the AF box on the head (H2).
For each burst B: top = lens focus distance fd2 (tag 0x4058 at integer lag 2) with a +/- DOF/2 band, marker =
box kind (filled square = head/eye box, hollow = body, x = no subject box), P-state frames shaded, reversals (0.5 DOF
rule, h2_metrics) marked; middle = es_rel (af_field focus score in the box, relative to the burst's 75th pct).
Strip = af_field tiles per frame: context (AF box drawn) over 1:1 pixels from the box (field/park1/tiles).
Output an/examples/ex_B<B>.png and ex_B<B>_strip.jpg. Usage: python3 h2_examples.py 126 0 204 17"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys, numpy as np, pandas as pd
import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt
from PIL import Image, ImageDraw, ImageFont
from load import load, P
import os

T = f'{PATHS.REPO}/field/park1/tiles/'
os.makedirs(P + 'an/examples', exist_ok=True)
fr = pd.read_pickle(P + 'an/h2_frames.pkl')
rv = pd.read_csv(P + 'an/h2_reversals.csv')
full = load()
font = ImageFont.load_default()
for B in map(int, sys.argv[1:]):
    g = fr[fr.B == B].sort_values('j')
    x = g.j.values
    s = g.set.iloc[0]
    fig, ax = plt.subplots(2, 1, figsize=(10, 6), sharex=True, gridspec_kw=dict(height_ratios=[2, 1]))
    fd, dof = g.fd2.values / 1000, g.dof2.values / 1000
    ax[0].fill_between(x, fd - dof / 2, fd + dof / 2, color='#9ecae1', alpha=0.5, lw=0, label='+/- DOF/2 (c = 0.03 mm)')
    ax[0].plot(x, fd, '-', color='#3182bd', lw=1)
    for kind, mk, fc in (('head', 's', '#3182bd'), ('body', 's', 'none'), ('lost', 'x', '#3182bd')):
        m = (g.box_kind == kind).values
        ax[0].plot(
            x[m],
            fd[m],
            mk,
            mfc=fc,
            mec='#3182bd',
            ms=6,
            ls='none',
            label=f'{kind} box' if kind != 'lost' else 'no subject box',
        )
    pm = (g.elig & g.stepP & g.step_ok).values
    for k in np.where(pm)[0]:
        ax[0].axvspan(x[k] - 0.5, x[k] + 0.5, color='#fdd0a2', alpha=0.4, lw=0)
    r = rv[(rv.B == B) & (rv.REV == 0.5)]
    for _, q in r.iterrows():
        k = int(q.j)
        ax[0].plot(k, g[g.j == k].fd2.iloc[0] / 1000, 'v', color='#d62728', ms=10)
    ax[0].set_ylabel('lens focus distance (m), tag at lag 2')
    ax[0].legend(fontsize=7, loc='best')
    ax[0].set_title(
        f'B{B}  {g.dir.iloc[0]}/{g.file.iloc[0]}..{g.file.iloc[-1]}  {s}   (orange = P frames: head box still; '
        f'red v = reversal >= 0.5 DOF)',
        fontsize=8,
    )
    ax[1].plot(x, g.es_rel.values, 'o-', color='#31a354', ms=4)
    ax[1].axhline(0.75, color='grey', ls='--', lw=0.8)
    ax[1].set_ylabel('es_rel (box)')
    ax[1].set_xlabel('frame in burst')
    fig.tight_layout()
    fig.savefig(P + f'an/examples/ex_B{B}.png', dpi=110)
    plt.close(fig)
    # strip
    h = full[full.B == B].sort_values('j')
    n = len(h)
    cols = min(n, 11)
    rows = (n + cols - 1) // cols
    TW = 140
    im = Image.new('RGB', (cols * TW, rows * (TW * 2 // 3 + TW + 24)), (25, 25, 25))
    d = ImageDraw.Draw(im)
    for i, (_, q) in enumerate(h.iterrows()):
        X, Y = (i % cols) * TW, (i // cols) * (TW * 2 // 3 + TW + 24)
        try:
            c = Image.open(T + q.tile + '_ctx.jpg')
            c.thumbnail((TW, TW))
            im.paste(c, (X, Y))
            p = Image.open(T + q.tile + '_px.jpg').resize((TW, TW))
            im.paste(p, (X, Y + TW * 2 // 3))
        except (OSError, TypeError):
            pass
        fdv = g[g.j == q.j].fd2
        d.text(
            (X + 2, Y + TW * 2 // 3 + TW),
            f'{q.j} {q.file[4:8]} {fdv.iloc[0] / 1000 if len(fdv) and np.isfinite(fdv.iloc[0]) else float("nan"):.2f}m',
            fill=(255, 255, 255),
            font=font,
        )
        d.text((X + 2, Y + TW * 2 // 3 + TW + 11), f'es {q.es_rel:.2f} {q.box_kind}', fill=(200, 200, 200), font=font)
    im.save(P + f'an/examples/ex_B{B}_strip.jpg', quality=88)
    print(B, s, n, 'frames')
