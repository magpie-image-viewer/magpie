# SPDX-License-Identifier: GPL-3.0-or-later
"""The user's fusion weights: a runtime overlay on the merged model's weights (field/merged.py), kept per viewer state.

The shipped model (merged14, field/merged.py) weighs six inputs in two groups. Edges: the box inputs fa_p and fa_tile75 (the
library's features of the RAW Box, the JPEG box's when the frame's Reference-Exposure Noise is below 1.70 (about ISO 1600 on the R5 Mark II)), the RAW Edge Width x_E and the edge steepness es_n50 (ln). Detail: the
Detail SNR, the fine and mid band readings tdf and tdm of the Empty Target bands over the frame's noise. Green Detail and Burst Octaves are
burst advisories since merged14 and have no weight here. The user steers the balance between the two groups per noise band with one slider each. A
band is a range of the model's own noise input Ln = clip(log2(sn_ref / s0), lo, hi) (the reference-exposure noise of the
frame since merged12n; the RAW noise sigma of the scored box before), four bands of equal width over [lo, hi]; the ISO is not an input, so a band header shows its noise range and
only the typical ISO of the frames of the open folder that fall into it. Slider b in [-1, +1] scales the band's Edges
inputs by 2^-b and its Detail inputs by 2^+b (each input's whole linear weight, the burst-centred share included); b between the band centres is interpolated linearly in Ln
(merged.balance_at), so levels do not jump at a band edge. The intercept and the noise term are unchanged, and the
JPEG-only fallback J5 (frames without a RAW reading) has no bands and is not touched.

A weight set is the four values b. Every saved set gets an id (time stamp and a hash of the values) and is appended to
fusion_user.json in the viewer state folder, so the history of the user's weights stays readable for a later analysis
(per noise band, and against the ratings: the ratings file's weights_set column holds the id of the set in force when
a frame was rated, empty when the user's weights were off). The file also holds the Apply flag. With Apply on, the
folder build (levels, ranking, filters) scores with the latest set, from the stored features: nothing is analysed again.

Model Weights page. A set may also carry hand-tuned extras (merged.WSet): name, w (a log2 multiplier per input on its
effective weight), c (intercept shift), n (noise prior: the weight of Ln in u_hat times 1 + n), h (box weight at high noise: the Ln x fa_tile75 weight times 1 + h) and cuts (kept in a stored set, no effect since merged12: its levels are not p cuts). The page (viewer/weights.html) previews them live and saves them as a named
set; the file's sel is the set in force (the latest set for a file without one), and select / delete / the Apply flag
(off = the fitted model) switch between them. A set without extras is the plain balance set above, scored bit for bit as
before.

Old sets. Every set carries the weight-set model it was made for (key model, GROUPS_V). Sets of an older model
(the merged9n JPEG / RAW balance, which has no model key, and the merged10 / merged11 Edges / Detail sets whose Detail was RAW Detail) are for a different grouping: they
are kept in the file, counted as `old` for the card's note, never applied, and the Apply flag of such a file starts off.
"""

import hashlib
import json
import os
import threading
import time

from field import merged

FILE = 'fusion_user.json'  # in the viewer state folder
GROUPS_V = 'edges-detail-5'  # the weight-set model: Edges (fa_p, fa_tile75, x_E, es_n50) / Detail (the Detail SNR tdf, tdm) on the noise bands of Ln from sn_ref (merged12n); edges-detail-4 (merged12 to merged13: Detail was Green Detail and Burst Octaves), edges-detail-3 (merged12: the bands read Ln from rb_sn, frames land in other bands) and edges-detail-1 (merged10 / merged11: Detail was RAW Detail) and files without a model key are old sets
EXT_V = 'edges-detail-2'  # per-set stamp of a set with extras (name, w, c, n, h, cuts); sets without extras carry none
KEEP = 400  # sets kept in the file; the oldest drop out first (the ids in the ratings file stay valid text)
LABELS = dict(
    fa_p=('Edge tiles', 'edges'),
    fa_tile75=('Edge tiles', 'edges'),
    x_E=('Edge width', 'edges'),
    les=('Edge steepness', 'edges'),
    tdf=('Detail SNR', 'detail'),
    tdm=('Detail SNR', 'detail'),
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


def clean_ext(d):
    """the extras of a request or file entry (name, w, c, n, h, cuts) as a dict with only the non-default ones, values clamped to
    the merged.W_MAX / C_MAX / N_MAX / H_MAX ranges and rounded (w, c, n, h 3 decimals, cuts 4), or None when a field is malformed (w must
    map known inputs to numbers, cuts must be two numbers 1 > sharp > likely > 0; a third value is accepted and ignored). {} for no extras"""

    def fin(v):
        return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) != float('inf')

    if d is None:
        return {}
    if not isinstance(d, dict):
        return None
    out = {}
    nm = d.get('name')
    if nm:
        if not isinstance(nm, str):
            return None
        out['name'] = nm.strip()[:60]
    w = d.get('w')
    if w:
        if not isinstance(w, dict):
            return None
        keep = {}
        for k, v in w.items():
            if k not in merged.GROUP or not fin(v):
                return None
            v = round(max(-merged.W_MAX, min(merged.W_MAX, float(v))), 3)
            if v:
                keep[k] = v
        if keep:
            out['w'] = keep
    for k, hi in (('c', merged.C_MAX), ('n', merged.N_MAX), ('h', merged.H_MAX)):
        v = d.get(k)
        if v:
            if not fin(v):
                return None
            v = round(max(-hi, min(hi, float(v))), 3)
            if v:
                out[k] = v
    cuts = d.get('cuts')
    if cuts:
        # two cuts (sharp, likely); a set saved with three (the soft cut, dropped 2026-10-15) loads and its third value is ignored
        if not isinstance(cuts, (list, tuple)) or len(cuts) not in (2, 3) or not all(fin(v) for v in cuts):
            return None
        c = [round(float(v), 4) for v in cuts[:2]]
        if not (1 > c[0] > c[1] > 0):
            return (
                None  # valid but not kept: merged12's four levels are not p cuts, a set's cuts have no effect any more
            )
    return out


def wset(s):
    """the merged.WSet of a stored set dict"""
    return merged.WSet(s['b'], s.get('w'), s.get('c', 0.0), s.get('n', 0.0), s.get('cuts'), s.get('h', 0.0))


def set_id(b, t, ext=None):
    """id of a weight set: its time stamp and the first 6 hex digits of a hash of the values, the extras and the time"""
    h = hashlib.sha1(f'{t}|{b}|{sorted((ext or {}).items())}'.encode()).hexdigest()[:6]
    return time.strftime('%Y%m%dT%H%M%S', time.localtime(t)) + '-' + h


def table():
    """the effective weight of each row of the card at each band centre: list of dict(name (the row's first input),
    label, group, inputs, shipped [N_BANDS]); a row sums merged.weight_at (the input's total linear weight at Ln of the band centre,
    logit units per unit of z) over its inputs (the user's balance multiplies it by 2^-b for the Edges group and 2^+b for the
    Detail group)"""
    ln = merged.band_centres()
    rows = {}
    for k in merged.GROUP:
        lab, grp = LABELS[k]
        r = rows.setdefault(lab, dict(name=k, label=lab, group=grp, inputs=[], shipped=[0.0] * merged.N_BANDS))
        r['inputs'].append(k)
        r['shipped'] = [r['shipped'][i] + merged.weight_at(k, x) for i, x in enumerate(ln)]
    for r in rows.values():
        r['shipped'] = [round(v, 4) for v in r['shipped']]
    order = ('Edge tiles', 'Edge width', 'Edge steepness', 'Detail SNR')  # the card's row order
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
    """fusion_user.json: the Apply flag, the selected set and the history of the user's weight sets (oldest first). Thread
    safe; every change is written through a temporary file and an atomic replace. A missing or unreadable file is an empty
    store"""

    def __init__(self, path):
        self.path, self.lock = path, threading.Lock()
        self.apply, self.sets, self.old = False, [], 0  # old: sets of an older weight-set model (kept, never applied)
        self.sel = ''  # id of the set in force while Apply is on; '' = the latest set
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
                ext = clean_ext({k: s.get(k) for k in ('name', 'w', 'c', 'n', 'h', 'cuts')})
                if b is not None and ext is not None and isinstance(s.get('id'), str):
                    self.sets.append(dict(id=s['id'], t=s.get('t', ''), b=b, model=GROUPS_V, **ext))
                    if any(k in ext for k in ('w', 'c', 'n', 'h', 'cuts')):
                        self.sets[-1]['ext'] = EXT_V
            self.old = len(self._old_sets)
            if isinstance(d.get('sel'), str) and any(s['id'] == d['sel'] for s in self.sets):
                self.sel = d['sel']
        except (OSError, ValueError, AttributeError):
            pass

    def _save(self):
        d = dict(model=GROUPS_V, apply=self.apply, sel=self.sel, sets=self._old_sets[-KEEP:] + self.sets[-KEEP:])
        os.makedirs(os.path.dirname(self.path) or '.', exist_ok=True)
        tmp = self.path + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as f:
            json.dump(d, f, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self.path)

    def _picked(self):
        """the set in force (the selected one, else the latest) as the stored dict, or None; call with the lock held"""
        for s in self.sets:
            if s['id'] == self.sel:
                return s
        return self.sets[-1] if self.sets else None

    def current(self):
        """the set the card and the page show (the selected one, else the latest; dict id, t, b and extras), or None before
        the first one"""
        with self.lock:
            s = self._picked()
            return dict(s) if s else None

    def active(self):
        """(id, merged.WSet) of the set in force: the selected one while Apply is on, else None. The WSet is a tuple of the
        four balances, so a caller that only knows balances reads it unchanged"""
        with self.lock:
            s = self._picked()
            return (s['id'], wset(s)) if self.apply and s else None

    def put(self, b, ext=None, keep=False):
        """save b (with the extras ext, as clean_ext returns them) as a weight set, select it and return it. keep: with Apply on, the set in force stays selected (a plain Save changes no scoring), unless it is the set this call replaces. A name that
        an existing set already carries and the same values select that set; the same name with changed values replaces
        it with a new set under a new id (an id always means the same values); a new name always makes a new set, even
        with values identical to another set (the id hashes the time and the name, not the values alone). Without a name, the same values and extras as the selected set save nothing and return that set (a
        slider released where it was)"""
        ext = dict(ext or {})
        name = ext.get('name')
        with self.lock:
            cur0 = self._picked() if keep and self.apply else None  # the set in force, to stay in force
            if name:
                old = next((s for s in self.sets if s.get('name') == name), None)
                if old is not None:
                    if old['b'] == b and {k: old[k] for k in ext_keys(old)} == ext:
                        self.sel = old['id']  # same values: keep the id
                        if cur0 and cur0['id'] != old['id']:
                            self.sel = cur0['id']
                        self._save()
                        return dict(old)
                    # changed values: the old entry goes and the new one gets a new id, so an id in a ratings row always
                    # means the same values
                    self.sets = [x for x in self.sets if x['id'] != old['id']]
                    if self.sel == old['id']:
                        self.sel = ''
            else:
                cur = self._picked()
                if cur and cur['b'] == b and {k: cur[k] for k in ext_keys(cur) if k != 'name'} == ext:
                    return dict(cur)
            t = time.time()
            s = dict(
                id=set_id(b, t, ext),
                t=time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(t)),
                b=b,
                model=GROUPS_V,
                **ext,
            )
            if any(k in ext for k in ('w', 'c', 'n', 'h', 'cuts')):
                s['ext'] = EXT_V
            self.sets.append(s)
            self.sel = s['id']
            if cur0 and any(x['id'] == cur0['id'] for x in self.sets):
                self.sel = cur0['id']
            self._save()
            return dict(s)

    def select(self, sid):
        """make the set sid the one in force (it is applied only while Apply is on); False when there is no such set"""
        with self.lock:
            if not any(s['id'] == sid for s in self.sets):
                return False
            self.sel = sid
            self._save()
            return True

    def delete(self, sid):
        """drop the set sid; the selection falls back to the latest remaining set, and Apply turns off when sid was the set in force. False when there is no such set"""
        with self.lock:
            n = len(self.sets)
            cur = self._picked()
            in_force = self.apply and cur is not None and cur['id'] == sid
            self.sets = [s for s in self.sets if s['id'] != sid]
            if len(self.sets) == n:
                return False
            if in_force:
                self.apply = False  # the set in force is gone: score with the fitted model, not the next set
            if self.sel == sid:
                self.sel = ''
            self._save()
            return True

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


def ext_keys(s):
    """the extra keys a stored set dict carries (name, w, c, n, h, cuts)"""
    return [k for k in ('name', 'w', 'c', 'n', 'h', 'cuts') if k in s]
