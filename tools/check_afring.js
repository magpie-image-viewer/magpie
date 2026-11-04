// SPDX-License-Identifier: GPL-3.0-or-later
// Exercise the actual page geometry and request functions without a browser or sample images.
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const assert = require('assert');

const page = fs.readFileSync(path.join(__dirname, '../viewer/index.html'), 'utf8');
const start = page.indexOf('    function rotPt(');
const end = page.indexOf('    // the selected subject of a frame', start);
assert(start >= 0 && end > start);
const state = { dir: 'one', mode: 'view', fv: {}, aring: true };
let frame = { file: 'a.CR3', img_w: 8000, img_h: 4000 };
let shown = frame, pending = [], status = { textContent: '' }, bitmap = {};
const bmc = new Map([['one/a.CR3/', { bmp: bitmap }]]);
const context = vm.createContext({
  S: state, V: { bmpDir: 'one', bmp: bitmap }, BMC: bmc, AbortController,
  url: (kind, file) => state.dir + '/' + file + '/' + (state.fv[file] || ''),
  curFrame: () => frame, shownFrame: () => shown,
  $: () => status, tbSync: () => {}, render: () => {},
  getJSON: () => new Promise(resolve => pending.push(resolve)),
});
vm.runInContext(page.slice(start, end), context);
const evaluate = expression => vm.runInContext(expression, context);
const history = {
  af_width: 4000, af_height: 2000, source: 'ctmd', layout: '168',
  crop: { margins: [0, 0, 0, 0], aspect_code: 0, cropped_width: 4000, cropped_height: 2000, cropped_left: 0, cropped_top: 0 },
  records: [
    { age_ms: 0, area: { cx: 1000, cy: 600, w: 200, h: 400 }, raw: { x: -500, y: 100 }, target: null, target_code: 9 },
    { age_ms: 10, area: null, raw: { x: 0, y: 0 }, target: null, target_code: null },
    { age_ms: 20, area: { cx: 1000, cy: 600, w: 200, h: 400 }, raw: null, target: null, target_code: 6 },
    { age_ms: 30, area: { cx: 900, cy: 600, w: 200, h: 400 }, raw: { x: -600, y: 100 }, target: null, target_code: null },
    { age_ms: 50, area: null, raw: { x: 0, y: 0 }, target: null, target_code: null },
  ]
};
context.history = history;
assert.strictEqual(evaluate('afRingTarget({target: null, target_code: 0})'), 'n/a (code 0)');
assert.strictEqual(evaluate('afRingTarget({target: null, target_code: 9})'), 'unknown (code 9)');
assert.strictEqual(evaluate('afRingTarget({target: null, target_code: null})'), 'unknown');
assert.strictEqual(evaluate('afRingTarget({target: "Eye", target_code: 5})'), 'Eye (code 5)');
const expected = [
  [0, [1800, 800, 2200, 1600], [2000, 1200], [3000, 2200]],
  [90, [2400, 1800, 3200, 2200], [2800, 2000], [1800, 3000]],
  [180, [5800, 2400, 6200, 3200], [6000, 2800], [5000, 1800]],
  [270, [800, 5800, 1600, 6200], [1200, 6000], [2200, 5000]],
];
for (const [rotation, box, centre, raw] of expected) {
  const result = JSON.parse(JSON.stringify(evaluate(`afRingGeometry(history, 8000, 4000, ${rotation})`)));
  assert.deepStrictEqual(result[0], { box, centre, raw });
  assert.strictEqual(result[1].box, null);
  assert.strictEqual(result[1].centre, null);
  assert(result[1].raw);
  assert.strictEqual(result[2].raw, null);
  assert(result[2].box);
}
assert.strictEqual(evaluate('afRingGeometry(history, 8000, 3000, 0)'), null, 'anisotropic geometry must not draw');
assert.strictEqual(evaluate('afRingGeometry(history, 8040.1, 4000, 0)'), null, 'aspect mismatch over 0.5% must not draw');
assert(evaluate('afRingGeometry(history, 8039, 4000, 0)'), 'aspect mismatch under 0.5% may draw with warning');
for (const cropChange of [
  { margins: [1, 0, 0, 0] }, { cropped_left: 1 }, { cropped_top: 1 }, { aspect_code: 12 }, { aspect_code: 13 },
  { cropped_width: 3000 }, { cropped_height: 1500 },
]) {
  context.testHistory = { ...history, crop: { ...history.crop, ...cropChange } };
  assert.strictEqual(evaluate('afRingGeometry(testHistory, 8000, 4000, 0)'), null, 'reported crop/aspect blocks drawing');
}
context.unknownHistory = {
  ...history, crop: { margins: null, aspect_code: null, cropped_width: null, cropped_height: null, cropped_left: null, cropped_top: null }
};
assert.strictEqual(evaluate('afRingGeometry(unknownHistory, 8000, 4000, 0)'), null, 'unknown crop cannot draw');
context.partialHistory = { ...history, crop: { ...history.crop, aspect_code: null } };
assert.strictEqual(evaluate('afRingGeometry(partialHistory, 8000, 4000, 0)'), null, 'missing aspect metadata cannot draw');
context.partialBlocked = { ...context.unknownHistory, crop: { ...context.unknownHistory.crop, aspect_code: 13 } };
assert.strictEqual(evaluate('afRingGeometry(partialBlocked, 8000, 4000, 0)'), null, 'known nonzero aspect blocks even if other fields are unknown');
for (const missing of ['margins', 'aspect_code', 'cropped_left', 'cropped_top']) {
  context.testHistory = { ...history, crop: { ...history.crop, [missing]: null } };
  assert.strictEqual(evaluate('afRingGeometry(testHistory, 8000, 4000, 0)'), null, `${missing} missing must block`);
  assert.strictEqual(evaluate('afRingGeometryWarning(testHistory, 8000, 4000)'), 'crop metadata incomplete; cannot verify geometry.');
}
context.unknownSize = { ...history, crop: { ...history.crop, cropped_width: null, cropped_height: null } };
assert(evaluate('afRingGeometry(unknownSize, 8000, 4000, 0)'), 'missing crop dimensions alone remain unverified');

// Exercise the real key handler and the ring button's real click binding without changing other controls.
const keyStart = page.indexOf('    function onKey(e) {');
const keyEnd = page.indexOf('    // ---------- culling marks and heroes', keyStart);
assert(keyStart >= 0 && keyEnd > keyStart);
let selected = 0, toggles = 0, blurred = 0;
const button = { id: 'lt-afring', tagName: 'BUTTON', blur: () => blurred++, closest: s => s.startsWith('button') ? button : null };
const globals = {
  CU: { open: false }, RT: { on: true }, RX: { edit: false },
  S: { mode: 'view', view: [{}, {}], sel: 0 }, afRingToggle: () => toggles++,
  select: i => { selected = i; }, keyAction: () => '', slog: () => {},
  $: s => s === '#lt-afring' ? button : { classList: { contains: () => false }, width: 1, height: 1 },
};
const keys = vm.createContext(new Proxy(globals, {
  has: () => true,
  get: (o, k) => Reflect.has(o, k) ? o[k] : (globalThis[k] ?? (() => {}))
}));
vm.runInContext(page.slice(keyStart, keyEnd), keys);
const binding = page.match(/^\s*\$\('#lt-afring'\)\.onclick = afRingToggle;$/m);
assert(binding);
vm.runInContext(binding[0], keys);
for (const key of [' ', 'Enter']) {
  let prevented = false;
  keys.onKey({ key, target: button, preventDefault: () => { prevented = true; } });
  assert.strictEqual(prevented, false, `${key} must remain a native button activation`);
  button.onclick({ currentTarget: button });
  assert.strictEqual(blurred, 0, 'ring button must retain focus after activation');
  assert.strictEqual(selected, 0, 'ring activation must not navigate');
}
assert.strictEqual(toggles, 2);
let prevented = false;
const otherButton = { ...button, id: 'another-button', closest: () => null };
keys.onKey({ key: ' ', target: otherButton, preventDefault: () => { prevented = true; } });
assert(prevented && selected === 1, 'Space on other controls retains existing navigation');

// Exercise the real drawFrame label collection for both AF and Subject labels.
const drawStart = page.indexOf('    function drawFrame(');
const drawEnd = page.indexOf('    // canvas point (device px)', drawStart);
assert(drawStart >= 0 && drawEnd > drawStart);
let subjectScene = false, fills = [];
const paint = {
  setTransform() {}, fillRect(x, y, w, h) { fills.push([x, y, x + w, y + h]); },
  save() {}, restore() {}, setLineDash() {}, beginPath() {}, rect() {}, moveTo() {}, lineTo() {}, stroke() {},
  strokeRect() {}, fillText() {}, measureText: text => ({ width: text.length * 6 }),
};
const canvas = { clientWidth: 200, clientHeight: 100, getContext: () => paint };
const sceneGlobals = {
  window: { devicePixelRatio: 1 }, cssv: () => '', rot: () => 0,
  rotBox: context.rotBox, rotPt: context.rotPt, scoresOn: () => true,
  boxesOf: () => ({ pts: [] }), isSub: () => subjectScene,
  parseBoxes: () => [[4000, 2000, 4400, 2400]],
  subjOf: () => subjectScene ? { box: [4000, 2000, 4400, 2400], outline: [] } : null,
  tkShown: () => false, outlinePending: () => false, lightBox() {},
  kindLabel: () => 'HEAD/EYE', spLabel: () => '', starTxt: () => '',
  fin: Number.isFinite, SRC_COL: {}, VCOL_D: {}, VSHORT: {},
  S: { ov: { box: true, lab: true, hatch: false, mark: false }, subjMode: 'box', occ: { on: false }, afStyle: 'thin', afs: { alpha: 1 }, rates: new Map() },
};
const scenes = vm.createContext(sceneGlobals);
vm.runInContext(page.slice(drawStart, drawEnd), scenes);
function actualLabelGeometry(subject, labelsOn = true) {
  subjectScene = subject; fills = [];
  let geometry;
  const fr = { file: frame.file, img_w: 8000, img_h: 4000, af_mode: subject ? 'none' : 'single', af_boxes: 'test' };
  scenes.drawFrame(canvas, null, fr, { cx: 4000, cy: 2000, z: 0.025 }, { labels: labelsOn, over: (_, g) => { geometry = g; } });
  if (labelsOn) {
    assert.deepStrictEqual(JSON.parse(JSON.stringify(geometry.labelRects)), [fills.at(-1)], 'reserve the actual painted label rectangle');
  } else assert.strictEqual(geometry.labelRects.length, 0);
  return geometry;
}
const afGeometry = actualLabelGeometry(false);
const subjectGeometry = actualLabelGeometry(true);
actualLabelGeometry(false, false);

(async () => {
  evaluate('AR.on = true; afRingRequest()');
  frame = { ...frame, file: 'b.CR3' };
  evaluate('afRingRequest()');
  pending[0]({ history });
  await Promise.resolve();
  assert.strictEqual(evaluate('AR.data'), null, 'old response must not commit');
  pending[1]({ history });
  await Promise.resolve();
  assert(evaluate('AR.data'));
  assert(status.textContent.includes('waiting'), 'do not describe new history over old bitmap');
  shown = frame;
  bmc.set('one/b.CR3/', { bmp: bitmap });
  evaluate('afRingStatusShown()');
  assert(status.textContent.includes('before newest'));
  assert(status.textContent.includes('unknown (code 9)'));
  assert(status.textContent.includes('ring codes 6, 9'));
  assert(status.textContent.includes('newest area recorded'));
  assert(status.textContent.includes('Raw-only samples (no area recorded; meaning unverified)'));
  evaluate('afRingRequest()');
  pending[2]({ history: { ...history, records: [{ ...history.records[0], target_code: 0 }, ...history.records.slice(1)] } });
  await Promise.resolve();
  assert(status.textContent.includes('target n/a (code 0)'), 'zero-code meaning appears in the actual legend');
  const strokes = [], labels = [], labelBoxes = [];
  let current = [], dash = [];
  context.testCtx = {
    textAlign: 'center', textBaseline: 'top',
    save() {}, restore() {}, setLineDash(d) { dash = Array.from(d); },
    beginPath() { current = []; }, moveTo(x, y) { current.push(['move', x, y]); },
    lineTo(x, y) { current.push(['line', x, y]); }, arc() {},
    stroke() { strokes.push({ dash, path: current.slice() }); }, strokeRect() {},
    measureText(text) {
      assert.strictEqual(this.textAlign, 'left');
      assert.strictEqual(this.textBaseline, 'alphabetic');
      return { width: text.length * 6 };
    },
    strokeText(text, x, y) {
      assert.strictEqual(this.textAlign, 'left');
      assert.strictEqual(this.textBaseline, 'alphabetic');
      labels.push(text); labelBoxes.push([x - 2, y - 13, x + text.length * 6 + 2, y + 5]);
    }, fillText() {},
  };
  evaluate('afRingDraw(testCtx, {W: 8000, H: 4000, cw: 8000, ch: 4000, r: 0, tx: x => x, ty: y => y, z: 1, dpr: 1}, curFrame())');
  const rawTrail = strokes.find(s => s.dash.length);
  assert.strictEqual(rawTrail.path.filter(p => p[0] === 'move').length, 2);
  assert.strictEqual(rawTrail.path.filter(p => p[0] === 'line').length, 0, 'raw-only sample must break the trail');
  assert.deepStrictEqual(labels, ['50–10 ms (2 samples)'], 'identical raw-only samples coalesce as a range and count');
  const count = strokes.length;
  frame.img_h = 3000;
  evaluate('afRingStatusShown(); afRingDraw(testCtx, {W: 8000, H: 3000, cw: 8000, ch: 4000, r: 0, tx: x => x, ty: y => y, z: 1, dpr: 1}, curFrame())');
  assert(status.textContent.includes('aspect/crop incompatibility'));
  assert.strictEqual(strokes.length, count, 'incompatible aspect suppresses actual drawing');
  frame.img_h = 4000;
  evaluate('afRingRequest()'); pending.at(-1)({ history: context.unknownHistory });
  await Promise.resolve();
  assert(status.textContent.includes('crop metadata incomplete; cannot verify geometry'));
  const beforeUnknown = strokes.length;
  evaluate('afRingDraw(testCtx, {W: 8000, H: 4000, cw: 8000, ch: 4000, r: 0, tx: x => x, ty: y => y, z: 1, dpr: 1}, curFrame())');
  assert.strictEqual(strokes.length, beforeUnknown, 'incomplete crop must suppress actual drawing');
  evaluate('afRingRequest()'); pending.at(-1)({ history: context.partialHistory });
  await Promise.resolve();
  assert(status.textContent.includes('crop metadata incomplete; cannot verify geometry'), 'missing aspect prevents drawing');
  evaluate('afRingRequest()'); pending.at(-1)({ history: context.unknownSize });
  await Promise.resolve();
  assert(status.textContent.includes('Crop metadata incomplete'));
  assert(status.textContent.includes('geometry unverified'));
  const zeroCrop = {
    margins: [0, 0, 0, 0], aspect_code: 0, cropped_width: 0, cropped_height: 0, cropped_left: 0, cropped_top: 0
  };
  evaluate('afRingRequest()'); pending.at(-1)({ history: { ...history, crop: zeroCrop } });
  await Promise.resolve();
  assert(status.textContent.includes('Crop metadata recorded'));
  assert(status.textContent.includes('geometry unverified'), 'zero metadata does not prove uncropped geometry');
  evaluate('afRingRequest()'); pending.at(-1)({ history: { ...history, crop: { ...history.crop, aspect_code: 13 } } });
  await Promise.resolve();
  assert(status.textContent.includes('crop/aspect metadata'));
  const beforeCrop = strokes.length;
  evaluate('afRingDraw(testCtx, {W: 8000, H: 4000, cw: 8000, ch: 4000, r: 0, tx: x => x, ty: y => y, z: 1, dpr: 1}, curFrame())');
  assert.strictEqual(strokes.length, beforeCrop, 'aspect code 13 suppresses actual drawing');
  const rawOnly = { ...history, layout: '64', records: history.records.map(r => ({ ...r, area: null, target: null, target_code: null })) };
  evaluate('afRingRequest()'); pending.at(-1)({ history: rawOnly });
  await Promise.resolve();
  assert(status.textContent.includes('newest area field not recorded'));
  assert(status.textContent.includes('Raw-only samples (area field not recorded; meaning unverified)'));
  assert(status.textContent.includes('target not recorded'));
  assert(!status.textContent.includes('no area recorded'));
  assert(!status.textContent.includes('box trail'));
  assert(!status.textContent.includes('raw-centre trail'));
  const rawOnlyStart = strokes.length, labelStart = labels.length;
  evaluate('afRingDraw(testCtx, {W: 8000, H: 4000, cw: 8000, ch: 4000, r: 0, tx: x => x, ty: y => y, z: 1, dpr: 1}, curFrame())');
  assert.deepStrictEqual(labels.slice(labelStart), ['50–10 ms (2 samples)', '30 ms', '0 ms']);
  const rawOnlyTrail = strokes.slice(rawOnlyStart).find(s => s.dash.length);
  assert.strictEqual(rawOnlyTrail.path.filter(p => p[0] === 'line').length, 0, 'R10 raw centres never connect');
  const repeated = { ...rawOnly, records: Array.from({ length: 32 }, (_, age_ms) => ({ age_ms, area: null, raw: { x: 0, y: 0 }, target: null, target_code: null })) };
  evaluate('afRingRequest()'); pending.at(-1)({ history: repeated });
  await Promise.resolve();
  const repeatedStart = labels.length;
  evaluate('afRingDraw(testCtx, {W: 8000, H: 4000, cw: 8000, ch: 4000, r: 0, tx: x => x, ty: y => y, z: 1, dpr: 1}, curFrame())');
  assert.deepStrictEqual(labels.slice(repeatedStart), ['31–0 ms (32 samples)']);
  assert.strictEqual(evaluate('AR.data.records.length'), 32, 'coalescing does not discard records');
  evaluate('afRingDraw(testCtx, {W: 8000, H: 4000, cw: 10, ch: 10, r: 0, tx: x => x - 3995, ty: y => y - 1995, z: 1, dpr: 1}, curFrame())');
  assert(status.textContent.includes('(0, 0) 31–0 ms (32 samples)'), 'hidden repeated ages and count appear in status');
  const single = { ...rawOnly, records: [{ age_ms: 0, area: null, raw: { x: 0, y: 0 }, target: null, target_code: null }] };
  evaluate('afRingRequest()'); pending.at(-1)({ history: single });
  await Promise.resolve();
  context.afGeometry = afGeometry;
  const reservedStart = labelBoxes.length;
  evaluate('afRingDraw(testCtx, afGeometry, curFrame())');
  const reservedBoxes = labelBoxes.slice(reservedStart), reserved = afGeometry.labelRects[0];
  assert.strictEqual(reservedBoxes.length, 1, 'the reserved AF label leaves another candidate');
  for (const b of reservedBoxes) assert(b[2] <= reserved[0] || b[0] >= reserved[2] || b[3] <= reserved[1] || b[1] >= reserved[3], 'ring label avoids the actual AF label');
  context.subjectGeometry = subjectGeometry;
  const subjectStart = labelBoxes.length;
  evaluate('afRingDraw(testCtx, subjectGeometry, curFrame())');
  const subjectBoxes = labelBoxes.slice(subjectStart), subjectReserved = subjectGeometry.labelRects[0];
  assert.strictEqual(subjectBoxes.length, 1);
  for (const b of subjectBoxes) assert(b[2] <= subjectReserved[0] || b[0] >= subjectReserved[2] || b[3] <= subjectReserved[1] || b[1] >= subjectReserved[3], 'ring label avoids the actual Subject label');
  context.fullReservation = { ...afGeometry, labelRects: [[0, 0, 200, 100]] };
  const fullStart = labels.length;
  evaluate('afRingDraw(testCtx, fullReservation, curFrame())');
  assert.strictEqual(labels.length, fullStart, 'fully reserved viewport suppresses ring label');
  assert(status.textContent.includes('(0, 0) 0 ms (1 sample)'));
  const nearby = { ...rawOnly, records: Array.from({ length: 5 }, (_, i) => ({ age_ms: i * 10, area: null, raw: { x: i * 2, y: 0 }, target: null, target_code: null })) };
  evaluate('afRingRequest()'); pending.at(-1)({ history: nearby });
  await Promise.resolve();
  const boxStart = labelBoxes.length, nearbyStart = labels.length, strokeStart = strokes.length;
  const nearbyDraw = 'afRingDraw(testCtx, {W: 8000, H: 4000, cw: 200, ch: 100, r: 0, tx: x => x - 3900, ty: y => y - 1950, z: 1, dpr: 1}, curFrame())';
  evaluate(nearbyDraw);
  const boxes = labelBoxes.slice(boxStart), visible = labels.slice(nearbyStart), message = status.textContent;
  for (let i = 0; i < boxes.length; i++) for (let j = i + 1; j < boxes.length; j++) {
    const a = boxes[i], b = boxes[j];
    assert(a[2] <= b[0] || a[0] >= b[2] || a[3] <= b[1] || a[1] >= b[3], 'nearby labels must not overlap');
  }
  for (const r of nearby.records) {
    const label = `${r.age_ms} ms`;
    assert(visible.includes(label) || message.includes(`(${r.raw.x}, ${r.raw.y}) ${label}`), 'every age remains visible or in status');
  }
  assert(message.includes('40–0 ms before newest'), 'legend retains the full age range');
  assert.strictEqual(evaluate('AR.data.records.length'), 5, 'collision handling keeps every record');
  assert(strokes.slice(strokeStart).filter(s => !s.dash.length && s.path.filter(p => p[0] === 'line').length === 2).length >= 5, 'every raw-only point is drawn');
  assert.strictEqual(strokes.slice(strokeStart).find(s => s.dash.length).path.filter(p => p[0] === 'line').length, 0);
  const againStart = labelBoxes.length;
  evaluate(nearbyDraw);
  assert.deepStrictEqual(labelBoxes.slice(againStart), boxes, 'label placement is deterministic');
  assert.strictEqual(status.textContent, message);
  const tinyStart = labels.length;
  evaluate('afRingDraw(testCtx, {W: 8000, H: 4000, cw: 10, ch: 10, r: 0, tx: x => x - 3995, ty: y => y - 1995, z: 1, dpr: 1}, curFrame())');
  assert.strictEqual(labels.length, tinyStart, 'labels that cannot fit are omitted from the image');
  for (const r of nearby.records) assert(status.textContent.includes(`(${r.raw.x}, ${r.raw.y}) ${r.age_ms} ms (1 sample)`));
  assert(status.textContent.includes('Unplaced raw-only labels:'));
  const areaOnly = { ...history, layout: '128r56', records: history.records.map(r => ({ ...r, area: r.area || { cx: 500, cy: 500, w: 200, h: 200 }, raw: null, target: null, target_code: null })) };
  evaluate('afRingRequest()'); pending.at(-1)({ history: areaOnly });
  await Promise.resolve();
  assert(status.textContent.includes('target not recorded'));
  assert(status.textContent.includes('Raw centre not recorded'));
  assert(status.textContent.includes('newest area recorded'));
  assert(!status.textContent.includes('raw-centre trail'));
  assert(!status.textContent.includes('Raw-only samples'));
  const allAreas = { ...history, records: history.records.map(r => ({ ...r, area: r.area || { cx: 500, cy: 500, w: 200, h: 200 } })) };
  evaluate('afRingRequest()'); pending.at(-1)({ history: allAreas });
  await Promise.resolve();
  assert(status.textContent.includes('newest area recorded'));
  assert(!status.textContent.includes('Raw-only samples'));
  assert(!status.textContent.includes('Raw centre (no area recorded'));
  const noAreaLatest = { ...history, records: history.records.map((r, i) => i === 0 ? { ...r, area: null } : r) };
  evaluate('afRingRequest()'); pending.at(-1)({ history: noAreaLatest });
  await Promise.resolve();
  assert(status.textContent.includes('newest no area recorded'));
  assert(status.textContent.includes('Raw-only samples (no area recorded; meaning unverified)'));
  evaluate('afRingRequest()');
  pending.at(-1)({ kind: 'geometry_unavailable', error: 'AF image dimensions unavailable or conflicting; cannot draw ring.' });
  await Promise.resolve();
  assert(status.textContent.includes('AF image dimensions unavailable or conflicting; cannot draw ring.'));
  assert.strictEqual(evaluate('AR.data'), null, 'a geometry failure must discard the previous overlay');
  const beforeUnavailable = strokes.length;
  evaluate('afRingDraw(testCtx, {W: 8000, H: 4000, cw: 8000, ch: 4000, r: 0, tx: x => x, ty: y => y, z: 1, dpr: 1}, curFrame())');
  assert.strictEqual(strokes.length, beforeUnavailable);
  evaluate('afRingRequest()'); pending.at(-1)({ history });
  await Promise.resolve();
  assert(status.textContent.includes('before newest'), 'retry after a geometry error can recover');
  state.fv[frame.file] = 'new-version';
  evaluate('afRingStatusShown()');
  assert(status.textContent.includes('waiting'), 'changed file signature must not reuse an old bitmap');
  delete state.fv[frame.file];
  state.dir = 'two';
  evaluate('afRingRequest()');
  pending.at(-1)({ history });
  await Promise.resolve();
  assert(status.textContent.includes('waiting'), 'same filename in another directory is not the same bitmap');
  evaluate('AR.on = false; afRingRequest()');
  assert.strictEqual(status.textContent, '');
  const pendingCount = pending.length;
  state.aring = false;
  evaluate('AR.on = true; afRingRequest()');
  assert.strictEqual(pending.length, pendingCount, 'the experimental flag off enqueues no /api/afring request');
  state.aring = true;
  console.log('AF ring geometry and stale-response checks: OK');
})().catch(err => { console.error(err); process.exitCode = 1; });
