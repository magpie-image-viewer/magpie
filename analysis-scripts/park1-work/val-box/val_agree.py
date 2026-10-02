"""Agreement of the validator's blind S1/S3 labels with the analyst's (rule: PLAN.md). Run from val-box/."""

import os as _os, sys as _sys

_sys.path.append(_os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "..", ".."))
import _paths as PATHS  # path roots from MAGPIE_* environment variables
import os, sys
import numpy as np, pandas as pd

EYE = f'{PATHS.RAWS}/park1-work/box/eye/'
for f in ['labels_S3_val.csv', 'labels_S1_val.csv', 'labels_val.sha256']:
    if not os.path.exists(f):
        sys.exit('my labels missing: ' + f)
rng = np.random.default_rng(1)


def kappa(a, b):
    a, b = np.asarray(a), np.asarray(b)
    cats = sorted(set(a) | set(b))
    po = np.mean(a == b)
    pe = sum(np.mean(a == c) * np.mean(b == c) for c in cats)
    return (po - pe) / (1 - pe) if pe < 1 else np.nan


def boot(a, b, n=4000):
    a, b = np.asarray(a), np.asarray(b)
    k = []
    for _ in range(n):
        i = rng.integers(0, len(a), len(a))
        k.append(kappa(a[i], b[i]))
    return np.nanpercentile(k, [2.5, 97.5])


def wilson(k, n, z=1.96):
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * np.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return c - h, c + h


def report(name, mine, theirs, col_m, col_t, alt=None, collapse=None):
    m = mine.merge(theirs, on='pid', suffixes=('_v', '_a'))
    a, b = m[col_m].fillna('NA').values, m[col_t].fillna('NA').values
    n = len(m)
    agree = int((a == b).sum())
    lo, hi = wilson(agree, n)
    print('\n== %s: n %d' % (name, n))
    print(
        'exact agreement %d/%d = %.2f [%.2f, %.2f]; kappa %.2f [%.2f, %.2f]'
        % (agree, n, agree / n, lo, hi, kappa(a, b), *boot(a, b))
    )
    if alt is not None:
        al = m[alt].fillna('').values
        len_ = int(((a == b) | (al == b)).sum())
        print('lenient (analyst = my label or my alt) %d/%d = %.2f' % (len_, n, len_ / n))
    if collapse:
        ca, cb = (
            pd.Series(a).map(lambda x: collapse.get(x, x)).values,
            pd.Series(b).map(lambda x: collapse.get(x, x)).values,
        )
        ag = int((ca == cb).sum())
        print(
            'collapsed %s: %d/%d = %.2f; kappa %.2f [%.2f, %.2f]'
            % (sorted(set(collapse.values())), ag, n, ag / n, kappa(ca, cb), *boot(ca, cb))
        )
    print('confusion (rows = validator, cols = analyst):')
    print(pd.crosstab(pd.Series(a, name='validator'), pd.Series(b, name='analyst')).to_string())
    print('marginals validator:', dict(pd.Series(a).value_counts()), ' analyst:', dict(pd.Series(b).value_counts()))
    if 'conf' in m:
        for c in ['sure', 'borderline']:
            s = m.conf.values == c
            if s.any():
                print('  %s: %d/%d agree' % (c, int((a[s] == b[s]).sum()), int(s.sum())))
    return m


v3 = pd.read_csv('labels_S3_val_q.csv')
a3 = pd.read_csv(EYE + 'labels_S3.csv')
v1 = pd.read_csv('labels_S1_val_q.csv')
a1 = pd.read_csv(EYE + 'labels_S1.csv')
c3 = {'perch': 'perch', 'near_clutter': 'clutter', 'background': 'clutter', 'trail': 'trail'}
m3 = report('S3 first-loss class', v3, a3, 'first_loss', 'at_loss', alt='alt', collapse=c3)
m3p = report('S3 +3 frame class (panels with a +3 frame)', v3[v3.plus3.notna()], a3, 'plus3', 'at_plus3', collapse=c3)
c1 = {'eye': 'eye_or_head', 'head': 'eye_or_head'}
m1 = (
    report(
        'S1 square-box position',
        v1,
        a1,
        'label',
        'label_a' if False else 'label',
        alt='alt',
        collapse={
            k: c1.get(k, 'not') for k in ['eye', 'head', 'body', 'feet_perch', 'off_object', 'other_bird', 'unclear']
        },
    )
    if False
    else None
)
# S1 has the same column name in both files
m1 = v1.merge(a1, on='pid', suffixes=('_v', '_a'))
a, b = m1.label_v.values, m1.label_a.values
n = len(m1)
ag = int((a == b).sum())
print('\n== S1 square-box position: n %d' % n)
print(
    'exact %d/%d = %.2f [%.2f, %.2f]; kappa %.2f [%.2f, %.2f]'
    % (ag, n, ag / n, *wilson(ag, n), kappa(a, b), *boot(a, b))
)
al = m1.alt.fillna('').values
print('lenient %d/%d' % (int(((a == b) | (al == b)).sum()), n))
ca = np.where(np.isin(a, ['eye', 'head']), 'eye_or_head', 'not')
cb = np.where(np.isin(b, ['eye', 'head']), 'eye_or_head', 'not')
print(
    'eye-or-head vs not: %d/%d agree; validator eye-or-head %d/%d, analyst %d/%d; kappa %.2f'
    % (
        int((ca == cb).sum()),
        n,
        int((ca == 'eye_or_head').sum()),
        n,
        int((cb == 'eye_or_head').sum()),
        n,
        kappa(ca, cb),
    )
)
print(pd.crosstab(pd.Series(a, name='validator'), pd.Series(b, name='analyst')).to_string())
print('\nS3 disagreements:')
d = m3[m3.first_loss != m3.at_loss][['pid', 'first_loss', 'alt', 'conf', 'at_loss', 'note_v', 'note_a']]
for _, r in d.iterrows():
    print(
        ' %s  me %s (alt %s, %s) | analyst %s\n     me: %s\n     an: %s'
        % (r.pid, r.first_loss, r.alt, r.conf, r.at_loss, r.note_v, r.note_a)
    )
print('\nS1 disagreements:')
for _, r in m1[m1.label_v != m1.label_a].iterrows():
    print(' %s me %s (alt %s) | analyst %s | an: %s' % (r.pid, r.label_v, r.alt, r.label_a, r.note_a))
# shares: analyst on the sampled 29 vs my labels on the same 29, and analyst on all 58
print('\nS3 class shares, analyst all 58:', dict(a3.at_loss.value_counts()))
print(
    'S3 class shares, analyst on my 29:',
    dict(m3.at_loss.value_counts()),
    ' mine on 29:',
    dict(m3.first_loss.value_counts()),
)
m3.to_csv('agree_S3_merged.csv', index=False)
m1.to_csv('agree_S1_merged.csv', index=False)

# vocabulary: the analyst used the body-box word part_body for square boxes on body parts (PLAN.md's head-box word is body)
print('\n== S1 with part_body == body (vocabulary, not a disagreement)')
b2 = np.where(b == 'part_body', 'body', b)
ag = int((a == b2).sum())
print(
    'exact %d/%d = %.2f [%.2f, %.2f]; kappa %.2f [%.2f, %.2f]'
    % (ag, n, ag / n, *wilson(ag, n), kappa(a, b2), *boot(a, b2))
)
# S3: perch vs moved-off (clutter, trail, background) vs other
cm = {'perch': 'perch', 'near_clutter': 'moved', 'trail': 'moved', 'background': 'moved'}
x = m3.first_loss.map(lambda s: cm.get(s, 'other')).values
y = m3.at_loss.map(lambda s: cm.get(s, 'other')).values
ag = int((x == y).sum())
print(
    '\n== S3 perch / moved-off (clutter+trail+background) / other: %d/%d = %.2f [%.2f, %.2f]; kappa %.2f [%.2f, %.2f]'
    % (ag, len(x), ag / len(x), *wilson(ag, len(x)), kappa(x, y), *boot(x, y))
)
print(pd.crosstab(pd.Series(x, name='validator'), pd.Series(y, name='analyst')).to_string())
# S3: clutter (near_clutter+background) vs trail among moved-off both agree
s = (x == 'moved') & (y == 'moved')
print(
    'among %d panels both call moved-off: trail vs clutter agreement %d/%d'
    % (s.sum(), int(((m3.first_loss.values == 'trail') == (m3.at_loss.values == 'trail'))[s].sum()), s.sum())
)
