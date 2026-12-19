// SPDX-License-Identifier: GPL-3.0-or-later
// web/app/rows.js - the metadata part of a frame row, ported from field/fastframe.analyse, field/meta.py and
// field/frame._in_focus_points: the same keys and values as the native /api/folder rows, from the crxfast metadata
// JSON (ExifTool tag names) and the size of the full-size JPEG. The analysis keys (scores, levels, box readings)
// are not here: the browser does not score yet.
import { rint } from '../engine/params.js';

const SETTING_TAGS = ['ServoAFCharacteristics', 'CaseAutoSetting', 'AFTrackingSensitivity', 'AFAccelDecelTracking',
  'AFAreaMode', 'SubjectToDetect', 'EyeDetection', 'WholeAreaTracking', 'ContinuousDrive'];
// meta.TEXT_TAGS without SubSecDateTimeOriginal and AFPointsInFocus (the row keeps them under other names); RFLensType
// stays in the row for burst.focus_scores' optics groups and is not served (backend.js NOT_SERVED), as natively
const TEXT_TAGS = ['LensModel', 'Model', 'FocusMode', 'ShutterMode', 'SubjectSwitching', 'AIServoFirstImage',
  'AIServoSecondImage', 'ActionPriority', 'InitialAFPointInServo', 'ImageStabilization', 'Orientation', 'PictureStyle',
  'Sharpness', 'HighISONoiseReduction', 'RFLensType', 'CanonExposureMode', 'MeteringMode', 'WhiteBalance', 'Quality',
  ...SETTING_TAGS];
// fastmeta.KEYS: the second-tier tags (None where a body has no such tag)
const EXTRA_TAGS = ['Extender', 'ExitPupilCode', 'CameraTemperature2', 'CameraTemperature3', 'BlackoutFreeShooting',
  'LensFocusDriveCount', 'LensDriveCount2', 'LensInitializationCount', 'PowerOnTime', 'PowerOnFileNumber',
  'WakeFileNumber', 'FormatFileNumber', 'PowerOnDirectoryNumber', 'BurstShotNumber', 'ImageStabilizationMode',
  'AFSamplingRate', 'AFDetectedSubject', 'AFTrackingTarget', 'AFDetectedParts', 'AFTrackingArea', 'AFEyeUsed',
  'RawBitDepth', 'SerialNumber', 'LensSerialNumber', 'CanonFirmwareVersion'];

const get = (e, k) => (e[k] === undefined ? null : e[k]);
const pyStr = v => (v === undefined ? '?' : v === null ? 'None' : String(v)); // str() of a JSON value

const FD_INF = 655.345; // FocusDistanceUpper at or above this means infinity (meta.FD_INF)
const f32 = word => { const d = new DataView(new ArrayBuffer(4)); d.setUint32(0, Number(BigInt.asUintN(32, BigInt(word))), true); return d.getFloat32(0, true); };

// meta.focus_mm -> [fd_mm, source]
export function focusMm(e) {
  const v = e.Canon_0x4058;
  if (typeof v === 'string') {
    const w = v.split(/\s+/).filter(Boolean);
    if (w.length >= 2 && /^-?\d+$/.test(w[1])) {
      const d = f32(w[1]);
      if (d > 50 && d < 1e6) return [d, '0x4058'];
    }
  }
  const lo = Number(e.FocusDistanceLower), hi = Number(e.FocusDistanceUpper);
  if (e.FocusDistanceLower != null && e.FocusDistanceUpper != null && isFinite(lo) && isFinite(hi)) {
    if (lo > 0 && hi >= FD_INF) return [NaN, 'bracket-inf'];
    if (lo > 0 && lo < 1000 && hi > 0 && hi < 1000) return [500 * (lo + hi), 'bracket'];
  }
  return [NaN, 'none'];
}

// meta.af_boxes: the AF areas in image pixels [x0, y0, x1, y1]
export function afBoxes(e, imgW, imgH) {
  const n = parseInt(e.ValidAFPoints || 0, 10) || 0;
  if (!n) return [];
  const arr = k => pyStr(e[k]).split(/\s+/).filter(Boolean).map(v => parseInt(v, 10)).slice(0, n);
  const W = e.AFImageWidth, H = e.AFImageHeight;
  const ws = arr('AFAreaWidths'), hs = arr('AFAreaHeights'), xs = arr('AFAreaXPositions'), ys = arr('AFAreaYPositions');
  let out = [];
  for (let i = 0; i < Math.min(ws.length, hs.length, xs.length, ys.length); i++) {
    const cx = W / 2 + xs[i], cy = H / 2 - ys[i];
    out.push([cx - ws[i] / 2, cy - hs[i] / 2, cx + ws[i] / 2, cy + hs[i] / 2]);
  }
  if (imgW && imgH && (imgW !== W || imgH !== H)) {
    const sx = imgW / W, sy = imgH / H;
    out = out.map(([a, b, c, d]) => [a * sx, b * sy, c * sx, d * sy]);
  }
  return out;
}

// meta.box_ok and meta.af_mode_use
const boxOk = (b, W, H) => b[2] > b[0] && b[3] > b[1] && (!(W && H) || ((b[0] + b[2]) / 2 >= 0 && (b[0] + b[2]) / 2 <= W && (b[1] + b[3]) / 2 >= 0 && (b[1] + b[3]) / 2 <= H));
export function afModeUse(boxes, pts, W, H) {
  const ok = boxes.map((b, i) => (boxOk(b, W, H) ? i : -1)).filter(i => i >= 0);
  if (ok.length === 1) return ['single', [boxes[ok[0]]]];
  if (ok.length) return ['multi', pts.filter(i => ok.includes(i)).map(i => boxes[i])];
  return ['none', []];
}

// frame._in_focus_points
export const inFocusPoints = e => (e.AFPointsInFocus == null || e.AFPointsInFocus === '' ? [] : (pyStr(e.AFPointsInFocus).match(/\d+/g) || []).map(Number));

// meta.settings_key and meta.servo_label
export function settingsKey(e) {
  const g = k => pyStr(e[k]);
  const c = g('ServoAFCharacteristics').toLowerCase().includes('auto') ? `CaseAuto ${g('CaseAutoSetting')}` : `${g('ServoAFCharacteristics')} TS ${g('AFTrackingSensitivity')} AD ${g('AFAccelDecelTracking')}`;
  return `${c} | ${g('AFAreaMode')} | subj ${g('SubjectToDetect')} eye ${g('EyeDetection')} WAT ${g('WholeAreaTracking')} | ${g('ContinuousDrive')}`;
}
export function servoLabel(e) {
  const g = k => pyStr(e[k]);
  if (g('ServoAFCharacteristics').toLowerCase().includes('auto')) return `CaseAuto ${g('CaseAutoSetting')}`;
  const isInt = k => /^\d+$/.test(String(e[k] ?? '').replace(/^[+-]+/, ''));
  const sgn = v => (v >= 0 ? '+' + v : String(v));
  return isInt('AFTrackingSensitivity') && isInt('AFAccelDecelTracking')
    ? `TS${sgn(parseInt(e.AFTrackingSensitivity, 10))} AD${sgn(parseInt(e.AFAccelDecelTracking, 10))}`
    : `TS${g('AFTrackingSensitivity')} AD${g('AFAccelDecelTracking')}`;
}

// fastframe._use_box: {mode, mbox}, mbox the measured box [x0, y0, x1, y1] (the single box, or the union of the
// in-focus boxes) clipped to the image, null when absent or smaller than 16 px
export function measuredBox(e, W, H) {
  const [mode, use] = afModeUse(afBoxes(e, W, H), inFocusPoints(e), W, H);
  if (!use.length) return { mode, mbox: null };
  const m = [Math.min(...use.map(b => b[0])), Math.min(...use.map(b => b[1])), Math.max(...use.map(b => b[2])), Math.max(...use.map(b => b[3]))];
  const mbox = [Math.max(0, m[0]), Math.max(0, m[1]), Math.min(W, m[2]), Math.min(H, m[3])];
  return { mode, mbox: mbox[2] - mbox[0] < 16 || mbox[3] - mbox[1] < 16 ? null : mbox };
}

const boxText = bs => bs.map(b => b.map(v => rint(v)).join(',')).join(';');

// optics.sensor_diag_of (fastframe.analyse's sensor_diag): the maker note's FocalPlaneDiagonal, else the sensor diagonal
// in mm from the Exif focal-plane resolution tags (diag_from_resolution: pixels per unit, the unit 2 inch, 3 cm, 4 mm, 2
// when absent; the Exif image size, else the JPEG's); null when a tag is missing
const UNIT_MM = { 2: 25.4, 3: 10.0, 4: 1.0 };
export function sensorDiag(e, W, H) {
  const d = get(e, 'FocalPlaneDiagonal');
  if (d) return d;
  if (!('FocalPlaneXResolution' in e) || !('FocalPlaneYResolution' in e)) return null;
  const f = v => (v === null || v === undefined || v === '' ? NaN : Number.isFinite(Number(v)) ? Number(v) : NaN);
  const u = e.FocalPlaneResolutionUnit, mm = UNIT_MM[u === null || u === undefined ? 2 : Math.trunc(Number(u))];
  const xr = f(e.FocalPlaneXResolution), yr = f(e.FocalPlaneYResolution);
  const w = f('ExifImageWidth' in e ? e.ExifImageWidth : W), h = f('ExifImageHeight' in e ? e.ExifImageHeight : H);
  if (!(mm && xr > 0 && yr > 0 && w > 0 && h > 0)) return null;
  return Math.hypot((w * mm) / xr, (h * mm) / yr);
}

// the frame row of one file: e is the metadata object, [W, H] the full-size JPEG's size
export function frameRow(name, e, W, H) {
  const boxes = afBoxes(e, W, H), [fd, fdSrc] = focusMm(e), pts = inFocusPoints(e);
  const [mode, use] = afModeUse(boxes, pts, W, H);
  const row = {
    file: name, time: get(e, 'SubSecDateTimeOriginal'), img_w: W, img_h: H,
    fd_mm: fd, fd_src: fdSrc, fd_lo: get(e, 'FocusDistanceLower'), fd_hi: get(e, 'FocusDistanceUpper'),
    fl: get(e, 'FocalLength'), fnum: get(e, 'FNumber'), sensor_diag: sensorDiag(e, W, H), exp_s: get(e, 'ExposureTime'), iso: get(e, 'ISO'),
    expcomp: get(e, 'ExposureCompensation'), roll: get(e, 'RollAngle'), pitch: get(e, 'PitchAngle'), ev: get(e, 'MeasuredEV'),
    setting: settingsKey(e), servo: servoLabel(e),
  };
  for (const k of TEXT_TAGS) row[k] = get(e, k);
  for (const k of EXTRA_TAGS) row[k] = get(e, k);
  row.af_in_focus = pts.length;
  row.af_mode = mode;
  row.af_boxes = mode === 'single' ? boxText(use) : '';
  row.focus_pts = mode === 'multi' ? boxText(use) : '';
  return row;
}
