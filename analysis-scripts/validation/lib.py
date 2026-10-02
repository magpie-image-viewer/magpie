import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import csv, json, collections, numpy as np, datetime

R = f'{PATHS.REPO}/cr3/'
FOLDERS = ['batch3', 'batch_tmp_displaytilt', 'batch4', 'batch4_more_tilt', 'batch5', 'batch6', 'batch7']
NUMK = [
    't_ms',
    'scen',
    'rep',
    'occl',
    'mirror',
    'code_fmt',
    'af_overlap',
    'af_overlap2',
    'bird_in',
    'bird',
    'z_head_mm',
    'z_box_mm',
    'z_focus_mm',
    'focus_err_mm',
    'dof_mm',
    'focus_err_dof',
    'af_lag_ms',
    'focus_lag_ms',
    'af_frozen',
    'speed',
    'screen_turn',
    'fd_lo',
    'fd_hi',
    'fnum',
    'af_box_rel',
    'eye_visible',
    'af_eye_dist',
    'bird_px',
    'focus_u',
    'n_af',
    'takeoff',
    'bird2',
    'sharp_screen',
    'eye_x',
    'eye_y',
    'aspect',
    'pos_fitted',
]


def fnum(v):
    try:
        return float(v)
    except:
        return None


def when(s):
    return datetime.datetime.strptime(s[:22], '%Y:%m:%d %H:%M:%S.%f').timestamp()


def load(folders=FOLDERS, ok=True):
    rows = []
    for d in folders:
        for r in csv.DictReader(open(R + d + '/bird_frames.csv')):
            if ok and r['status'] != 'ok':
                continue
            for k in NUMK:
                r[k] = fnum(r.get(k))
            r['folder'] = d
            r['case'] = r['setting'].split(' | ')[0].replace('Case Manual ', '')
            r['ts'] = when(r['time']) if r.get('time') else None
            r['boxes'] = [tuple(map(int, b.split(','))) for b in r['af_boxes'].split(';')] if r['af_boxes'] else []
            r['num'] = int(r['file'][4:8])
            rows.append(r)
    return rows


def takeoffs(rows):
    tk = collections.defaultdict(list)
    for r in rows:
        tk[(r['folder'], int(r['takeoff']))].append(r)
    for v in tk.values():
        v.sort(key=lambda r: r['t_ms'])
    return tk


def cache(folder):
    c = json.load(open(R + folder + '/bird_cache.json'))
    return {v['file']: v for v in c.values()}


def boot_diff(a, b, n=10000, seed=0):
    a = np.asarray([x for x in a if x == x])
    b = np.asarray([x for x in b if x == x])
    rng = np.random.default_rng(seed)
    m = rng.choice(b, (n, len(b))).mean(1) - rng.choice(a, (n, len(a))).mean(1)
    return b.mean() - a.mean(), np.percentile(m, 2.5), np.percentile(m, 97.5)


def boot_mean(a, n=10000, seed=0):
    a = np.asarray([x for x in a if x == x])
    rng = np.random.default_rng(seed)
    m = rng.choice(a, (n, len(a))).mean(1)
    return a.mean(), np.percentile(m, 2.5), np.percentile(m, 97.5)


def perm_diff(a, b, n=20000, seed=0):
    a = np.asarray([x for x in a if x == x])
    b = np.asarray([x for x in b if x == x])
    rng = np.random.default_rng(seed)
    obs = b.mean() - a.mean()
    z = np.r_[a, b]
    c = 0
    for _ in range(n):
        rng.shuffle(z)
        c += abs(z[len(a) :].mean() - z[: len(a)].mean()) >= abs(obs) - 1e-12
    return obs, (c + 1) / (n + 1)


from math import comb


def fisher(a, n1, b, n2):
    # two-sided Fisher exact on [[a,n1-a],[b,n2-b]]
    K = a + b
    N = n1 + n2
    p = lambda x: comb(n1, x) * comb(n2, K - x) / comb(N, K)
    p0 = p(a)
    lo = max(0, K - n2)
    hi = min(K, n1)
    return sum(p(x) for x in range(lo, hi + 1) if p(x) <= p0 * (1 + 1e-9))
