// SPDX-License-Identifier: GPL-3.0-or-later
// web/app/sessionlog.js - the session log of the browser version (field/sessionlog.py's records, kept in IndexedDB;
// owner, 2026-12-19: "kept in browser storage with an export button"). One session per page load, named as native
// names its files (session-<YYYYmmdd-HHMMSS>-<id>.jsonl, the id a random number in place of the process id); every
// record is {t: local ISO time with ms, ms: since the page started, src: 'server' (the backend) or 'client' (the page),
// kind, ...fields}, line numbers n from 0. The newest KEEP sessions are kept. The list of sessions (name, size in
// bytes of their JSON lines, mtime in s) lives in localStorage, the records in the IndexedDB store 'logs' under the
// key [name, n]. The log page (log.html) reads them through web/app/logboot.js; nothing here raises into a caller.
export const KEEP = 30, SLOW_MS = 500, READ_MAX = 5000, BATCH_MAX = 2000;
export const NAME_RE = /^session-\d{8}-\d{6}-\d+\.jsonl$/;
const LIST = 'magpie-web-logs';
const p2 = n => String(n).padStart(2, '0');
export const localIso = d => `${d.getFullYear()}-${p2(d.getMonth() + 1)}-${p2(d.getDate())}T${p2(d.getHours())}:${p2(d.getMinutes())}:${p2(d.getSeconds())}.${String(d.getMilliseconds()).padStart(3, '0')}`;
// field/sessionlog._clean: what JSON cannot hold becomes null
const clean = v => (typeof v === 'number' ? (Number.isFinite(v) ? v : null) : v === undefined ? null : v);
const list = () => { try { return JSON.parse(localStorage.getItem(LIST) || '[]'); } catch (e) { return []; } };
const keep = l => { try { localStorage.setItem(LIST, JSON.stringify(l)); } catch (e) { /* no storage */ } };
const range = name => IDBKeyRange.bound([name, 0], [name, Infinity]);
const req = r => new Promise((ok, no) => { r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error); });

export class SessionLog {
  constructor(db, startup = {}) {
    const d = new Date();
    this.db = db;
    this.t0 = performance.now();
    this.n = 0;
    this.size = 0;
    this.name = `session-${d.getFullYear()}${p2(d.getMonth() + 1)}${p2(d.getDate())}-${p2(d.getHours())}${p2(d.getMinutes())}${p2(d.getSeconds())}-${Math.floor(Math.random() * 1e6)}.jsonl`;
    this.chain = Promise.resolve();
    this.prune();
    this.event('startup', { browser: true, ...startup });
  }
  line(src, kind, fields) {
    const rec = { t: fields._t || localIso(new Date()), ms: Math.round(10 * (performance.now() - this.t0)) / 10, src, kind: String(kind).slice(0, 40) };
    for (const [k, v] of Object.entries(fields)) if (k !== '_t' && !(k in rec)) rec[k] = clean(v);
    return rec;
  }
  write(recs) {
    if (!recs.length || !this.db) return;
    const first = this.n;
    this.n += recs.length;
    for (const r of recs) this.size += JSON.stringify(r).length + 1;
    const l = list().filter(e => e.name !== this.name);
    l.push({ name: this.name, size: this.size, mtime: Date.now() / 1000 });
    keep(l);
    this.chain = this.chain.then(() => new Promise(ok => {
      try {
        const tx = this.db.transaction('logs', 'readwrite'), st = tx.objectStore('logs');
        recs.forEach((r, i) => st.put(r, [this.name, first + i]));
        tx.oncomplete = tx.onerror = tx.onabort = () => ok();
      } catch (e) { ok(); }
    }));
  }
  event(kind, fields = {}) { try { this.write([this.line('server', kind, { ...fields })]); } catch (e) { /* never into the caller */ } }
  // field/sessionlog.client: the page's batch; t (the page's time) kept as ct, at the arrival time
  client(batch) {
    try {
      const recs = [];
      for (const r of (Array.isArray(batch) ? batch : []).slice(0, BATCH_MAX)) {
        if (!r || typeof r !== 'object' || !r.kind) continue;
        const f = {};
        for (const [k, v] of Object.entries(r)) if (!['kind', 't', 'ms', 'src', 'at'].includes(k)) f[k] = v;
        f.at = localIso(new Date());
        if ('t' in r) {
          f.ct = r.t;
          const d = new Date(r.t);
          if (!Number.isNaN(d.getTime())) f._t = localIso(d);
        }
        recs.push(this.line('client', r.kind, f));
      }
      this.write(recs);
      return recs.length;
    } catch (e) { return 0; }
  }
  // field/sessionlog.http_done: a failed (status >= 400) or slow (> SLOW_MS) backend request
  http(method, url, status, ms) {
    if (!(status >= 400 || ms > SLOW_MS)) return;
    this.event('http', { method, endpoint: String(url).split('?')[0], status, dur_ms: Math.round(ms * 10) / 10, slow: ms > SLOW_MS });
  }
  prune() {
    const l = list().sort((a, b) => b.mtime - a.mtime), drop = l.slice(KEEP - 1);
    if (!drop.length) return;
    keep(l.slice(0, KEEP - 1));
    this.chain = this.chain.then(() => new Promise(ok => {
      try {
        const tx = this.db.transaction('logs', 'readwrite');
        for (const e of drop) tx.objectStore('logs').delete(range(e.name));
        tx.oncomplete = tx.onerror = tx.onabort = () => ok();
      } catch (e) { ok(); }
    }));
  }
}

// the readers (GET /api/sessionlogs, /api/sessionlog), for the viewer's backend and the log page
export function files(current = '') {
  return list().sort((a, b) => b.mtime - a.mtime).map(e => ({ ...e, current: e.name === current }));
}
export async function read(db, name, since = 0, limit = READ_MAX) {
  const e = list().find(x => x.name === name);
  if (!db || typeof name !== 'string' || !NAME_RE.test(name) || !e) return null;
  since = Math.max(0, Math.floor(Number(since) || 0));
  limit = Math.max(0, Math.min(READ_MAX, Math.floor(limit == null ? READ_MAX : Number(limit))));
  const tx = db.transaction('logs', 'readonly'), st = tx.objectStore('logs');
  const keys = await req(st.getAllKeys(IDBKeyRange.bound([name, since], [name, Infinity]), limit));
  const vals = await req(st.getAll(IDBKeyRange.bound([name, since], [name, Infinity]), limit));
  const records = vals.map((r, i) => ({ ...r, n: keys[i][1] }));
  const next = records.length ? records[records.length - 1].n + 1 : since;
  return { file: name, records, next, size: e.size };
}
// the whole session as JSON lines (the Export button of the log page)
export async function exportText(db, name) {
  let out = '', since = 0;
  for (;;) {
    const r = await read(db, name, since);
    if (!r || !r.records.length) break;
    out += r.records.map(({ n, ...x }) => JSON.stringify(x)).join('\n') + '\n';
    since = r.next;
  }
  return out;
}
