// SPDX-License-Identifier: GPL-3.0-or-later
// web/app/backend.js - the /api routes of the viewer page answered in the browser: the part of af_viewer.py the
// Library and the Image view need, on folders the user opened (sources.js) and the engine workers (pool.js).
// handle({method, url, body}) -> {status, headers, body, own}; own: the body is not kept here (it may be transferred). The
// frame rows carry the metadata (rows.js), the first-pass readings (the engine workers) and the Fusion Score (score.js,
// on the page's thread over the whole folder: the noise chain pools frames and the rank reads the burst).
import { frameRow } from './rows.js';
import { group, summarise } from './bursts.js';
import { scoreRows } from './score.js';
import { annotate as precapOf } from './precap.js';
import { analyse, verdicts, summariseMore, subjectFill } from './burstcols.js';
import { build as libRows, mapNumbers, mergedOf, rawWhy, describe as rgdDescribe, noiseMax, overNoiseOf, OVERNOISE_WHY } from './librows.js';
import * as DP from './debugpkg.js';
import { zipBlob } from './copypicks.js';
import * as HEAT from './heat.js';
import { files as slFiles, read as slRead, exportText as slExport } from './sessionlog.js';
import { Ratings, MemRatings, RowLog, parseRating, snapshot, makeRow, memPrefs } from './ratings.js';
import { Cull, MemFolders, CullError } from './cull.js';
import * as BS from './blurscale.js';
import * as SW from './swatch.js';
import * as NZ from './noise.js';
import { parseBox, chunkOf, bands, assemble, features as fmFeatures, asJson as fmJson, stackOf, burstRows, SHARP_P } from './focusmap.js';
export const WORKERS_KEY = 'magpie-web-workers'; // localStorage: the Analysis workers count

// first-pass columns the native /api/folder reply does not carry (af_viewer.py FRAME_COLS): kept in the stored row for
// the next steps, left out of the page's rows
const ROW_ONLY = ['box_es25', 'box_es40', 'box_es60', 'ring_es25', 'ring_es40', 'ring_es60', 'box_mb_dir', 'box_es_dirs',
  'box_lapn', 'ring_lapn', 'box_mean', 'box_std', 'box_px', 'mbox', 'gdesc', 'bdesc', 'cols_why',
  // the RAW half (step 2b): the readings the score reads, not in the native reply (af_viewer.py FRAME_COLS carries
  // raw_gate, raw_why and raw_ew_*)
  'lum_r2post', 'lum_z2_log10', 'raw_dec', 'raw_gv', 'raw_a', 'raw_a_se', 'raw_bins', 'raw_mw', 'raw_bg', 'raw_full',
  'raw_contam', 'raw_nbits', 'raw_td', 'raw_cx', 'raw_cut',
  // the RAW Box (step 2b-2, rawgate.box_features; the reply carries rb_noise_sigma)
  'rb_rc', 'rb_es_c50', 'rb_es_n50', 'rb_ob_q25', 'rb_ob_med', 'rb_ob_n', 'rb_tiles_c', 'rb_hf_n', 'rb_tx_ok', 'rb_p_tex',
  'rb_es_q75', 'rb_tiles', 'rb_es_q75_2p', 'rb_ms',
  // the sensor crop of the embedded JPEG and the sensor size (crxfast's info: cleft, ctop, cwidth, cheight, raw_width,
  // raw_height), for the areas of the Library View's rows (rawcrop.info: crop, sensor)
  'raw_geom'];
// the Blur Meter columns of a frame row (af_viewer.py BLUR_COLS)
const BLUR_COLS = ['blur_px', 'blur_dir', 'blur_lvl', 'blur_la', 'blur_lc', 'blur_tiles', 'blur_max', 'blur_region', 'blur_meas', 'blur_cap'];

const LEVELS = ['sharp', 'likely', 'soft', 'verysoft']; // field/merged.py LEVELS
const BANDS = [74, 45, 28]; // S cut-offs of the levels, field/merged.py
const RAW_VIEWS = ['raw', 'rawv'];
const UNSCORED = 'not scored: the scoring module did not load';
// the scored columns a frame row of the native reply carries (af_viewer.py FRAME_COLS) that score.js writes; fa_level
// stays in the stored row only
const NOT_SERVED = ['fa_level', 'pc_on', 'pm_gap', 'RFLensType']; // precap's inputs and the es reference's lens key: not served natively

const json = (obj, status = 200) => ({ status, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(obj) });
const text = (s, status) => ({ status, headers: { 'Content-Type': 'text/plain; charset=utf-8' }, body: s });
// a stored mark's key: the file name with its size and date, so a file of the same name on another card (R52_xxxx
// names repeat) or a changed file does not get it
const markKey = (name, f) => name + '|' + (f ? f.size + ':' + f.lastModified : '');
const hash = s => { let h = 2166136261 >>> 0; for (let i = 0; i < s.length; i++) h = Math.imul(h ^ s.charCodeAt(i), 16777619) >>> 0; return h.toString(16).padStart(8, '0'); };

class LRU {
  constructor(n) { this.n = n; this.m = new Map(); }
  get(k, make) {
    if (this.m.has(k)) { const v = this.m.get(k); this.m.delete(k); this.m.set(k, v); return v; }
    const v = make();
    this.m.set(k, v);
    if (this.m.size > this.n) this.m.delete(this.m.keys().next().value);
    Promise.resolve(v).catch(() => this.m.delete(k)); // a failure is not kept
    return v;
  }
}

// the view of a /api/libview* query: {r (worker.js libview), m (the mode shown), asked, first (why the asked mode had
// nothing), ...} or {reply, status} for an answer without a view. json: the JSON route (the fallback chain box, then the
// image centre; the layer and atlas URLs resolve exactly the mode they name, under the key of the file they were made on)
async function lvOf(q, isJson) {
  const p = q.p || '', i = p.lastIndexOf('/'), d = p.slice(0, i), name = p.slice(i + 1);
  if (!d || !this.folders.has(d)) return { reply: { error: 'not under a root' }, status: 403 };
  const st = this.folders.get(d);
  await st.listed;
  const f = st.handles.get(name);
  if (!f) return { reply: { error: 'not under a root' }, status: 403 };
  const key = st.fv[name], backend = 'cpp';
  if (!isJson && q.k !== key) return { reply: { unavailable: 'the file or the selected subject changed; reload the view' } };
  if (isJson && q.blind === '1') return { reply: { unavailable: 'hidden while scores are hidden (blind rating)', blind: true, backend } };
  const row = st.rows.get(name);
  if (!row || row.error) return { reply: { unavailable: row ? 'the analysis could not read this frame' : 'not analysed yet', backend, retry: !row } };
  const dec = /\.cr3$/i.test(name) ? 'raw' : 'jpeg';
  let asked = q.mode === 'centre' ? 'centre' : q.mode === 'subject' || q.mode === 'afsub' ? q.mode : 'box';
  if (asked !== 'box' && asked !== 'centre') // no subject reading in the browser (no detector): as native, no fallback
    return { reply: { unavailable: 'no subject reading: subject detection is not available in the browser', backend, asked, library: true } };
  // a J5 row (its JPEG box measured): the contrast p of the box (the scored row's merged_inputs fa_p) for the stored block
  let fxp;
  if (row.lib_skip === 0) { const sc = await this.scorer, g = sc ? this.grouped(st, sc) : null; fxp = g?.fx.get(name)?.p; }
  const chain = isJson && asked === 'box' ? ['box', 'centre'] : [asked];
  let first = null;
  for (const m of chain) {
    const ck = `${p}:${key}|${m}|${dec}`, cached = this.lviews.m.has(ck);
    const r = await this.lviews.get(ck, () => {
      const pr = this.engine.run('libview', f, { row: lvRow(row, fxp), dec, centre: m === 'centre' });
      pr.then(x => { pr.res = x; }, () => {}); // read by the rows route (map numbers) without waiting
      return pr;
    });
    if (r.why) { first = first || r.why; continue; }
    const ms = (m === 'box' ? '' : '&mode=centre') + (dec === 'raw' ? '&dec=raw' : '');
    return { r, m, asked, first, p, name, st, row, key, ms, cached };
  }
  return { reply: { unavailable: first, backend, asked, library: true } };
}

// Python's float() of a query value (NaN when it raises): digits with single underscores between them, inf, nan
function pyFloat(v) {
  if (typeof v !== 'string') return NaN;
  const t = v.trim(), d = '\\d(?:_?\\d)*';
  if (/^[+-]?(inf|infinity|nan)$/i.test(t)) return /nan/i.test(t) ? NaN : t[0] === '-' ? -Infinity : Infinity;
  return new RegExp(`^[+-]?(${d}(\\.(${d})?)?|\\.${d})([eE][+-]?${d})?$`).test(t) ? Number(t.replace(/_/g, '')) : NaN;
}

// the row the Inspector's worker gets: with the box's contrast p of a J5 row (libview.js stored), as an own key (the row's
// _fx is not enumerable and a worker message would drop it)
const lvRow = (row, p) => (p === undefined ? row : { ...row, _fx: { p } });

export class Backend {
  // sources: the Sources of sources.js; engine: {run(op, file, opts) -> Promise<result>, size}; store: marks etc.
  // The Blur Meter (the native Motion switch) is not ported (owner, 2026-12-08: "Motion blur - let's not bother with
  // porting or exposing it at all at the moment"): the frame rows carry its columns empty, as the native reply does
  // with the switch off (its default), and /api/blurmeter answers off
  // scorer: a promise of score.js's scorer (loadScorer), or null; a scorer that fails to load leaves the frames unrated
  // rows: a RowCache (rowcache.js) that keeps the first-pass rows between loads, or null (none kept)
  // the reply of /api/workers in the shape of the native one (af_viewer: workers_state), the count only
  workers() {
    const e = this.engine, n = e.size, mb = e.heap ? Math.round(e.heap / 1048576) : '?';
    return { n, active: n, pool: n, busy: 0, size: n, usable: e.max || n, default: e.dflt || n, forced: null, mb_per_worker: mb, auto: { on: false, n }, measure: { state: 'idle', trying: null, elapsed: 0, budget: 0, result: null } };
  }
  // log: a SessionLog (sessionlog.js) or null (the log routes answer empty)
  // scalePrefs: {get, set} of the Blur scale settings (blurscale.js settings(); localStorage in the page)
  constructor({ sources, engine, store, scorer = null, rows = null, log = null, ratings = null, cull = null, scalePrefs = null, boot = Date.now().toString(16) }) {
    Object.assign(this, { sources, engine, store, rows, log, boot });
    this.scalePrefs = scalePrefs || memPrefs();
    this.ratings = ratings || new Ratings(new MemRatings()); // ratings.js: Rating tools
    this.cull = cull || new Cull({ folders: new MemFolders(), log: new RowLog(new MemRatings()) }); // cull.js: Copy to folder
    this.scorer = Promise.resolve(scorer).catch(e => { this.scoreErr = String((e && e.message) || e); return null; });
    this.folders = new Map();
    this.thumbs = new LRU(4000);
    this.prvws = new LRU(200);
    this.fulls = new LRU(4);
    this.heats = new LRU(24); // the rows' heat (libheat MAX_HEAT), ok replies only
    this.lviews = new LRU(6); // the Inspector's views (af_viewer LIBVIEW and ATLAS): the reply body and its PNGs
    this.fmaps = new LRU(128); // the focus maps of the last frames (af_viewer FOCUSMAPS and STACKMAPS; display only)
    this.swRefs = new LRU(16); // the Blur scale's reference crops and patterns (af_viewer BlurScale.refs) and swatch PNGs
    this.swPngs = new LRU(256);
    this.swModels = new LRU(64); // frame signature -> its noise model or null (af_viewer BlurScale.models)
    this.swWhites = new LRU(16); // (frame signature, size) -> the white noise of the frame's grain (BlurScale.whites)
  }
  // af_viewer BlurScale.noise_model: the matched noise model of the frame of x (scaleOf), measured by an engine worker
  // around its AF box (the image centre without one), or null when it cannot be measured
  noiseOf(x) {
    return this.swModels.get(`${x.d}/${x.name}:${x.st.fv[x.name]}`, async () => {
      const fr = x.fmap.get(x.name) || {}, v = typeof fr.fa_sn === 'number' ? fr.fa_sn : pyFloat(fr.fa_sn);
      try {
        const r = await this.engine.run('noise', x.st.handles.get(x.name), { box: parseBox(fr.af_boxes), sn: Number.isFinite(v) && v > 0 ? v : null, orientation: fr.Orientation });
        if (r.why) throw new Error(r.why);
        return r.model;
      } catch (e) {
        console.warn('[scale] noise model of ' + x.name + ' failed: ' + ((e && e.message) || e));
        return null;
      }
    });
  }
  // af_viewer BlurScale.swatch: one swatch PNG of reference key (pattern:NAME or a frame of x, scaleOf) of size px
  // blurred by a disc of diameter dia px; tx: the frame on screen (scaleOf), whose noise the swatch gets (null: clean)
  swatch(key, x, size, dia, tx = null) {
    const tag = key.startsWith('pattern:') ? key : key + ':' + x.st.fv[x.name];
    const lin = this.swRefs.get(tag + '|' + size, async () => {
      if (key.startsWith('pattern:')) return SW.pattern(key.slice(8), size);
      const fr = x.fmap.get(x.name) || {};
      if (fr.error) throw Object.assign(new Error(x.name + ' was not analysed: it cannot be the blur reference'), { status: 404 });
      const box = parseBox(fr.af_boxes);
      if (!box) throw Object.assign(new Error(x.name + ' has no AF box'), { status: 404 });
      const n = size + 2 * BS.PAD, r = await this.engine.run('region', x.st.handles.get(x.name), { box, n, halfMax: 640 });
      if (r.why) throw new Error(r.why);
      return SW.cropReference({ rgb: new Uint8Array(r.rgb), width: r.width, height: r.height, rx0: r.rx0, ry0: r.ry0 }, box, size, fr.Orientation);
    });
    const ts = tx ? `${tx.d}/${tx.name}:${tx.st.fv[tx.name]}` : '';
    return this.swPngs.get(`${tag}|${size}|${BS.roundN(dia, 3)}|${ts}`, async () => {
      const { lin: l, n } = await lin, mt = tx ? await this.noiseOf(tx) : null;
      if (!mt) return SW.png(SW.swatchRgb(l, n, dia, size), size, size);
      // the seed as native's: int(sha1(the frame signature)[:8], 16)
      const white = await this.swWhites.get(ts + '|' + size, async () => NZ.whiteNoise(size, await NZ.seedOf(ts)));
      const mr = key.startsWith('pattern:') ? null : await this.noiseOf(x);
      return SW.png(NZ.addNoise(SW.swatchRgb(l, n, dia, size, { float: true }), size, dia, { white, target: mt, ref: mr }), size, size);
    });
  }

  async handle({ method = 'GET', url, body }) {
    const u = new URL(url, 'http://x'), q = Object.fromEntries(u.searchParams), path = u.pathname;
    try {
      const fn = (method === 'POST' ? this.post : this.get)[path];
      if (fn) return await fn.call(this, q, body);
      return json({ error: `${path} is not available in the browser yet` }, 404);
    } catch (e) {
      return json({ error: String((e && e.message) || e) }, e && e.status ? e.status : 500);
    }
  }

  // ---- Prepare all roots (af_viewer Store.prepare_state / prepare_roots) ----
  prepareState() {
    const j = this.prep || { state: 'idle', folders: 0, total: 0, done: 0, skipped: 0, errors: [], current: '' };
    const { stop, ...out } = j;
    return { ...out, errors: [...j.errors] };
  }
  prepareRoots(cancel = false) {
    if (cancel) { if (this.prep) this.prep.stop = true; return this.prepareState(); }
    if (this.prep && ['scanning', 'running'].includes(this.prep.state)) return this.prepareState();
    const job = (this.prep = { state: 'scanning', folders: 0, total: 0, done: 0, skipped: 0, errors: [], current: '', stop: false });
    const wait = ms => new Promise(ok => setTimeout(ok, ms));
    (async () => {
      try {
        const dirs = (await this.tree()).filter(r => r.n).map(r => r.path);
        Object.assign(job, { state: 'running', total: dirs.length });
        for (const d of dirs) {
          if (job.stop) return;
          job.current = d;
          const st = this.folder(d);
          await st.listed;
          while (st.state === 'running') { if (job.stop) return; await wait(200); }
          if (st.err) job.errors.push(d + ': ' + st.err);
          job.done += st.files.length;
          job.folders++;
        }
      } catch (e) {
        job.errors.push(String((e && e.message) || e));
      } finally {
        job.state = job.stop ? 'cancelled' : job.errors.length ? 'error' : 'done';
        job.current = '';
      }
    })();
    return this.prepareState();
  }

  // ---- folders ----
  rootPaths() { return this.sources.list().map(s => s.path); }
  async tree() {
    const dirs = [];
    for (const s of this.sources.list()) {
      const walk = async (rel, depth) => {
        const ents = await s.entries(rel);
        const raws = ents.filter(e => e.kind === 'file' && /\.cr3$/i.test(e.name) && !e.name.startsWith('.'));
        const subs = ents.filter(e => e.kind === 'dir' && !e.name.startsWith('.')).sort((a, b) => (a.name.toLowerCase() < b.name.toLowerCase() ? -1 : a.name.toLowerCase() > b.name.toLowerCase() ? 1 : 0));
        const me = { n: raws.length, raw: raws.length, sub: raws.length, raw_sub: raws.length, more: false, path: s.join(rel), name: depth ? rel[rel.length - 1] : s.path, depth };
        const kids = [];
        for (const d of subs) kids.push(...(await walk([...rel, d.name], depth + 1)));
        for (const k of kids) if (k.depth === depth + 1) (me.sub += k.sub), (me.raw_sub += k.raw_sub);
        return me.raw_sub ? [me, ...kids] : [];
      };
      dirs.push(...(await walk([], 0)));
    }
    return dirs;
  }

  folder(d) {
    let st = this.folders.get(d);
    if (st) return st;
    const { source, rel } = this.sources.resolve(d);
    // frev: the rev at which each frame's row last changed, orev: the rev of the last change of the frame order (the
    // page's /api/folder?since=R deltas, as af_viewer.py)
    st = { dir: d, state: 'running', done: 0, total: 0, err: null, rev: 1, rows: new Map(), files: [], fv: {}, cache: null, frev: new Map(), sent: new Map(), orev: 0, order: '' };
    this.folders.set(d, st);
    st.listed = (async () => {
      const ents = await source.entries(rel);
      st.files = ents.filter(e => e.kind === 'file' && /\.cr3$/i.test(e.name) && !e.name.startsWith('.')).map(e => e.name).sort();
      st.total = st.files.length;
      st.handles = new Map();
      await Promise.all(st.files.map(async n => {
        const f = await source.file([...rel, n]);
        st.handles.set(n, f);
        st.fv[n] = hash(`${d}/${n}:${f.size}:${f.lastModified}`);
      }));
    })();
    st.ready = (async () => {
      await st.listed;
      // rows analysed before (by this build, of the same files) are not analysed again
      const stored = this.rows ? await this.rows.getMany(st.files.map(n => [n, st.handles.get(n)])).catch(() => new Map()) : new Map();
      for (const [n, row] of stored) st.rows.set(n, row);
      st.done += stored.size; st.stored = stored.size;
      if (stored.size) (st.rev++, st.cache = null);
      const todo = st.files.filter(n => !stored.has(n));
      let next = 0;
      const work = async () => {
        while (next < todo.length && !st.cancelled) {
          const n = todo[next++];
          try {
            const r = await this.engine.run('meta', st.handles.get(n), { frame: true });
            if (!r.img) throw new Error(r.imgWhy || 'no full-size JPEG');
            // the metadata columns, then the JPEG half of the native first pass (step 2a) and its RAW half for a
            // single-box frame (step 2b; the rating comes later)
            const row = frameRow(n, r.meta || {}, r.img[0], r.img[1]);
            if (r.pc) Object.assign(row, r.pc);
            row.box_backend = 'cpp'; // the box readings are sharplib's (the native viewer's only backend)
            if (r.cols) Object.assign(row, r.cols);
            else if (r.colsWhy) row.cols_why = r.colsWhy;
            const inf = r.info;
            if (inf && inf.cwidth && inf.cheight) row.raw_geom = [inf.cleft, inf.ctop, inf.cwidth, inf.cheight, inf.raw_width, inf.raw_height];
            if (r.raw) Object.assign(row, r.raw);
            else if (r.rawWhy) Object.assign(row, { raw_gate: 'fail', raw_why: 'no RAW reading: ' + r.rawWhy });
            // the JPEG box of a frame with no RAW Box (the J5 fallback, worker.js). A box the library refuses: native's
            // finish_box raises there (cppmodel.legacy_fa on empty features, KeyError) and stores an error row; so does this
            if (r.jbox) Object.assign(row, r.jbox);
            else if (r.jboxWhy === 'small') row.error = 'the AF box is too small for the JPEG box measure (under 32 px)';
            else if (r.jboxWhy) row.cols_why = 'the JPEG box: ' + r.jboxWhy;
            st.rows.set(n, row);
            if (this.rows) this.rows.put(n, st.handles.get(n), row);
          } catch (e) {
            st.rows.set(n, { file: n, error: 'unreadable', note: String((e && e.message) || e) });
          }
          st.done++; st.rev++; st.cache = null;
        }
      };
      // as many loops as the pool can grow to: the pool's size is the limit, so a new worker count applies at once
      await Promise.all(Array.from({ length: Math.max(1, this.engine.max || this.engine.size) }, work));
      if (this.rows) this.rows.flush();
      st.state = 'done'; st.rev++; st.cache = null;
    })().catch(e => { st.state = 'error'; st.err = String((e && e.message) || e); st.rev++; });
    return st;
  }

  // the folder's frames and bursts as the reply serves them, scored (sc: the scorer, null: unrated)
  grouped(st, sc) {
    if (st.cache) return st.cache;
    const ok = [...st.rows.values()].filter(r => !r.error), bad = [...st.rows.values()].filter(r => r.error);
    const g = group(ok, st.dir);
    analyse(g); // burst.analyse: box behaviour, focus distance, the es references
    const extra = sc ? scoreRows(sc, g) : null;
    if (!sc) for (const r of g) Object.assign(r, { rank: null, n_ranked: 0, mg_why: UNSCORED });
    verdicts(g);
    for (const r of g) subjectFill(r);
    const sums = summarise(g), size = new Map(sums.map(b => [b.burst, b.n])), pcs = precapOf(g);
    summariseMore(g, sums);
    const frames = g.map((r, i) => {
      const o = { ...r };
      delete o._ts;
      for (const k of ROW_ONLY) delete o[k];
      for (const k of NOT_SERVED) delete o[k];
      for (const k of BLUR_COLS) o[k] = null; // the native reply with the Motion switch off (af_viewer.py BLUR_COLS)
      return Object.assign(o, { n: size.get(r.burst), sources: [], precap: pcs[i], sj: null });
    });
    for (const b of sums) Object.assign(b, extra ? extra.get(b.burst) : { best: null });
    st.cache = { frames: frames.concat(bad), bursts: sums, fx: new Map(g.map(r => [r.file, r._fx])) };
    // a row that changed (its own reading, or its burst after a regrouping) gets the current rev
    for (const r of st.cache.frames) { const s = JSON.stringify(r); if (st.sent.get(r.file) !== s) st.sent.set(r.file, s), st.frev.set(r.file, st.rev); }
    const order = st.cache.frames.map(r => r.file).join('/');
    if (order !== st.order) (st.order = order), (st.orev = st.rev);
    return st.cache;
  }

  // the Caches section of Settings (af_viewer.caches_info): what the browser version keeps
  async caches() {
    const saved = this.rows ? await this.rows.count().catch(() => null) : null;
    let mem = 0;
    for (const st of this.folders.values()) mem += st.rows.size;
    return [
      {
        id: 'focus', name: 'Focus results',
        what: 'The analysis of every frame, kept in this browser so a reopened folder is not analysed again. ' +
          'Reset drops the results and analyses the open folder again from the start.',
        where: this.rows ? 'this browser and memory' : 'memory',
        entries: (saved == null ? '' : saved + ' frames saved, ') + mem + ' frames in memory', bytes: null,
        buttons: [{ id: 'focus', label: 'Reset', tip: 'Drop the focus results and analyse the open folder again',
          confirm: 'Reset focus results?\n\nEvery analysed frame is dropped (memory and this browser) and the open folder is analysed again from the start. A pass that runs now is cancelled.' }],
      },
      {
        id: 'previews', name: 'Previews',
        what: 'Thumbnails, preview images and full images of the last frames', where: 'memory',
        entries: `${this.thumbs.m.size} thumbnails, ${this.prvws.m.size} previews, ${this.fulls.m.size} full images`, bytes: null,
        buttons: [{ id: 'previews', label: 'Reset', tip: 'Drop the thumbnails, previews and full images', confirm: '' }],
      },
    ];
  }

  status(st) {
    return {
      dir: st.dir, state: st.state, done: st.done, total: st.total, err: st.err, rev: st.rev, boot: this.boot,
      det: { mode: 'off', reason: 'not available in the browser yet' },
      box: { state: 'done', done: 0, total: 0, backend: 'wasm', requested: 'auto', reason: this.scoreErr ? 'browser: the scoring module failed: ' + this.scoreErr : 'browser: WebAssembly' },
      occ: { on: false }, rgd: { state: 'idle', done: 0, total: 0 }, bmeter: { on: false, fill: 0, total: 0 },
      wrongpart: false, levels: LEVELS, bands: BANDS, noise_max: null, phase: '',
      nn: { on: false, setting: false, forced: '', state: '', loaded: false },
      fps: null, read_mb_s: 0, busy_mb_s: null, util: null, drive: '', drive_slow: false, drive_min: 0,
    };
  }

  // marks are stored under the folder's path with the opened folder's own name: two folders of one name opened in
  // another order ('/100CANON', '/100CANON (2)') keep their marks; the key's size and date tell their files apart
  // a Copy to folder route: the body parsed, a CullError as its status with {error, suggest}
  async culled(body, fn) {
    let b;
    try { b = typeof body === 'string' ? JSON.parse(body || '{}') : body || {}; } catch { return json({ error: 'bad JSON' }, 400); }
    if (!b || typeof b !== 'object') return json({ error: 'bad JSON' }, 400);
    try { return json(await fn(b)); } catch (e) {
      if (e instanceof CullError) return json(e.suggest ? { error: e.message, suggest: e.suggest } : { error: e.message }, e.status);
      return json({ error: String((e && e.message) || e) }, 500);
    }
  }
  // the Blur scale's view of frame p: its folder, the folder rows, the frames rated Sharp, the settings; null when p is
  // not a file of an open folder
  async scaleOf(p) {
    const i = typeof p === 'string' ? p.lastIndexOf('/') : -1, d = i > 0 ? p.slice(0, i) : '', name = p ? p.slice(i + 1) : '';
    let st;
    try { st = this.folder(d); await st.listed; } catch { return null; }
    if (!st.handles || !st.handles.has(name)) return null;
    const frames = this.grouped(st, await this.scorer).frames, fmap = new Map(frames.map(f => [f.file, f]));
    const rated = BS.sharpRated(await this.ratings.last(), this.bucket(d), st.handles);
    return { d, name, st, frames, fmap, rated, cfg: BS.settings(this.scalePrefs.get()) };
  }
  bucket(d) {
    try { const { source, rel } = this.sources.resolve(d); return ['', source.base || source.name, ...rel].join('/'); } catch { return d; }
  }
  fileOf(p) {
    if (!p) throw Object.assign(new Error('not under a root'), { status: 403 });
    const i = p.lastIndexOf('/'), d = p.slice(0, i), name = p.slice(i + 1);
    const st = this.folder(d);
    return st.listed.then(() => { // the listing, not the whole metadata pass: pictures show while a big folder is read
      const f = st.handles.get(name);
      if (!f) throw Object.assign(new Error('not under a root'), { status: 403 });
      return { f, key: `${p}:${st.fv[name]}` };
    });
  }

  // focusmap.compute of one frame: its grid rows split in bands over the engine workers
  focusMapOf(f, key, iso, chunk, H) {
    return this.fmaps.get(`${key}|${chunk}|${iso}`, async () => {
      const t0 = performance.now(), bs = H > 0 ? bands(H, chunk, this.engine.size) : [[0, 1 << 30]];
      const parts = await Promise.all(bs.map(([r0, r1]) => this.engine.run('focusmap', f, { iso, chunk, r0, r1 })));
      const bad = parts.find(r => r.why);
      if (bad) throw new Error(bad.why);
      if (H > 0 && parts[0].H !== H) return assemble(await Promise.all(bands(parts[0].H, chunk, this.engine.size).map(([r0, r1]) => this.engine.run('focusmap', f, { iso, chunk, r0, r1 }))), chunk, performance.now() - t0);
      return assemble(parts, chunk, performance.now() - t0);
    });
  }

  // af_viewer.stack_of: the maps of every frame of the burst (a failed one is null), then stackmap.summary
  async stackFor(st, d, name, chunk) {
    const sc = await this.scorer, g = this.grouped(st, sc), me = g.frames.find(x => x.file === name);
    if (!me) return null;
    const rows = burstRows(g.frames, me);
    const maps = await Promise.all(rows.map(x => {
      const rr = st.rows.get(x.file) || {}, iso0 = Number(x.iso), iso = x.iso !== null && x.iso !== undefined && x.iso !== '' && Number.isFinite(iso0) ? iso0 : null;
      return this.focusMapOf(st.handles.get(x.file), `${d}/${x.file}:${st.fv[x.file]}`, iso, chunk, Number(rr.img_h) || 0).catch(() => null);
    }));
    return stackOf(rows, maps, rows.indexOf(me));
  }

  async image(kind, q) {
    const { f, key } = await this.fileOf(q.p);
    const jpeg = b => ({ status: 200, headers: { 'Content-Type': 'image/jpeg', 'Cache-Control': 'private, max-age=86400' }, body: b });
    if (kind === 'thumb') return jpeg(await this.thumbs.get(key, () => this.engine.run('thumb', f).then(r => r.jpeg)));
    if (kind === 'prvw') return jpeg(await this.prvws.get(key, () => this.engine.run('prvw', f).then(r => r.jpeg)));
    const camera = async () => {
      const r = await this.fulls.get(key, () => this.engine.run('full', f));
      return r.jpeg || (await this.prvws.get(key, () => this.engine.run('prvw', f).then(x => x.jpeg)));
    };
    if (!RAW_VIEWS.includes(q.r)) return jpeg(await camera());
    const ev = Number(q.ev) || 0, tone = q.tone === 'std' ? 'std' : 'exp', px = q.fmt === 'rgba';
    const r = await this.engine.run('render', f, { tone, ev, encode: px ? null : 'jpeg' });
    if (r.why) return { status: 200, headers: { 'Content-Type': 'image/jpeg', 'Cache-Control': 'no-store', 'X-Raw-Fallback': r.why }, body: await camera() };
    if (px) return { status: 200, own: true, headers: { 'Content-Type': 'application/octet-stream', 'Cache-Control': 'no-store', 'X-Pixel-Format': 'rgba', 'X-Image-Width': String(r.width), 'X-Image-Height': String(r.height) }, body: r.rgba };
    return { status: 200, own: true, headers: { 'Content-Type': 'image/jpeg', 'Cache-Control': 'no-store' }, body: r.jpeg };
  }
}

// ---- the Debug package (af_viewer.py debug_gather and field/debugpack.py build) ----
let buildInfoP = null; // web/buildinfo.mjs's module of the site (globalThis.MAGPIE_BUILDINFO in the Node checks)
const buildInfo = () => (buildInfoP ??= globalThis.MAGPIE_BUILDINFO ? Promise.resolve(globalThis.MAGPIE_BUILDINFO) : import('./buildinfo.js').then(m => m.default, () => null));
const SCORE_KEYS = ['level', 'mg_p', 'mg_p_base', 'mg_model', 'mg_why', 'mg_p_lvl', 'mg_e', 'mg_uabs', 'mg_level', 'mg_cap', 'mg_airy', 'rank', 'n_ranked', 'af_mode', 'box_kind'];
const BURST_KEYS = ('file level mg_p mg_p_base mg_model mg_why mg_uabs mg_e mg_p_lvl mg_level mg_cap rank n_ranked rgd_ok rgd_ref rgd_why gd_z gd_rel bl_x bl_rel bl_term ' +
  'raw_a_used raw_step raw_ew_x rb_noise_sigma rb_sn_ref iso af_mode box_kind burst i t_ms').split(' ');
const pick = (o, ks) => Object.fromEntries(ks.map(k => [k, o[k] ?? null]));
// a route's reply as the page reads it (af_viewer debug_capture)
async function capture(route, q) {
  const r = await P.get[route].call(this, q);
  return JSON.parse(r.body);
}
// -> {blob, name, gaps, ms} or null (not analysed yet)
// ui-text-check: off (the Debug package's manifest and gaps: read by developers in the zip, never shown on the page)
async function debugPackage(p, q) {
  const t0 = performance.now(), ms = {}, i = p.lastIndexOf('/'), d = p.slice(0, i), name = p.slice(i + 1);
  const st = this.folders.get(d);
  await st.listed;
  const row = st.rows.get(name), sc = await this.scorer, g = this.grouped(st, sc), fr = g.frames.find(x => x.file === name);
  if (!row || row.error || !fr || fr.error) return null;
  const f = (await this.fileOf(p)).f, gaps = [], mode = q.mode ?? null, src = q.src ?? null;
  const qq = Object.fromEntries(Object.entries(q).filter(([k]) => k === 'mode' || k === 'src'));
  qq.p = p;
  const cr3 = /\.cr3$/i.test(name), rg = row.raw_geom;
  const geom = cr3 && rg ? { img: [rg[2], rg[3]], crop: rg.slice(0, 4), sensor: rg.slice(4, 6) } : { img: null, crop: null, sensor: null };
  if (cr3 && !rg) gaps.push('target.crop: RAW geometry unreadable (' + (row.raw_why || 'crxfast did not open the RAW') + ')');
  let tags = {};
  if (!cr3) gaps.push('readings.af_meta: not a CR3, no maker-note tags');
  else {
    const m = await this.engine.run('meta', f, {}).catch(e => ({ metaWhy: String((e && e.message) || e) }));
    if (m.meta) tags = m.meta;
    else gaps.push('readings.af_meta: maker notes unreadable (' + (m.metaWhy || m.openWhy || 'no tags') + ')');
  }
  const readings = { query: qq, frame_row: fr, frame_row_sj: null, cache_row: {} };
  for (const [k, v] of Object.entries(row)) if (!((typeof v === 'string' || Array.isArray(v) || ArrayBuffer.isView(v) || (v && typeof v === 'object')) && JSON.stringify(v).length > 4000)) readings.cache_row[k] = v;
  try { readings.rows = await capture.call(this, '/api/libview/rows', qq); } catch (e) { gaps.push('readings.rows: ' + ((e && e.message) || e)); }
  readings.heat = {};
  for (const rid of ['afbox', 'edgewidth', 'rawnoise', 'greendetail', 'bandladder'])
    try { readings.heat[rid] = await capture.call(this, '/api/libview/heat', { ...qq, path: p, row: rid }); } catch (e) { readings.heat[rid] = { ok: false, why: String((e && e.message) || e) }; }
  const [view, why] = sc ? mergedOf(fr, row, g.fx.get(name) || {}, sc) : [null, 'not scored: the scoring module did not load'];
  if (view && !('u_one' in view)) { // the pre-v3 blur, overridden by level v3 and not shown: it needs stage B
    view.u_one = null;
    gaps.push('readings.merged.view.u_one: the pre-v3 blur (overridden by level v3, not shown) needs stage B, which the browser version does not run');
  }
  readings.merged = { view, why };
  readings.score = pick(fr, SCORE_KEYS);
  readings.framenoise = { a: fr.raw_a_used ?? null, b: row.raw_bg ?? null, step: fr.raw_step ?? null };
  readings.regdetail = { describe: rgdDescribe(fr), entry: null };
  const sn = row.rb_sn_ref ?? fr.rb_sn_ref ?? null;
  readings.noise_ceiling = { sn_ref: sn, rb_sn: row.rb_noise_sigma ?? fr.rb_noise_sigma ?? null, ceiling: noiseMax(), over: !!overNoiseOf({ sn_ref: sn }), why: OVERNOISE_WHY };
  readings.af_meta = DP.tagsClean(tags);
  readings.selected_subject = null;
  for (const k of ['frame_row', 'frame_row_sj', 'cache_row']) if (readings[k] && typeof readings[k] === 'object') readings[k] = DP.tagsClean(readings[k]);
  const peers = g.frames.filter(x => !x.error && x.burst === fr.burst).sort((a, b) => (Number.isFinite(a.i) ? a.i : 0) - (Number.isFinite(b.i) ? b.i : 0) || (a.file < b.file ? -1 : a.file > b.file ? 1 : 0));
  const burst = { burst: fr.burst ?? null, this: name, frames: peers.map(x => pick(x, BURST_KEYS)), summary: g.bursts.filter(b => b && (b.burst ?? b.id) === fr.burst) };
  const settings = { config: {}, det_mode: 'off', box_backend: 'wasm (browser: WebAssembly)', subject_reject: null, blur_meter: false, wrongpart: false,
    auto_seed: false, tracked_stamp: null, crxfast_shrink: true, view: { mode, src } };
  gaps.push('settings.config: the browser version keeps the page settings in the page (no config.json)');
  const { target, overlay, region, gaps: tg } = DP.makeTarget(fr, row, geom, tags, mode, src);
  gaps.push(...tg);
  const code = DP.describeCode(await buildInfo(), typeof navigator !== 'undefined' ? navigator.userAgent : null);
  gaps.push(...code.gaps);
  ms.describe = Math.round(10 * (performance.now() - t0)) / 10;
  let t1 = performance.now(), crop16 = null, crop8 = null;
  if (region) {
    const R = geom.crop ? DP.cropRegion(region, geom.crop) : 'images/target_crop*: no RAW crop geometry';
    if (typeof R === 'string') gaps.push(R);
    else {
      const c = await this.engine.run('tcrop', f, { region: R }).catch(e => ({ why: String((e && e.message) || e) }));
      if (c.why !== undefined) gaps.push('images/target_crop*: ' + c.why);
      else [crop16, crop8] = await Promise.all([DP.pngGrey(c.a16, c.w, c.h), DP.pngGrey(c.g8, c.w, c.h)]);
    }
  }
  ms.crops = Math.round(10 * (performance.now() - t1)) / 10;
  t1 = performance.now();
  const pv = await this.engine.run('dpreview', f, { overlay, orientation: fr.Orientation ?? null }).catch(e => ({ why: String((e && e.message) || e) }));
  if (pv.why !== undefined) gaps.push('images/preview.jpg: ' + pv.why);
  ms.preview = Math.round(10 * (performance.now() - t1)) / 10;
  t1 = performance.now();
  const cr3hex = await DP.sha256hex(await f.arrayBuffer());
  ms.raw_copy = Math.round(10 * (performance.now() - t1)) / 10;
  const zipName = `magpie-debug-${await DP.packageHash(cr3hex, target, code.versions)}.zip`;
  let log = null;
  if (!this.log) gaps.push('logs/session.jsonl: no session log in this browser');
  else try { log = await slExport(this.log.db, this.log.name); } catch (e) { gaps.push('logs/session.jsonl: ' + ((e && e.message) || e)); }
  const manifest = { format: DP.FORMAT, created: DP.isoUtc(Date.now()), source: { name, size: f.size, sha256: cr3hex, mtime: DP.isoUtc(f.lastModified) },
    git: code.git, versions: code.versions, libs: code.libs, env: {}, settings, gaps, producer: code.producer };
  const now = Date.now(), ent = (n, data, mtime = now) => ({ name: n, blob: data instanceof Blob ? data : new Blob([data]), mtime });
  const ents = [ent('raw/' + name, f, f.lastModified), ent('manifest.json', DP.jsonBytes(manifest)), ent('target.json', DP.jsonBytes(target)),
    ent('readings/frame.json', DP.jsonBytes(readings)), ent('readings/burst.json', DP.jsonBytes(burst))];
  if (pv.jpeg) ents.push(ent('images/preview.jpg', pv.jpeg));
  if (crop16) ents.push(ent('images/target_crop.png', crop16), ent('images/target_crop_display.png', crop8));
  if (log !== null) ents.push(ent('logs/session.jsonl', new TextEncoder().encode(log)));
  ents.push(ent('README.txt', new TextEncoder().encode(DP.README({ raw: name }))));
  const blob = await zipBlob(ents);
  ms.total = Math.round(10 * (performance.now() - t0)) / 10;
  return { blob, name: zipName, gaps, ms };
}
// ui-text-check: on

const P = Backend.prototype;
P.get = {
  async '/api/tree'(q) {
    return json({ roots: this.rootPaths(), top: null, dirs: await this.tree(), scan: { state: 'done', scanned: 0, errors: [] }, pick: true, recent: 0, recent_list: [] });
  },
  async '/api/folder'(q) {
    if (!q.d) return json({ error: 'no folder' }, 400);
    const st = this.folder(q.d);
    await st.listed; // the first reply lists the files, as the native one does
    const g = this.grouped(st, await this.scorer), since = /^\d+$/.test(q.since || '') ? Number(q.since) : null, out = this.status(st);
    if (since === null) return json({ ...out, fv: st.fv, files: st.files, frames: g.frames, bursts: g.bursts, sj_bursts: [], delta: false });
    if (st.orev > since) out.order = g.frames.map(r => r.file);
    return json({ ...out, files: st.files, frames: g.frames.filter(r => st.frev.get(r.file) > since), bursts: g.bursts, sj_bursts: [], delta: true });
  },
  async '/api/status'(q) { return json(this.status(this.folder(q.d))); },
  '/api/thumb'(q) { return this.image('thumb', q); },
  '/api/prvw'(q) { return this.image('prvw', q); },
  '/api/full'(q) { return this.image('full', q); },
  async '/api/exif'(q) {
    const i = q.p.lastIndexOf('/'), st = this.folder(q.p.slice(0, i));
    await st.ready;
    return json(st.rows.get(q.p.slice(i + 1)) || {});
  },
  // Ratings.folder: the rated files of a folder (a row counts on the file it was made on: same size and date)
  async '/api/ratings'(q) {
    let st;
    try { st = this.folder(q.d); await st.listed; } catch { return json({ error: 'not under a root' }, 403); }
    try { return json(await this.ratings.folder(this.bucket(q.d), st.files.map(n => [n, st.handles.get(n)]))); } catch (e) { return json({ error: String((e && e.message) || e) }, 500); }
  },
  // Cull.culls: the copy marks of a folder's frames
  async '/api/culls'(q) {
    if (!q.d) return json({ files: {} });
    let st;
    try { st = this.folder(q.d); await st.listed; } catch { return json({ error: 'not under a root' }, 403); }
    return json({ files: await this.cull.culls(this.bucket(q.d), st.files.map(n => [n, st.handles.get(n)])) });
  },
  async '/api/cull/folders'() { return json({ ...(await this.cull.list()), local: this.cull.local }); },
  async '/api/tracked'(q) { return json({ dir: q.d, bursts: {}, pending: false, failed: {}, left: 0, of: 0 }); },
  async '/api/marks'(q) {
    // a stored mark counts only on the file it was made on (same name, size and date): see store.js and markKey
    const ents = (await this.store.marks(this.bucket(q.d))) || {}, out = {};
    let st;
    try { st = this.folder(q.d); await st.listed; } catch { return json({ marks: out }); }
    for (const n of st.files) { const m = ents[markKey(n, st.handles.get(n))]; if (m) out[n] = { pick: m.pick, reject: m.reject, hero: m.hero }; }
    return json({ marks: out });
  },
  async '/api/ratetools'() { return json(await this.ratings.tools()); },
  async '/api/blurmeter'() { return json({ on: false }); },
  // the evidence behind a level (the Info panel's cards and rows; levelv3.breakdown): not ported yet. The page shows an
  // unavailable reply as a note ("Evidence: ...") instead of the 404's error text
  // the Box Edges heat of the evidence card: the Library View's tile map is not ported (the card shows its crop without it)
  // af_viewer.get_libview (field/libview.py): what the sharpness library sees in the frame's AF box (a multi-point
  // frame: its in-focus points), else the square at the image centre, measured in a worker (worker.js libview) on the
  // RAW of a CR3 (the scoring decode), with the merged headline; its layers in one atlas PNG, or one PNG each when the
  // crop is too large for one. No subject modes (no detector), no Alias Map and no Bayer Denoiser yet
  async '/api/libview'(q) {
    const t0 = performance.now(), v = await lvOf.call(this, q, true);
    if (v.reply && String(v.reply.unavailable || '').startsWith('RAW decode: ')) { // as native: the headline needs no RAW view
      const sc = await this.scorer, st = this.folders.get(q.p.slice(0, q.p.lastIndexOf('/'))), name = q.p.slice(q.p.lastIndexOf('/') + 1);
      const g = sc ? this.grouped(st, sc) : null, fr = g ? g.frames.find(f => f.file === name) : null;
      const [merged, merged_why] = sc ? mergedOf(fr || null, st.rows.get(name), g.fx.get(name) || {}, sc) : [null, UNSCORED];
      return json({ unavailable: v.reply.unavailable, backend: v.reply.backend, dec: 'raw', merged, merged_why });
    }
    if (v.reply) return json(v.reply, v.status || 200);
    const { r, m, asked, first, p, name, st, row, key, ms, cached } = v;
    const out = { ...r.info }; // native's layers (the Alias Map chip shows on a RAW frame, greyed by unported.js); URLs for the served ones
    const sc = await this.scorer;
    if (!sc) [out.merged, out.merged_why] = [null, UNSCORED];
    else {
      const g = this.grouped(st, sc), fr = g.frames.find(f => f.file === name);
      [out.merged, out.merged_why] = mergedOf(fr || null, row, g.fx.get(name) || {}, sc);
    }
    const u = encodeURIComponent(p);
    Object.assign(out, { file: name, key, backend: row.box_backend || 'cpp', cached, asked, mode: m, src: null,
      urls: Object.fromEntries(r.layers.map(n => [n, `/api/libview/img?p=${u}&l=${n}&k=${key}${ms}`])) });
    if (r.lay) out.atlas = { ...r.lay, url: `/api/libview/atlas?p=${u}&k=${key}${ms}` };
    if (m !== asked) out.fallback = { to: m, why: first };
    // measure: the engine's decode and measurement; layers: the layers and their PNG (when the view was made); server: this reply
    out.ms = { measure: r.ms.measure, layers: r.ms.layers, server: Math.round(10 * (performance.now() - t0)) / 10 };
    return json(out);
  },
  async '/api/libview/img'(q) {
    const v = await lvOf.call(this, q, false);
    if (v.reply) return text(v.reply.unavailable || v.reply.error, v.status || 404);
    const png = v.r.pngs ? v.r.pngs[q.l] : null;
    if (png) return { status: 200, headers: { 'Content-Type': 'image/png', 'Cache-Control': 'private, max-age=3600' }, body: png };
    // a crop with an atlas: the page draws its layers from the atlas and asks for none of these
    return text(v.r.layers.includes(q.l) ? 'this view has its layers in its atlas' : 'unknown layer', v.r.layers.includes(q.l) ? 404 : 400);
  },
  async '/api/libview/atlas'(q) {
    const v = await lvOf.call(this, q, false);
    if (v.reply) return text(v.reply.unavailable || v.reply.error, v.status || 404);
    if (!v.r.atlas) return text('the crop is too large for one atlas', 404);
    return { status: 200, headers: { 'Content-Type': 'image/png', 'Cache-Control': 'private, max-age=3600' }, body: v.r.atlas };
  },
  // af_viewer.get_libview_heat with field/libheat.py (heat.js) for the AF target: the Box Edges tiles, the Edge Width
  // dots and the RAW Noise blocks from the engine (mw_heat, on the pixels of the scored reading); Green Detail has no
  // heat (no Burst Registration in the browser), Burst Octaves its outline. Replies kept per frame and row (24)
  async '/api/libview/heat'(q) {
    const t0 = performance.now(), p = q.p || q.path || '', i = p.lastIndexOf('/'), d = p.slice(0, i), name = p.slice(i + 1);
    if (!d || !this.folders.has(d)) return json({ error: 'not under a root' }, 403);
    if (q.blind === '1') return json({ ok: false, why: 'hidden' });
    const st = this.folders.get(d), row = st.rows.get(name);
    if (!row || row.error) return json({ ok: false, why: !row ? 'not analysed yet' : 'the analysis could not read this frame' });
    if (q.mode === 'subject') return json({ ok: false, why: 'no subject selected on this frame: the Subject target has no map here' });
    const rid = q.row || '', key = st.fv[name], ck = `${p}:${key}|${rid}`;
    const pre = HEAT.early(rid, name);
    if (pre) return json(HEAT.finish(rid, pre, t0));
    const got = await this.heats.get(ck, () => (async () => {
      let box;
      try { box = HEAT.boxOf(row); } catch (e) { return { ok: false, why: e.message }; }
      const sc = await this.scorer, g = sc ? this.grouped(st, sc) : null, fx = g ? g.fx.get(name) || {} : {};
      const f = (await this.fileOf(p)).f;
      const j = await this.engine.run('heat', f, { rid, box, iso: row.iso, a: fx.a ?? NaN });
      return j.why !== undefined ? { ok: false, why: j.why } : HEAT.shape(rid, j);
    })());
    if (got.ok === false) this.heats.m.delete(ck); // as libheat: a reason is not kept
    return json(HEAT.finish(rid, got, t0));
  },
  // af_viewer.get_libview_rows for the AF target (librows.js): no subject, no Library View maps, no Burst Registration
  async '/api/libview/rows'(q) {
    const p = q.p || '', i = p.lastIndexOf('/'), d = p.slice(0, i), name = p.slice(i + 1);
    if (!d || !this.folders.has(d)) return json({ error: 'not under a root' }, 403);
    const st = this.folders.get(d);
    await st.listed;
    const row = st.rows.get(name);
    if (!row || row.error) return json({ unavailable: row ? 'the analysis could not read this frame' : 'not analysed yet', retry: !row });
    const sc = await this.scorer;
    if (!sc) return json({ unavailable: UNSCORED });
    const g = this.grouped(st, sc), fr = g.frames.find(f => f.file === name), fx = g.fx.get(name);
    if (!fr || !fx) return json({ unavailable: 'the frame is not scored yet', retry: true });
    const rg = row.raw_geom, geom = rg ? { img: [rg[2], rg[3]], crop: rg.slice(0, 4), sensor: rg.slice(4, 6) } : { img: null, crop: null, sensor: null };
    let burst = null;
    if ('rgd_ok' in fr) { // what regdetail.apply needs for a burst term (no Burst Registration in the browser: none registered)
      const peers = g.frames.filter(f => f.burst === fr.burst && !f.error), okf = v => typeof v === 'number' && Number.isFinite(v);
      burst = { n: peers.length, reg: peers.filter(f => f.rgd_ok === 1 && okf(f.gd_z)).length, pending: peers.some(f => (f.af_mode === 'single' || f.zone_box) && !okf(f.rgd_ok)) };
    }
    // af_viewer.map_numbers: the frame's Inspector result (its AF box view, made and kept by /api/libview) first
    const pv = this.lviews.m.get(`${p}:${st.fv[name]}|box|${/\.cr3$/i.test(name) ? 'raw' : 'jpeg'}`), nums = pv && pv.res && !pv.res.why ? pv.res.nums : null;
    const out = libRows({ fr, row, fx, geom, sc, bm: q.bm !== '0', blind: q.blind === '1', burst, maps: mapNumbers(row, fr, nums), whyRaw: rawWhy(fr, row, fx) });
    // the Alias Map is not ported: its row cannot be filled by opening the layer
    for (const r of out.rows || []) if (r.id === 'alias' && r.value === null && /open the layer/.test(r.why || '')) { r.why = 'the Alias Map is not available in the browser yet'; r.state = 'off'; }
    return json({ ...out, file: name, mode: 'box', basis: 'af', header: 'AF box' });
  },
  // af_viewer.get_debug_package (field/debugpack.py, web/app/debugpkg.js): the zip of one frame with its readings, its
  // target, the CR3 byte for byte and images. 403 outside the roots and for a blind query (the package holds the
  // scores), 404 for a frame that is not analysed yet; one package at a time (each reads a whole CR3)
  async '/api/debug/package'(q) {
    const p = q.p || q.path || '', i = p.lastIndexOf('/'), d = p.slice(0, i);
    if (!d || !this.folders.has(d)) return json({ error: 'not under a root' }, 403);
    if (q.blind === '1') return json({ error: 'hidden in blind mode' }, 403);
    const run = (this.dpLock || Promise.resolve()).then(() => debugPackage.call(this, p, q));
    this.dpLock = run.catch(() => {});
    const r = await run;
    if (!r) return json({ error: 'the frame is not analysed yet', retry: true }, 404);
    return {
      status: 200, own: true, body: r.blob,
      headers: { 'Content-Type': 'application/zip', 'Content-Disposition': `attachment; filename="${r.name}"`, 'Cache-Control': 'no-store',
        'X-Debug-Name': r.name, 'X-Debug-Ms': String(r.ms.total), 'X-Debug-Gaps': String(r.gaps.length) },
    };
  },
  // af_viewer.get_focusmap (focusmap.js): the whole-frame focus map, and on a frame without an AF box the Stack Map of
  // its burst. No subject boxes in the browser (no detector)
  async '/api/focusmap'(q) {
    const p = q.p || '', i = p.lastIndexOf('/'), d = p.slice(0, i), name = p.slice(i + 1);
    if (!d || !this.folders.has(d)) return json({ error: 'not under a root' }, 403);
    const st = this.folders.get(d);
    await st.listed;
    const f = st.handles.get(name);
    if (!f) return json({ error: 'not under a root' }, 403);
    const r = st.rows.get(name) || {}, chunk = chunkOf(q.chunk, r.img_w);
    const iso0 = Number(r.iso), iso = r.iso !== null && r.iso !== undefined && r.iso !== '' && Number.isFinite(iso0) ? iso0 : null;
    let fm;
    try {
      fm = await this.focusMapOf(f, `${p}:${st.fv[name]}`, iso, chunk, Number(r.img_h) || 0);
    } catch (e) {
      return json({ error: `focus map failed (${String((e && e.message) || e)})` }, 500);
    }
    const af = parseBox(r.mbox) || parseBox(r.af_boxes);
    const out = { ...fmJson(fm, fmFeatures(fm, af, {})), file: name, af, subjects: {}, sharp_p: SHARP_P };
    if (r.af_mode === 'none') { // no AF box (manual focus): the Stack Map of the frame's burst (af_viewer.stack_of)
      try {
        out.stack = await this.stackFor(st, d, name, chunk);
      } catch (e) {
        out.stack = { error: String((e && e.message) || e) };
      }
    }
    return json(out);
  },
  async '/api/autoseedset'() { return json({ on: false }); },
  async '/api/root/prepare'() { return json(this.prepareState()); },
  // the session log (sessionlog.js): this page's session and the kept ones of this browser
  async '/api/sessionlogs'() { return json({ files: this.log ? slFiles(this.log.name) : [], current: this.log ? this.log.name : '', trace: false }); },
  async '/api/sessionlog'(q) {
    const r = this.log ? await slRead(this.log.db, q.file || this.log.name, q.since, q.limit == null ? undefined : q.limit) : null;
    return r ? json(r) : json({ error: 'no such session file' }, 404);
  },
  async '/api/engines'() { return json({ engines: [], det: { mode: 'off', backend: '', state: '' }, box: { name: 'wasm', requested: 'auto', reason: 'browser: WebAssembly' }, owner: '' }); },
  async '/api/workers'() { return json(this.workers()); },
  // af_viewer get_scale: the settings, the panel's JSON of a frame and the swatches (with the matched noise of the frame
  // on screen, n, unless the reference noise is set to clean)
  async '/api/scale/config'() { const c = BS.settings(this.scalePrefs.get()); return json({ source: c.source, pattern: c.pattern, noise: c.noise }); },
  async '/api/scale'(q) {
    const s = String(q.s ?? '').trim() || '96', size = /^[+-]?\d+$/.test(s) ? Number(s) : 0;
    if (!(size >= 32 && size <= 256)) return json({ error: 'bad size' }, 400);
    const x = await this.scaleOf(q.p);
    if (!x) return json({ error: 'not under a root' }, 403);
    const out = BS.info(x.d, x.frames, x.fmap, x.name, q.blind === '1', size, x.cfg, x.rated), fr = x.fmap.get(x.name) || {};
    // a file with no full-size JPEG (HDR PQ): the page shows its preview, not 100 %, and the noise op has no model
    // (eagle, 2026-12-19); the page shows note under the panel (native sends none)
    if (fr.error && /full-size JPEG|HDR PQ/i.test(fr.note || '')) out.note = 'This file has no full-size JPEG (HDR PQ). The image is shown at preview scale, so it does not match the swatches at 100 %, and they carry no matched noise.';
    return json(out);
  },
  async '/api/scale/swatch'(q) {
    const s = String(q.s ?? '').trim() || '96', size = /^[+-]?\d+$/.test(s) ? Number(s) : 0;
    if (!(size >= 32 && size <= 256)) return json({ error: 'bad size' }, 400);
    const text = (status, body) => ({ status, headers: { 'Content-Type': 'text/plain' }, body });
    const ref = q.ref || '';
    let x = null;
    if (ref.startsWith('pattern:')) {
      if (!Object.hasOwn(BS.PATTERN_NAMES, ref.slice(8))) return text(400, 'unknown pattern');
    } else if (!(x = await this.scaleOf(ref.startsWith('subject:') ? ref.slice(8) : ref))) return text(403, 'not under a root');
    const dia = pyFloat(q.d);
    if (!(dia >= 0 && dia <= 2 * BS.PAD - 4)) return text(400, 'bad blur diameter');
    const tx = q.n ? await this.scaleOf(q.n) : null;
    if (q.n && !tx) return text(403, 'not under a root');
    if (ref.startsWith('subject:')) return text(404, x.name + ' has no selected subject'); // no tracker in the browser
    try {
      const body = await this.swatch(ref, x, size, dia, tx);
      return { status: 200, headers: { 'Content-Type': 'image/png', 'Cache-Control': 'private, max-age=3600' }, body };
    } catch (e) {
      if (e.status === 404) return text(404, e.message);
      throw e;
    }
  },
  async '/api/caches'() { return json({ state: this.rows ? 'this browser' : 'this browser, memory only', sections: await this.caches() }); },
};
P.post = {
  // Settings > Performance, Analysis workers: the engine pool's size, 1 to the CPU count, kept in this browser (owner,
  // 2026-12-19: one slider over the pool; Auto workers and Find best worker count are hidden, unported.js)
  async '/api/workers'(q, body) {
    const b = typeof body === 'string' ? JSON.parse(body || '{}') : body || {}, n = b.n ?? b.use;
    if (n == null) return json({ ...this.workers(), ok: false, error: 'workers: Auto is not available in the browser' });
    this.engine.resize(Number(n));
    try { localStorage.setItem(WORKERS_KEY, String(this.engine.size)); } catch (e) { /* no storage: this session only */ }
    return json({ ...this.workers(), ok: true });
  },
  async '/api/marks'(q, body) {
    // af_viewer.post_marks: {d, name, pick?, reject?, hero?} merged into the file's mark; pick and reject exclusive
    let b;
    try { b = typeof body === 'string' ? JSON.parse(body || '{}') : body || {}; } catch { return json({ error: 'bad JSON' }, 400); }
    const d = b.d, name = b.name;
    if (!d || !this.folders.has(d)) return json({ error: 'not under a root' }, 403);
    if (typeof name !== 'string' || !name || name.includes('/') || name === '.' || name === '..') return json({ error: 'name must be a file name' }, 400);
    const KEYS = ['pick', 'reject', 'hero'], nw = {};
    for (const k of KEYS) if (k in b) {
      if (![0, 1, true, false].includes(b[k])) return json({ error: k + ' must be 0 or 1' }, 400);
      nw[k] = Number(b[k]);
    }
    if (!Object.keys(nw).length) return json({ error: 'nothing to do' }, 400);
    const st = this.folders.get(d);
    await st.listed;
    const k = markKey(name, st.handles && st.handles.get(name));
    let mark, bad = false;
    await this.store.update(this.bucket(d), ents => {
      mark = Object.fromEntries(KEYS.map(x => [x, ents[k] && ents[k][x] ? 1 : 0]));
      Object.assign(mark, nw);
      if (nw.pick && !('reject' in nw)) mark.reject = 0;
      if (nw.reject && !('pick' in nw)) mark.pick = 0;
      if (mark.pick && mark.reject) return !(bad = true);
      if (Object.values(mark).some(Boolean)) ents[k] = mark;
      else delete ents[k];
    });
    if (bad) return json({ error: 'pick and reject are exclusive' }, 400);
    return json({ ok: true, name, mark });
  },
  // af_viewer.post_caches_reset: {id, d} -> {ok, msg, sections}; focus drops the stored rows and the folders in memory
  // (the page opens its folder again, which analyses it again), previews the image caches, all both
  async '/api/caches/reset'(q, body) {
    let b;
    try { b = typeof body === 'string' ? JSON.parse(body || '{}') : body || {}; } catch { return json({ error: 'bad JSON' }, 400); }
    const id = String(b && b.id);
    if (!['focus', 'previews', 'all'].includes(id)) return json({ error: 'unknown cache section' }, 400);
    const msg = [];
    if (id === 'focus' || id === 'all') {
      const n = this.rows ? await this.rows.count().catch(() => 0) : 0;
      if (this.rows) await this.rows.clear();
      for (const st of this.folders.values()) st.cancelled = true; // a pass that runs now stops
      this.folders.clear();
      msg.push(`focus results dropped (${n} saved frames); the open folder is analysed again`);
    }
    if (id === 'previews' || id === 'all') {
      for (const c of [this.thumbs, this.prvws, this.fulls]) c.m.clear();
      msg.push('previews dropped');
    }
    return json({ ok: true, msg: msg.join('; '), sections: await this.caches() });
  },
  async '/api/sessionlog'(q, body) { // the page's records, batched: {events: [...]}
    let b = {};
    try { b = typeof body === 'string' ? JSON.parse(body || '{}') : body || {}; } catch (e) { return json({ error: 'bad JSON' }, 400); }
    return json({ ok: true, n: this.log ? this.log.client(b.events) : 0 });
  },
  async '/api/ratemode'() { return json({ ok: true }); },
  // Copy to folder (cull.js): POST /api/cull {path, dest, new, near} or {path, last: true}, rename after a 409
  async '/api/cull'(q, body) {
    return this.culled(body, async b => {
      const p = typeof b.path === 'string' ? b.path : '', i = p.lastIndexOf('/');
      let f;
      try { f = (await this.fileOf(p)).f; } catch { throw new CullError(403, 'not under a root'); }
      const out = await this.cull.copy(this.bucket(p.slice(0, i)) + '/' + p.slice(i + 1), f, { dest: b.dest, isNew: !!b.new, near: b.near || null, last: !!b.last, rename: !!b.rename });
      return { ...out, ok: true };
    });
  },
  async '/api/cull/pick'(q, body) { return this.culled(body, () => this.cull.choose()); },
  async '/api/cull/forget'(q, body) { return this.culled(body, b => this.cull.forget(b.dest)); },
  // af_viewer.post_ratetools: {on} -> the Rating tools setting (kept in this browser)
  async '/api/ratetools'(q, body) {
    let b;
    try { b = typeof body === 'string' ? JSON.parse(body || '{}') : body || {}; } catch { return json({ error: 'bad JSON' }, 400); }
    if (!b || typeof b.on !== 'boolean') return json({ error: 'on must be true or false' }, 400);
    this.ratings.setTools(b.on);
    return json({ ok: true, ...(await this.ratings.tools()) });
  },
  // af_viewer post_scale: POST /api/scale/ref {d, p, cur}: frame p is the blur reference of its burst (p '' or null: back
  // to automatic for the burst of frame cur); POST /api/scale/config {source, pattern, noise}. Kept in this browser
  async '/api/scale/ref'(q, body) {
    let b;
    try { b = typeof body === 'string' ? JSON.parse(body || '{}') : body || {}; } catch { return json({ error: 'bad JSON' }, 400); }
    if (!b || typeof b !== 'object' || Array.isArray(b)) return json({ error: 'bad JSON' }, 400);
    const d = typeof b.d === 'string' ? b.d : '', p = b.p ? await this.scaleOf(b.p) : null, cur = !b.p && b.cur ? await this.scaleOf(b.cur) : null;
    let dirOk = !!d;
    if (d) try { await this.folder(d).listed; } catch { dirOk = false; }
    if (!dirOk || (b.p && (!p || p.d !== d)) || (!b.p && (!cur || cur.d !== d))) return json({ error: 'bad folder or frame' }, 400);
    const x = p || cur, ov = BS.setPin(x.cfg.override, d, x.fmap, p ? b.p : null, p ? null : b.cur);
    this.scalePrefs.set({ ...(this.scalePrefs.get() || {}), override: ov });
    return json({ ok: true, ref: p ? p.name : null });
  },
  async '/api/scale/config'(q, body) {
    let b;
    try { b = typeof body === 'string' ? JSON.parse(body || '{}') : body || {}; } catch { return json({ error: 'bad JSON' }, 400); }
    if (!b || typeof b !== 'object' || Array.isArray(b)) return json({ error: 'bad JSON' }, 400);
    const { source: src, pattern: pat, noise: nz } = b;
    if (![undefined, null, 'auto', 'pattern'].includes(src) || (pat !== undefined && pat !== null && !Object.hasOwn(BS.PATTERN_NAMES, pat)) || ![undefined, null, 'matched', 'clean'].includes(nz))
      return json({ error: 'bad source, pattern or noise' }, 400);
    const c = { ...(this.scalePrefs.get() || {}) };
    if (src) c.source = src;
    if (pat) c.pattern = pat;
    if (nz) c.noise = nz;
    this.scalePrefs.set(c);
    const s = BS.settings(c);
    return json({ ok: true, source: s.source, pattern: s.pattern, noise: s.noise });
  },
  // af_viewer POST /api/rate: {p, grade, tags, focus, shown, mode, rmode, source} -> one row of the ratings file
  // (ratings.js), the snapshot from the folder row the page shows
  async '/api/rate'(q, body) {
    let b;
    try { b = typeof body === 'string' ? JSON.parse(body || '{}') : body || {}; } catch { return json({ error: 'bad JSON' }, 400); }
    if (!b || typeof b !== 'object' || Array.isArray(b)) return json({ error: 'bad JSON' }, 400);
    const p = typeof b.p === 'string' ? b.p : '', i = p.lastIndexOf('/'), d = p.slice(0, i), name = p.slice(i + 1);
    const st = d && this.folders.get(d);
    if (st) await st.listed;
    if (!st || !st.handles || !st.handles.has(name)) return json({ error: 'bad path or rating' }, 400);
    const fr = this.grouped(st, await this.scorer).frames.find(x => x.file === name) || null, rt = parseRating(b, fr);
    if (typeof rt === 'string') return json({ error: 'bad path or rating: ' + rt }, 400);
    let row;
    // SCALE.record before the row is added: a frame being rated Sharp is not yet its own reference
    const x = await this.scaleOf(p), scale = BS.record(x.d, x.frames, x.fmap, name, !b.shown, x.cfg, x.rated);
    try { row = await this.ratings.add(makeRow(this.bucket(d) + '/' + name, st.handles.get(name), ...rt, b.shown, snapshot(fr, b), scale)); } catch (e) {
      return json({ error: 'rating not saved: ' + String((e && e.message) || e) }, 500);
    }
    return json({ ok: true, file: name, rating: row.rating, grade: row.grade, tags: row.tags.split(';').filter(Boolean), focus: row.focus_x !== '' ? [Number(row.focus_x), Number(row.focus_y)] : null });
  },
  // af_viewer Store.prepare_roots: every folder with CR3 files under the open folders, analysed one after the other
  // with the normal pool (the rows land in this browser's row cache, so the folders open at once later); no preview
  // store (thumbnails and previews are kept in memory only). Cancel stops before the next folder or frame.
  async '/api/root/prepare'() { return json({ ok: true, ...this.prepareRoots() }); },
  async '/api/root/prepare/cancel'() { return json({ ok: true, ...this.prepareRoots(true) }); },
  async '/api/root/pick'() { return this.pickFolder ? json(await this.pickFolder()) : json({ ok: false, error: 'no folder picker' }, 501); },
};
