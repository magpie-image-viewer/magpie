"""Analysis helpers of a finished (or running) round: read the picks, join the hidden strata, bootstrap over bursts.

  load_picks(dir)            {item: pick}: the last pick of every item, undo rows clear it (the replay of picks.csv)
  load_rows(dir)             strata.csv rows joined with the pick: dicts with 'pick' ('' = not answered), numeric fields as floats
  iso_band(iso)              'lt1600' (< 1600), '1600-5000' (1600 to under 6400), 'ge6400' (>= 6400)
  bootstrap(rows, stat)      (estimate, lo, hi): the 95 % interval of stat(rows) over bursts resampled with replacement
  paired_diff(rows, a, b)    (estimate, lo, hi) of mean(a(row)) - mean(b(row)) with the same burst resamples for both
  auc(score, label)          rank AUC (ties get the mean rank); auc_ci(rows, score, label) its burst bootstrap interval
  by_band(rows, fn)          {band: fn(rows of the band)} for the three ISO bands and 'all'
  load_taps(dir), tap_rows(dir), dump_taps(dir)   tap mode: the answered items with fx, fy (full-res px of the stored frame),
                             cx, cy, zoom; dump_taps writes taps.csv keyed by file + datetime; tap_report prints the counts

The unit of every interval is the burst (rows of one burst move together), never the frame. Cards mode: a pick labels the
zone with the verdict of the card picked (label_of). Every card whose verdict agrees with that label is credited as correct
(credit); the strict form also needs the card's rank to be within TOL (0.15) of the picked card's rank (credit_strict). The
number of times a card was picked is never an accuracy: two cards that agree both deserve the credit, only one is clicked.
Agent labels, if a round is labelled by an agent instead of a person, must be labelled so in every table that uses them.
"""

import csv
import os

import numpy as np

from . import server

BANDS = ('lt1600', '1600-5000', 'ge6400')
TOL = 0.15  # strict credit: ranks within this of the picked card's rank
SEED = 20261014  # bootstrap seed used in the earlier rounds
NBOOT = 2000


def load_picks(d):
    """{item: pick} of round folder d: the last row of an item wins, an undo row clears the item"""
    return server.replay(os.path.join(d, 'picks.csv'))


def _num(v):
    try:
        return float(v)
    except (TypeError, ValueError):
        return v


def load_rows(d):
    """strata.csv rows (values that look numeric become floats) with 'pick' added ('' when not answered), 'idx' an int"""
    picks = load_picks(d)
    with open(os.path.join(d, 'strata.csv'), newline='') as f:
        rows = [{k: _num(v) for k, v in r.items()} for r in csv.DictReader(f)]
    for r in rows:
        r['idx'] = int(r['idx'])
        r['pick'] = picks.get(r['idx'], '')
        if 'iso' in r and isinstance(r['iso'], float):
            r['band'] = iso_band(r['iso'])
    return rows


def iso_band(iso):
    """ISO band name: lt1600, 1600-5000 or ge6400"""
    return BANDS[0] if iso < 1600 else BANDS[1] if iso < 6400 else BANDS[2]


def _groups(rows, key='burst'):
    """list of row lists, one per burst (rows without a burst are their own group)"""
    g = {}
    for i, r in enumerate(rows):
        g.setdefault(r.get(key) or ('#%d' % i), []).append(r)
    return list(g.values())


def bootstrap(rows, stat, n=NBOOT, seed=SEED, key='burst'):
    """(estimate, lo, hi): stat(rows) and the 95 % percentile interval over n resamples of the bursts with replacement.
    stat takes a list of rows and returns a number (nan when it cannot be computed)."""
    g = _groups(rows, key)
    rng = np.random.default_rng(seed)
    est = stat(rows)
    vals = []
    for _ in range(n):
        pick = rng.integers(len(g), size=len(g))
        v = stat([r for j in pick for r in g[j]])
        if v == v:
            vals.append(v)
    if len(vals) < n // 2:
        return est, float('nan'), float('nan')
    lo, hi = np.percentile(vals, [2.5, 97.5])
    return est, float(lo), float(hi)


def mean_of(fn):
    """stat for bootstrap: the mean of fn(row) over the rows that give a number (None and nan are skipped)"""

    def stat(rows):
        v = [x for x in (fn(r) for r in rows) if x is not None and x == x]
        return float(np.mean(v)) if v else float('nan')

    return stat


def paired_diff(rows, a, b, n=NBOOT, seed=SEED, key='burst'):
    """(estimate, lo, hi) of mean(a(row)) - mean(b(row)) over the rows where both give a number, burst bootstrap; a and b are
    functions of a row (for example the credit of two cards)"""

    def stat(rs):
        d = []
        for r in rs:
            x, y = a(r), b(r)
            if x is not None and y is not None and x == x and y == y:
                d.append(x - y)
        return float(np.mean(d)) if d else float('nan')

    return bootstrap(rows, stat, n, seed, key)


def auc(score, label):
    """rank AUC of scores against 0/1 labels (the chance a random positive scores above a random negative; ties count half);
    nan when a class is empty"""
    s = np.asarray(score, float)
    y = np.asarray(label, bool)
    ok = np.isfinite(s)
    s, y = s[ok], y[ok]
    p, q = int(y.sum()), int((~y).sum())
    if p == 0 or q == 0:
        return float('nan')
    order = np.argsort(s, kind='mergesort')
    ss = s[order]
    ranks = np.empty(len(s))
    i = 0
    while i < len(s):
        j = i
        while j + 1 < len(s) and ss[j + 1] == ss[i]:
            j += 1
        ranks[order[i : j + 1]] = (i + j) / 2 + 1
        i = j + 1
    return float((ranks[y].sum() - p * (p + 1) / 2) / (p * q))


def auc_ci(rows, score, label, n=NBOOT, seed=SEED):
    """(auc, lo, hi) of score(row) against label(row) (0 / 1 / None to skip), burst bootstrap"""

    def stat(rs):
        pairs = [(score(r), label(r)) for r in rs]
        pairs = [(s, y) for s, y in pairs if y is not None]
        return auc([s for s, _ in pairs], [y for _, y in pairs]) if pairs else float('nan')

    return bootstrap(rows, stat, n, seed)


def by_band(rows, fn):
    """{band: fn(rows of the band)} for lt1600, 1600-5000, ge6400 and 'all' (rows need an 'iso' or 'band' field)"""
    out = {'all': fn(rows)}
    for b in BANDS:
        sub = [r for r in rows if r.get('band') == b]
        out[b] = fn(sub) if sub else None
    return out


# ---------------------------------------------------------------------------------------------- cards mode
def answered(rows):
    """rows with a pick that is not skip"""
    return [r for r in rows if r['pick'] not in ('', 'skip')]


def label_of(row):
    """the label a pick gives the zone: the verdict of the card picked ('' when no card pick). Skip gives no label."""
    p = row['pick']
    return str(row.get('card_%s_verdict' % p, '')) if p not in ('', 'skip') else ''


def credit(row, key, strict=False):
    """1.0 / 0.0 / None: does the reading of card `key` agree with the label the pick gave the zone? Every card whose verdict
    equals the picked card's verdict is credited (not only the one that was clicked). strict also needs its rank within TOL of
    the picked card's rank. None when the row has no card pick or the card has no verdict."""
    lab = label_of(row)
    v = row.get('card_%s_verdict' % key)
    if not lab or not v:
        return None
    ok = v == lab
    if ok and strict:
        r, rp = row.get('card_%s_rank' % key), row.get('card_%s_rank' % row['pick'])
        if not isinstance(r, float) or not isinstance(rp, float):
            return None
        ok = abs(r - rp) <= TOL
    return 1.0 if ok else 0.0


def credit_table(rows, keys, strict=False):
    """{card key: (credit rate, lo, hi, rows)} over the answered rows, burst bootstrap"""
    rows = answered(rows)
    out = {}
    for k in keys:
        est, lo, hi = bootstrap(rows, mean_of(lambda r, k=k: credit(r, k, strict)))
        out[k] = (est, lo, hi, sum(credit(r, k, strict) is not None for r in rows))
    return out


# ---------------------------------------------------------------------------------------------- tap mode
TAP_FIELDS = ['file', 'datetime', 'burst', 'pick', 'fx', 'fy', 'cx', 'cy', 'zoom', 'crop_w', 'crop_h', 'time']


def load_taps(d):
    """{item: picks.csv row} of the current pick of every item of a tap round (cx, cy, fx, fy, zoom as strings)"""
    return server.replay_rows(os.path.join(d, 'picks.csv'))


def tap_rows(d):
    """one dict per answered item of a tap round, keyed by file + datetime: the hidden strata fields (source, band, ...), pick,
    fx, fy (stored-frame px of the full-size image), cx, cy (crop px), zoom (page scale when tapped), time; the point fields are
    floats for a `next` pick and None for noeye / cant"""
    last = load_taps(d)
    out = []
    for r in load_rows(d):
        t = last.get(r['idx'])
        if t is None:
            continue
        has = t.get('cx') not in (None, '')
        out.append(
            dict(
                r,
                pick=t['pick'],
                time=t['time'],
                **{k: (float(t[k]) if has else None) for k in ('cx', 'cy', 'fx', 'fy', 'zoom')},
            )
        )
    return out


def dump_taps(d, path=None, log=print):
    """write taps.csv in round folder d (or path): TAP_FIELDS plus every strata field, one row per answered item, keyed by file
    and datetime; -> the rows"""
    rows = tap_rows(d)
    skip = {'idx', 'id', 'pick', 'file', 'datetime', 'burst', 'time'}
    extra = [k for k in (rows[0] if rows else {}) if k not in skip and k not in TAP_FIELDS]
    path = path or os.path.join(d, 'taps.csv')
    with open(path, 'w', newline='') as f:
        w = csv.writer(f)
        w.writerow(TAP_FIELDS + extra)
        for r in rows:
            crop_w, crop_h = _crop_size(r)
            vals = dict(r, crop_w=crop_w, crop_h=crop_h)
            w.writerow(['' if vals.get(k) is None else vals[k] for k in TAP_FIELDS + extra])
    log('taps: %d rows -> %s' % (len(rows), path))
    return rows


def _crop_size(r):
    """(width, height) of the displayed crop of a strata row, from its crop window and orientation"""
    x0, y0, x1, y1 = (int(v) for v in str(r['crop_win']).split(','))
    return (y1 - y0, x1 - x0) if r['orientation'] in ('Rotate 270 CW', 'Rotate 90 CW') else (x1 - x0, y1 - y0)


def tap_report(d, rows, log=print):
    """tap mode: counts per button (also per stratum field of the rows that has few values) and the taps.csv dump"""
    t = dump_taps(d, log=log)
    n = {}
    for r in t:
        n[r['pick']] = n.get(r['pick'], 0) + 1
    log(
        'taps by button: '
        + ', '.join('%s %d' % kv for kv in sorted(n.items()))
        + '; unanswered %d' % (len(rows) - len(t))
    )
    for f in ('source', 'band', 'size'):
        vals = sorted({str(r[f]) for r in t if f in r and r[f] != ''})
        if 1 < len(vals) <= 8:
            log(
                '  by %s: ' % f
                + '; '.join(
                    '%s: %s'
                    % (
                        v,
                        ', '.join(
                            '%s %d' % kv for kv in sorted(_count([r['pick'] for r in t if str(r.get(f)) == v]).items())
                        ),
                    )
                    for v in vals
                )
            )
    z = [r['zoom'] for r in t if r['zoom'] is not None]
    if z:
        log(
            'tap zoom: median %.2f, 10 / 90 %% %.2f / %.2f (n %d)' % (np.median(z), *np.percentile(z, [10, 90]), len(z))
        )


def _count(xs):
    out = {}
    for x in xs:
        out[x] = out.get(x, 0) + 1
    return out


def is_tap(d):
    """True when round folder d is a tap round (config.json mode)"""
    import json

    try:
        return json.load(open(os.path.join(d, 'config.json'))).get('mode') == 'tap'
    except OSError:
        return False


def report(d, log=print):
    """print the summary of a round folder: answers, grades or card credit by ISO band, paired card differences; a tap round
    prints the counts per button and writes taps.csv"""
    rows = load_rows(d)
    if is_tap(d):
        log('items %d, answered %d' % (len(rows), sum(r['pick'] != '' for r in rows)))
        return tap_report(d, rows, log)
    ans = answered(rows)
    log('items %d, answered %d, skipped %d' % (len(rows), len(ans), sum(r['pick'] == 'skip' for r in rows)))
    counts = {}
    for r in rows:
        counts[r['pick'] or '(none)'] = counts.get(r['pick'] or '(none)', 0) + 1
    log('picks: ' + ', '.join('%s %d' % kv for kv in sorted(counts.items())))
    if 'band' in rows[0]:
        for b in BANDS:
            sub = [r for r in ans if r.get('band') == b]
            log('  band %-9s answered %d' % (b, len(sub)))
    keys = [c[5:-8] for c in rows[0] if c.startswith('card_') and c.endswith('_verdict')]
    if keys:
        log(
            'card credit (a pick labels the zone with the picked card\'s verdict; every agreeing card is credited), burst 95 % CI'
        )
        for strict in (False, True):
            for band, t in by_band(ans, lambda rs: credit_table(rs, keys, strict) if rs else None).items():
                if t:
                    log('  %s band %-9s ' % ('strict' if strict else 'credit', band) + '  '.join(
                        '%s %.3f [%.3f, %.3f] n=%d' % (k, *v) for k, v in t.items()))  # fmt: skip
        for i, a in enumerate(keys):
            for b in keys[i + 1 :]:
                e, lo, hi = paired_diff(ans, lambda r, a=a: credit(r, a), lambda r, b=b: credit(r, b))
                log('  paired credit %s - %s: %+.3f [%+.3f, %+.3f]' % (a, b, e, lo, hi))
