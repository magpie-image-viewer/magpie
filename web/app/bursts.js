// SPDX-License-Identifier: GPL-3.0-or-later
// web/app/bursts.js - burst grouping and the burst summaries, ported from field/burst.py (group, shot_span and the
// metadata part of summarise; the analysis part is burstcols.js). Rows are frameRow() rows of one folder.

export const GAP = 0.3; // s: a longer step between two frames starts a new burst
export const BSN_GAP = 2.0; // s: longest step inside one burst when BurstShotNumber groups the frames
export const ORF_GAP = 1.5;

// burst._ts: 'YYYY:MM:DD HH:MM:SS[.ff]' -> seconds (the zone suffix is ignored, as strptime on s[:22] does)
export function ts(s) {
  if (typeof s !== 'string') return NaN;
  const m = /^(\d{4}):(\d{2}):(\d{2}) (\d{2}):(\d{2}):(\d{2})(?:\.(\d{1,6}))?/.exec(s.slice(0, 22));
  if (!m) return NaN;
  const t = Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4], +m[5], +m[6]) / 1000;
  return m[7] ? t + Number('0.' + m[7]) : t;
}
const num = v => (v === null || v === undefined || v === '' || isNaN(Number(v)) ? NaN : Number(v));
const rint = x => { const f = Math.floor(x), d = x - f; return d > 0.5 ? f + 1 : d < 0.5 ? f : f % 2 === 0 ? f : f + 1; };

// burst.group: rows sorted by capture time with burst (1-based), i, t_ms, dt_ms and shot_gap added (dir: the folder)
export function group(rows, dir = '') {
  const df = rows.map(r => ({ ...r, _ts: ts(r.time), _dir: dir }));
  df.sort((a, b) => (a._ts === b._ts || (isNaN(a._ts) && isNaN(b._ts)) ? (a.file < b.file ? -1 : a.file > b.file ? 1 : 0) : isNaN(a._ts) ? 1 : isNaN(b._ts) ? -1 : a._ts - b._ts));
  let burst = 0;
  for (let k = 0; k < df.length; k++) {
    const r = df[k], p = df[k - 1];
    const thr = /\.orf$/i.test(r.file) ? Math.max(GAP, ORF_GAP) : GAP;
    const dt = p ? r._ts - p._ts : NaN;
    let isNew = isNaN(dt) ? true : dt > thr;
    const n = num(r.BurstShotNumber), pn = p ? num(p.BurstShotNumber) : NaN;
    const has = !isNaN(n) && !isNaN(pn);
    if (has) isNew = n <= pn || dt > BSN_GAP;
    if (p && r.PowerOnTime != null && p.PowerOnTime != null && r.PowerOnTime !== p.PowerOnTime) isNew = true;
    if (!p || (String(r.setting) !== String(p.setting) && !has)) isNew = true;
    if (isNew) burst++;
    r.burst = burst;
  }
  const first = new Map();
  let prevBurst = -1, i = 0, prevN = NaN, prevTs = NaN;
  for (const r of df) {
    if (r.burst !== prevBurst) (i = 0), first.set(r.burst, r._ts), (prevN = NaN), (prevTs = NaN), (prevBurst = r.burst);
    r.i = i;
    const n = num(r.BurstShotNumber);
    r.shot_gap = isNaN(n) ? null : n - (i > 0 ? prevN : 0) - 1;
    if (r.shot_gap !== null && isNaN(r.shot_gap)) r.shot_gap = null;
    r.t_ms = isNaN(r._ts) ? null : rint((r._ts - first.get(r.burst)) * 1000);
    r.dt_ms = i === 0 || isNaN(r._ts) || isNaN(prevTs) ? null : rint((r._ts - prevTs) * 1000);
    prevN = n; prevTs = r._ts; i++;
  }
  for (const r of df) delete r._dir;
  return df;
}

// burst.shot_span
function shotSpan(g) {
  const n = g.map(r => num(r.BurstShotNumber));
  if (!n.length || n.some(isNaN)) return [null, null, null];
  const mx = Math.max(...n);
  return [Math.min(...n), mx, mx - n.length];
}

// the metadata part of burst.summarise (no level, reference or motion columns: nothing is scored)
export function summarise(df) {
  const out = [];
  for (const [bid, g] of Map.groupBy(df, r => r.burst)) {
    const r0 = g[0], last = g[g.length - 1], dur = last.t_ms;
    const [sf, sl, sm] = shotSpan(g);
    out.push({
      burst: bid, first_file: r0.file, last_file: last.file, start: r0.time, n: g.length, dur_ms: dur,
      shot_first: sf, shot_last: sl, shot_missing: sm,
      fps: (g.length - 1) / Math.max((dur ?? 0) / 1000, 1e-3),
      servo: r0.servo, case: r0.ServoAFCharacteristics, ts: r0.AFTrackingSensitivity, ad: r0.AFAccelDecelTracking,
      area: r0.AFAreaMode, subject: r0.SubjectToDetect, eye: r0.EyeDetection, drive: r0.ContinuousDrive,
      shutter: r0.ShutterMode, lens: r0.LensModel, fl: r0.fl, fnum: r0.fnum, exp_s: r0.exp_s, iso: r0.iso,
      single: g.filter(r => r.af_mode === 'single').length / g.length,
    });
  }
  return out;
}
