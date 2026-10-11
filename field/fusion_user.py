# SPDX-License-Identifier: GPL-3.0-or-later
"""The user's fusion weights: a runtime overlay on the merged model's weights (field/merged.py), kept per viewer state.

The shipped model (merged.MAIN, merged10, scored from the RAW alone) weighs five inputs in two groups. Edges: the box
inputs fa_p and fa_tile75 (the library's features of the RAW Box) and the RAW Edge Width x_E. Detail: RAW Detail
(lum_r2post, lum_z2_log10). The user steers the balance between the two groups per noise band with one slider each. A
band is a range of the model's own noise input Ln = clip(log2(rb_sn / s0), lo, hi) (the RAW noise sigma of the scored
box), four bands of equal width over [lo, hi]; the ISO is not an input, so a band header shows its noise sigma range and
only the typical ISO of the frames of the open folder that fall into it. Slider b in [-1, +1] scales the band's Edges
inputs by 2^-b and its Detail inputs by 2^+b; b between the band centres is interpolated linearly in Ln
(merged.balance_at), so levels do not jump at a band edge. The intercept and the noise term are unchanged, and the
JPEG-only fallback J5 (frames without a RAW reading) has no bands and is not touched.

A weight set is the four values b. Every saved set gets an id (time stamp and a hash of the values) and is appended to
fusion_user.json in the viewer state folder, so the history of the user's weights stays readable for a later analysis
(per noise band, and against the ratings: the ratings file's weights_set column holds the id of the set in force when
a frame was rated, empty when the user's weights were off). The file also holds the Apply flag. With Apply on, the
folder build (levels, ranking, filters) scores with the latest set, from the stored features: nothing is analysed again.

Old sets. Every set carries the weight-set model it was made for (key model, GROUPS_V). Sets of an older model
(the merged9n JPEG / RAW balance, which has no model key) are for a different grouping and a different noise scale: they
are kept in the file, counted as `old` for the card's note, never applied, and the Apply flag of such a file starts off.
"""

import hashlib
import json
import os
import threading
import time

from field import merged

FILE = 'fusion_user.json'  # in the viewer state folder
GROUPS_V = (
    'edges-detail-1'  # the weight-set model: Edges / Detail on the RAW noise bands of merged10 (older files have none)
)
KEEP = 400  # sets kept in the file; the oldest drop out first (the ids in the ratings file stay valid text)
LABELS = dict(
    fa_p=('Edge tiles', 'edges'),
    fa_tile75=('Edge tiles', 'edges'),
    x_E=('Edge width', 'edges'),
    lum_r2post=('Fine detail', 'detail'),
    lum_z2_log10=('Fine detail', 'detail'),
)  # input -> (row label of the card, group); the card merges the rows of a label


def clean_b(b):
    """the balance list of a request as N_BANDS floats within +-B_MAX (rounded to 2 decimals), or None when it is not
    a list of that many finite numbers"""
    if not isinstance(b, (list, tuple)) or len(b) != merged.N_BANDS:
        return None
    out = []
    for v in b:
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v or abs(v) == float('inf'):
            return None
        out.append(round(max(-merged.B_MAX, min(merged.B_MAX, float(v))), 2))
    return out


def set_id(b, t):
    """id of a weight set: its time stamp and the first 6 hex digits of a hash of the values and the time"""
    h = hashlib.sha1(f'{t}|{b}'.encode()).hexdigest()[:6]
    return time.strftime('%Y%m%dT%H%M%S', time.localtime(t)) + '-' + h


def table():
    """the effective weight of each row of the card at each band centre: list of dict(name (the row's first input),
    label, group, inputs, shipped [N_BANDS]); a row sums w + w' Ln(centre) of merged.MAIN over its inputs (the user's balance
    multiplies it by 2^-b for the Edges group and 2^+b for the Detail group)"""
    ln = merged.band_centres()
    rows = {}
    for k, w, wl, _med, _mu, _sd in merged.MAIN['terms']:
        lab, grp = LABELS[k]
        r = rows.setdefault(lab, dict(name=k, label=lab, group=grp, inputs=[], shipped=[0.0] * merged.N_BANDS))
        r['inputs'].append(k)
        r['shipped'] = [r['shipped'][i] + w + wl * x for i, x in enumerate(ln)]
    for r in rows.values():
        r['shipped'] = [round(v, 4) for v in r['shipped']]
    order = ('Edge tiles', 'Edge width', 'Fine detail')  # the card's row order
    return sorted(rows.values(), key=lambda r: order.index(r['label']) if r['label'] in order else len(order))


def bands(iso_median=None, counts=None):
    """the band descriptions: list of dict(lo, hi (Ln edges), centre (Ln), sn_lo, sn_hi (the RAW noise sigma at the
    edges, s0 2^Ln), iso (median ISO of the open folder's frames in the band, or None), n (their count))"""
    e, c = merged.band_edges(), merged.band_centres()
    s0 = merged.MAIN['s0']
    return [
        dict(
            lo=e[k],
            hi=e[k + 1],
            centre=c[k],
            sn_lo=s0 * 2 ** e[k],
            sn_hi=s0 * 2 ** e[k + 1],
            iso=None if not iso_median else iso_median[k],
            n=0 if not counts else counts[k],
        )
        for k in range(merged.N_BANDS)
    ]


class Store:
    """fusion_user.json: the Apply flag and the history of the user's weight sets (oldest first). Thread safe; every
    change is written through a temporary file and an atomic replace. A missing or unreadable file is an empty store"""

    def __init__(self, path):
        self.path, self.lock = path, threading.Lock()
        self.apply, self.sets, self.old = False, [], 0  # old: sets of an older weight-set model (kept, never applied)
        self._old_sets = []
        try:
            with open(path, encoding='utf-8') as f:
                d = json.load(f)
            mine = d.get('model') == GROUPS_V
            self.apply = bool(d.get('apply')) and mine
            for s in d.get('sets') or []:
                if not isinstance(s, dict):
                    continue
                if s.get('model') != GROUPS_V:
                    self._old_sets.append(s)
                    continue
                b = clean_b(s.get('b'))
                if b is not None and isinstance(s.get('id'), str):
                    self.sets.append(dict(id=s['id'], t=s.get('t', ''), b=b, model=GROUPS_V))
            self.old = len(self._old_sets)
        except (OSError, ValueError, AttributeError):
            pass

    def _save(self):
        d = dict(model=GROUPS_V, apply=self.apply, sets=self._old_sets[-KEEP:] + self.sets[-KEEP:])
        os.makedirs(os.path.dirname(self.path) or '.', exist_ok=True)
        tmp = self.path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(d, f, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.path)

    def current(self):
        """the latest weight set (dict id, t, b), or None before the first one"""
        with self.lock:
            return dict(self.sets[-1]) if self.sets else None

    def active(self):
        """(id, b) of the set in force: the latest one while Apply is on, else None"""
        with self.lock:
            return (self.sets[-1]['id'], tuple(self.sets[-1]['b'])) if self.apply and self.sets else None

    def put(self, b):
        """save b as the latest weight set and return it; the same values as the latest set save nothing and return
        that set (a slider released where it was)"""
        with self.lock:
            if self.sets and self.sets[-1]['b'] == b:
                return dict(self.sets[-1])
            t = time.time()
            s = dict(id=set_id(b, t), t=time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(t)), b=b, model=GROUPS_V)
            self.sets.append(s)
            self._save()
            return dict(s)

    def set_apply(self, on):
        """turn the user's weights on or off (the sets stay); True when the flag changed"""
        with self.lock:
            if self.apply == bool(on):
                return False
            self.apply = bool(on)
            self._save()
            return True

    def history(self, n=30):
        """the last n sets, newest first, as copies"""
        with self.lock:
            return [dict(s) for s in self.sets[-n:][::-1]]
