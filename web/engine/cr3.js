// SPDX-License-Identifier: GPL-3.0-or-later
// web/engine/cr3.js - the embedded images of a CR3 (ISO BMFF), ported from field/cr3.py and field/frame._prvw:
// the header up to mdat, the ~1620 x 1080 PRVW preview of the header and the full-size JPEG of the first track.
// read(offset, length) -> Promise<Uint8Array> reads the file (a File slice in the browser).

export const HEVC_MSG = 'HDR PQ CR3: the embedded images are HEVC, there is no full-size JPEG';

const u32 = (b, o) => ((b[o] << 24) | (b[o + 1] << 16) | (b[o + 2] << 8) | b[o + 3]) >>> 0;
const u64 = (b, o) => u32(b, o) * 4294967296 + u32(b, o + 4);
const typ = (b, o) => String.fromCharCode(b[o], b[o + 1], b[o + 2], b[o + 3]);

function concat(a, b) {
  const c = new Uint8Array(a.length + b.length);
  c.set(a);
  c.set(b, a.length);
  return c;
}

// the header bytes up to the mdat box and the moov span [a, b) (field/cr3.read_cr3, first part)
export async function readHead(read) {
  let head = await read(0, 768 * 1024), pos = 0, moov = null;
  while (pos + 16 <= head.length) {
    let size = u32(head, pos), hl = 8;
    const t = typ(head, pos + 4);
    if (size === 1) (size = u64(head, pos + 8)), (hl = 16);
    if (t === 'moov') moov = [pos + hl, pos + size];
    if (t === 'mdat') return { head: head.subarray(0, pos), moov };
    if (size < 8) break;
    pos += size;
    if (pos + 16 > head.length) head = concat(head, await read(head.length, pos + 64 * 1024 - head.length));
  }
  return { head, moov };
}

function* kids(h, a, b) {
  while (a + 8 <= b) {
    let size = u32(h, a), hl = 8;
    if (size === 1) (size = u64(h, a + 8)), (hl = 16);
    if (size < hl) return;
    yield [typ(h, a + 4), a + hl, a + size];
    a += size;
  }
}
const child = (h, span, name) => {
  for (const [t, x, y] of kids(h, span[0], span[1])) if (t === name) return [x, y];
  return null;
};

// the PRVW preview JPEG in the header (frame._prvw), or null
export function prvw(head) {
  const s = new TextDecoder('latin1').decode(head);
  const i = s.indexOf('PRVW');
  if (i < 0) return null;
  const j = s.indexOf('\xff\xd8', i);
  return j >= 0 && j < i + 64 ? head.subarray(j) : null;
}

// {offset, size} of the full-size JPEG (the first track's one sample), or {why}
export function fullJpegSpan(head, moov) {
  if (!moov) return { why: 'no moov/mdat' };
  const need = (span, ...names) => {
    for (const n of names) span = span ? child(head, span, n) : null;
    if (!span) throw new Error(`no ${names.join('/')} box in the first track`);
    return span;
  };
  try {
    const trak = need(moov, 'trak'), stbl = need(trak, 'mdia', 'minf', 'stbl'), stsd = need(stbl, 'stsd');
    const ent = new TextDecoder('latin1').decode(head.subarray(stsd[0], stsd[1]));
    if (ent.includes('HEVC') || ent.includes('hvcC')) return { why: HEVC_MSG };
    const sz = need(stbl, 'stsz');
    const size = u32(head, sz[0] + 4) || u32(head, sz[0] + 12);
    const co = child(head, stbl, 'co64');
    const offset = co ? u64(head, co[0] + 8) : u32(head, need(stbl, 'stco')[0] + 8);
    return { offset, size };
  } catch (e) {
    return { why: e.message };
  }
}

// [width, height] of a JPEG from its SOF segment (tjdec.header), or null when the bytes end before it
export function jpegSize(b) {
  if (b[0] !== 0xff || b[1] !== 0xd8) return null;
  let i = 2;
  while (i + 9 <= b.length) {
    if (b[i] !== 0xff) return null;
    const m = b[i + 1];
    if (m === 0xff) { i++; continue; }
    if (m >= 0xc0 && m <= 0xcf && m !== 0xc4 && m !== 0xc8 && m !== 0xcc) return [(b[i + 7] << 8) | b[i + 8], (b[i + 5] << 8) | b[i + 6]];
    if (m === 0xd8 || (m >= 0xd0 && m <= 0xd7) || m === 0x01) { i += 2; continue; }
    i += 2 + ((b[i + 2] << 8) | b[i + 3]);
  }
  return null;
}

// the JPEG bytes with the EXIF Orientation tag set to 1 (af_viewer.jpeg_upright_tag): the page turns the pixels itself
export function uprightTag(jpg) {
  if (jpg[0] !== 0xff || jpg[1] !== 0xd8) return jpg;
  let i = 2;
  const n = jpg.length;
  while (i + 4 <= n && jpg[i] === 0xff) {
    const m = jpg[i + 1];
    if (m === 0xda || m === 0xd9) break;
    const ln = (jpg[i + 2] << 8) | jpg[i + 3];
    if (m === 0xe1 && String.fromCharCode(...jpg.subarray(i + 4, i + 10)) === 'Exif\0\0') {
      const t = i + 10, le = jpg[t] === 0x49 && jpg[t + 1] === 0x49, be = jpg[t] === 0x4d && jpg[t + 1] === 0x4d;
      if (!le && !be) return jpg;
      const r16 = o => (le ? jpg[o] | (jpg[o + 1] << 8) : (jpg[o] << 8) | jpg[o + 1]);
      const r32 = o => (le ? (jpg[o] | (jpg[o + 1] << 8) | (jpg[o + 2] << 16) | (jpg[o + 3] << 24)) >>> 0 : u32(jpg, o));
      const ifd = t + r32(t + 4);
      if (ifd + 2 > n) return jpg;
      for (let k = 0, cnt = r16(ifd); k < cnt; k++) {
        const e = ifd + 2 + 12 * k;
        if (e + 12 <= n && r16(e) === 0x0112) {
          if (r16(e + 8) === 1) return jpg;
          const out = jpg.slice();
          if (le) (out[e + 8] = 1), (out[e + 9] = 0);
          else (out[e + 8] = 0), (out[e + 9] = 1);
          return out;
        }
      }
      return jpg;
    }
    i += 2 + ln;
  }
  return jpg;
}
