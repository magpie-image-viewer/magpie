// SPDX-License-Identifier: GPL-3.0-or-later
// web/app/precap.js - field/precap.py in the browser: the pre-capture state and the Press Mark of a Canon CR3 (which
// frames of a burst were written from the pre-capture buffer, before the full shutter press).
//   read(meta, head, readAt) -> {pc_on: 1 / 0 / NaN, pm_gap: int / NaN} (precap.read): pc_on from the crxfast tag
//     Canon_0x0099_010c (Custom Functions 2, record 0x010c, fourth value), pm_gap from the CameraInfo block of the CTMD
//     sample (readAt(offset, n) -> Promise<Uint8Array>, the file's bytes; head the header bytes up to mdat)
//   annotate(rows) -> one precap entry (or null) per row of a grouped folder (burst and capture order; rows carry _ts,
//     pc_on, pm_gap, ContinuousDrive), as precap.annotate
const PRESS_BACK = { 8: 3, 5: 3, 4: 1 }; // ContinuousDrive code -> frames between the Press Mark and the press frame
const GAP_FACTOR = 2.5, GAP_MIN_MS = 150, ON_VALUE = 768, OFF_VALUE = 0xfffff100, CTMD_BUF = 16384;

const u32be = (b, a) => ((b[a] << 24) >>> 0) + (b[a + 1] << 16) + (b[a + 2] << 8) + b[a + 3];
const u64be = (b, a) => u32be(b, a) * 4294967296 + u32be(b, a + 4);
const u16le = (b, a) => b[a] | (b[a + 1] << 8);
const u32le = (b, a) => (b[a] | (b[a + 1] << 8) | (b[a + 2] << 16) | (b[a + 3] << 24)) >>> 0;
const typ = (b, a) => String.fromCharCode(b[a], b[a + 1], b[a + 2], b[a + 3]);

function* boxes(h, a, b) {
  while (a + 8 <= b) {
    const size = u32be(h, a);
    if (size < 8) return;
    yield [typ(h, a + 4), a + 8, a + size];
    a += size;
  }
}

// (file offset, size) of the first sample of the CTMD track (precap._ctmd), or null
function ctmd(h) {
  let a = 0;
  while (a + 8 <= h.length) {
    const size = u32be(h, a);
    if (size < 8) return null;
    if (typ(h, a + 4) === 'moov') return ctmdIn(h, a + 8, a + size);
    a += size;
  }
  return null;
}

const has = (h, x, y, s) => new TextDecoder('latin1').decode(h.subarray(x, Math.min(y, h.length))).includes(s);

function ctmdIn(h, a, b) {
  for (const [t, x, y] of boxes(h, a, b)) {
    if (t !== 'trak') continue;
    let stbl = null;
    for (const [t1, x1, y1] of boxes(h, x, y)) {
      if (t1 !== 'mdia') continue;
      for (const [t2, x2, y2] of boxes(h, x1, y1)) {
        if (t2 !== 'minf') continue;
        for (const [t3, x3, y3] of boxes(h, x2, y2)) if (t3 === 'stbl') stbl = [x3, y3];
      }
    }
    if (!stbl) continue;
    const kids = {};
    for (const [t1, x1, y1] of boxes(h, stbl[0], stbl[1])) kids[t1] = [x1, y1];
    if (!kids.stsd || !has(h, kids.stsd[0], kids.stsd[1], 'CTMD')) continue;
    if (!kids.stsz || !(kids.co64 || kids.stco)) return null;
    const sz = kids.stsz[0];
    const size = u32be(h, sz + 4) || u32be(h, sz + 12);
    const off = kids.co64 ? u64be(h, kids.co64[0] + 8) : u32be(h, kids.stco[0] + 8);
    return [off, size];
  }
  return null;
}

// the press marker counter gap of the CameraInfo block (precap._gap), or null
async function gap(head, readAt) {
  const loc = ctmd(head);
  if (!loc) return null;
  const [off, size] = loc;
  const buf = await readAt(off, Math.min(size, CTMD_BUF));
  const rd = async (a, n) => {
    if (a + n <= buf.length) return buf.subarray(a, a + n);
    const r = await readAt(off + a, n);
    if (r.length < n) throw new RangeError('short read');
    return r;
  };
  let pos = 0;
  for (let k = 0; k < 40; k++) {
    if (pos + 12 > size) return null;
    const r = await rd(pos, 6), rsize = u32le(r, 0), rtype = u16le(r, 4);
    if (rsize < 12) return null;
    const t = pos + 20;
    if (rtype >= 7 && rsize > 28 && typ(await rd(t, 4), 0) === 'II*\0') {
      const ifd = u32le(await rd(t + 4, 4), 0), n = u16le(await rd(t + ifd, 2), 0);
      const ents = await rd(t + ifd + 2, 12 * Math.min(n, 512));
      for (let i = 0; i < Math.floor(ents.length / 12); i++) {
        const tag = u16le(ents, 12 * i), ty = u16le(ents, 12 * i + 2), cnt = u32le(ents, 12 * i + 4), v = u32le(ents, 12 * i + 8);
        if (tag === 0x000d && ty === 7 && cnt >= 8) {
          const ab = await rd(t + v + 4, 4), x = u16le(ab, 0), y = u16le(ab, 2);
          return ((y - x + 32768) & 0xffff) - 32768;
        }
      }
    }
    pos += rsize;
  }
  return null;
}

// the values of the tag as a list of numbers (crxfast gives them as a list or a space-separated string), or null
function values(v) {
  if (Array.isArray(v)) return v.map(Number);
  if (typeof v === 'string') return v.trim().split(/\s+/).map(Number);
  return null;
}

export async function read(meta, head, readAt) {
  const out = { pc_on: NaN, pm_gap: NaN };
  try {
    const v = values(meta && meta.Canon_0x0099_010c);
    if (v && v.length > 3) {
      const x = v[3] < 0 ? v[3] + 4294967296 : v[3];
      if (x === ON_VALUE) out.pc_on = 1;
      else if (x === OFF_VALUE) out.pc_on = 0;
    }
    const g = await gap(head, readAt);
    if (g != null) out.pm_gap = g;
  } catch {
    /* a file this reader does not understand: NaN */
  }
  return out;
}

const fin = x => typeof x === 'number' && isFinite(x);

// precap.mark: index of the first frame whose gap is above frame 0's and stays above it to the end, or null
export function mark(g) {
  if (g.length < 2 || !g.every(fin)) return null;
  const above = g.map(x => x > g[0]);
  if (!above[above.length - 1]) return null;
  let last = 0;
  for (let i = 1; i < g.length; i++) if (!above[i]) last = i;
  const i = last + 1;
  return i < g.length ? i : null;
}

const pressIndex = (mk, drive) => (PRESS_BACK[drive] == null ? null : Math.max(0, mk - PRESS_BACK[drive]));

function median(a) {
  const s = [...a].sort((x, y) => x - y), n = s.length;
  return n % 2 ? s[(n - 1) / 2] : (s[n / 2 - 1] + s[n / 2]) / 2;
}

// object-array inequality as numpy's s[1:] != s[:-1] on dtype object (NaN != NaN, None == None)
const neq = (a, b) => (typeof a === 'number' && isNaN(a)) || (typeof b === 'number' && isNaN(b)) || a !== b;

// precap.split: press numbers of the frames of one burst in time order
export function split(ts, drive, pc) {
  const n = ts.length;
  if (!n) return [];
  const dt = [];
  for (let i = 1; i < n; i++) dt.push((ts[i] - ts[i - 1]) * 1000);
  const med = dt.length ? median(dt) : 0, lim = Math.max(GAP_FACTOR * med, GAP_MIN_MS);
  const out = [0];
  for (let i = 1; i < n; i++) {
    const nw = dt[i - 1] > lim || (drive && neq(drive[i], drive[i - 1])) || (pc && neq(pc[i], pc[i - 1]));
    out.push(out[i - 1] + (nw ? 1 : 0));
  }
  return out;
}

function driveCode(t) {
  if (typeof t !== 'string') return null;
  t = t.toLowerCase();
  return t.includes('high+') ? 8 : t.includes('high') ? 5 : t.includes('low') ? 4 : null;
}

const num = x => (x == null || x === '' ? NaN : Number(x));

export function annotate(rows) {
  const n = rows.length, out = new Array(n).fill(null);
  if (!n || !rows.some(r => 'pc_on' in r) || !rows.some(r => 'pm_gap' in r)) return out;
  const on = rows.map(r => num(r.pc_on)), gp = rows.map(r => num(r.pm_gap)), ts = rows.map(r => num(r._ts));
  const drive = rows.map(r => (r.ContinuousDrive === undefined ? null : r.ContinuousDrive));
  let start = 0;
  while (start < n) {
    let end = start;
    while (end < n && rows[end].burst === rows[start].burst) end++;
    const tsl = ts.slice(start, end);
    const pn = tsl.every(fin) ? split(tsl, drive.slice(start, end), on.slice(start, end)) : new Array(end - start).fill(0);
    for (const p of [...new Set(pn)].sort((a, b) => a - b)) {
      const idx = [];
      pn.forEach((q, k) => q === p && idx.push(k + start));
      if (!idx.every(j => on[j] === 1)) continue;
      const code = driveCode(drive[idx[0]]), g = idx.map(j => gp[j]);
      const mk = g.every(fin) ? mark(g) : null;
      const pi = mk != null ? pressIndex(mk, code) : null;
      idx.forEach((j, k) => {
        const d = drive[j];
        out[j] = { on: true, press_idx: pi, idx_in_press: k, n_buffer: pi != null ? pi : 0, press: p, drive: d == null || (typeof d === 'number' && isNaN(d)) ? null : String(d) };
      });
    }
    start = end;
  }
  return out;
}
