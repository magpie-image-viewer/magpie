// SPDX-License-Identifier: GPL-3.0-or-later
// web/tests/cull_check.mjs - Copy to folder in the browser backend (web/app/cull.js, the /api/cull* and /api/culls
// routes of backend.js) in Node, against native af_viewer.Cull on the same steps (web/tests/ref_cull.py). The folder
// dialog is a stand-in handing out folders on disk (nodedir.mjs). Checks: every reply (status code; the copy's
// status, file, dest and size; the error and suggested name), 400 texts aside (the browser makes a typed folder
// inside the selected one: its own text); the copy log rows (status, name, size, date, dest folder); the copy marks;
// the copies byte for byte; the folder list's keys; a photo folder refused; no dialog in a browser without one.
//   node web/tests/cull_check.mjs OUT/web/engine DIR REF.json SCRATCH
import { readFileSync, writeFileSync, rmSync, existsSync } from 'node:fs';
import { resolve } from 'node:path';
import { nodeBackend, DiskSource } from './node_backend.mjs';
import { NodeDir } from './nodedir.mjs';
import { Cull, MemFolders, photoRefuse } from '../app/cull.js';
import { RowLog, MemRatings, readRows } from '../app/ratings.js';

const [engDir, dir, refPath, scratch] = process.argv.slice(2);
const ref = JSON.parse(readFileSync(refPath, 'utf8'));
let bad = 0;
const ok = (cond, what) => { if (!cond) { bad++; console.log('FAIL ' + what); } else console.log('ok   ' + what); };
const J = JSON.stringify;

const { src, be, call, sources } = await nodeBackend(engDir, dir);
const D = encodeURIComponent(src.path);
let f;
for (let i = 0; i < 6000; i++) { f = (await call('/api/folder?d=' + D)).j; if (f.state !== 'running') break; await new Promise(r => setTimeout(r, 50)); }
ok(f.state === 'done', 'folder pass done');
ok(J(f.files.slice().sort().slice(0, 4)) === J(ref.files), 'the same first four files as the reference: ' + ref.files.join(' '));

const root = resolve(scratch, 'web');
rmSync(root, { recursive: true, force: true });
const log = new RowLog(new MemRatings());
let next = null; // the folder the stand-in dialog hands out
be.cull = new Cull({ folders: new MemFolders(), log, pick: async () => next, refuse: photoRefuse(sources) });
const k = await call('/api/cull/folders');
ok(J(Object.keys(k.j).sort()) === J(['folders', 'last', 'local']) && k.j.local === true && k.j.folders.length === 0 && k.j.last === null, 'GET /api/cull/folders before a copy: ' + J(k.j));

const got = [];
for (const s of ref.steps) {
  const p = src.path + '/' + ref.files[s.i];
  if (s.op === 'junk') { writeFileSync(resolve(root, s.dest, ref.files[s.i]), '0123456789'); got.push({ status: 200 }); continue; }
  if (s.op === 'culls') { got.push({ status: 200, files: (await call('/api/culls?d=' + D)).j.files }); continue; }
  if (s.op === 'forget') { const r = await call('/api/cull/forget', { dest: s.dest }); got.push(r.status === 200 ? { status: 200, folders: r.j.folders.map(x => x.path) } : { status: r.status, error: r.j.error, suggest: r.j.suggest ?? null }); continue; }
  let body = { path: p, dest: s.dest, new: !!s.new, near: s.near, last: !!s.last, rename: !!s.rename };
  if (s.new && s.dest === 'D1') { // the page's Browse: the dialog, then the copy into the chosen folder
    next = new NodeDir(resolve(root, 'D1'));
    const pk = await call('/api/cull/pick', {});
    body = { ...body, dest: pk.j.path };
  }
  const r = await call('/api/cull', body);
  got.push(r.status === 200 ? { status: 200, status2: r.j.status, file: r.j.file, dest: r.j.dest, size: r.j.size } : { status: r.status, error: r.j.error, suggest: r.j.suggest ?? null });
}
const norm = (r, i) => {
  if (r.status === 200 && 'status2' in r) return J({ status: r.status2, file: r.file, dest: r.dest, size: r.size });
  if (r.status === 200) return J(r);
  return J(ref.steps[i].op === 'copy' && r.status === 400 ? { status: 400 } : { status: r.status, error: r.error, suggest: r.suggest });
};
const want = ref.replies.map((r, i) => (typeof r.status === 'string' ? J({ status: r.status, file: r.file, dest: r.dest, size: r.size }) : norm(r, i)));
const diff = got.map((r, i) => (norm(r, i) === want[i] ? null : i + ' ' + J(ref.steps[i]) + ': ' + norm(r, i) + ' / ' + want[i])).filter(Boolean);
ok(!diff.length, ref.steps.length + ' steps answered as native (' + got.map(r => r.status2 || r.status).join(' ') + ')' + (diff.length ? ': ' + diff.join('; ') : ''));

// the log
const nat = readRows(ref.log).rows, mine = await log.rows();
const ld = [];
for (let i = 0; i < Math.max(nat.length, mine.length); i++) {
  const a = mine[i] || {}, b = nat[i] || {};
  for (const c of ['status', 'name', 'size']) if ((a[c] ?? '') !== (b[c] ?? '')) ld.push(i + ' ' + c + ' ' + J(a[c]) + ' / ' + J(b[c]));
  if ((a.mtime || b.mtime) && !(Math.abs(Number(a.mtime) - Number(b.mtime)) < 0.001)) ld.push(i + ' mtime ' + a.mtime + ' / ' + b.mtime);
  const base = x => (x || '').slice((x || '').lastIndexOf('/') + 1);
  if (base(a.dest) !== base(b.dest)) ld.push(i + ' dest ' + a.dest + ' / ' + b.dest);
  if (a.path !== src.path + '/' + (b.path || '').slice((b.path || '').lastIndexOf('/') + 1)) ld.push(i + ' path ' + a.path);
}
ok(!ld.length && mine.length === nat.length, 'copy log: ' + mine.length + ' rows as native (status, name, size, date, dest folder; path the page\'s)' + (ld.length ? ': ' + ld.slice(0, 6).join('; ') : ''));
ok(J(got.find(r => r.files)?.files) === J(ref.culls), 'copy marks as native: ' + J(ref.culls));

// the copies byte for byte; the typed folder made inside the selected one
const same = (a, b) => existsSync(b) && readFileSync(a).equals(readFileSync(b));
const pairs = [[0, 'D1/' + ref.files[0]], [1, 'D1/' + ref.files[1]], [2, 'D1/' + ref.files[2].replace(/(\.[^.]+)$/, ' (1)$1')], [3, 'D1/Sub/' + ref.files[3]]];
ok(pairs.every(([i, t]) => same(resolve(dir, ref.files[i]), resolve(root, t))), 'the copies are the source files byte for byte (' + pairs.map(x => x[1]).join(', ') + ')');
ok(readFileSync(resolve(root, 'D1', ref.files[2]), 'utf8') === '0123456789', 'the different file of that name is left as it was');

// refusals
next = new NodeDir(resolve(dir)); // the photo folder itself: DiskSource has no handle, so a handle source stands in
const hs = { list: () => [{ handle: { resolve: async h => (h.p === resolve(dir) ? [] : null) } }] };
const c2 = new Cull({ folders: new MemFolders(), log: new RowLog(new MemRatings()), pick: async () => next, refuse: photoRefuse(hs) });
let e2 = null;
try { await c2.choose(); } catch (e) { e2 = e; }
ok(e2 && e2.status === 403 && /photo folder/.test(e2.message) && !(await c2.entries()).length, 'a photo folder is refused and not listed: ' + (e2 && e2.message));
next = null;
ok(J((await call('/api/cull/pick', {})).j) === J({ cancelled: true }), 'a dialog closed without a folder: {cancelled: true}');
be.cull = new Cull({ folders: new MemFolders(), log: new RowLog(new MemRatings()) });
const np = await call('/api/cull/pick', {});
ok(np.status === 501 && (await call('/api/cull/folders')).j.local === false, 'a browser without folder access: no dialog (501), local false: ' + np.j.error);
ok((await call('/api/cull', { path: '/elsewhere/x.CR3', dest: 'D1' })).status === 403 && (await be.handle({ method: 'POST', url: '/api/cull', body: '{' })).status === 400, 'a file outside the open folders: 403; bad JSON: 400');
rmSync(root, { recursive: true, force: true });
console.log(bad ? bad + ' checks failed' : 'all checks passed');
process.exit(bad ? 1 : 0);
