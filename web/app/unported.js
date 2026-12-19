// SPDX-License-Identifier: GPL-3.0-or-later
// web/app/unported.js - the controls of the viewer page whose features the browser version does not have yet, greyed
// (owner, 2026-12-08: "Unported items - gray for now"). The page is the native one unchanged, so the controls are found
// by their hover tip (title or data-tip) or a settings attribute, also when the page builds them later. A greyed control
// keeps its tip, with a note in front; a click on it or its hotkey shows a toast instead of calling a route the
// browser does not answer.
const NOTE = 'Not in the browser version yet. ';
// name: what the toast calls it; tip: the start of its hover tip; sel: a selector; keys: its hotkeys (KeyboardEvent.key)
export const OFF = [
  { name: 'Bayer Denoiser', sel: '[data-dn]' }, // an Inspector panel; before the Inspector rule, whose tip it shares
  { name: 'Inspector', tip: /^Inspector\b/, keys: ['v', 'V'] },
  { name: 'Blur scale', tip: /^Blur (scale|reference)\b/, keys: ['r', 'R'] },
  { name: 'Subject selection', tip: /^Select (a )?subject\b/, keys: ['t', 'T'] },
  { name: 'AutoSubject', tip: /^AutoSubject\b/ },
  { name: 'Copy to folder', tip: /^Copy to folder\b/, keys: ['c', 'C'] }, // Copy picks (Shift+P): copypicks.js
  { name: 'Debug package', tip: /^Debug package\b/ },
  { name: 'Pan Diff', tip: /^Pan Diff\b/ },
  { name: 'Prepare all roots', sel: '#t-prepare' },
  { name: 'Neural networks', sel: '[data-nn]' },
  { name: 'Reference noise', sel: '[data-bnoise]' },
  { name: 'Burst tracker', sel: '[data-tkon]', keys: ['k'] }, // the trackers follow a subject T selects: not ported
  { name: 'Subject selection', sel: '#lt-clr' }, // Clear subject (its tip is data-tipt)
  // the routes these call are not answered (woodpecker-8, 2026-12-19: a 404 toast or a failed switch instead of a note)
  { name: 'Rating tools', sel: '[data-rt]' },
  { name: 'Camera AF ring', sel: '#lt-afring' },
  { name: 'Occluder Rejection', sel: '[data-occ]' },
  { name: 'Session log page', sel: '[data-logpage]' },
  { name: 'Camera AF ring', sel: '[data-aring]' }, // its Settings switch (Experimental)
];
// hidden, not greyed: features the browser version leaves out for good, for now. The Motion measurements (the Blur
// Meter; owner, 2026-12-08: "Motion blur - let's not bother with porting or exposing it at all at the moment. It needs
// more work on a fundamental level"): the page already hides the Motion view buttons and ignores D while they are
// off, which /api/blurmeter always answers, so what is left to hide is their switch in Settings, Experimental, the
// motion cell of the filmstrip bars (shown natively even with the switch off; its width goes to the sharpness cell)
// and the Motion entry of the Options tip
const HIDE = ['.srow:has([data-bmeter])', '.fbar-motion',
  // Burst Registration and Follow: Registered stay native (owner, 2026-12-19: "keep it native only ... Those measurements
  // are for library adjustments for the most part anyway"): the two buttons and the Registered choice of Follow target
  '#lt-lineup', '#t-lineup', '[data-ft="reg"]',
  // Performance: the count only (owner, 2026-12-19); Auto workers and Find best worker count are native
  '.srow:has([data-wkauto])', '.srow:has([data-wkm])'];
// the keys of hidden features: swallowed without a note (Shift+G, Follow: Registered), and their help rows removed
const QUIET = new Set(['G']);
// removed, not hidden: Pair Rating's Settings row (native only, owner; its page is not in the site: woodpecker-8 saw the
// row survive the CSS rule)
const REMOVE = ['[data-ppage]'];
const CSS = '.fbar{grid-template-columns:24px 1fr 22px!important}';
const TIP_CUT = [/,? Motion \(when on\)/];
const KEYS = new Map(OFF.flatMap(o => (o.keys || []).map(k => [k, o.name])));

function ruleOf(el) {
  for (const o of OFF) {
    if (o.sel && el.matches(o.sel)) return o;
    if (o.tip) {
      const t = el.dataset.webTip ?? el.getAttribute('data-tip') ?? el.getAttribute('title');
      if (t && o.tip.test(t)) return o;
    }
  }
  return null;
}

function grey(root) {
  for (const el of root.querySelectorAll(REMOVE.join(','))) (el.closest('.srow') || el).remove();
  for (const el of root.querySelectorAll('[title], [data-tip]'))
    for (const a of ['title', 'data-tip']) {
      const t = el.getAttribute(a);
      if (!t) continue;
      const u = TIP_CUT.reduce((s, re) => s.replace(re, ''), t);
      if (u !== t) el.setAttribute(a, u);
    }
  for (const el of root.querySelectorAll('button, [role="button"], label, a, input, [data-nn], [data-bnoise], [title], [data-tip]')) {
    if (el.classList.contains('web-off') || !(el.matches('button, [role="button"], a, input, [data-nn], [data-bnoise]') || el.closest('button'))) continue;
    const o = ruleOf(el);
    if (!o) continue;
    el.classList.add('web-off');
    el.setAttribute('aria-disabled', 'true');
    el.dataset.webOff = o.name;
    for (const a of ['title', 'data-tip']) {
      const t = el.getAttribute(a);
      if (t && !t.startsWith(NOTE)) { el.dataset.webTip = t; el.setAttribute(a, NOTE + t); }
    }
    if (!el.getAttribute('title') && !el.getAttribute('data-tip')) el.setAttribute('title', NOTE + o.name);
    if (el.tagName === 'INPUT') el.disabled = true; // a slider takes no click to stop
  }
  // the key help table (?): a row whose key belongs to a greyed feature says so ('G' is the key g, 'Shift+G' is G)
  for (const r of root.querySelectorAll('#hkeys .hr:not(.web-offrow)')) {
    const ks = (r.querySelector('.hk')?.getAttribute('title') || '').split(/\s*\/\s*|\s+/)
      .map(t => (/^Shift\+[A-Z]$/.test(t) ? t.slice(6) : /^[A-Z]$/.test(t) ? t.toLowerCase() : null)).filter(Boolean);
    if (ks.length && ks.every(k => QUIET.has(k))) { r.remove(); continue; }
    if (!ks.some(k => KEYS.has(k))) continue;
    r.classList.add('web-offrow');
    r.querySelector('.hd')?.insertAdjacentHTML('beforeend', '<span class="sc">not in the browser version yet</span>');
  }
}

const say = name => (typeof toast === 'function' ? toast(name + ': not in the browser version yet') : null);

export function greyUnported() {
  const css = document.createElement('style');
  css.textContent = '.web-off{opacity:.38!important;filter:grayscale(1)!important;cursor:not-allowed!important}.web-offrow{opacity:.5}' +
    HIDE.map(s => s + '{display:none!important}').join('') + CSS;
  document.head.append(css);
  grey(document);
  let queued = false;
  new MutationObserver(() => {
    if (queued) return;
    queued = true;
    requestAnimationFrame(() => { queued = false; grey(document); });
  }).observe(document.body, { childList: true, subtree: true, attributes: true, attributeFilter: ['title', 'data-tip'] });
  // the page's own handlers run later (bubble phase): a click or a hotkey of a greyed feature stops here
  const stop = (e, name) => { e.preventDefault(); e.stopImmediatePropagation(); say(name); };
  for (const t of ['click', 'mousedown', 'pointerdown', 'dblclick'])
    window.addEventListener(t, e => { const el = e.target.closest && e.target.closest('.web-off'); if (el) { e.preventDefault(); e.stopImmediatePropagation(); if (t === 'click') say(el.dataset.webOff); } }, true);
  window.addEventListener('keydown', e => {
    if (e.ctrlKey || e.metaKey || e.altKey || !(KEYS.has(e.key) || QUIET.has(e.key))) return;
    const t = e.target;
    if (t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName))) return;
    if (QUIET.has(e.key)) { e.preventDefault(); e.stopImmediatePropagation(); return; }
    stop(e, KEYS.get(e.key));
  }, true);
}
