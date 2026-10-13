# SPDX-License-Identifier: GPL-3.0-or-later
"""Outputs of af_field.py: summary text, timeline plots, contact sheets."""

import os
import numpy as np
import pandas as pd
from PIL import Image, ImageDraw, ImageFont

# status palette (dataviz reference): verdict = a state, each also has its own marker / letter
VCOL = {
    'sharp': '#0ca30c',
    'soft': '#d03b3b',
    'motion': '#fab219',
    'bg': '#ec835a',
    'lost': '#898781',
    'nodata': '#c3c2b7',
}
VMARK = {'sharp': 'o', 'soft': 'X', 'motion': '^', 'bg': 'D', 'lost': 's', 'nodata': '.'}
VLET = {'sharp': 'S', 'soft': 'x', 'motion': 'M', 'bg': 'B', 'lost': 'L', 'nodata': '?'}
INK, INK2, MUTED, GRID, SURF = '#0b0b0b', '#52514e', '#898781', '#e1e0d9', '#fcfcfb'


def _fmt(v, f='{:.0f}'):
    return '-' if v is None or (isinstance(v, float) and not np.isfinite(v)) else f.format(v)


def summary_text(fr, bu):
    L = [
        f'{len(fr)} frames, {len(bu)} bursts, {fr.dir.nunique()} folders',
        'per burst: servo setting | frames, ms | tracked (single box) share, head-box share | sharp-level share of all / of '
        'tracked frames | first drop (2 frames in a row neither sharp nor likely) ms | lost frames (first ms) | frozen (first ms) | jumps | '
        'focus distance start -> end m, slope mm/s, reversals | level counts of tracked frames (sharp, likely, unsure)',
        'shares count the frame level (sharp, likely, unsure, noedge, overnoise, wrongpart). Old verdicts (per-frame column verdict in frames.csv and marks in the plots): sharp = es_rel >= 0.75 x the reference (75th pct of es in the burst, or in the folder frames with the same '
        'optics and picture style: ref=optics/style/folder); motion = edges widened along one direction (bursts only); '
        'bg = the ring kept its sharpness while the box went soft (bursts only); lost = no subject box; nodata = no edges. '
        'Read AF-FIELD-TOOLS.md before trusting a column.',
        '',
    ]
    for servo, g in bu.groupby('servo'):
        L.append(
            f'== {servo}: {len(g)} bursts, {int(g.n.sum())} frames; median sharp-level share {g.sharp.median():.0%}, '
            f'tracked {g.single.median():.0%}, head box {g.head_share.median():.0%}; bursts with a freeze {int((g.frozen > 0).sum())}, '
            f'with lost frames {int((g.lost > 0).sum())}, with focus reversals {int((g.fd_rev > 0).sum())}'
        )
        for _, b in g.iterrows():
            L.append(
                f"  #{b.burst:<4} {b.dir}/{b.first_file}..{b.last_file}  {b.n:3d} fr {b.dur_ms:5.0f} ms  "
                f"trk {b.single:4.0%} head {_fmt(b.head_share, '{:4.0%}')}  sharp {b.sharp:4.0%}/{_fmt(b.sharp_of_tracked, '{:4.0%}')}  "
                f"drop {_fmt(b.first_drop_ms):>5}  lost {b.lost:2d} ({_fmt(b.first_lost_ms)})  frz {b.frozen:2d} ({_fmt(b.first_frozen_ms)})  "
                f"jmp {b.jumps:2d}  fd {_fmt(b.fd_start_m, '{:.2f}')}->{_fmt(b.fd_end_m, '{:.2f}')} m "
                f"{_fmt(b.fd_slope_mm_s, '{:+.0f}')} mm/s rev {b.fd_rev}  l/u {b.level_likely}/{b.level_unsure}  "
                f"f/{_fmt(b.fnum, '{:.1f}')} {_fmt(b.fl)}mm 1/{_fmt(1 / b.exp_s if b.exp_s else np.nan)}"
                + (' REF-LOW' if b.get('ref_low') else '')
                + (f' ref={b.ref_scope}' if b.ref_scope != 'burst' else '')
            )
        L.append('')
    return '\n'.join(L)


def _mpl():
    import matplotlib

    matplotlib.use('Agg')
    import matplotlib.pyplot as plt

    plt.rcParams.update(
        {
            'font.family': 'sans-serif',
            'font.size': 8,
            'axes.edgecolor': '#c3c2b7',
            'axes.labelcolor': INK2,
            'xtick.color': MUTED,
            'ytick.color': MUTED,
            'axes.facecolor': SURF,
            'figure.facecolor': SURF,
            'axes.grid': True,
            'grid.color': GRID,
            'grid.linewidth': 0.6,
            'axes.spines.top': False,
            'axes.spines.right': False,
            'legend.frameon': False,
        }
    )
    return plt


def overview_plot(fr, path, max_rows=150):
    """one row per burst, one mark per frame at its time in the burst, by verdict;
    black ring = frozen box, hollow = body box (filled = head box)"""
    plt = _mpl()
    bids = list(fr.burst.unique())[:max_rows]
    fig, ax = plt.subplots(figsize=(11, 1.4 + 0.22 * len(bids)))
    for row, bid in enumerate(bids):
        g = fr[fr.burst == bid]
        for v, gv in g.groupby('verdict'):
            head = gv.box_kind == 'head'
            for hk, sub in ((True, gv[head]), (False, gv[~head])):
                if not len(sub):
                    continue
                ax.scatter(
                    sub.t_ms,
                    np.full(len(sub), row),
                    s=26,
                    marker=VMARK[v],
                    facecolors=VCOL[v] if (hk or v in ('lost', 'nodata')) else 'none',
                    edgecolors=VCOL[v],
                    linewidths=1.2,
                    zorder=3,
                )
        fz = g[g.frozen == 1]
        ax.scatter(
            fz.t_ms,
            np.full(len(fz), row),
            s=70,
            marker='o',
            facecolors='none',
            edgecolors=INK,
            linewidths=0.8,
            zorder=4,
        )
    labels = [f"#{b} {fr[fr.burst == b].servo.iloc[0]}  {fr[fr.burst == b].file.iloc[0]}" for b in bids]
    ax.set_yticks(range(len(bids)), labels, fontsize=6.5)
    ax.invert_yaxis()
    ax.set_xlabel('ms since the first frame of the burst')
    handles = [plt.Line2D([], [], marker=VMARK[v], color=VCOL[v], ls='', ms=6, label=v) for v in VCOL if v != 'nodata']
    handles += [
        plt.Line2D([], [], marker='o', mfc='none', mec=INK, ls='', ms=8, label='frozen box'),
        plt.Line2D([], [], marker='o', mfc='none', mec=VCOL['sharp'], ls='', ms=6, label='hollow = body box'),
    ]
    ax.legend(handles=handles, ncol=7, loc='lower left', bbox_to_anchor=(0, 1.0), fontsize=7)
    ax.set_title('AF verdict per frame (filled = head/eye box)', loc='left', fontsize=9, color=INK, pad=22)
    fig.tight_layout()
    fig.savefig(path, dpi=110)
    plt.close(fig)


def burst_plot(g, path):
    """small multiples for one burst, shared time axis: focus score, box
    size/position change, lens focus distance (each on its own axis)"""
    plt = _mpl()
    fig, axs = plt.subplots(3, 1, figsize=(8, 5.6), sharex=True, gridspec_kw=dict(height_ratios=[1.3, 0.8, 1]))
    t = g.t_ms
    ax = axs[0]
    ax.plot(t, g.es_rel, color=MUTED, lw=1, zorder=2)
    for v, gv in g.groupby('verdict'):
        ax.scatter(
            gv.t_ms,
            gv.es_rel.fillna(0),
            s=30,
            marker=VMARK[v],
            color=VCOL[v],
            label=v,
            zorder=3,
            edgecolors=SURF,
            linewidths=0.8,
        )
    import field.burst as B

    ax.axhline(B.SHARP, color=INK2, lw=0.8, ls='--')
    ax.text(t.min(), B.SHARP + 0.03, 'sharp threshold', va='bottom', fontsize=7, color=INK2)
    ax.set_ylabel('focus score\n(es / burst ref)')
    ax.set_ylim(0, max(1.4, float(np.nanmax(g.es_rel)) + 0.1) if np.isfinite(g.es_rel).any() else 1.4)
    ax.legend(ncol=6, fontsize=7, loc='lower left', bbox_to_anchor=(0, 1.0))
    ax = axs[1]
    ax.plot(t, g.bg_ratio, color='#2a78d6', lw=1.5, marker='.', ms=6)
    ax.axhline(1, color=INK2, lw=0.8, ls='--')
    fz = g[g.frozen == 1]
    ax.scatter(
        fz.t_ms, fz.bg_ratio.fillna(1), s=60, facecolors='none', edgecolors=INK, lw=0.9, label='frozen box', zorder=4
    )
    jp = g[g.jump == 1]
    ax.scatter(jp.t_ms, jp.bg_ratio.fillna(1), s=40, marker='|', color=INK, label='box jump', zorder=4)
    ax.set_ylabel('ring / box\nsharpness')
    if len(fz) or len(jp):
        ax.legend(fontsize=7, loc='upper left')
    ax = axs[2]
    fd = g.fd_img / 1000
    ax.plot(t, fd, color='#2a78d6', lw=1.5, marker='.', ms=6)
    if np.isfinite(g.dof_mm).any():
        ax.fill_between(
            t, fd - g.dof_mm / 2000, fd + g.dof_mm / 2000, color='#86b6ef', alpha=0.35, lw=0, label='depth of field'
        )
    rv = g[g.fd_rev == 1]
    ax.scatter(rv.t_ms, rv.fd_img / 1000, s=50, marker='v', color=INK, label='direction reversal', zorder=4)
    ax.set_ylabel(f'lens focus\ndistance (m)\n(tag lag {g.fd_lag.iloc[0]:g} stills)')
    ax.legend(fontsize=7, loc='best')
    ax.set_xlabel('ms since the first frame of the burst')
    r0 = g.iloc[0]
    fig.suptitle(
        f"burst #{r0.burst}  {r0.dir}/{r0.file}..{g.file.iloc[-1]}  {r0.servo}  {r0.LensModel} {r0.fl} mm f/{r0.fnum}",
        x=0.01,
        ha='left',
        fontsize=9,
        color=INK,
    )
    fig.tight_layout()
    fig.savefig(path, dpi=100)
    plt.close(fig)


def contact_sheet(g, tile_dir, path, cols=8, tile=220):
    """per frame, top to bottom: whole frame with the AF box(es); grey crop of the
    box (+25 %) fitted to the tile; 1:1 pixels at the box centre. Border colour
    and letter = verdict; es = es_rel, ring = bg_ratio"""
    try:
        font = ImageFont.load_default(13)
    except TypeError:
        font = ImageFont.load_default()
    n = len(g)
    rows = -(-n // cols)
    th = tile * 3 + 36
    sheet = Image.new('RGB', (cols * (tile + 6), rows * (th + 6)), (26, 26, 25))
    for k, (_, r) in enumerate(g.iterrows()):
        x, y = (k % cols) * (tile + 6) + 3, (k // cols) * (th + 6) + 3
        col = VCOL.get(r.verdict, '#c3c2b7')
        d = ImageDraw.Draw(sheet)
        d.rectangle([x - 3, y - 3, x + tile + 2, y + th + 2], fill=col)
        d.rectangle([x, y, x + tile - 1, y + th - 1], fill=(26, 26, 25))
        stem = r.get('tile')
        for j, suf in enumerate(('_ctx.jpg', '_crop.jpg', '_px.jpg')):
            p = os.path.join(tile_dir, f'{stem}{suf}') if isinstance(stem, str) else None
            if p and os.path.exists(p):
                im = Image.open(p)
                sheet.paste(im, (x + (tile - im.size[0]) // 2, y + j * tile + (tile - im.size[1]) // 2))
        es = '-' if not np.isfinite(r.es_rel) else f'{r.es_rel:.2f}'
        extra = (' FRZ' if r.frozen else '') + (' JMP' if r.jump else '') + (' REV' if r.fd_rev else '')
        d.text(
            (x + 3, y + 3 * tile + 2),
            f"{VLET.get(r.verdict, '?')} {r.file[:-4]} {r.t_ms:.0f}ms {r.box_kind}",
            fill=(255, 255, 255),
            font=font,
        )
        d.text(
            (x + 3, y + 3 * tile + 18),
            f"es {es} ring {_fmt(r.bg_ratio, '{:.2f}')}{extra}",
            fill=(220, 220, 210),
            font=font,
        )
    sheet.save(path, quality=85)


def folder_sheets(fr, tile_dir, out_dir, per_page=64, cols=8):
    """all frames of each folder in time order, 64 per page (for sets of selected frames)"""
    paths = []
    for d, g in fr.groupby('dir', sort=False):
        g = g.sort_values('ts')
        for p in range(0, len(g), per_page):
            path = os.path.join(out_dir, f'folder_{d}_{p // per_page + 1:02d}.jpg')
            contact_sheet(g.iloc[p : p + per_page], tile_dir, path, cols=cols)
            paths.append(path)
    return paths
