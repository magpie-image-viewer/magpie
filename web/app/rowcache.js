// SPDX-License-Identifier: GPL-3.0-or-later
// web/app/rowcache.js - the analysed rows of the browser version kept in this browser's IndexedDB (store 'rows'), so a
// folder opened again (after a reload, or another day) is not analysed again. A row is the first-pass result of one
// file: the metadata columns, the JPEG half and the RAW half (backend.js); the score, the burst analysis and the
// pre-capture marks are computed again on every load from the rows (they read the whole folder).
// Key: BUILD|name|size|lastModified. BUILD is the hash of the files that make a row (web/build.sh writes it into
// buildid.js: the engine module and its JavaScript, rows.js, precap.js, backend.js), so a new engine never reads a row an older
// one made; rows of other builds are deleted when the store opens. A file is known by its name, size and date, as the
// marks are (backend.js markKey): another card with the same file names does not get these rows. Rows that failed
// (unreadable files) are not kept: the next load tries again.
import { idbReq } from './store.js';

export const STORE = 'rows';
const SEP = '|';
const TOP = String.fromCharCode(0xffff); // above every character of a key

export class RowCache {
  // db: the open IndexedDB of store.js (version 3 has the 'rows' store); build: the BUILD string of buildid.js
  constructor(db, build) {
    this.db = db;
    this.build = String(build);
    this.pending = new Map(); // key -> row, written in batches
    this.timer = null;
    this.flushing = Promise.resolve();
  }
  key(name, f) { return [this.build, name, f.size, f.lastModified].join(SEP); }
  req(mode, fn) { return idbReq(this.db, STORE, mode, fn); }
  // delete the rows of other builds (keys below 'BUILD|' or above 'BUILD|' + TOP)
  async prune() {
    const lo = this.build + SEP, hi = lo + TOP;
    await this.req('readwrite', s => {
      s.delete(IDBKeyRange.upperBound(lo, true));
      return s.delete(IDBKeyRange.lowerBound(hi, true));
    });
  }
  // the stored rows of the files: Map name -> row (a missing file is left out); files: [[name, File], ...]
  async getMany(files) {
    const out = new Map();
    if (!files.length) return out;
    await new Promise((ok, no) => {
      const t = this.db.transaction(STORE, 'readonly'), s = t.objectStore(STORE);
      for (const [n, f] of files) {
        const g = s.get(this.key(n, f));
        g.onsuccess = () => { if (g.result && typeof g.result === 'object') out.set(n, g.result); };
      }
      t.oncomplete = ok;
      t.onerror = () => no(t.error);
      t.onabort = () => no(t.error || new Error('IndexedDB transaction aborted'));
    });
    return out;
  }
  // keep a row (written within a second, in one transaction with the others of that second)
  put(name, f, row) {
    if (!row || row.error) return;
    this.pending.set(this.key(name, f), structuredClone(row)); // as it is now: the write comes up to a second later
    if (!this.timer) this.timer = setTimeout(() => this.flush(), 1000);
  }
  flush() {
    clearTimeout(this.timer);
    this.timer = null;
    if (!this.pending.size) return this.flushing;
    const batch = [...this.pending];
    this.pending.clear();
    // a failed write (quota, private mode) only costs a new analysis next time
    this.flushing = this.flushing.then(() => this.req('readwrite', s => { for (const [k, r] of batch) s.put(r, k); })).catch(() => {});
    return this.flushing;
  }
  async count() {
    await this.flush();
    const lo = this.build + SEP;
    return this.req('readonly', s => s.count(IDBKeyRange.bound(lo, lo + TOP)));
  }
  async clear() {
    this.pending.clear();
    clearTimeout(this.timer);
    this.timer = null;
    await this.flushing;
    await this.req('readwrite', s => s.clear());
  }
}
