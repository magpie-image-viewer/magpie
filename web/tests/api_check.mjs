// SPDX-License-Identifier: GPL-3.0-or-later
// web/tests/api_check.mjs - the browser backend (web/app/backend.js) in Node against the native viewer's replies.
// The folder sources and the engine are Node stand-ins: the folders are read from disk, the metadata comes from the
// WebAssembly engine (OUT/web/engine, NODEFS), the JPEG routes serve the camera previews unscaled (Node has no image
// encoder; headless Chrome checks the real worker, web/tests/page_check.mjs). Checks: the reply keys of every route
// the page calls against the native fixtures, the tree and folder rows, the marks semantics of af_viewer.post_marks,
// the image routes' types and headers, the RAW view's size against the reference crop, 403 and 404.
//   node web/tests/api_check.mjs OUT/web/engine FIXTURES DIR REF.jsonl
// FIXTURES: the native /api replies of DIR (tree.json, folder.json, status.json, ...); REF.jsonl: ref_engine.py on DIR.
import { readFileSync, readdirSync, statSync, openSync, readSync, closeSync, openAsBlob } from 'node:fs';
import { resolve, basename } from 'node:path';
import { pathToFileURL } from 'node:url';
import { Backend } from '../app/backend.js';
import { Sources } from '../app/sources.js';
import { MemoryStore } from '../app/store.js';
import { readHead, prvw, fullJpegSpan, jpegSize, uprightTag } from '../engine/cr3.js';
import { frameRow, measuredBox } from '../app/rows.js';
import { KEYS, RAW_KEYS, LIBM_KEYS, ISA_KEYS, near } from './frame_keys.mjs';
import { makeScorer } from '../app/score.js';
import { read as precapRead } from '../app/precap.js';

const [engDir, fx, dir, refPath] = process.argv.slice(2);
const createModule = (await import(pathToFileURL(resolve(engDir, 'crxweb.js')))).default;
const { makeEngine } = await import(pathToFileURL(resolve(engDir, 'engine.js')));
const M = await createModule(), E = makeEngine(M);
M.FS.mkdir('/d');
M.FS.mount(M.NODEFS, { root: resolve(dir) }, '/d');

let bad = 0;
const ok = (cond, what) => { if (!cond) { bad++; console.log('FAIL ' + what); } else console.log('ok   ' + what); };
const keys = o => Object.keys(o).sort().join(',');

// a folder on disk as a source (File objects backed by the files)
class DiskSource {
  constructor(root) { this.root = root; this.name = basename(root); }
  join(rel) { return [this.path, ...rel].join('/'); }
  async entries(rel) { return readdirSync(resolve(this.root, ...rel), { withFileTypes: true }).map(e => ({ name: e.name, kind: e.isDirectory() ? 'dir' : 'file' })); }
  async file(rel) {
    const p = resolve(this.root, ...rel), st = statSync(p);
    const f = new File([await openAsBlob(p)], rel[rel.length - 1], { lastModified: st.mtimeMs });
    f.diskPath = p;
    return f;
  }
}
const readerOf = p => async (off, n) => { const b = Buffer.alloc(n), fd = openSync(p, 'r'); try { return new Uint8Array(b.buffer, 0, readSync(fd, b, 0, n, off)); } finally { closeSync(fd); } };
const engine = {
  size: 2,
  async run(op, f, opts = {}) {
    const read = readerOf(f.diskPath), nfs = '/d/' + f.name;
    if (op === 'meta') {
      const r = E.meta(nfs), { head, moov } = await readHead(read), s = fullJpegSpan(head, moov);
      const out = { ...r, img: s.why ? null : jpegSize(await read(s.offset, Math.min(s.size, 1 << 22))), imgWhy: s.why || '', pc: await precapRead(r.meta, head, read) };
      if (opts.frame && out.img) { // as worker.js: the JPEG half of the first-pass row
        const e = r.meta || {}, { mode, mbox } = measuredBox(e, out.img[0], out.img[1]);
        const c = E.frameJpeg(await read(s.offset, s.size), prvw(head), { mode, mbox });
        if (c.why) out.colsWhy = c.why;
        else out.cols = c;
        const fr = frameRow(f.name, e, out.img[0], out.img[1]); // and the RAW half of a single-box frame
        if (fr.af_mode === 'single') {
          const x = E.frameRaw(nfs, { box: String(fr.af_boxes).split(';')[0].split(',').map(v => parseInt(v, 10)), iso: fr.iso });
          if (x.why) out.rawWhy = x.why;
          else out.raw = x;
        }
      }
      return out;
    }
    if (op === 'thumb' || op === 'prvw') { const { head } = await readHead(read); return { jpeg: prvw(head).slice() }; }
    if (op === 'full') { const { head, moov } = await readHead(read), s = fullJpegSpan(head, moov); return s.why ? { why: s.why } : { jpeg: uprightTag(await read(s.offset, s.size)) }; }
    if (op === 'render') { const r = E.render(nfs, opts); return r.why || !opts.encode ? r : { why: 'no JPEG encoder in Node' }; }
    throw new Error('op ' + op);
  },
};

const sources = new Sources(), src = sources.add(new DiskSource(resolve(dir)));
// the Fusion Score module built beside the engine (OUT/web/app/scorewasm.js)
const scorer = makeScorer(await (await import(pathToFileURL(resolve(engDir, '../app/scorewasm.js')))).default());
const be = new Backend({ sources, engine, store: new MemoryStore(), scorer });
const call = async (url, body) => { const r = await be.handle({ method: body ? 'POST' : 'GET', url, body: body && JSON.stringify(body) }); return { ...r, j: /json/.test(r.headers['Content-Type']) ? JSON.parse(r.body) : null }; };
const nat = n => JSON.parse(readFileSync(resolve(fx, n + '.json'), 'utf8'));
const D = encodeURIComponent(src.path);

// the tree
const tree = (await call('/api/tree')).j, ntree = nat('tree');
ok(keys(tree) === keys(ntree), 'tree keys');
const nd = ntree.dirs.find(x => x.path === resolve(dir)), wd = tree.dirs.find(x => x.path === src.path);
ok(nd && wd && keys(nd) === keys(wd) && nd.n === wd.n && nd.raw_sub === wd.raw_sub, `tree row of the folder (${wd && wd.n} frames, native ${nd && nd.n})`);

// a picture is served while the folder's metadata pass still runs (it waits for the listing only)
const first = (await call('/api/folder?d=' + D)).j;
const early = await call('/api/thumb?p=' + encodeURIComponent(src.path + '/' + first.files[first.files.length - 1]));
const during = (await call('/api/status?d=' + D)).j;
ok(first.files.length === nd.n && first.state === 'running' && early.status === 200, `first folder reply lists ${first.files.length} files while running; a thumbnail is served during the pass (state then: ${during.state}, ${during.done}/${during.total})`);

// the folder: wait for the first pass, then compare
let f;
for (let i = 0; i < 600; i++) { f = (await call('/api/folder?d=' + D)).j; if (f.state !== 'running') break; await new Promise(r => setTimeout(r, 50)); }
const nf = nat('folder');
ok(f.state === 'done', 'folder pass done (' + f.state + (f.err ? ': ' + f.err : '') + ')');
ok(keys(f) === keys(nf), 'folder keys');
ok(f.frames.length === nf.frames.length && f.bursts.length === nf.bursts.length, `frames ${f.frames.length}/${nf.frames.length}, bursts ${f.bursts.length}/${nf.bursts.length}`);
ok(f.frames.every(r => !r.error), 'no unreadable frames');
// expected to differ: a frame native reads through rawpy (a CRX layout crxfast does not decode) has no RAW reading here, so
// its RAW columns, its score and its burst's scored columns are not compared (named, not hidden)
const RAWPY = new Set(f.frames.filter(r => /^no RAW reading: not ported/.test(r.raw_why || '')).map(r => r.file));
const RAWPY_B = new Set(f.frames.filter(r => RAWPY.has(r.file)).map(r => r.burst));
if (RAWPY.size) console.log('info expected to differ (native reads them with rawpy): ' + RAWPY.size + ' frames, ' + RAWPY_B.size + ' bursts: ' + [...RAWPY].join(' '));
{ // a skipped frame must be one the native reference (ref_engine.py) read with rawpy: a decode the browser lost is a failure
  const back = new Map(readFileSync(refPath, 'utf8').trim().split('\n').map(l => JSON.parse(l.replace(/\bNaN\b/g, 'null'))).filter(o => o.file).map(o => [basename(o.file), o.backend]));
  const odd = [...RAWPY].filter(n => back.get(n) !== 'rawpy');
  ok(!odd.length, 'every frame without a RAW reading here is one native reads with rawpy (' + RAWPY.size + ')' + (odd.length ? ': not ' + odd.map(n => n + ' (' + back.get(n) + ')').join(', ') : ''));
}
// the Fusion Score (step 3: score.js) in the folder rows and bursts, against the native reply. Continuous columns within
// 1e-9 relative (libm), the box noise and outline columns of the RAW Box (fa_sn, fa_ob: SIMD reductions) within 2e-4, the
// rest exact
{
  const nrow = new Map(nf.frames.map(r => [r.file, r]));
  const within = (a, b, t) => JSON.stringify(a ?? null) === JSON.stringify(b ?? null) || (typeof a === 'number' && typeof b === 'number' && Math.abs(a - b) <= t * Math.max(Math.abs(a), Math.abs(b)));
  const NUM = ['mg_p', 'mg_rank', 'mg_p_lvl', 'mg_e', 'mg_uabs', 'mg_airy', 'mg_tile75', 'tg_l', 'tg_u', 'raw_a_used', 'raw_step', 'rb_sn_ref', 'fa_p',
    'fa_tile75', 'fa_tiles', 'fa_hf', 'fa_obn', 'rank', 'n_ranked', 'diff_neff', 'diff_sa', 'diff_dr2'];
  const STR = ['mg_model', 'mg_level', 'mg_box_src', 'tg_state', 'mg_why', 'mg_cap', 'level', 'diff'];
  const diff = [], lv = new Map();
  for (const r of f.frames) {
    if (RAWPY.has(r.file)) continue;
    const n = nrow.get(r.file) || {};
    for (const k of NUM) if (!within(r[k], n[k], 1e-9)) diff.push(r.file + ' ' + k + ' ' + JSON.stringify(r[k]) + ' / ' + JSON.stringify(n[k]));
    for (const k of ['fa_sn', 'fa_ob']) if (!within(r[k], n[k], 2e-4)) diff.push(r.file + ' ' + k + ' ' + JSON.stringify(r[k]) + ' / ' + JSON.stringify(n[k]));
    for (const k of STR) if ((r[k] ?? '') !== (n[k] ?? '')) diff.push(r.file + ' ' + k + ' ' + JSON.stringify(r[k]) + ' / ' + JSON.stringify(n[k]));
    for (const [k, v] of Object.entries(n.levels || {})) {
      const w = (r.levels || {})[k] || [];
      if (v.length !== w.length || v.some((x, i) => !within(w[i], x, 1e-9))) diff.push(r.file + ' levels.' + k + ' ' + JSON.stringify(w) + ' / ' + JSON.stringify(v));
    }
    lv.set(r.level, (lv.get(r.level) || 0) + 1);
  }
  ok(!diff.length, 'scored columns in ' + f.frames.length + ' folder rows as the native reply (levels ' + [...lv].map(([k, v]) => k + ' ' + v).join(', ') + ')' + (diff.length ? ', differ (' + diff.length + '): ' + diff.slice(0, 8).join(', ') + (diff.length > 8 ? ' ...' : '') : ''));
  const nb = new Map(nf.bursts.map(b => [b.burst, b])), bd = [];
  const BK = ['best', 'levels', 'sharp', 'sharp_of_tracked', 'level_sharp', 'level_likely', 'level_unsure', 'level_soft', 'level_verysoft', 'level_wrong', 'lost', 'first_lost_ms', 'first_drop_ms'];
  for (const b of f.bursts) for (const k of BK) if (!RAWPY_B.has(b.burst) && !within(b[k], (nb.get(b.burst) || {})[k], 1e-12)) bd.push('burst ' + b.burst + ' ' + k + ' ' + JSON.stringify(b[k]) + ' / ' + JSON.stringify((nb.get(b.burst) || {})[k]));
  ok(!bd.length, 'the scored burst columns (' + BK.join(', ') + ') of ' + f.bursts.length + ' bursts as the native reply' + (bd.length ? ', differ: ' + bd.slice(0, 6).join(', ') : ''));
  // the analysis columns (web/app/analyse.js: burst.analyse, verdicts, af_target, af_note, the subject fills) and the burst
  // summary's analysis part, within 1e-9 relative (libm: hypot, the slope's sums), the rest exact; fd_slope_mm_s of a
  // burst at one focus distance is 0 here and a rounding residue of np.polyfit natively: within 1e-9 mm/s absolute (the
  // least-squares slope on a near-constant distance cancels; numpy's lstsq and the closed form differ in the last bits)
  const AN = ['zone_box', 'zone_src', 'roi_src', 'roi_mask', 'roi_poly', 'zone_why', 'zone_hold', 'cam_box', 'box_kind', 'box_kind_s', 'box_size', 'box_size_img', 'kind_flip', 'jump', 'frozen',
    'box_same', 'box_run', 'box_speed', 'out_change', 'fd_img', 'dof_mm', 'mag', 'coc_mm', 'sensor_mm', 'fd_rev', 'fd_vel', 'floor', 'es', 'ring_es', 'es_ref', 'ref_scope', 'es_rel',
    'bg_ratio', 'ring_rel', 'bg_rel', 'mb_ex', 'smear_px', 'verdict', 'af_note', 'subj_box', 'fa_s_mask', 'fa_s_tiles', 'fa_s_conf', 'lib_tiles_total', 'lib_es_c50', 'gd_z', 'bl_term'];
  const ad = [];
  for (const r of f.frames) for (const k of AN) { const n = (nrow.get(r.file) || {})[k]; if (!within(r[k], n, 1e-9) && !(r[k] === 0 && n === 0)) ad.push(r.file + ' ' + k + ' ' + JSON.stringify(r[k]) + ' / ' + JSON.stringify(n)); }
  ok(!ad.length, 'analysis columns (' + AN.length + ') in ' + f.frames.length + ' rows as the native reply' + (ad.length ? ', differ (' + ad.length + '): ' + ad.slice(0, 8).join(', ') : ''));
  const BA = ['floor', 'es_ref', 'ref_scope', 'head_share', 'frozen', 'first_frozen_ms', 'jumps', 'kind_flips', 'kind_flips_per_s', 'fd_start_m', 'fd_end_m', 'fd_slope_mm_s', 'fd_rev', 'dof_mm',
    'smear_med_px', 'mb_med', 'ref_vs_folder', 'ref_low'], ba = [];
  const zero = (k, a, b) => k === 'fd_slope_mm_s' && typeof a === 'number' && typeof b === 'number' && Math.abs(a - b) < 1e-9;
  for (const b of f.bursts) for (const k of BA) if (!within(b[k], (nb.get(b.burst) || {})[k], 1e-9) && !zero(k, b[k], (nb.get(b.burst) || {})[k])) ba.push('burst ' + b.burst + ' ' + k + ' ' + JSON.stringify(b[k]) + ' / ' + JSON.stringify((nb.get(b.burst) || {})[k]));
  ok(!ba.length, 'the burst analysis columns of ' + f.bursts.length + ' bursts as the native reply' + (ba.length ? ', differ (' + ba.length + '): ' + ba.slice(0, 8).join(', ') : ''));
  // pre-capture (web/app/precap.js: precap.annotate)
  const pd = f.frames.filter(r => JSON.stringify(r.precap ?? null) !== JSON.stringify((nrow.get(r.file) || {}).precap ?? null)).map(r => r.file);
  ok(!pd.length, 'precap of ' + f.frames.length + ' rows as the native reply (' + f.frames.filter(r => r.precap).length + ' pre-capture frames)' + (pd.length ? ', differ: ' + pd.slice(0, 6).join(', ') : ''));
}
ok(JSON.stringify(f.files) === JSON.stringify(nf.files), 'file list');
// the JPEG half of the first pass (step 2a) in the folder rows, against the native viewer's rows where it has the column
{
  const nrow = new Map(nf.frames.map(r => [r.file, r])), same = (a, b) => JSON.stringify(a ?? null) === JSON.stringify(b ?? null);
  const ALL = [...KEYS, ...RAW_KEYS], ks = ALL.filter(k => nf.frames.some(r => k in r)), diff = [];
  // the RAW readings through an FFT or libm within 1e-11 relative (musl and glibc round a few of them differently)
  // the RAW Box reductions (rb_noise_sigma is the one in the reply): the fixtures come from a native viewer on its
  // default ISA path (AVX-512), the engine runs scalar or SIMD128 kernels; each path sums in its own order (frame_check.mjs
  // checks the scalar engine bit for bit against SHARP_ISA=scalar rows), so these compare within 2e-4 relative here
  const eq = (k, a, b) => same(a, b) || (LIBM_KEYS.includes(k) && near(a, b, 1e-11)) || (ISA_KEYS.includes(k) && near(a, b, 2e-4));
  for (const r of f.frames) for (const k of ks) if (!RAWPY.has(r.file) && !eq(k, r[k], nrow.get(r.file)?.[k])) diff.push(r.file + ' ' + k + ' ' + JSON.stringify(r[k]) + ' / ' + JSON.stringify(nrow.get(r.file)?.[k]));
  ok(ks.length && !diff.length, `first-pass columns in the folder rows: ${ks.length} columns x ${f.frames.length} frames as the native reply${diff.length ? ', differ: ' + diff.slice(0, 6).join(', ') + (diff.length > 6 ? ' ...' : '') : ''}`);
  console.log('info first-pass columns the native reply does not carry: ' + ALL.filter(k => !ks.includes(k)).join(' '));
  const nk = new Set(nf.frames.flatMap(r => Object.keys(r))), extra = [...new Set(f.frames.flatMap(r => Object.keys(r)))].filter(k => !nk.has(k));
  ok(!extra.length, 'no frame-row key the native reply lacks' + (extra.length ? ': ' + extra.join(', ') : ''));
  const wk = new Set(f.frames.flatMap(r => Object.keys(r)));
  console.log('info frame keys the browser does not produce yet: ' + [...nk].filter(k => !wk.has(k)).join(' '));
  const st = be.folders.get(src.path), stored = st && [...st.rows.values()];
  // a frame with no AF box (af_mode none) has no box columns, as natively; a single-box frame has the RAW ones
  const keep = r => 'gdesc' in r && (r.af_mode === 'none' || 'box_es40' in r) && (r.af_mode !== 'single' || ('raw_td' in r && 'raw_a' in r));
  const lack = (stored || []).filter(r => !keep(r) && !RAWPY.has(r.file));
  ok(stored && !lack.length, 'the stored rows keep the first-pass columns (JPEG and RAW) for the next steps' +
    (lack.length ? ': not ' + lack.slice(0, 4).map(r => r.file + ' (' + r.af_mode + ', no ' + ['box_es40', 'gdesc', 'raw_td', 'raw_a'].filter(k => !(k in r)).join(' ') + '; ' + (r.cols_why || r.raw_why || r.error || '') + ')').join(', ') : ''));
}
ok(keys((await call('/api/status?d=' + D)).j) === keys(nat('status')), 'status keys');
const bk = new Set(Object.keys(nf.bursts[0])), wbk = new Set(Object.keys(f.bursts[0]));
// the burst summary's score part (level counts, references, tracking) comes with scoring; the page guards each one
console.log('info burst keys the browser does not produce yet: ' + [...bk].filter(k => !wbk.has(k)).length + ' of ' + bk.size + ': ' + [...bk].filter(k => !wbk.has(k)).join(' '));
ok([...wbk].every(k => bk.has(k) || k === 'best'), 'no burst key the native viewer lacks');

// the other routes the page calls on load
for (const [n, url] of [['ratings', '/api/ratings'], ['culls', '/api/culls?d=' + D], ['tracked', '/api/tracked?d=' + D], ['marks', '/api/marks?d=' + D],
  ['ratetools', '/api/ratetools'], ['blurmeter', '/api/blurmeter'], ['autoseedset', '/api/autoseedset'], ['prepare', '/api/root/prepare'],
  ['sessionlogs', '/api/sessionlogs'], ['engines', '/api/engines'], ['workers', '/api/workers'], ['caches', '/api/caches']]) {
  const r = await call(url);
  ok(r.status === 200 && keys(r.j) === keys(nat(n)), n + ' keys');
}

// marks: af_viewer.post_marks semantics
const nm = f.files[0], mk = b => call('/api/marks', { d: src.path, name: nm, ...b });
let r = await mk({ pick: 1 });
ok(r.status === 200 && JSON.stringify(r.j.mark) === '{"pick":1,"reject":0,"hero":0}', 'pick');
r = await mk({ reject: 1 });
ok(JSON.stringify(r.j.mark) === '{"pick":0,"reject":1,"hero":0}', 'reject clears pick');
r = await mk({ hero: 1 });
ok(JSON.stringify(r.j.mark) === '{"pick":0,"reject":1,"hero":1}', 'hero kept with reject');
ok((await call('/api/marks?d=' + D)).j.marks[nm].hero === 1, 'marks read back');
ok((await mk({ pick: 1, reject: 1 })).status === 400, 'pick and reject together: 400');
ok((await call('/api/marks', { d: src.path, name: '../x', pick: 1 })).status === 400, 'bad name: 400');
ok((await call('/api/marks', { d: '/elsewhere', name: nm, pick: 1 })).status === 403, 'folder not open: 403');
ok((await mk({ pick: 2 })).status === 400, 'pick 2: 400');
await mk({ pick: 0, reject: 0, hero: 0 });
ok(!(nm in (await call('/api/marks?d=' + D)).j.marks), 'clearing every mark removes the entry');
// a stored mark belongs to the file it was made on (name, size and date): another file of that name does not get it
await mk({ pick: 1, hero: 1 });
const ents = await be.store.marks(src.path), k0 = Object.keys(ents).find(k => k.startsWith(nm + '|'));
ok(k0 && /\|\d+:\d+$/.test(k0) && Object.keys((await call('/api/marks?d=' + D)).j.marks[nm]).join() === 'pick,reject,hero', 'the mark is stored under name|size:date; the reply has the native fields only');
ents[nm + '|1:1'] = ents[k0]; delete ents[k0]; await be.store.setMarks(src.path, ents);
ok(!(nm in (await call('/api/marks?d=' + D)).j.marks), 'a mark made on another file of the same name is not shown');
r = await mk({ reject: 1 });
ok(JSON.stringify(r.j.mark) === '{"pick":0,"reject":1,"hero":0}', 'nor merged into a new mark');
await mk({ pick: 0, reject: 0, hero: 0 });
ok(Object.keys(await be.store.marks(src.path)).join() === nm + '|1:1', 'clearing removes only this file\'s entry');
// the same folder opened twice is '/<name> (2)': its marks are stored with the folder's own name, so they show in both
const src2 = sources.add(new DiskSource(resolve(dir)));
await call('/api/folder?d=' + encodeURIComponent(src2.path));
r = await call('/api/marks', { d: src2.path, name: nm, hero: 1 });
ok(r.status === 200 && src2.path.endsWith(' (2)') && (await call('/api/marks?d=' + D)).j.marks[nm]?.hero === 1, 'a mark made in ' + src2.path + ' shows in ' + src.path);
await call('/api/marks', { d: src2.path, name: nm, hero: 0 });
sources.remove(src2.path);

// images
const P = encodeURIComponent(src.path + '/' + nm), jpg = b => b && b[0] === 0xff && b[1] === 0xd8;
for (const k of ['thumb', 'prvw', 'full']) { const x = await call(`/api/${k}?p=${P}`); ok(x.status === 200 && x.headers['Content-Type'] === 'image/jpeg' && jpg(x.body), k + ' is a JPEG'); }
const ref = readFileSync(refPath, 'utf8').trim().split('\n').map(l => JSON.parse(l)).find(o => o.file && basename(o.file) === nm);
const px = await call(`/api/full?p=${P}&r=raw&fmt=rgba&tone=exp&ev=0`);
if (ref && ref.crop) {
  const [, , w, h] = ref.crop; // rawcrop: [left, top, width, height]
  ok(px.headers['X-Pixel-Format'] === 'rgba' && +px.headers['X-Image-Width'] === w && +px.headers['X-Image-Height'] === h && px.body.length === w * h * 4, `RAW view rgba ${px.headers['X-Image-Width']}x${px.headers['X-Image-Height']} (reference ${w}x${h})`);
} else ok(px.headers['X-Raw-Fallback'], 'RAW view falls back on a body without one (' + (px.headers['X-Raw-Fallback'] || 'no fallback') + ')');
const fb = await call(`/api/full?p=${P}&r=raw`);
ok(fb.headers['X-Raw-Fallback'] === 'no JPEG encoder in Node' && jpg(fb.body), 'RAW view JPEG falls back to the camera JPEG with a reason');

// refusals
ok((await call('/api/thumb?p=' + encodeURIComponent('/elsewhere/x.CR3'))).status === 403, 'file outside the open folders: 403');
ok((await call('/api/thumb?p=' + encodeURIComponent(src.path + '/nope.CR3'))).status === 403, 'unknown file: 403');
ok((await call('/api/pairs')).status === 404, 'route not ported: 404');

console.log(bad ? `${bad} checks failed` : 'all checks passed');
process.exit(bad ? 1 : 0);
