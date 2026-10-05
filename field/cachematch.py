# SPDX-License-Identifier: GPL-3.0-or-later
"""Name matcher for the frame-row cache: a folder that moved, or a disk mounted at another path, keeps its rows.

A cache key is `CACHE_V:abspath:size:int(mtime)`. When the exact key misses, a row cached under another folder
counts as the same frame when the file name, size, whole-second mtime and CACHE_V agree. The matched row is
copied with its path fields rewritten to the new place and stored under the new key, so the next lookup is exact.

One dict is built when the cache loads (Index.add per key, no scan per frame). Two rows with the same name, size
and time: the one whose folder name equals the new folder's name wins, else the first one added.
"""

import os

LEGACY_KEYS = {
    'fa_band': 'fa_level'
}  # row keys older caches wrote under a former name (the focus band became the level)


def upgrade_row(row):
    """rename the former keys of a cached frame row in place (a new key already there wins), -> row; a cache written
    before the focus band became the level still loads, and is saved back under the new key"""
    if isinstance(row, dict):
        for old, new in LEGACY_KEYS.items():
            if old in row:
                v = row.pop(old)
                row.setdefault(new, v)
    return row


def split_key(key):
    """-> (version, path, size, mtime) of a cache key, or None when it does not have the shape"""
    try:
        v, rest = key.split(':', 1)
        p, size, mt = rest.rsplit(':', 2)
        return v, p, int(size), int(mt)
    except (ValueError, AttributeError):
        return None


def relocate(row, path):
    """copy of a frame row that lives at `path` now: path and dir are rewritten, and any other text value that
    is the old path, or lies under the old folder, follows"""
    path = os.path.abspath(path)
    new_dir = os.path.dirname(path)
    old = row.get('path')
    r = dict(row)
    if isinstance(old, str) and old:
        old_dir = os.path.dirname(old)
        for k, v in row.items():
            if not isinstance(v, str) or k in ('path', 'dir'):
                continue
            if v == old:
                r[k] = path
            elif old_dir and v.startswith(old_dir + os.sep):
                r[k] = new_dir + v[len(old_dir) :]
    r['path'] = path
    r['dir'] = os.path.basename(new_dir)
    return r


class Index:
    """name + size + mtime index of cache keys: add() while the cache loads, adopt() on a miss"""

    def __init__(self):
        self.by_alt = {}  # (version, name, size, mtime) -> [(parent folder name, row), ...]

    def __len__(self):
        return len(self.by_alt)

    def add(self, key, row):
        k = split_key(key)
        if k is None:
            return
        self.by_alt.setdefault((k[0], os.path.basename(k[1]), k[2], k[3]), []).append(
            (os.path.basename(os.path.dirname(k[1])), row)
        )

    def find(self, key):
        """-> the stored row of the frame of `key` under another folder (not relocated), or None"""
        k = split_key(key)
        if k is None:
            return None
        hits = self.by_alt.get((k[0], os.path.basename(k[1]), k[2], k[3]))
        if not hits:
            return None
        parent = os.path.basename(os.path.dirname(k[1]))
        for par, row in hits:
            if par == parent:
                return row
        return hits[0][1]

    def adopt(self, key):
        """-> the matched row rewritten to the path of `key`, or None (the caller stores it under `key`)"""
        row = self.find(key)
        if not isinstance(row, dict):
            return None
        return relocate(row, split_key(key)[1])
