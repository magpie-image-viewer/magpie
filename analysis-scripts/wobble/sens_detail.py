"""Which batch14 stall takeoffs change under X1 / X2, and why; plus post-hoc X2b (drop only episode stills that are
demonstrable strip artefacts: EXIF FLAT although the strip predicts a bin reversal).
python3 sens_detail.py > sens_detail.txt"""

from sens import *

ART = {(r.batch, f) for r in E[(E.exif == 'FLAT') & E.pred_rev].itertuples() for f in r.files.split(';')}


def stall_detail(s):
    fly, t = met.prep(s, 'drop')
    if len(fly) < 8:
        return None, None
    zh = met.A(fly, 'z_head_mm')
    zf = met.A(fly, 'z_focus_mm')
    ov = np.nan_to_num(met.A(fly, 'af_overlap'))
    fz = np.array([r['af_frozen'] == '1' for r in fly])
    fs = np.array([r['focus_state'] for r in fly])
    ok = np.isfinite(zh)
    zhi = np.interp(t, t[ok], zh[ok])
    v = met.vel(t, zhi)
    e = np.sign(v) * (zf - zhi)
    c = (ov >= 0.25) & ~fz & (fs == 'ok') & (e <= -40) & (np.abs(v) > 50)
    bi = longest(c)
    return len(bi) >= 5, [fly[i]['file'] for i in bi]


def run(v, extra=None):
    rows = rows_csv('batch14', 'bird_frames.csv')
    for r in rows:
        if r['takeoff'] == '47':
            r['takeoff'] = '45'
    rows = [r for r in rows if r['takeoff'] != '11']
    rows = variant(rows, 'batch14', v)
    if extra:
        rows = [r for r in rows if ('batch14', r['file']) not in extra]
    out = {}
    for k, s in met.takeoffs(rows).items():
        st, files = stall_detail(s)
        if st is not None:
            out[k[1]] = (st, files, int(s[0]['AFAccelDecelTracking']))
    return out


base = run('V0')
x1 = run('X1')
x2 = run('X2')
x2b = run('X1', ART)
for nm, d in (('X1', x1), ('X2', x2), ('X2b', x2b)):
    lost = [k for k in base if base[k][0] and not (k in d and d[k][0])]
    gained = [k for k in d if d[k][0] and not base.get(k, (False,))[0]]
    ka = sum(d[k][0] for k in d if d[k][2] == -2)
    na = sum(1 for k in d if d[k][2] == -2)
    kb = sum(d[k][0] for k in d if d[k][2] == 2)
    nb = sum(1 for k in d if d[k][2] == 2)
    print(
        f'{nm}: -2 {ka}/{na}, +2 {kb}/{nb}, Fisher p {fisher_p(ka, na - ka, kb, nb - kb):.3f}; lost stalls {lost}, gained {gained}'
    )
    for k in lost:
        run_files = base[k][1]
        why = []
        for f in run_files:
            tags = []
            if ('batch14', f) in UNC:
                tags.append('unconfirmed-episode')
            if ('batch14', f) in ART:
                tags.append('artefact')
            if ('batch14', f) in O1:
                tags.append('O1')
            if tags:
                why.append(f'{f}:{"+".join(tags)}')
        print(
            f'   takeoff {k} (A/D {base[k][2]:+d}) base run {run_files[0]}..{run_files[-1]} ({len(run_files)} stills); removed from run: {why if why else "whole takeoff (X1)"}'
        )
E2 = E[E.tk.isin([f'batch14:{k}' for k in base if base[k][0]])]
print('\nepisodes inside base stall takeoffs:')
print(
    E2[['tk', 'kind', 'file0', 'file1', 'nsteps', 'amp', 'exif', 'pred_rev', 'box_switch', 'after_rev']].to_string(
        index=False
    )
)
