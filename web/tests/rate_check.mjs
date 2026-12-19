// SPDX-License-Identifier: GPL-3.0-or-later
// web/tests/rate_check.mjs - Rating tools in the browser backend (web/app/ratings.js, the /api/rate, /api/ratings and
// /api/ratetools routes of backend.js) in Node, against the native ratings file of the same sequence of ratings
// (web/tests/ref_rate.py: af_viewer.parse_rating, rate_snapshot, Ratings.add on the native folder rows). Checks: the
// constants of ratecols.js, every reply, the folder reply, the rated count, the rows column by column (t, path and the
// microseconds of mtime aside), the CSV store on a folder on disk (header, append, a last line without its newline, a
// header without a newer column, a file that is not a ratings file), the move between stores, and that a row counts
// only on the file it was made on.
//   node web/tests/rate_check.mjs OUT/web/engine DIR REF.json SCRATCH
import { readFileSync, writeFileSync, mkdirSync, rmSync, statSync, existsSync } from 'node:fs';
import { resolve } from 'node:path';
import { nodeBackend } from './node_backend.mjs';
import * as C from '../app/ratecols.js';
import { Ratings, MemRatings, CsvRatings, readRows, csvLine, FILE, pyStr, pyRound } from '../app/ratings.js';

const [engDir, dir, refPath, scratch] = process.argv.slice(2);
const ref = JSON.parse(readFileSync(refPath, 'utf8'));
let bad = 0;
const ok = (cond, what) => { if (!cond) { bad++; console.log('FAIL ' + what); } else console.log('ok   ' + what); };
const J = JSON.stringify;

ok(J(ref.consts) === J(Object.fromEntries(Object.keys(ref.consts).map(k => [k, C[k]]))), 'ratecols.js holds the native constants (' + C.RATE_COLS.length + ' columns, model ' + C.MODEL_FA + '); else: python web/tests/ref_rate.py --cols > web/app/ratecols.js');
ok(pyStr(1e-7) === '1e-07' && pyStr(0.0001) === '0.0001' && pyStr(1.5e-5) === '1.5e-05' && pyStr(1e16) === '1e+16' && pyStr(true) === 'True' && pyStr([1, 'a']) === "[1, 'a']" && pyRound(2.5) === 2 && pyRound(3.5) === 4 && pyRound(-0.5) === 0, 'Python number, list and round forms');

const { src, be, call } = await nodeBackend(engDir, dir);
const D = encodeURIComponent(src.path);
let f;
for (let i = 0; i < 6000; i++) { f = (await call('/api/folder?d=' + D)).j; if (f.state !== 'running') break; await new Promise(r => setTimeout(r, 50)); }
ok(f.state === 'done', 'folder pass done');
ok(J((await call('/api/ratetools')).j) === J({ on: false, setting: null, rated: 0 }) && J((await call('/api/ratings?d=' + D)).j) === '{}', 'nothing rated: tools off, no ratings');

// the sequence
const rep = [];
for (const s of ref.steps) rep.push(await call('/api/rate', { ...s.body, p: src.path + '/' + s.file }));
const want = ref.replies.map(r => J(r)), got = rep.map(r => J(r.status === 200 ? { status: 200, ...r.j } : { status: r.status, ...r.j }));
const rd = want.map((w, i) => (w === got[i] ? null : i + ': ' + got[i] + ' / ' + w)).filter(Boolean);
ok(!rd.length, ref.steps.length + ' POST /api/rate replies as native (' + ref.replies.filter(r => r.status === 200).length + ' written, ' + ref.replies.filter(r => r.status !== 200).length + ' refused)' + (rd.length ? ': ' + rd.join('; ') : ''));
const fo = (await call('/api/ratings?d=' + D)).j, strip = o => Object.fromEntries(Object.entries(o).map(([k, v]) => [k, { ...v, t: null }]));
ok(J(strip(fo)) === J(strip(ref.folder)), 'GET /api/ratings as native: ' + Object.keys(fo).length + ' rated (' + Object.entries(fo).map(([k, v]) => k + ' ' + v.rating).join(', ') + ')' + (J(strip(fo)) === J(strip(ref.folder)) ? '' : ': ' + J(fo) + ' / ' + J(ref.folder)));
ok((await call('/api/ratetools')).j.rated === ref.rated && (await call('/api/ratetools')).j.on === true, 'rated ' + ref.rated + ' as native; the tools are on without a saved choice');

// the rows, column by column
{
  const nat = readRows(ref.csv), mine = await be.ratings.cur.rows();
  ok(J(nat.cols) === J(C.RATE_COLS), 'the native file has the ' + C.RATE_COLS.length + ' columns of ratecols.js in that order');
  ok(nat.rows.length === mine.length, 'rows: ' + mine.length + ' / native ' + nat.rows.length);
  const num = s => (s === '' ? NaN : Number(s)), diff = new Map(), cnt = new Map();
  for (let i = 0; i < Math.min(nat.rows.length, mine.length); i++) for (const k of C.RATE_COLS) {
    if (k === 't' || k === 'path') continue;
    const a = String(mine[i][k] ?? ''), b = nat.rows[i][k] ?? '';
    cnt.set(k, (cnt.get(k) || 0) + (b !== '' ? 1 : 0));
    if (a === b) continue;
    if (k === 'mtime' && Math.abs(num(a) - num(b)) < 0.001) continue; // File.lastModified is in ms
    const x = num(a), y = num(b);
    if (Number.isFinite(x) && Number.isFinite(y) && Math.abs(x - y) <= 1e-9 * Math.max(Math.abs(x), Math.abs(y))) continue;
    if (!diff.has(k)) diff.set(k, []);
    diff.get(k).push(i + ' ' + J(a) + ' / ' + J(b));
  }
  const filled = [...cnt].filter(([, n]) => n).map(([k]) => k);
  ok(!diff.size, 'every column of every row as native, t and path aside (' + filled.length + ' columns hold a value natively)' + (diff.size ? ': ' + [...diff].map(([k, v]) => k + ' [' + v.slice(0, 2).join('; ') + ']').join(', ') : ''));
  ok(mine.every(r => r.path.startsWith(src.path + '/') && r.dir === src.path.split('/').pop()), 'the path column holds the folder as the page names it (' + mine[0].path + ')');
}

// a row counts only on the file it was made on
{
  const n0 = ref.steps[0].file, last = (await be.ratings.cur.rows()).filter(r => r.file === n0).pop();
  await be.ratings.add({ ...last, size: '1', rating: 'sharp', grade: 'sharp', tags: '' });
  ok(!((await call('/api/ratings?d=' + D)).j[n0]), 'a rating made on another file of the same name (other size) is not shown');
  await be.ratings.add({ ...last, mtime: (Number(last.mtime) + 3600).toFixed(6) });
  ok((await call('/api/ratings?d=' + D)).j[n0]?.rating === last.rating, 'a date a whole hour off (a FAT card) still counts');
  await be.ratings.add({ ...last, mtime: (Number(last.mtime) + 100).toFixed(6) });
  ok(!((await call('/api/ratings?d=' + D)).j[n0]), 'a date 100 s off does not');
  await be.ratings.add(last);
}

// refusals and the setting
ok((await call('/api/rate', { p: '/elsewhere/x.CR3', grade: 'sharp' })).status === 400 && (await call('/api/rate', { p: src.path + '/nope.CR3', grade: 'sharp' })).status === 400, 'a file outside the open folders or not in it: 400');
ok((await be.handle({ method: 'POST', url: '/api/rate', body: '{' })).status === 400, 'bad JSON: 400');
ok((await call('/api/ratings?d=' + encodeURIComponent('/elsewhere'))).status === 403 && (await call('/api/ratings')).status === 403, 'ratings of a folder not open: 403');
let t = await call('/api/ratetools', { on: false });
ok(t.status === 200 && J(t.j) === J({ ok: true, on: false, setting: false, rated: ref.rated }), 'switch off: ' + J(t.j));
ok((await call('/api/ratetools', { on: 'yes' })).status === 400 && (await call('/api/ratetools')).j.on === false, 'on must be a boolean: 400, the setting kept');

// the CSV store on a folder on disk (a stand-in for a FileSystemDirectoryHandle)
class NodeDir {
  constructor(p) { this.p = p; mkdirSync(p, { recursive: true }); }
  async getFileHandle(name, o = {}) {
    const fp = resolve(this.p, name);
    if (!existsSync(fp)) { if (!o.create) throw Object.assign(new Error('not found'), { name: 'NotFoundError' }); writeFileSync(fp, ''); }
    return {
      getFile: async () => new File([readFileSync(fp)], name, { lastModified: statSync(fp).mtimeMs }),
      createWritable: async (w = {}) => {
        let buf = w.keepExistingData ? Buffer.from(readFileSync(fp)) : Buffer.alloc(0), pos = 0;
        return {
          seek: async n => { pos = n; },
          write: async s => { const b = Buffer.from(s, 'utf8'), out = Buffer.alloc(Math.max(buf.length, pos + b.length)); buf.copy(out); b.copy(out, pos); buf = out; pos += b.length; },
          close: async () => writeFileSync(fp, buf),
        };
      },
    };
  }
}
{
  const sp = resolve(scratch, 'rate-csv');
  rmSync(sp, { recursive: true, force: true });
  const nd = new NodeDir(sp), csv = new CsvRatings(nd), mine = await be.ratings.cur.rows();
  const r = new Ratings(new MemRatings());
  await r.cur.append(mine);
  await r.use(csv);
  const text = readFileSync(resolve(sp, FILE), 'utf8');
  const lastOf = rows => { const m = new Map(); for (const x of rows) { m.delete(x.path); m.set(x.path, x); } return [...m.values()]; };
  ok(text === csvLine(C.RATE_COLS) + lastOf(mine).map(x => csvLine(C.RATE_COLS.map(k => x[k]))).join(''), 'a move into a Magpie folder writes the header and the last row of each path (' + lastOf(mine).length + ' rows, ' + text.length + ' bytes)');
  ok(J(await csv.rows()) === J(lastOf(mine).map(x => Object.fromEntries(C.RATE_COLS.map(k => [k, String(x[k] ?? '')])))), 'the rows read back as written');
  writeFileSync(resolve(sp, FILE), text.slice(0, -2)); // the last line without its newline
  await csv.append([mine[0]]);
  const t2 = readFileSync(resolve(sp, FILE), 'utf8');
  ok(t2 === text + csvLine(C.RATE_COLS.map(k => mine[0][k])), 'an append after a last line without its newline adds it first');
  const short = C.RATE_COLS.slice(0, -2); // a file written before the last two columns
  writeFileSync(resolve(sp, FILE), csvLine(short) + csvLine(short.map(k => mine[0][k])));
  await csv.append([mine[1]]);
  const t3 = readRows(readFileSync(resolve(sp, FILE), 'utf8'));
  ok(J(t3.cols) === J(C.RATE_COLS) && t3.rows.length === 2 && t3.rows[0].size === '' && t3.rows[1].mtime === mine[1].mtime, 'a header without the newer columns gets them; the older row keeps them empty');
  writeFileSync(resolve(sp, FILE), 'a,b\r\n1,2\r\n');
  let err = '';
  try { await csv.append([mine[0]]); } catch (e) { err = e.message; }
  ok(/not a ratings file/.test(err) && readFileSync(resolve(sp, FILE), 'utf8') === 'a,b\r\n1,2\r\n', 'a file that is not a ratings file is refused and left as it is');
  const q = 'x,"y"\nz';
  ok(J(readRows(csvLine(['path', 'rating']) + csvLine([q, 'sharp'])).rows) === J([{ path: q, rating: 'sharp' }]), 'a cell with a comma, a quote and a line break reads back');
  rmSync(sp, { recursive: true, force: true });
}

console.log(bad ? bad + ' checks failed' : 'all checks passed');
process.exit(bad ? 1 : 0);
