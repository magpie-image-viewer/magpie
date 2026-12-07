// SPDX-License-Identifier: GPL-3.0-or-later
// web/tests/engine_check.mjs - the browser engine (OUT/web/engine, web/build.sh) against the native reference
// (web/tests/ref_engine.py) on the same CR3 files, in Node. Prints one line per file and a summary; exit 1 on a
// mismatch. usage: node web/tests/engine_check.mjs OUT/web/engine REF.jsonl
import { createHash } from 'node:crypto';
import { readFileSync } from 'node:fs';
import { dirname, basename, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const [engDir, refPath] = process.argv.slice(2);
const { default: createModule } = await import(pathToFileURL(resolve(engDir, 'crxweb.js')));
const { makeEngine } = await import(pathToFileURL(resolve(engDir, 'engine.js')));
const { lutExposure, lutMatched } = await import(pathToFileURL(resolve(engDir, 'params.js')));
const M = await createModule();
const E = makeEngine(M);
const sha = b => createHash('sha256').update(b).digest('hex');
const lines = readFileSync(refPath, 'utf8').trim().split('\n').map(l => JSON.parse(l.replace(/\bNaN\b/g, 'null')));
const ref0 = lines.shift();
let bad = 0, n = 0, skipped = 0, rawpy = 0;
const say = (ok, what) => {
  if (!ok) bad++;
  return ok ? '' : ' FAIL:' + what;
};
// the tone LUTs, independent of any file
const luts = { exp0: sha(lutExposure(0)), exp1: sha(lutExposure(1)), std: sha(lutMatched()) };
for (const k of Object.keys(luts)) console.log(`lut ${k}: ${luts[k] === ref0.luts[k] ? 'same' : 'DIFFERENT'}`), (bad += luts[k] === ref0.luts[k] ? 0 : 1);

const mounts = new Map();
const pathOf = f => {
  const d = dirname(f);
  if (!mounts.has(d)) {
    const m = '/m' + mounts.size;
    M.FS.mkdir(m);
    M.FS.mount(M.NODEFS, { root: d }, m);
    mounts.set(d, m);
  }
  return mounts.get(d) + '/' + basename(f);
};
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const keyDiff = (a, b) => {
  const ks = new Set([...Object.keys(a || {}), ...Object.keys(b || {})]);
  return [...ks].filter(k => !same(a?.[k], b?.[k])).slice(0, 6);
};
for (const r of lines) {
  n++;
  const p = pathOf(r.file);
  let line = basename(r.file), t0 = performance.now();
  try {
    const m = E.meta(p);
    const tm = performance.now() - t0;
    if (r.meta_err) line += ` meta: native error (${r.meta_err.slice(0, 60)}), web status ${m.metaStatus}`;
    else line += say(same(m.meta, r.meta), 'meta keys ' + keyDiff(m.meta, r.meta).join(',')) || ` meta same (${tm.toFixed(1)} ms)`;
    if (r.why) {
      const v = E.render(p);
      line += v.why ? ' render: no RAW view on both' : say(false, 'render: web renders, native says ' + r.why);
    } else {
      t0 = performance.now();
      const v = E.render(p);
      const tr = performance.now() - t0;
      if (v.why && r.backend === 'rawpy') rawpy++, (line += ' render: native decodes it with rawpy, the browser has no RAW view (camera JPEG; ' + v.why + ')');
      else if (v.why) line += say(false, 'render: ' + v.why);
      else {
        const pr = v.params;
        line += say(same(pr.black, r.black) && pr.white === r.white && same(pr.wb, r.wb), 'levels or wb') ;
        line += say(same(pr.rgbCam, r.rgb_cam), 'rgb_cam ' + JSON.stringify(pr.rgbCam.map((x, i) => x - r.rgb_cam[i])));
        const rgb = new Uint8Array((v.rgba.length / 4) * 3);
        for (let i = 0, j = 0; i < v.rgba.length; i += 4, j += 3) (rgb[j] = v.rgba[i]), (rgb[j + 1] = v.rgba[i + 1]), (rgb[j + 2] = v.rgba[i + 2]);
        if (r.rgb_sha == null) skipped++, (line += ' render: no native hash');
        else line += say(sha(rgb) === r.rgb_sha, 'render pixels') || ` render same ${v.width}x${v.height} (${tr.toFixed(0)} ms)`;
      }
    }
  } catch (e) {
    line += r.meta_err && r.why ? ' both fail (' + String(e.message).slice(0, 60) + ')' : say(false, 'web error ' + e.message);
  }
  console.log(line);
}
console.log(`${n} files, ${bad} mismatches, ${skipped} without a native render hash, ${rawpy} rawpy-only bodies without a RAW view`);
process.exit(bad ? 1 : 0);
