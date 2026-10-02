"""Example figures (PNG) for AF-WOBBLE-OUTLIERS.md. Reads JPEGs from the SSD (read-only).
python3 examples.py OUTDIR"""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import sys, io, json

sys.path.insert(0, PATHS.REPO)
from core import af_bird
from lib import *
from PIL import Image, ImageDraw
import matplotlib

matplotlib.use('Agg')
import matplotlib.pyplot as plt

OUT = sys.argv[1] if len(sys.argv) > 1 else W
C1, C2, C3, C4 = '#2a78d6', '#eb6834', '#1baf7a', '#4a3aa7'
TXT, TXT2, SURF = '#0b0b0b', '#52514e', '#fcfcfb'
plt.rcParams.update(
    {
        'figure.facecolor': SURF,
        'axes.facecolor': SURF,
        'axes.edgecolor': '#b8b7b0',
        'axes.labelcolor': TXT2,
        'xtick.color': TXT2,
        'ytick.color': TXT2,
        'text.color': TXT,
        'axes.grid': True,
        'grid.color': '#e6e5e0',
        'grid.linewidth': 0.6,
        'font.size': 9,
        'axes.spines.top': False,
        'axes.spines.right': False,
    }
)
LAG = dict(batch7=-1, batch10=-2, batch11=-2, batch12=-2, batch13=-2, batch14=-2, batch15=0)
S = pd.read_pickle(f'{W}/stills.pkl').merge(pd.read_pickle(f'{W}/refocus.pkl'), on=['batch', 'file'], how='left')
CACHE = {}


def cache(b):
    if b not in CACHE:
        CACHE[b] = {v['file']: v for v in json.load(open(f'{R}cr3/{b}/{FN[b]}_cache.json')).values()}
    return CACHE[b]


def img(b, f):
    p = SSD + b + '/' + f
    jpg = af_bird.read_cr3(p)[1] if f.upper().endswith('.CR3') else open(p, 'rb').read()
    return Image.open(io.BytesIO(jpg)).convert('RGB')


def seq(b, f0, nb, na):
    h = (
        S[(S.batch == b) & (S.tk == S[(S.batch == b) & (S.file == f0)].tk.iloc[0])]
        .sort_values(['ts', 'file'])
        .reset_index(drop=True)
    )
    h['exif_al'] = h.fd_mid.shift(LAG[b])
    i = h.index[h.file == f0][0]
    return h, h.iloc[max(0, i - nb) : i + na]


def exif_to_strip(b, fd):
    g = S[(S.batch == b) & (S.focus_state == 'ok')]
    c = np.polyfit(g.z_focus_mm, g.fd_mid, 1)
    return (fd - c[1]) / c[0]


def strip_crop(b, f, ua, ub, width=1500, height=34):
    """rectified focus strip between screen u = ua .. ub (perspective warp through the homography)"""
    v = cache(b)[f]
    Hm = np.array(v['_H'])
    im = img(b, f)
    A = Hm @ np.array([[(ub - ua) / width, 0, ua], [0, 0.024 / height, 0.013], [0, 0, 1.0]])
    A = A / A[2, 2]
    c = im.transform((width, height), Image.PERSPECTIVE, tuple(A.ravel()[:8]), Image.BICUBIC)
    return c


def fig_zigzag(b, f0, nb, na, name, title):
    h, w = seq(b, f0, nb, na)
    fig = plt.figure(figsize=(9.5, 6.6))
    ax = fig.add_axes([0.09, 0.6, 0.6, 0.32])
    t = w.t_ms.values
    ax.plot(t, w.z_head_mm, color=C1, lw=2, marker='o', ms=4, label='bird head (screen truth)')
    ax.plot(t, w.z_box_mm, color=C3, lw=2, marker='s', ms=4, label='AF box')
    ax.plot(t, w.z_focus_mm, color=C2, lw=2, marker='o', ms=5, label='lens, from focus strip')
    ax.step(
        t,
        exif_to_strip(b, w.exif_al),
        where='mid',
        color=C4,
        lw=2,
        label='lens, EXIF distance bin\n(2-still lag removed, strip scale)',
    )
    ax.set_xlabel('ms since takeoff')
    ax.set_ylabel('distance from camera (mm)')
    ax.legend(loc='upper left', bbox_to_anchor=(1.01, 1.0), frameon=False, fontsize=8)
    ax.set_title(title, fontsize=10, loc='left')
    # strip crops, one row per still
    rows = []
    ua = max(0.05, np.nanmin(w.focus_u) - 0.12)
    ub = min(0.95, np.nanmax(w.focus_u) + 0.12)
    for r in w.itertuples():
        c = strip_crop(b, r.file, ua, ub)
        d = ImageDraw.Draw(c)
        if np.isfinite(r.focus_u):
            xx = (r.focus_u - ua) / (ub - ua) * c.size[0]
            d.polygon([(xx - 8, 0), (xx + 8, 0), (xx, 12)], fill=(235, 104, 52))
        rows.append((r.file, c))
    ax2 = fig.add_axes([0.17, 0.04, 0.8, 0.46])
    H = sum(c.size[1] + 4 for _, c in rows)
    Wd = rows[0][1].size[0]
    canvas = Image.new('RGB', (Wd, H), (252, 252, 251))
    y = 0
    for _, c in rows:
        canvas.paste(c, (0, y))
        y += c.size[1] + 4
    ax2.imshow(canvas)
    ax2.set_xticks([])
    ax2.set_yticks([(rows[0][1].size[1] + 4) * (k + 0.5) for k in range(len(rows))])
    ax2.set_yticklabels([f'{f[:-4]}  t={int(t_)} ms' for (f, _), t_ in zip(rows, t)], fontsize=7)
    ax2.grid(False)
    ax2.set_title(
        f'focus strip, rectified, screen u {ua:.2f}..{ub:.2f} (far side left); sharp dots = focus; orange tick = strip reading',
        fontsize=8,
        loc='left',
        color=TXT2,
    )
    fig.savefig(f'{OUT}/{name}', dpi=110)
    plt.close(fig)


def fig_hop(b, files, name):
    ru = rulers(b)
    G = np.load(f'{W}/flat_gain_batch.npy', allow_pickle=True).item()[b]
    fig, axs = plt.subplots(2, 1, figsize=(8, 6.4), gridspec_kw=dict(height_ratios=[1.3, 1]))
    ax = axs[0]
    for k, f in enumerate(files):
        u, v = ru[f]
        s = np.convolve(v, np.ones(3) / 3, mode='same')
        s[0], s[-1] = s[1], s[-2]
        s = s / np.median(s)
        col = [C1, C2][k % 2]
        ax.plot(u, s + 0.0 * k, color=col, lw=1.6, alpha=0.9)
        kk = int(np.argmax(s))
        ax.plot(u[kk], s[kk], 'o', color=col, ms=8, mec=SURF, mew=2)
    r = S[(S.batch == b) & S.file.isin(files)]
    ax.set_xlim(0.1, 0.45)
    ax.set_xlabel('position along the strip (fraction of screen width; far side = left)')
    ax.set_ylabel('dot sharpness / median')
    ax.set_title(
        f'{b} {files[0][:-4]}..{files[-1][:-4]}: flat-topped peak, argmax (dots) hops between fixed bumps\n'
        f'strip readings {", ".join(str(int(z)) for z in r.z_focus_mm)} mm; EXIF bin constant {r.fd_lo.iloc[0]:.2f}-{r.fd_hi.iloc[0]:.2f} m; head {int(r.z_head_mm.min())}-{int(r.z_head_mm.max())} mm',
        fontsize=8.5,
        loc='left',
    )
    ax = axs[1]
    ok = S[(S.focus_state == 'ok') & S.batch.isin(['batch10', 'batch11', 'batch12', 'batch13', 'batch14'])]
    asp = ok.aspect.median()
    a = 0.05 / asp
    x0, x1 = 1.5 * a, 1 - 1.5 * a
    wbin = (x1 - x0) / 64
    kb = np.round((ok.focus_u - x0) / wbin - 0.5).astype(int)
    hb = np.bincount(kb, minlength=64)
    ok2 = ok.dropna(subset=['u_cen'])
    kc = np.round((ok2.u_cen - x0) / wbin - 0.5).astype(int)
    hc = np.bincount(kc.clip(0, 63), minlength=64)
    ax.bar(np.arange(64) - 0.2, hb, width=0.4, color=C2, label='af_bird argmax reading')
    ax.bar(np.arange(64) + 0.2, hc, width=0.4, color=C1, label='centroid reading (this analysis)')
    ax.set_xlabel('strip bin (0 = far end)')
    ax.set_ylabel('stills (batches 10-14)')
    ax.legend(frameon=False, fontsize=8)
    ax.set_title(
        'readings pile up on the same bins in every session (strip texture, not geometry)', fontsize=8.5, loc='left'
    )
    fig.tight_layout()
    fig.savefig(f'{OUT}/{name}', dpi=110)
    plt.close(fig)


def patch(b, f, u, v=0.30, half=64, zoom=3):
    Hm = np.array(cache(b)[f]['_H'])
    im = img(b, f)
    c = af_bird.apply(Hm, [(u, v)])[0]
    cr = im.crop((int(c[0] - half), int(c[1] - half), int(c[0] + half), int(c[1] + half)))
    return cr.resize((cr.size[0] * zoom, cr.size[1] * zoom), Image.NEAREST)


def fig_moire(items, name):
    fig, axs = plt.subplots(1, len(items), figsize=(3.3 * len(items), 3.9))
    for ax, (b, f, u, lab) in zip(axs, items):
        ax.imshow(patch(b, f, u))
        ax.set_xticks([])
        ax.set_yticks([])
        ax.grid(False)
        ax.set_title(f'({b}, {f[:-4]}) u={u}\n{lab}', fontsize=8, loc='left')
    fig.suptitle(
        'Plain background at v = 0.30, 128 x 128 image px shown at 3x (nearest neighbour): the monitor pixel grid only shows where the screen plane is in focus',
        fontsize=9,
        x=0.01,
        ha='left',
    )
    fig.tight_layout()
    fig.subplots_adjust(top=0.78)
    fig.savefig(f'{OUT}/{name}', dpi=110)
    plt.close(fig)


def fig_perched(b, f, name):
    h, w = seq(b, f, 40, 40)
    p = h[h.phase == 'perch']
    v = cache(b)[f]
    im = img(b, f)
    bx = v['_boxes'][0]
    cx, cy = (bx[0] + bx[2]) / 2, (bx[1] + bx[3]) / 2
    cr = im.crop((int(cx - 128), int(cy - 128), int(cx + 128), int(cy + 128))).resize((512, 512), Image.NEAREST)
    d = ImageDraw.Draw(cr)
    s = 2
    d.rectangle(
        ((bx[0] - cx + 128) * s, (bx[1] - cy + 128) * s, (bx[2] - cx + 128) * s, (bx[3] - cy + 128) * s),
        outline=(235, 104, 52),
        width=3,
    )
    fig = plt.figure(figsize=(9, 4.2))
    ax = fig.add_axes([0.01, 0.05, 0.42, 0.85])
    ax.imshow(cr)
    ax.set_xticks([])
    ax.set_yticks([])
    ax.grid(False)
    ax.set_title(
        f'({b}, {f[:-4]}) perched, AF box (orange), 256 px at 2x\npixel grid sharp on the bird = screen plane in focus',
        fontsize=8,
        loc='left',
    )
    ax = fig.add_axes([0.52, 0.14, 0.45, 0.72])
    ax.plot(p.t_ms, p.z_head_mm, color=C1, lw=2, marker='o', ms=4, label='bird head')
    ax.plot(p.t_ms, p.z_focus_mm, color=C2, lw=2, marker='o', ms=4, label='lens, strip')
    ax.step(p.t_ms, exif_to_strip(b, p.exif_al), where='mid', color=C4, lw=2, label='lens, EXIF bin')
    ax.set_xlabel('ms before takeoff')
    ax.set_ylabel('mm')
    ax.legend(frameon=False, fontsize=8)
    ax.set_title(
        f'{len(p)} perched stills: strip SD {p.z_focus_mm.std():.1f} mm, max step {np.abs(np.diff(p.z_focus_mm)).max():.0f} mm,\nEXIF bin changes {int((p.fd_lo.diff().fillna(0) != 0).sum())}',
        fontsize=8,
        loc='left',
    )
    fig.savefig(f'{OUT}/{name}', dpi=110)
    plt.close(fig)


def fig_flicker(b, f0, n, name):
    h, w = seq(b, f0, 0, n)
    fig, axs = plt.subplots(2, n, figsize=(1.7 * n, 4.6), gridspec_kw=dict(height_ratios=[1.6, 1]))
    for k, r in enumerate(w.itertuples()):
        v = cache(b)[r.file]
        im = img(b, r.file)
        bb = [int(x) for x in r.bird_box.split(',')]
        cx, cy = (bb[0] + bb[2]) / 2, (bb[1] + bb[3]) / 2
        half = 1.1 * max(bb[2] - bb[0], bb[3] - bb[1]) / 2
        cr = im.crop((int(cx - half), int(cy - half), int(cx + half), int(cy + half)))
        sc = 300 / cr.size[0]
        cr = cr.resize((300, 300))
        d = ImageDraw.Draw(cr)
        bx = v['_boxes'][0]
        d.rectangle(
            ((bx[0] - cx + half) * sc, (bx[1] - cy + half) * sc, (bx[2] - cx + half) * sc, (bx[3] - cy + half) * sc),
            outline=(235, 104, 52),
            width=4,
        )
        axs[0, k].imshow(cr)
        axs[0, k].set_xticks([])
        axs[0, k].set_yticks([])
        axs[0, k].grid(False)
        axs[0, k].set_title(f'{r.file[4:-4]}\n{"head" if r.af_box_rel < 0.8 else "body"} box', fontsize=7.5)
    gs = axs[1, 0].get_gridspec()
    for a in axs[1, :]:
        a.remove()
    ax = fig.add_subplot(gs[1, :])
    ax.plot(w.t_ms, w.z_head_mm, color=C1, lw=2, marker='o', ms=4, label='head')
    ax.plot(w.t_ms, w.z_box_mm, color=C3, lw=2, marker='s', ms=4, label='AF box')
    ax.plot(w.t_ms, w.z_focus_mm, color=C2, lw=2, marker='o', ms=4, label='lens (strip)')
    ax.set_xlabel('ms since takeoff')
    ax.set_ylabel('mm')
    ax.legend(frameon=False, fontsize=8, ncol=3, loc='upper left')
    fig.suptitle(
        f'({b}, {f0[:-4]}..): the AF box flips head <-> body every still and its depth jumps 10-20 mm; in this case the lens stays on the head (on average it follows 30-50 % of a jump)',
        fontsize=9,
        x=0.01,
        ha='left',
    )
    fig.tight_layout()
    fig.savefig(f'{OUT}/{name}', dpi=110)
    plt.close(fig)


if __name__ == '__main__':
    fig_zigzag(
        'batch11',
        'R52_9869.CR3',
        3,
        7,
        'ex1_real_zigzag_b11_R52_9869.png',
        '(batch11, R52_9866-9875) A/D +2 zigzag flight: lens zig-zags 879 -> 903 -> 878 -> 985 mm\nwhile the head box sits on the head; the EXIF lens distance makes the same back-and-forth',
    )
    fig_zigzag(
        'batch13',
        'R52_5307.CR3',
        3,
        8,
        'ex2_real_overshoot_b13_R52_5307.png',
        '(batch13, R52_5304-5314) A/D +2 dart: lens runs 45 mm ahead of the head, jumps 61 mm back,\nthen settles; box steady on the head; EXIF confirms the step back and forth',
    )
    fig_hop(
        'batch11',
        ['R52_7181.CR3', 'R52_7182.CR3', 'R52_7183.CR3', 'R52_7184.CR3', 'R52_7185.CR3', 'R52_7186.CR3'],
        'ex3_strip_hopping_b11_R52_7181.png',
    )
    fig_moire(
        [
            ('batch11', 'R52_9182.CR3', 0.6, 'near side in focus, pitch 2.5 px:\ngrid resolved + colour fringes'),
            ('batch11', 'R52_9272.CR3', 0.6, 'same place, 5 DOF/2 out of focus:\nno grid, no moire'),
            ('batch11', 'R52_6823.CR3', 0.1, 'far side in focus, pitch 1.7 px (< 2):\ngrid beyond resolution, faint'),
            ('batch15', 'R52_5455.JPG', 0.5, 'JPEG M in focus, pitch 1.7 px:\ncolour moire bands'),
        ],
        'ex4_moire_in_focus.png',
    )
    fig_perched('batch13', 'R52_5087.CR3', 'ex5_perched_moire_steady_b13_R52_5087.png')
    fig_flicker('batch13', 'R52_7232.CR3', 8, 'ex6_box_flicker_b13_R52_7232.png')
    print('ok')
