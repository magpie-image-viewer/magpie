// SPDX-License-Identifier: GPL-3.0-or-later
// web/app/ratings.js - the frame ratings of Rating tools (owner, 2026-12-19: a CSV in the Magpie folder, in the layout
// of the native ratings file). af_viewer.Ratings, parse_rating and rate_snapshot, and field/blurscale.py's rating rules,
// for the browser: rows of the native columns (ratecols.js) appended one per rating, the last row of a path wins, a
// clear is a row with every rating column empty. Where the rows live: web-ratings.csv in the Magpie folder when one is
// chosen (CsvRatings), else IndexedDB (IdbRatings) or memory. The browser has no file paths: the path column holds the
// folder's path as the page names it (backend.js bucket: the opened folder's name and the folders below it) with the
// file name, and a row counts on a file only when its size and date match (rate_same), so frames of one name from
// two cards keep their own ratings. A native viewer does not match these rows to its files by path.
import { RATE_COLS, SCALE_COLS, LEVEL_KEYS, SOURCES, GRADE_KEYS, TAGS, LABEL_TAG_ORDER, SCALE_V, MODEL_FA } from './ratecols.js';

export const FILE = 'web-ratings.csv';
const RATINGS = [...GRADE_KEYS, ...TAGS];

// blurscale.rating_label: the first tag in LABEL_TAG_ORDER, else the grade, else '' (cleared)
export function ratingLabel(grade, tags) {
  for (const t of LABEL_TAG_ORDER) if (tags.includes(t)) return t;
  return grade || '';
}
// blurscale.norm_tags: an array in TAGS order without duplicates, or null when one is unknown; a list or 'a;b'
export function normTags(tags) {
  if (typeof tags === 'string') tags = tags.split(';').filter(Boolean);
  if (!Array.isArray(tags) || !tags.every(t => typeof t === 'string') || !tags.every(t => TAGS.includes(t))) return null;
  return TAGS.filter(t => tags.includes(t));
}
const fin = v => typeof v === 'number' && Number.isFinite(v);
// af_viewer.parse_rating: [grade, tags, focus] or an error text
export function parseRating(q, fr) {
  if (!['grade', 'tags', 'focus'].some(k => k in q)) {
    const r = q.rating || '';
    if (typeof r !== 'string' || (r && !RATINGS.includes(r))) return 'unknown rating';
    return GRADE_KEYS.includes(r) ? [r, [], null] : ['', r ? [r] : [], null];
  }
  const grade = q.grade || '';
  if (typeof grade !== 'string' || (grade && !GRADE_KEYS.includes(grade))) return 'unknown grade';
  const tags = normTags(q.tags || []);
  if (tags === null) return 'unknown tag';
  let fp = q.focus ?? null;
  if (fp !== null) {
    if (!Array.isArray(fp) || fp.length !== 2 || !fp.every(fin)) return 'bad focus point';
    const w0 = Number((fr || {}).img_w), h0 = Number((fr || {}).img_h);
    const w = Number.isFinite(w0) && w0 > 0 ? w0 : 1e5, h = Number.isFinite(h0) && h0 > 0 ? h0 : 1e5;
    if (!(fp[0] >= 0 && fp[0] <= w && fp[1] >= 0 && fp[1] <= h)) return 'focus point outside the frame';
    fp = [fp[0], fp[1]];
  }
  return [grade, tags, fp];
}
// af_viewer.rate_snapshot without the cache row (the browser has no Subject-mode columns): the page's frame row
export function snapshot(fr, q) {
  if (!fr) return null;
  const out = { ...fr };
  if (out.level != null) out.band = out.level;
  for (const [k, v] of Object.entries(fr.levels || {})) if (LEVEL_KEYS.includes(k) && Array.isArray(v) && v.length >= 2) { out['p_' + k] = v[0]; out['band_' + k] = v[1]; }
  out.mode = ['box', 'sub', 'mix'].includes(q.mode) ? q.mode : '';
  out.rmode = q.rmode === 'auto' ? 'auto' : '';
  out.source = SOURCES.includes(q.source) ? q.source : '';
  return out;
}
// Python's round() (half to even), for the focus point's pixel columns
export function pyRound(x) {
  const f = Math.floor(x), d = x - f;
  return d > 0.5 ? f + 1 : d < 0.5 ? f : f % 2 === 0 ? f : f + 1;
}
// Python's str() of a value a frame row holds (the csv module writes str(v)): repr of a float, True / False, lists and
// dicts as Python prints them. A JSON number has no int / float kind: 1.0 is written 1 (a reader parses both the same)
export function pyStr(v) {
  if (v === null || v === undefined) return 'None';
  if (v === true) return 'True';
  if (v === false) return 'False';
  if (typeof v === 'number') return pyNum(v);
  if (typeof v === 'string') return v;
  return pyRepr(v);
}
const EXP = /^(-?[\d.]+)e([+-])(\d+)$/;
function pyNum(v) {
  if (Number.isNaN(v)) return 'nan';
  if (!Number.isFinite(v)) return v > 0 ? 'inf' : '-inf';
  if (Number.isInteger(v) && Math.abs(v) < 1e16) return String(v);
  // the shortest round trip, as Python's repr; Python writes the exponent form below 1e-4 and from 1e16 with two digits
  // at least (1e-07), JavaScript below 1e-6 and from 1e21 (1e-7)
  const a = Math.abs(v), m = EXP.exec(a < 1e-4 || a >= 1e16 ? v.toExponential() : String(v));
  return m ? m[1] + 'e' + m[2] + m[3].padStart(2, '0') : String(v);
}
function pyRepr(v) {
  if (typeof v === 'string') return "'" + v.replace(/\\/g, '\\\\').replace(/'/g, "\\'") + "'";
  if (typeof v === 'number' && !Number.isFinite(v)) return 'None'; // jsonable_tree: NaN as None
  if (Array.isArray(v)) return '[' + v.map(pyRepr).join(', ') + ']';
  if (v && typeof v === 'object') return '{' + Object.entries(v).map(([k, x]) => pyRepr(k) + ': ' + pyRepr(x)).join(', ') + '}';
  return pyStr(v);
}
// a cell: an empty one for a value the frame row lacks, as None; a NaN too (the native rows hold None there: a live
// native viewer writes es of a lost frame empty)
const cell = v => (v === null || v === undefined || (typeof v === 'number' && !Number.isFinite(v)) ? '' : pyStr(v));
// a local time as time.strftime('%Y-%m-%d %H:%M:%S')
export function stamp(d = new Date()) {
  const p = n => String(n).padStart(2, '0');
  return d.getFullYear() + '-' + p(d.getMonth() + 1) + '-' + p(d.getDate()) + ' ' + p(d.getHours()) + ':' + p(d.getMinutes()) + ':' + p(d.getSeconds());
}
// Ratings.add: the row of one rating. path: the folder path and file name; file: the File (size and date); fr: snapshot();
// scale: the Blur scale columns (blurscale.record, SCALE.record natively), empty without
export function makeRow(path, file, grade, tags, focus, shown, fr, scale) {
  fr = fr || {};
  const rating = ratingLabel(grade, tags), i = path.lastIndexOf('/'), dir = path.slice(0, i);
  const own = new Set(['t', 'path', 'dir', 'file', 'size', 'mtime', 'rating', 'shown', 'model', 'grade', 'tags', 'focus_x', 'focus_y']);
  const row = {};
  for (const k of RATE_COLS) if (!own.has(k) && !SCALE_COLS.includes(k)) row[k] = cell(fr[k]);
  for (const k of SCALE_COLS) row[k] = scale && scale[k] !== undefined ? String(scale[k]) : '';
  Object.assign(row, {
    t: stamp(), path, dir: dir.slice(dir.lastIndexOf('/') + 1), file: path.slice(i + 1),
    size: file ? String(file.size) : '', mtime: file ? (file.lastModified / 1000).toFixed(6) : '',
    rating, shown: shown ? '1' : '0', model: MODEL_FA,
    grade: rating ? grade : '', tags: rating ? tags.join(';') : '',
    focus_x: rating && focus ? String(pyRound(focus[0])) : '', focus_y: rating && focus ? String(pyRound(focus[1])) : '',
    scale: SCALE_V,
  });
  return row;
}
// blurscale.row_rating and Ratings.public: the page's view of a row
const num = s => (s === '' || s == null ? NaN : Number(s));
export function rowRating(r) {
  if ((r.scale || 'v1') === 'v1') return ['', [], null];
  let grade = r.grade || '', tags = normTags(r.tags || '') || [];
  if (!grade && !tags.length) { const x = r.rating || ''; [grade, tags] = GRADE_KEYS.includes(x) ? [x, []] : TAGS.includes(x) ? ['', [x]] : ['', []]; }
  const fx = num(r.focus_x), fy = num(r.focus_y);
  return [grade, tags, Number.isFinite(fx) && Number.isFinite(fy) ? [fx, fy] : null];
}
export function publicRow(r) {
  const [grade, tags, fp] = rowRating(r);
  return { rating: r.rating, grade, tags, focus: fp, t: r.t, shown: r.shown, scale: r.scale || 'v1' };
}
// Ratings.rate_same with the recorded size and date: same size, and dates within 2 s or a whole number of hours apart
// up to 14 h (FAT cards keep local time). A row without them cannot be told from another card's file of that name
export function sameFile(r, f) {
  if (!f) return false;
  const sz = r.size;
  if (!(sz && /^\d+$/.test(sz)) || f.size !== Number(sz)) return false;
  const rec = Number(r.mtime);
  if (!r.mtime || !Number.isFinite(rec)) return true;
  const dt = Math.abs(f.lastModified / 1000 - rec), h = dt % 3600;
  return dt <= 2 || (dt <= 50400 && (h <= 2 || 3600 - h <= 2));
}

// the csv module: QUOTE_MINIMAL, \r\n after each row
const q1 = s => (/[",\r\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s);
export const csvLine = vals => vals.map(v => q1(String(v ?? ''))).join(',') + '\r\n';
// rows of a CSV text (arrays of strings); quoted cells may hold commas, quotes and line breaks
export function parseCsv(text) {
  const out = [], n = text.length;
  let row = [], c = '', i = 0, q = false;
  while (i < n) {
    const ch = text[i];
    if (q) {
      if (ch === '"') { if (text[i + 1] === '"') { c += '"'; i += 2; continue; } q = false; i++; continue; }
      c += ch; i++; continue;
    }
    if (ch === '"') { q = true; i++; continue; }
    if (ch === ',') { row.push(c); c = ''; i++; continue; }
    if (ch === '\r' || ch === '\n') { row.push(c); out.push(row); row = []; c = ''; i += ch === '\r' && text[i + 1] === '\n' ? 2 : 1; continue; }
    c += ch; i++;
  }
  if (c !== '' || row.length) { row.push(c); out.push(row); }
  return out;
}
// csv.DictReader: the first row names the columns, a short row leaves the rest empty, a blank line is skipped
export function readRows(text) {
  if (text.charCodeAt(0) === 0xfeff) text = text.slice(1);
  const rows = parseCsv(text);
  if (!rows.length) return { cols: [], rows: [] };
  const cols = rows[0];
  return { cols, rows: rows.slice(1).filter(r => r.length > 1 || r[0] !== '').map(r => Object.fromEntries(cols.map((k, j) => [k, r[j] ?? '']))) };
}

// the stores: rows() in the order written, append(rows)
export class MemRatings {
  constructor() { this.kind = 'memory'; this.r = []; }
  async rows() { return this.r.slice(); }
  async append(rows) { this.r.push(...rows.map(r => ({ ...r }))); }
  async clear() { this.r = []; }
}
// (also the copy log's stores, cull.js: another IndexedDB store, another file name and columns)
export class IdbRatings {
  constructor(db, store = 'ratings') { this.db = db; this.store = store; this.kind = 'browser'; }
  tx(mode, fn) {
    return new Promise((ok, no) => {
      const t = this.db.transaction(this.store, mode), r = fn(t.objectStore(this.store));
      t.oncomplete = () => ok(r && r.result);
      t.onerror = () => no(t.error);
      t.onabort = () => no(t.error || new Error('IndexedDB transaction aborted'));
    });
  }
  async rows() { return (await this.tx('readonly', s => s.getAll())) || []; }
  async append(rows) { await this.tx('readwrite', s => { for (const r of rows) s.add(r); }); }
  async clear() { await this.tx('readwrite', s => s.clear()); }
}
// web-ratings.csv in the Magpie folder: appended under one lock of this browser (two tabs on one folder keep both
// their rows). A file without the path and rating columns is refused; a header without a newer column gets it (the
// whole file written once, as Ratings._extend_header); a last line without its newline gets one first
export class CsvRatings {
  // file, cols: the file name and its columns; need: the columns a file of this kind must have; what: its kind, for the error
  constructor(dir, { file = FILE, cols = RATE_COLS, need = ['path', 'rating'], what = 'ratings' } = {}) { Object.assign(this, { dir, file, cols, need, what }); this.kind = 'folder'; }
  locked(fn) { return typeof navigator !== 'undefined' && navigator.locks ? navigator.locks.request('magpie-web-' + this.file, fn) : fn(); }
  async text() {
    try { return await (await (await this.dir.getFileHandle(this.file)).getFile()).text(); } catch (e) { if (e && e.name === 'NotFoundError') return ''; throw e; }
  }
  check(cols) { if (!this.need.every(k => cols.includes(k))) throw new Error(this.file + ' in the Magpie folder is not a ' + this.what + ' file (no ' + this.need.join(' and ') + ' columns)'); }
  async rows() { const t = await this.text(), r = readRows(t); if (t) this.check(r.cols); return r.rows; }
  async append(rows) {
    if (!rows.length) return;
    await this.locked(async () => {
      const h = await this.dir.getFileHandle(this.file, { create: true }), f = await h.getFile(), text = f.size ? await f.text() : '';
      let cols = this.cols, head = '', pre = '', whole = null;
      if (text) {
        const nl = text.indexOf('\n'), first = parseCsv(nl < 0 ? text : text.slice(0, nl + 1))[0] || [];
        this.check(first);
        const miss = this.cols.filter(k => !first.includes(k));
        cols = [...first, ...miss];
        if (!/\n$/.test(text)) pre = '\r\n';
        if (miss.length) whole = csvLine(cols) + (nl < 0 ? '' : text.slice(nl + 1)) + pre;
      } else head = csvLine(cols);
      const body = rows.map(r => csvLine(cols.map(k => r[k] ?? ''))).join('');
      if (whole !== null) { const w = await h.createWritable(); await w.write(whole + body); await w.close(); return; }
      const w = await h.createWritable({ keepExistingData: true });
      await w.seek(f.size);
      await w.write(pre + head + body);
      await w.close();
    });
  }
}

// the last row of each path, in the order written (what a move to another store takes along)
export function lastRows(rows) {
  const m = new Map();
  for (const r of rows) { m.delete(r.path); m.set(r.path, r); }
  return [...m.values()];
}
export function memPrefs() { let v = null; return { get: () => v, set: x => { v = x; } }; }

// rows in one store at a time, moved along when the store changes; rows leave IndexedDB when they move into a folder,
// as the marks do (store.js SwitchStore.use). keep(rows): what a move takes along (all of them: a log)
export class RowLog {
  constructor(cur, keep = rows => rows) { this.cur = cur; this.keep = keep; }
  get kind() { return this.cur.kind; }
  async use(next) {
    if (next === this.cur) return;
    const prev = this.cur;
    await next.append(this.keep(await prev.rows()));
    this.cur = next;
    if (prev.kind === 'browser' && next.kind === 'folder') await prev.clear();
  }
  async rows() { return this.cur.rows(); }
  async add(row) { await this.cur.append([row]); return row; }
}

// what the backend holds: the current store and the Rating tools setting (prefs: get / set of the saved choice)
export class Ratings {
  constructor(cur, prefs) { this.cur = cur; this.prefs = prefs || memPrefs(); }
  get kind() { return this.cur.kind; }
  // switch to another store, taking the current ratings along (the last row of each path: what the page shows); rows
  // leave IndexedDB when they move into a folder, as the marks do (store.js SwitchStore.use)
  async use(next) {
    if (next === this.cur) return;
    const prev = this.cur;
    await next.append(lastRows(await prev.rows()));
    this.cur = next;
    if (prev.kind === 'browser' && next.kind === 'folder') await prev.clear();
  }
  async last() { const m = new Map(); for (const r of await this.cur.rows()) m.set(r.path, r); return m; }
  async rated() { let n = 0; for (const r of (await this.last()).values()) if (r.rating) n++; return n; }
  // Ratings.tools: a saved choice wins; without one the tools are on when a rating is stored
  async tools() {
    const v = this.prefs.get(), n = await this.rated(), set = typeof v === 'boolean' ? v : null;
    return { on: set === null ? n > 0 : set, setting: set, rated: n };
  }
  setTools(on) { this.prefs.set(on); }
  // Ratings.folder: {file name: publicRow} of the rated files of a folder. base: the folder's path in the path column;
  // files: [[name, File]]
  async folder(base, files) {
    const last = await this.last(), out = {};
    for (const [n, f] of files) { const r = last.get(base + '/' + n); if (r && r.rating && sameFile(r, f)) out[n] = publicRow(r); }
    return out;
  }
  async add(row) { await this.cur.append([row]); return row; }
}
