// SPDX-License-Identifier: GPL-3.0-or-later
// Browser half of tools/check_browse_layout.py (never imported at runtime): drives the page in headless Chrome over the
// DevTools protocol (Node 22 or later, global WebSocket) and prints PASS / FAIL lines.
//   node tools/check_browse_layout.mjs BASE_URL MIXED_DIR BIG_DIR OUT_DIR CHROME_PORT
import fs from 'node:fs';

const [base, mixed, big, outDir, cport] = process.argv.slice(2);
const tabs = await (await fetch(`http://127.0.0.1:${cport}/json`)).json();
const ws = new WebSocket(tabs.find(t => t.type === 'page').webSocketDebuggerUrl);
await new Promise(r => (ws.onopen = r));
let id = 0;
const pend = {}, errors = [];
ws.onmessage = m => {
  const d = JSON.parse(m.data);
  if (d.id && pend[d.id]) { pend[d.id](d); delete pend[d.id]; }
  else if (d.method === 'Runtime.exceptionThrown') errors.push(d.params.exceptionDetails.exception?.description || d.params.exceptionDetails.text);
};
const cmd = (method, params = {}) => new Promise((res, rej) => {
  const t = setTimeout(() => rej(new Error('timeout ' + method)), 30000);
  pend[++id] = d => { clearTimeout(t); d.error ? rej(new Error(d.error.message)) : res(d.result); };
  ws.send(JSON.stringify({ id, method, params }));
});
const sleep = ms => new Promise(r => setTimeout(r, ms));
const ev = async expr => {
  const r = await cmd('Runtime.evaluate', { expression: expr, returnByValue: true, awaitPromise: true });
  if (r.exceptionDetails) throw new Error(expr.slice(0, 80) + ' -> ' + (r.exceptionDetails.exception?.description || r.exceptionDetails.text));
  return r.result.value;
};
const waitFor = async (expr, ms = 60000) => {
  const t0 = Date.now();
  while (Date.now() - t0 < ms) { try { if (await ev(expr)) return true; } catch (e) { /* not ready */ } await sleep(250); }
  return false;
};
const KC = { Enter: 13, Escape: 27, ArrowRight: 39, ArrowLeft: 37, ArrowUp: 38, ArrowDown: 40, ']': 221, '[': 219, Home: 36, End: 35, Tab: 9 };
const key = async k => {
  for (const type of ['keyDown', 'keyUp'])
    await cmd('Input.dispatchKeyEvent', { type, key: k, code: k, windowsVirtualKeyCode: KC[k] || k.toUpperCase().charCodeAt(0), text: type === 'keyDown' && k.length === 1 ? k : undefined });
  await sleep(150);
};
let fails = 0;
const check = (name, ok, info) => { if (!ok) fails++; console.log((ok ? 'PASS ' : 'FAIL ') + name + (!ok && info !== undefined ? '  [' + (typeof info === 'string' ? info : JSON.stringify(info)) + ']' : '')); };
const shot = async name => fs.writeFileSync(`${outDir}/${name}.png`, Buffer.from((await cmd('Page.captureScreenshot', { format: 'png' })).data, 'base64'));
const size = (w, h = 800) => cmd('Emulation.setDeviceMetricsOverride', { width: w, height: h, deviceScaleFactor: 1, mobile: false });
const load = async dir => {
  await cmd('Page.navigate', { url: 'about:blank' }); await sleep(300);
  await cmd('Page.navigate', { url: `${base}/#d=${encodeURIComponent(dir)}` });
  const ok = await waitFor("typeof S !== 'undefined' && S.dir && S.state === 'done' && S.view.length > 0 && S.bursts.size > 0 && !S.loading", 120000);
  await sleep(800);
  return ok;
};

// one pass over the Sections grid: the geometry every row shares
const GEOM = `(() => {
  const g = document.querySelector('#grid'), cs = getComputedStyle(g), gr = g.getBoundingClientRect();
  const x0 = gr.left + g.clientLeft + parseFloat(cs.paddingLeft), step = SEC.cw + SEC_GAP, bad = [];
  let n = 0, wmin = 1e9, wmax = 0, hmin = 1e9, hmax = 0, over = 0;
  for (const c of g.querySelectorAll('.cell')) {
    const r = c.getBoundingClientRect();
    if (!r.width) continue;
    n++; wmin = Math.min(wmin, r.width); wmax = Math.max(wmax, r.width);
    const im = c.querySelector('.im').getBoundingClientRect(); hmin = Math.min(hmin, im.height); hmax = Math.max(hmax, im.height);
    const col = (r.left - x0) / step;
    if (Math.abs(col - Math.round(col)) * step > 1.5 || Math.round(col) >= SEC.cols || Math.round(col) < 0) bad.push([c.dataset.f, Math.round(r.left - x0), SEC.cols]);
    if (r.right > gr.right + 1 || r.left < gr.left - 1) over++;
  }
  return JSON.stringify({ n, bad: bad.slice(0, 5), nbad: bad.length, wmin, wmax, hmin, hmax, over, cols: SEC.cols, cw: SEC.cw, W: SEC.W, sw: g.scrollWidth, cwid: g.clientWidth });
})()`;

await cmd('Runtime.enable'); await cmd('Page.enable');
await size(1400);

// ---------- Sections: mixed bursts ----------
check('mixed folder loads', await load(mixed));
await ev('setStacks(false)');
await sleep(500);
const mx = JSON.parse(await ev(`JSON.stringify({ view: S.view.length, bursts: [...S.bursts.values()].map(b => [b.burst, b.n]), portrait: S.view.filter(f => (S.frames.get(f.file) || f).orient > 4 || (S.frames.get(f.file) || f).rot).length })`));
const sizes = mx.bursts.map(b => b[1]).sort((a, b) => a - b).join(',');
check('synthetic bursts 1,1,2,3,3,8,12', sizes === '1,1,2,3,3,8,12', sizes);
const kinds = JSON.parse(await ev(`JSON.stringify({ grp: [...document.querySelectorAll('#grid .grp')].map(e => +e.dataset.n), sec: document.querySelectorAll('#grid .bsec').length })`));
check('bursts of 1..3 are slot groups, 8 and 12 are sections', kinds.grp.length === 5 && kinds.sec === 2, kinds);
const widths = [380, 520, 760, 1100, 1700], tws = [100, 170, 260, 320, 360];
for (const w of widths) {
  await size(w); await sleep(400);
  for (const tw of tws) {
    await ev(`setTw(${tw})`); await sleep(250);
    const m = JSON.parse(await ev(GEOM));
    check(`w${w} tw${tw}: one column geometry`, m.nbad === 0 && m.n >= 30, m);
    check(`w${w} tw${tw}: no horizontal overflow`, m.sw <= m.cwid + 1 && m.over === 0, m);
    check(`w${w} tw${tw}: every slot the same size (portrait too)`, m.wmax - m.wmin <= 1.5 && m.hmax - m.hmin <= 1.5, m);
  }
}
await size(1100); await ev('setTw(170)'); await sleep(400);
const gm = JSON.parse(await ev(GEOM));
check('small bursts start on the columns of the long ones', gm.nbad === 0, gm);
const hdr = JSON.parse(await ev(`JSON.stringify([...document.querySelectorAll('#grid .bh, #grid .grp-hdr, #grid .grp-hdr > span')].map(e => parseFloat(getComputedStyle(e).fontSize)))`));
check('burst and group headers are at least 12 px', hdr.length > 0 && Math.min(...hdr) >= 12, hdr);
const pt = JSON.parse(await ev(`(() => { const c = [...document.querySelectorAll('#grid .cell')].find(e => e.classList.contains('vert')); if (!c) return JSON.stringify(null); const i = c.querySelector('img'); return JSON.stringify({ fit: getComputedStyle(i).objectFit, w: c.getBoundingClientRect().width, im: c.querySelector('.im').getBoundingClientRect().height }); })()`));
check('a portrait frame fills a slot whole (contain, not cover)', pt && pt.fit === 'contain', pt);
await shot('sections-mixed-1100');
await size(380); await sleep(400);
await shot('sections-mixed-380');
await ev('setTw(360)'); await sleep(300);
await shot('sections-mixed-380-max');
await size(1100); await ev('setTw(170)'); await sleep(300);
// the header sticks only inside its own section
const sticky = JSON.parse(await ev(`(() => { const g = document.querySelector('#grid'), out = [];
  const secs = [...g.querySelectorAll('.bsec')];
  const pos = getComputedStyle(secs[0].querySelector('.bh')).position;
  for (let t = 0; t <= g.scrollHeight; t += 40) { g.scrollTop = t; for (const s of secs) { const h = s.querySelector('.bh').getBoundingClientRect(), r = s.getBoundingClientRect(); if (r.bottom > g.getBoundingClientRect().top && h.bottom > r.bottom + 1) out.push([t, s.getAttribute('aria-label')]); } }
  g.scrollTop = 0; return JSON.stringify({ pos, out: out.slice(0, 3) }); })()`));
check('sticky header stays inside its own section', sticky.pos === 'sticky' && sticky.out.length === 0, sticky);

// filtered large bursts stay burst sections
// three picks in each large burst (and one in a small one): the Picked filter leaves 3 frames of 8 and of 12, which stay burst sections
await ev(`(() => { const by = new Map(); S.view.forEach((f, k) => { (by.get(f.burst) || by.set(f.burst, []).get(f.burst)).push(k); });
  window.__picks = []; for (const [b, ks] of by) { const n = S.bursts.get(b).n; if (n === 8 || n === 12) window.__picks.push(...ks.slice(1, 4)); else if (n === 3 && window.__picks.length < 7) window.__picks.push(ks[0]); } })()`);
for (const k of await ev('window.__picks')) { await ev(`select(${k}, false); markFrame('p')`); await sleep(150); }
await sleep(500);
await ev(`(() => { const f = document.querySelector('#filter'); f.value = 'picked'; f.dispatchEvent(new Event('change', { bubbles: true })); })()`);
await sleep(900);
const fl = JSON.parse(await ev(`JSON.stringify({ sec: [...document.querySelectorAll('#grid .bsec')].map(e => [e.getAttribute('aria-label'), e.querySelector('.bh').textContent]), grp: document.querySelectorAll('#grid .grp').length })`));
check('picked 3 of an 8 and a 12 frame burst: still sections "3 of N shown"', fl.sec.length === 2 && fl.sec.every(s => /3 of (8|12) shown/.test(s[1]) && /3 of/.test(s[0])), fl);
check('a filter that leaves 1 frame of a 3 frame burst keeps it a group', fl.grp >= 1, fl);
check('filtered result stays aligned', JSON.parse(await ev(GEOM)).nbad === 0);
await shot('sections-filtered-top3');
await ev(`(() => { const f = document.querySelector('#filter'); f.value = 'all'; f.dispatchEvent(new Event('change', { bubbles: true })); })()`);
await sleep(600);
for (const k of await ev('window.__picks')) { await ev(`select(${k}, false); markFrame('p')`); await sleep(100); }   // the picks off again
await sleep(400);

// ---------- semantics and keyboard (Sections) ----------
const sem = JSON.parse(await ev(`JSON.stringify({ role: $('#grid').getAttribute('role'), lab: $('#grid').getAttribute('aria-label'), opt: [...document.querySelectorAll('#grid .cell')].every(c => c.getAttribute('role') === 'option' && c.getAttribute('aria-label') && c.id), pr: [$('#t-stk').getAttribute('aria-pressed'), $('#t-sec').getAttribute('aria-pressed')], sl: [$('#cardScale').getAttribute('aria-label'), $('#cardScaleT').textContent] })`));
check('Sections: listbox, labelled options, pressed state', sem.role === 'listbox' && sem.lab && sem.opt && sem.pr.join() === 'false,true', sem);
check('slider is named Thumbnail size in Sections', sem.sl[0] === 'Thumbnail size' && sem.sl[1] === 'Thumbnail size', sem);
await ev(`$('#grid').focus(); select(0, true)`);
await key('ArrowRight'); await key('ArrowDown');
const ad = JSON.parse(await ev(`JSON.stringify({ sel: S.sel, ad: $('#grid').getAttribute('aria-activedescendant'), id: (cellEl(S.sel) || {}).id, as: cellEl(S.sel)?.getAttribute('aria-selected') })`));
check('keyboard moves the selection; activedescendant follows', ad.sel > 1 && ad.ad === ad.id && ad.as === 'true', ad);
// selection kept switching views
await ev('select(10, true)');
await ev('setStacks(true)'); await sleep(300); await ev('setStacks(false)'); await sleep(300);
const kept = JSON.parse(await ev(`JSON.stringify({ sel: S.sel, vis: (() => { const c = cellEl(S.sel), g = $('#grid').getBoundingClientRect(), r = c && c.getBoundingClientRect(); return !!r && r.bottom > g.top && r.top < g.bottom; })() })`));
check('selection kept and visible after Stacks and back', kept.sel === 10 && kept.vis, kept);

// ---------- Stacks ----------
await ev('setStacks(true)'); await sleep(500);
const st = JSON.parse(await ev(`JSON.stringify({ pr: [$('#t-stk').getAttribute('aria-pressed'), $('#t-sec').getAttribute('aria-pressed')], n: document.querySelectorAll('#burstStacksGrid .sk').length, lab: [...document.querySelectorAll('#burstStacksGrid .sk')].every(c => c.getAttribute('aria-label') && c.getAttribute('role') === 'listitem'),
  tabs: [...document.querySelectorAll('#burstStacksGrid .sk')].filter(c => c.tabIndex === 0).length, ro: $('#burstStacksGrid').getAttribute('role'), rl: $('#burstStacksGrid').getAttribute('aria-label'),
  open: [...document.querySelectorAll('#burstStacksGrid .sk-open')].map(b => { const r = b.getBoundingClientRect(); return [Math.round(r.width), Math.round(r.height)]; }),
  fs: [...document.querySelectorAll('#burstStacksGrid .sk .meta, #burstStacksGrid .sk .sum, #burstStacksGrid .sk .cover')].map(e => parseFloat(getComputedStyle(e).fontSize)),
  sl: $('#cardScale').getAttribute('aria-label') })`));
check('Stacks: pressed state, labelled region, one tab stop', st.pr.join() === 'true,false' && st.lab && st.tabs === 1 && st.ro === 'list' && st.rl, st);
check('Stacks: one card per burst, an Open button of at least 24 px', st.n === 7 && st.open.length === 7 && st.open.every(s => s[0] >= 24 && s[1] >= 24), st);
check('Stacks: small text is at least 12 px; slider is Card size', Math.min(...st.fs) >= 12 && st.sl === 'Card size', st);
const cv = JSON.parse(await ev(`JSON.stringify([...document.querySelectorAll('#burstStacksGrid .sk .cover')].map(e => e.textContent))`));
check('Stacks: every card says who chose the cover', cv.length === 7 && cv.every(t => /^Cover: /.test(t)), cv);
await shot('stacks-1100');
// click selects, Enter opens, brackets scrub
await ev(`(() => { const c = [...document.querySelectorAll('#burstStacksGrid .sk')].find(c => +c.dataset.k1 - +c.dataset.k0 >= 7); c.querySelector('.deck').dispatchEvent(new MouseEvent('click', { bubbles: true })); })()`);
await sleep(200);
check('click selects, does not open', await ev(`S.mode === 'browse' && !!document.querySelector('#burstStacksGrid .sk.sel')`));
const k0 = await ev('S.sel');
await key(']'); await key(']');
const sc = JSON.parse(await ev(`JSON.stringify({ sel: S.sel, lab: document.querySelector('#burstStacksGrid .sk.sel .sk-open').getAttribute('aria-label'), badge: document.querySelector('#burstStacksGrid .sk.sel .sk-scrub-badge')?.textContent })`));
check('] scrubs forward without a pointer', sc.sel === k0 + 2 && /of \d+/.test(sc.lab) && /\d+ \/ \d+/.test(sc.badge || ''), sc);
await key('[');
check('[ scrubs back', (await ev('S.sel')) === k0 + 1);
await shot('stacks-scrubbed');
await key('Enter'); await sleep(600);
check('Enter opens the viewer on the scrubbed frame', await ev(`S.mode === 'view' && S.sel === ${k0 + 1}`));
await key('Escape'); await sleep(500);
check('Escape returns to Stacks', await ev(`S.mode === 'browse'`));
check('Escape puts the focus back on the card that opened it', await ev(`document.activeElement.classList.contains('sk') && document.activeElement.classList.contains('sel')`), await ev('document.activeElement.tagName + "." + document.activeElement.className'));
await ev(`document.querySelector('#burstStacksGrid .sk.sel .sk-open').click()`); await sleep(500);
check('the Open button opens the viewer', await ev(`S.mode === 'view'`));
await key('Escape'); await sleep(400);
await ev(`(() => { const c = document.querySelector('#burstStacksGrid .sk'); c.dispatchEvent(new MouseEvent('dblclick', { bubbles: true })); })()`); await sleep(500);
check('double-click opens the viewer', await ev(`S.mode === 'view'`));
await key('Escape'); await sleep(400);
// blind: no score words on the cards
await ev(`if (scoresOn()) toggleScores()`); await sleep(400);
const bl = JSON.parse(await ev(`JSON.stringify([...document.querySelectorAll('#burstStacksGrid .sk')].map(c => c.getAttribute('aria-label') + ' ' + c.textContent))`));
check('blind: no score or level words on the cards', bl.every(t => !/top score|\d+ of \d+ sharp/.test(t)), bl.filter(t => /top score| sharp/.test(t)));
await ev(`if (!scoresOn()) toggleScores()`); await sleep(300);
await ev('setStacks(false)');

// ---------- the windowed grid (>= 500 frames) ----------
check('big folder loads', await load(big));
await ev('setStacks(false)'); await sleep(800);
const gv = JSON.parse(await ev(`JSON.stringify({ n: S.view.length, on: GV.on, blocks: GV.blocks.length })`));
check('GV path is on for >= 500 frames', gv.n >= 500 && gv.on, gv);
for (const w of [420, 1100, 1700]) {
  await size(w); await sleep(500);
  await ev('setTw(260)'); await sleep(400);
  const m = JSON.parse(await ev(GEOM));
  check(`GV w${w}: aligned, no overflow`, m.nbad === 0 && m.over === 0 && m.sw <= m.cwid + 1 && m.n > 0, m);
}
await size(1100); await ev('setTw(170)'); await sleep(500);
const th0 = await ev(`$('#grid').scrollHeight`);
await ev(`$('#grid').scrollTop = $('#grid').scrollHeight / 2`); await sleep(700);
const mid = JSON.parse(await ev(GEOM));
check('GV mid-scroll: live cells aligned', mid.nbad === 0 && mid.n > 0, mid);
await ev('select(300, true)'); await sleep(600);
await key('ArrowDown'); await key('ArrowDown');
const mv = JSON.parse(await ev(`JSON.stringify({ sel: S.sel, vis: (() => { const c = cellEl(S.sel), g = $('#grid').getBoundingClientRect(), r = c && c.getBoundingClientRect(); return !!r && r.bottom > g.top && r.top < g.bottom; })(), ad: $('#grid').getAttribute('aria-activedescendant') === 'cell-' + S.sel })`));
check('GV keyboard: ArrowDown moves vertically, cell visible, active descendant set', mv.sel > 300 && mv.vis && mv.ad, mv);
await size(600); await sleep(800);
const th1 = await ev(`$('#grid').scrollHeight`);
check('GV re-estimates on resize (height changes with the column count)', th1 !== th0, [th0, th1]);
check('GV resized: aligned', JSON.parse(await ev(GEOM)).nbad === 0);
await size(1100); await sleep(500);
await shot('sections-gv-1100');
await ev('setStacks(true)'); await sleep(300); await ev('setStacks(false)'); await sleep(500);
check('GV: selection kept over Stacks and back', (await ev('S.sel')) > 300);

// ---------- explorer ----------
check('mixed folder again', await load(mixed));
await ev('setStacks(false)');
const ex = JSON.parse(await ev(`JSON.stringify({ tree: $('#tree').getAttribute('role'), rows: [...document.querySelectorAll('#tree .dir')].every(r => r.getAttribute('role') === 'treeitem' && r.getAttribute('aria-level')), tabs: [...document.querySelectorAll('#tree .dir')].filter(r => r.tabIndex === 0).length,
  rc: !$('#tree-recent').hidden, reg: $('#tree-recent').getAttribute('aria-label'), n: document.querySelectorAll('#rc-list .rc-row').length,
  x: [...document.querySelectorAll('#rc-list .rc-x')].map(b => { const r = b.getBoundingClientRect(); return [Math.round(r.width), Math.round(r.height), b.getAttribute('aria-label')]; }),
  fgt: $('#t-forget').textContent })`));
check('explorer: tree roles and one tab stop', ex.tree === 'tree' && ex.rows && ex.tabs === 1, ex);
check('explorer: recent list apart from the tree, remove buttons of at least 24 px with names', ex.rc && ex.n >= 3 && ex.x.every(s => s[0] >= 24 && s[1] >= 24 && /^Remove .* from recent folders$/.test(s[2])), ex);
check('explorer: Clear is a secondary action', /Clear/.test(ex.fgt) && !/Forget/.test(ex.fgt), ex);
const dups = JSON.parse(await ev(`JSON.stringify([...document.querySelectorAll('#rc-list .rc-row')].map(r => [r.querySelector('.rc-n').textContent, r.querySelector('.rc-p').textContent, r.querySelector('.rc-open').getAttribute('aria-label')]))`));
const names = dups.map(d => d[0]), dn = names.filter((n, i) => names.indexOf(n) !== i);
check('explorer: duplicates told apart by their parent', dn.length > 0 && dups.filter(d => dn.includes(d[0])).every((d, i, a) => a.filter(x => x[1] === d[1]).length === 1), dups);
check('explorer: a missing folder is marked and cannot be opened', await ev(`!!document.querySelector('#rc-list .rc-row.gone .rc-open[disabled]')`));
await size(1100, 800); await sleep(300);
const rh = JSON.parse(await ev(`JSON.stringify((() => { const l = $('#rc-list').getBoundingClientRect(), r = [...document.querySelectorAll('#rc-list .rc-row')].map(e => e.getBoundingClientRect()), t = $('#tree').getBoundingClientRect(); return { vis: r.filter(b => b.bottom <= l.bottom + 1 && b.top >= l.top - 1).length, rows: r.length, tree: t.height, bottom: $('#tree-recent').getBoundingClientRect().bottom, vh: innerHeight }; })())`));
check('recent list shows 4 rows at 1100x800 and the open tree keeps room', rh.vis >= Math.min(4, rh.rows) && rh.tree >= 80 && rh.bottom <= rh.vh, rh);
await shot('explorer-recent-1100x800');
await shot('explorer-recent');
const dirBefore = await ev('S.dir');
const n0 = await ev(`document.querySelectorAll('#rc-list .rc-row').length`);
await ev(`document.querySelector('#rc-list .rc-row.gone .rc-x').click()`); await sleep(700);
const rm = JSON.parse(await ev(`JSON.stringify({ n: document.querySelectorAll('#rc-list .rc-row').length, undo: !$('#rc-undo').hidden, dir: S.dir, live: $('#live').textContent })`));
check('remove: one row less, undo offered, no folder opened, announced', rm.n === n0 - 1 && rm.undo && rm.dir === dirBefore && /Removed/.test(rm.live), rm);
const uv = JSON.parse(await ev(`JSON.stringify((() => { const u = $('#rc-undo').getBoundingClientRect(), l = $('#rc-list').getBoundingClientRect(); return { top: u.top, bottom: u.bottom, vh: innerHeight, above: u.bottom <= l.top + 1 }; })())`));
check('the Removed/Undo line is in view, above the list', uv.top >= 0 && uv.bottom <= uv.vh && uv.above, uv);
await shot('explorer-removed-undo');
await ev(`document.querySelector('#rc-undo-b').click()`); await sleep(700);
const un = JSON.parse(await ev(`JSON.stringify({ n: document.querySelectorAll('#rc-list .rc-row').length, gone: !!document.querySelector('#rc-list .rc-row.gone'), dir: S.dir })`));
check('undo: the row is back and nothing opened', un.n === n0 && un.gone && un.dir === dirBefore, un);
const persisted = JSON.parse(await ev(`fetch('/api/tree').then(r => r.json()).then(t => JSON.stringify(t.recent_list.length))`));
check('removal and undo persisted on the server', persisted === n0, persisted);
// one thumbnail range, toolbar and Settings
await ev(`setStacks(false)`); await sleep(300);
const rg = JSON.parse(await ev(`JSON.stringify({ tb: [$('#cardScale').min, $('#cardScale').max, $('#cardScale').value], T: [TSIZE.min, TSIZE.max] })`));
await ev(`$('#t-set').click()`); await sleep(300);
const st2 = JSON.parse(await ev(`JSON.stringify(document.querySelector('#tsize') ? [$('#tsize').min, $('#tsize').max, $('#tsize').value] : null)`));
check('Thumbnail size: toolbar and Settings share one range and value', rg.tb[0] === String(rg.T[0]) && rg.tb[1] === String(rg.T[1]) && (!st2 || (st2[0] === rg.tb[0] && st2[1] === rg.tb[1] && st2[2] === rg.tb[2])), [rg, st2]);
await key('Escape'); await sleep(200);
// focus ring on the Stacks / Sections buttons
await ev(`$('#t-sec').focus()`);
await key('Shift');
const rn = JSON.parse(await ev(`JSON.stringify(['#t-stk', '#t-sec'].map(q => { $(q).focus(); const c = getComputedStyle($(q)); return [c.outlineStyle, c.outlineWidth, $(q).matches(':focus-visible')]; }))`));
check('Stacks/Sections buttons show a 2px focus ring from the keyboard', rn.every(r => r[0] !== 'none' && r[1] === '2px'), rn);
// tree keyboard
await ev(`document.querySelector('#tree .dir[tabindex="0"]').focus()`);
const f0 = await ev(`document.activeElement.dataset.k`);
await key('ArrowDown');
const f1 = await ev(`document.activeElement.classList.contains('dir') ? document.activeElement.dataset.k : 'x'`);
check('explorer: ArrowDown moves between folders', f1 !== 'x' && f1 !== f0 || (await ev(`document.querySelectorAll('#tree .dir').length`)) === 1, [f0, f1]);
check('explorer: arrows do not move the frame selection', await ev(`S.mode === 'browse'`));
// remote browsers: no paths
const rem = JSON.parse(await ev(`fetch('/api/tree').then(r => r.json()).then(t => JSON.stringify({ n: t.recent_list.length }))`));
check('local browser gets the list', rem.n === n0, rem);
check('no page errors', errors.length === 0, errors.slice(0, 3));
console.log(fails ? `FAILED: ${fails}` : 'OK');
ws.close();
process.exit(fails ? 1 : 0);
