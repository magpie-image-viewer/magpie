// SPDX-License-Identifier: GPL-3.0-or-later
// web/app/debugpkg.js - the Debug package of one frame (field/debugpack.py, format "magpie-debug/1"), built in the
// browser: the pure parts (clean, canon, tags_clean, make_target, af_points, the README, the PNGs and the zip's members)
// here, the gathering (af_viewer.py debug_gather) in backend.js. The same members and keys as native; the differences
// are named in web/FEATURES.md (every member stored, the manifest's versions and libraries from the build, no Python).
import { f as pyf } from './pyfmt.js';
import { afBoxes, inFocusPoints } from './rows.js';

export const FORMAT = 'magpie-debug/1';
export const PREVIEW_QUALITY = 95;
export const LUMA_SCALE = 65535;
export const PAD = 2; // rawcrop.PAD
const SECRET_TAGS = /serial|owner|gps|artist|copyright|author|camerainfo|userdef/i;
const PATH_KEY = /dir|folder|root|path|copy|recent|last|file/i;
const r1 = v => Number(pyf(v, 1)); // round(v, 1)
const pyRound = v => { const f = Math.floor(v), d = v - f; return d > 0.5 || (d === 0.5 && f % 2 !== 0) ? f + 1 : f; }; // round(v)

export const README = ({ raw }) => `Magpie debug package (${FORMAT})

One frame, packed so that an agent can replay what the viewer measured, offline.

  manifest.json              what this is: format, source file (name, size, sha256, mtime), git commit of the viewer,
                             every version constant, library versions, MAGPIE_* environment, viewer settings, gaps
  target.json                what was measured: kind (box, mask or none), the box in RAW sensor pixels, the camera's
                             AF points, the subject source, the mask file
  target_mask.png            only for a mask target: 8-bit mask (255 inside), at the full resolution the runtime reads
  readings/frame.json        every reading the viewer holds for the frame: the Inspector rows (the numbers behind every
                             displayed value), the heat maps, the level and why, the scores, the Frame Noise line, Green
                             Detail registration, the Noise Ceiling, the maker-note AF data, the frame's stored rows
  readings/burst.json        the summary rows of every frame of this frame's burst (no neighbour CR3 is included)
  logs/session.jsonl         the viewer's session log up to the package (what it scored, showed and failed at), one JSON record per line
  raw/${raw}   the CR3, byte for byte; re-process this file to reproduce the readings
  images/preview.jpg         the full frame as the viewer shows it, the target drawn (JPEG quality ${PREVIEW_QUALITY})
  images/target_crop.png     16-bit grey PNG: the RAW luma of the target region before any display gamma, linear:
                             value / ${LUMA_SCALE} = linear luma, 1.0 clipped (the pipeline's own demosaic and camera matrix)
  images/target_crop_display.png   the same crop as 8-bit grey with the Scoring Tone (median to 0.18, sRGB gamma)

Coordinates: boxes in target.json are RAW sensor pixels (the full sensor mosaic, margins included). The viewer's own
image pixels are those of the embedded JPEG, unrotated: sensor px = image px + (crop_left, crop_top) (target.json crop).

Package name: magpie-debug-<h>.zip, h = first 16 hex digits of sha256 over the CR3's sha256 (hex), the canonical JSON
(sorted keys, compact separators) of target.json and the canonical JSON of manifest.versions.

This package was made by the browser version of the viewer (manifest.producer): its readings are the browser's, which
match the native viewer's except where web/FEATURES.md names a difference.

PRIVACY: the CR3 carries its EXIF and maker notes: the camera body and lens serial numbers, possibly GPS and the owner
name. readings/frame.json leaves the serial, owner and GPS tags out, the CR3 does not. Share the package deliberately.
`;

// debugpack.clean: a JSON-safe copy (NaN and infinity as null, typed arrays and Sets as lists, Maps as objects, bytes as
// a size note); keys whose value is undefined are left out
export function clean(v) {
  if (v === null || v === undefined || typeof v === 'boolean' || typeof v === 'string') return v ?? null;
  if (typeof v === 'number') return Number.isFinite(v) ? v : null;
  if (typeof v === 'bigint') return Number(v);
  if (v instanceof Uint8Array || v instanceof ArrayBuffer) return `<${v.byteLength} bytes>`;
  if (ArrayBuffer.isView(v)) return Array.from(v, clean);
  if (Array.isArray(v) || v instanceof Set) return Array.from(v, clean);
  if (v instanceof Map) return Object.fromEntries([...v].map(([k, x]) => [String(k), clean(x)]));
  if (typeof v === 'object') {
    const o = {};
    for (const [k, x] of Object.entries(v)) if (x !== undefined) o[k] = clean(x);
    return o;
  }
  return String(v);
}
// debugpack.canon: sorted keys, compact separators, ASCII (JavaScript's number text: 1.0 is "1", so the package name is
// not native's for the same frame)
const ESC = '\\' + 'u';
export function canon(obj) {
  const sort = v => (Array.isArray(v) ? v.map(sort) : v && typeof v === 'object' ? Object.fromEntries(Object.keys(v).sort().map(k => [k, sort(v[k])])) : v);
  return JSON.stringify(sort(clean(obj))).replace(/[^\x00-\x7f]/g, c => ESC + c.charCodeAt(0).toString(16).padStart(4, '0'));
}
const hex = b => Array.from(new Uint8Array(b), x => x.toString(16).padStart(2, '0')).join('');
export const sha256hex = async data => hex(await crypto.subtle.digest('SHA-256', data));
export const packageHash = async (cr3hex, target, versions) => (await sha256hex(new TextEncoder().encode(cr3hex + canon(target) + canon(versions)))).slice(0, 16);
export const jsonBytes = obj => new TextEncoder().encode(JSON.stringify(clean(obj), null, 1));
export const isoUtc = ms => new Date(ms).toISOString().replace(/\.\d+Z$/, 'Z');

export const tagsClean = tags => Object.fromEntries(Object.entries(tags || {}).filter(([k]) => !SECRET_TAGS.test(String(k))));

// debugpack.clean_settings
export function cleanSettings(cfg) {
  const out = {}, isPath = s => typeof s === 'string' && (s.includes('/') || s.includes('\\'));
  const scalar = x => x === null || ['boolean', 'number', 'string'].includes(typeof x);
  for (const k of Object.keys(cfg || {}).sort()) {
    let v = cfg[k];
    if (PATH_KEY.test(k)) continue;
    if (isPath(v)) v = '<path>';
    if (scalar(v)) out[k] = v;
    else if (Array.isArray(v) && v.length <= 16 && v.every(x => x !== null && scalar(x))) out[k] = v.map(x => (isPath(x) ? '<path>' : x));
    else if (v && typeof v === 'object' && !Array.isArray(v) && Object.keys(v).length <= 32) out[k] = cleanSettings(v);
  }
  return out;
}

// debugpack.af_points
export function afPoints(tags, imgWH) {
  const t = tags || {}, n = parseInt(t.ValidAFPoints || 0, 10) || 0;
  if (!n) return [];
  const arr = k => String(t[k] ?? '').split(/\s+/).filter(Boolean).map(x => parseInt(x, 10)).slice(0, n);
  let boxes = [], inf = new Set();
  try { boxes = afBoxes(t, ...(imgWH || [null, null])); } catch { boxes = []; }
  try { inf = new Set(inFocusPoints(t)); } catch { inf = new Set(); }
  const ws = arr('AFAreaWidths'), hs = arr('AFAreaHeights'), xs = arr('AFAreaXPositions'), ys = arr('AFAreaYPositions'), out = [];
  for (let i = 0; i < Math.min(n, ws.length, hs.length, xs.length, ys.length); i++)
    out.push({ i, x: xs[i], y: ys[i], w: ws[i], h: hs[i], box_jpeg: i < boxes.length ? boxes[i].map(r1) : null, in_focus: inf.has(i) });
  return out;
}

// debugpack._parse_box
export function parseBox(s) {
  for (const part of String(s ?? '').split(';')) {
    const v = part.split(',').map(x => (x.trim() === '' ? NaN : Number(x)));
    if (v.length === 4 && v.every(Number.isFinite) && v[2] > v[0] && v[3] > v[1]) return v;
  }
  return null;
}

// debugpack.make_target for the browser: no subject (no detector), so the box branch only -> {target, overlay, region, gaps}
export function makeTarget(fr, row, geom, tags, mode, src) {
  const gaps = [];
  const imgWH = geom && geom.img ? geom.img : [fr.img_w, fr.img_h];
  const off = geom && geom.crop ? [geom.crop[0], geom.crop[1]] : null;
  if (!off) gaps.push('target.coords: no RAW crop geometry (not a CR3): boxes are image px of the embedded JPEG');
  const toSensor = b => (b == null ? null : off ? [r1(b[0] + off[0]), r1(b[1] + off[1]), r1(b[2] + off[0]), r1(b[3] + off[1])] : b.map(r1));
  const afMode = fr.af_mode || 'none';
  const cam = afMode === 'single' ? parseBox(fr.af_boxes) : parseBox((row || {}).mbox || fr.mbox);
  let kind = 'none', box = null, srcname = 'none';
  if (afMode === 'single' && cam) [kind, box, srcname] = ['box', cam, 'af_box'];
  if (kind === 'none') gaps.push('target: no target (the frame has no single AF box and no selected subject); no crop and no mask');
  const pts = afPoints(tags, imgWH[0] ? imgWH : null);
  const target = {
    kind,
    box: toSensor(box),
    coords: off
      ? 'RAW sensor pixels (x0, y0, x1, y1) of the full sensor mosaic, margins included; sensor px = image px of the embedded JPEG (unrotated) + crop offset (crop_left, crop_top)'
      : 'image px of the embedded JPEG, unrotated (no RAW crop geometry)',
    box_jpeg: box === null ? null : box.map(r1),
    cam_box: toSensor(cam),
    cam_box_jpeg: cam === null ? null : cam.map(r1),
    zone_box: null,
    af_mode: afMode,
    af_points: pts,
    subject_source: srcname,
    mask_file: null,
    mask_origin_jpeg: null,
    mask_packed: null,
    subject: null,
    view: { mode: mode ?? null, src: src ?? null },
    image_wh: imgWH[0] ? [...imgWH] : null,
    crop: geom && geom.crop ? [...geom.crop] : null,
    sensor_wh: geom && geom.sensor ? [...geom.sensor] : null,
    crop_scale: LUMA_SCALE,
  };
  const overlay = { boxes: [], segments: [] };
  if (box !== null) overlay.boxes.push([box, [255, 220, 0], 'target']);
  if (cam !== null && (kind !== 'box' || String(cam) !== String(box))) overlay.boxes.push([cam, [0, 220, 255], 'camera AF']);
  const camR = cam && String(cam.map(r1));
  for (const p of pts) if (p.box_jpeg && String(p.box_jpeg) !== camR) overlay.boxes.push([p.box_jpeg, [0, 160, 255], '']);
  return { target, overlay, region: box, gaps };
}

// debugpack.target_crops: the region rounded and clipped to the RAW crop -> [x0, y0, x1, y1] or a gap text
export function cropRegion(region, crop) {
  let [x0, y0, x1, y1] = region.map(pyRound);
  [x0, y0, x1, y1] = [Math.max(PAD, x0), Math.max(PAD, y0), Math.min(crop[2] - PAD, x1), Math.min(crop[3] - PAD, y1)];
  if (x1 - x0 < 8 || y1 - y0 < 8) return 'images/target_crop*: the target region is too small or outside the RAW crop';
  return [x0, y0, x1, y1];
}

// ---- PNG: grey, 8 or 16 bit (big-endian samples), filter 0, zlib by CompressionStream (else stored blocks) ----
const CRC = (() => {
  const t = new Uint32Array(256);
  for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0; }
  return t;
})();
const crc32 = (b, c = 0xffffffff) => { for (let i = 0; i < b.length; i++) c = CRC[(c ^ b[i]) & 0xff] ^ (c >>> 8); return (c ^ 0xffffffff) >>> 0; };
function chunk(type, data) {
  const o = new Uint8Array(12 + data.length), dv = new DataView(o.buffer);
  dv.setUint32(0, data.length);
  for (let i = 0; i < 4; i++) o[4 + i] = type.charCodeAt(i);
  o.set(data, 8);
  dv.setUint32(8 + data.length, crc32(o.subarray(4, 8 + data.length)));
  return o;
}
function adler(b) { let a = 1, s = 0; for (let i = 0; i < b.length; i++) { a = (a + b[i]) % 65521; s = (s + a) % 65521; } return ((s << 16) | a) >>> 0; }
function zlibStored(raw) {
  const n = Math.max(1, Math.ceil(raw.length / 65535)), o = new Uint8Array(2 + raw.length + 5 * n + 4);
  o[0] = 0x78, o[1] = 0x01;
  let p = 2;
  for (let i = 0; i < n; i++) {
    const s = raw.subarray(i * 65535, Math.min(raw.length, (i + 1) * 65535));
    o[p] = i === n - 1 ? 1 : 0, o[p + 1] = s.length & 255, o[p + 2] = s.length >> 8, o[p + 3] = ~s.length & 255, o[p + 4] = (~s.length >> 8) & 255;
    o.set(s, p + 5), (p += 5 + s.length);
  }
  new DataView(o.buffer).setUint32(p, adler(raw));
  return o;
}
async function zlib(raw) {
  if (typeof CompressionStream === 'undefined') return zlibStored(raw);
  return new Uint8Array(await new Response(new Blob([raw]).stream().pipeThrough(new CompressionStream('deflate'))).arrayBuffer());
}
// grey pixels (Uint8Array for 8 bit, Uint16Array for 16 bit), w x h -> PNG bytes
export async function pngGrey(px, w, h) {
  const d16 = px instanceof Uint16Array, bpp = d16 ? 2 : 1, raw = new Uint8Array((w * bpp + 1) * h);
  for (let y = 0; y < h; y++) {
    const o = y * (w * bpp + 1) + 1;
    if (!d16) raw.set(px.subarray(y * w, (y + 1) * w), o);
    else for (let x = 0; x < w; x++) { const v = px[y * w + x]; raw[o + 2 * x] = v >> 8, (raw[o + 2 * x + 1] = v & 255); }
  }
  const ih = new Uint8Array(13), dv = new DataView(ih.buffer);
  dv.setUint32(0, w), dv.setUint32(4, h), (ih[8] = d16 ? 16 : 8), (ih[9] = 0);
  const parts = [Uint8Array.of(137, 80, 78, 71, 13, 10, 26, 10), chunk('IHDR', ih), chunk('IDAT', await zlib(raw)), chunk('IEND', new Uint8Array(0))];
  const out = new Uint8Array(parts.reduce((s, p) => s + p.length, 0));
  let o = 0;
  for (const p of parts) out.set(p, o), (o += p.length);
  return out;
}

// debugpack.collect_versions / collect_libs / git_state from the build (web/buildinfo.mjs: the generated buildinfo.js
// of the site; a source checkout has none) -> {versions, libs, git, producer, gaps}
export function describeCode(bi, platform) {
  const gaps = [];
  if (!bi) {
    gaps.push('versions: no build information (the page runs from a source checkout, not a built site)');
    gaps.push('git: no commit (no build information)');
  }
  const b = bi || {}, sh = b.sharplib || {}, cx = b.crxfast || {};
  gaps.push(...(b.version_gaps || []));
  const libs = {
    sharplib: { abi: sh.abi ?? null, version: null, isa: b.isa || null, commit: sh.commit ?? null },
    crxfast: { abi: cx.abi ?? null, version: cx.version ?? null, isa: b.isa || null, commit: cx.commit ?? null },
    rawpy: null, numpy: null, python: null, platform: platform || null, box_backend: 'wasm (browser: WebAssembly)',
  };
  gaps.push('libs.sharplib.version: libsharp exports no version string; commit is the checkout it was built from');
  gaps.push('libs.rawpy, numpy, python: the browser version runs no Python (WebAssembly engine)');
  if (bi && (b.git || {}).commit == null) gaps.push('git: no commit (not a git checkout, or git is not installed)');
  return {
    versions: b.versions || {},
    libs,
    git: { commit: (b.git || {}).commit ?? null, dirty: (b.git || {}).dirty ?? null },
    producer: { app: 'magpie-web', built: b.built || null, isa: b.isa || null },
    gaps,
  };
}
