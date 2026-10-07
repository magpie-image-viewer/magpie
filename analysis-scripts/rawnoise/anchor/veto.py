# THROWAWAY: item 3 kill criterion. On the rows of a viewer frames.csv that have subject boundary points, run
# cppmodel.classify_row twice: with p_sharp as before fa4e (ISO term) and as now (fa_sn term), and count the veto decisions
# (wrongpart) and levels that change. Rows: af_mode single, box_backend cpp, fa_s_bbn >= OB_MIN_N, box not off the subject.
# Usage: veto.py <frames.csv> ...   (read only)
import csv, math, os, sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..'))
from field import cppmodel, focus_abs as fa

NEW = fa.p_sharp
CUR = {}


def old_p(t75, hf, sn):
    iso = CUR['iso']
    if not (np.isfinite(t75) and np.isfinite(hf) and iso and iso > 0):
        return float('nan')
    return float(1 / (1 + np.exp(-(-6.2068 + 19.9578 * t75 + 0.6478 * hf + 0.2835 * np.log2(iso / 1600)))))


def num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return math.nan


tot = dict(rows=0, subj=0, veto_old=0, veto_new=0, veto_flip=0, level_flip=0, nofasn=0, pass_subj=0)
for path in sys.argv[1:]:
    c = dict.fromkeys(tot, 0)
    for r in csv.DictReader(open(path)):
        c['rows'] += 1
        if r.get('af_mode') != 'single' or r.get('box_backend') != 'cpp':
            continue
        if not num(r.get('fa_s_bbn')) >= fa.OB_MIN_N:
            continue
        b = cppmodel.box_level(r)[1]
        if fa.box_off_subject(b, num(r.get('fa_s_cov'))):
            continue
        c['subj'] += 1
        CUR['iso'] = num(r.get('iso'))
        fa.p_sharp = old_p
        po, lo = cppmodel.classify_row(r)
        fa.p_sharp = NEW
        pn, ln = cppmodel.classify_row(r)
        if not math.isfinite(num(r.get('fa_sn'))):
            c['nofasn'] += 1
        c['pass_subj'] += b in cppmodel.PASS
        c['veto_old'] += lo == 'wrongpart'
        c['veto_new'] += ln == 'wrongpart'
        c['veto_flip'] += (lo == 'wrongpart') != (ln == 'wrongpart')
        c['level_flip'] += lo != ln
    print(os.path.basename(os.path.dirname(path)), c)
    for k in tot:
        tot[k] += c[k]
print('total', tot)
print(
    'veto flips / rows with subject features: %d / %d = %.2f %%'
    % (tot['veto_flip'], tot['subj'], 100 * tot['veto_flip'] / max(1, tot['subj']))
)
print('veto flips / rows with a passing box level and subject features: %d / %d' % (tot['veto_flip'], tot['pass_subj']))
