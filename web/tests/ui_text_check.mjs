// SPDX-License-Identifier: GPL-3.0-or-later
// web/tests/ui_text_check.mjs - the words the viewer pages show must not carry development context or filler the owner
// ruled out (2026-12-20: "run all text fields in the UI through the plain-prose skill, compact them, prevent context
// bleeds"). Reads the text a page can show: HTML text, the title / placeholder / aria-label / alt / data-tip values
// and the string and template literals of the scripts (comments are skipped), and reports each banned phrase with its
// line. Text that never reaches the screen (the Debug package's manifest and README, read by developers) sits between
// the comments "ui-text-check: off" and "ui-text-check: on" and is skipped. Run from the repository root:
//   node web/tests/ui_text_check.mjs [FILE...]        (default: viewer/*.html pages, web/app/*.js but
//                                                     debugpkg.js, which only writes the Debug package zip)
// Exit 0: none found; 1: found (each printed).
import { readFileSync, readdirSync } from 'node:fs';

// phrase, why. Each is matched case-insensitively on word boundaries.
const BANNED = [
  ['No hotkey', 'tips name a hotkey only when there is one'],
  ['No personal ratings', 'unsolicited reassurance'],
  ['ported', 'development status ("not in the browser yet" is the user wording)'],
  ['native viewer', 'development context'],
  ['browser version', 'development context'],
  ['rawpy', 'library name'],
  ['crxfast', 'library name'],
  ['sharplib', 'library name'],
  ['af_viewer', 'module name'],
  ['field/[a-z_]+\\.py', 'module path'],
  ['for the owner', 'development context'],
];
// literals whose text is data, not words on screen (API keys, selectors): skipped when they look like code
const looksLikeCode = s => !/\s/.test(s) && !/[.!?]$/.test(s);

function texts(src, html) {
  const out = [];
  let i = 0;
  const n = src.length;
  const line = k => src.slice(0, k).split('\n').length;
  const push = (a, b) => { const s = src.slice(a, b); if (s.trim() && !looksLikeCode(s)) out.push([s, line(a)]); };
  const lastSig = k => { let j = k - 1; while (j >= 0 && /\s/.test(src[j])) j--; return j < 0 ? '' : src[j]; };
  function js(endTag) {
    const depth = [];
    while (i < n) {
      if (endTag && !depth.length && src.startsWith('</script', i)) return;
      const c = src[i];
      if (c === '/' && src[i + 1] === '/') { const j = src.indexOf('\n', i); i = j < 0 ? n : j; continue; }
      if (c === '/' && src[i + 1] === '*') { const j = src.indexOf('*/', i + 2); i = j < 0 ? n : j + 2; continue; }
      if (c === "'" || c === '"') { const a = ++i; while (i < n && src[i] !== c && src[i] !== '\n') { if (src[i] === '\\') i++; i++; } push(a, i); i++; continue; }
      if (c === '`') { i++; tmpl(); continue; }
      if (depth.length && c === '{') depth[depth.length - 1]++;
      if (depth.length && c === '}') { if (depth[depth.length - 1] === 0) { depth.pop(); i++; tmpl(); continue; } depth[depth.length - 1]--; }
      if (c === '/') {
        const p = lastSig(i), w = /([A-Za-z_$][\w$]*)\s*$/.exec(src.slice(Math.max(0, i - 12), i));
        if (!p || '(,=:[!&|?{};+-*%<>~^'.includes(p) || (w && ['return', 'typeof', 'case', 'in', 'of'].includes(w[1]))) {
          let j = i + 1, cls = false;
          while (j < n && src[j] !== '\n') { if (src[j] === '\\') { j += 2; continue; } if (src[j] === '[') cls = true; else if (src[j] === ']') cls = false; else if (src[j] === '/' && !cls) break; j++; }
          if (src[j] === '/') { i = j + 1; continue; }
        }
      }
      i++;
    }
    function tmpl() {
      const a = i;
      while (i < n) {
        if (src[i] === '\\') { i += 2; continue; }
        if (src[i] === '`') { push(a, i); i++; return; }
        if (src[i] === '$' && src[i + 1] === '{') { push(a, i); i += 2; depth.push(0); return; }
        i++;
      }
    }
  }
  if (!html) { js(false); return out; }
  while (i < n) {
    if (src.startsWith('<!--', i)) { const j = src.indexOf('-->', i); i = j < 0 ? n : j + 3; continue; }
    if (src[i] === '<') {
      const j = src.indexOf('>', i), tag = src.slice(i, j + 1);
      for (const m of tag.matchAll(/\b(?:title|placeholder|aria-label|alt|data-tip)=("[^"]*"|'[^']*')/g)) out.push([m[1].slice(1, -1), line(i)]);
      i = j + 1;
      if (/^<script\b/i.test(tag)) js(true);
      else if (/^<style\b/i.test(tag)) i = src.indexOf('</style', i);
      continue;
    }
    const j = src.indexOf('<', i), e = j < 0 ? n : j;
    if (src.slice(i, e).trim()) out.push([src.slice(i, e), line(i)]);
    i = e;
  }
  return out;
}

let files = process.argv.slice(2);
if (!files.length) files = ['viewer/index.html', 'viewer/log.html', 'viewer/pairs.html', 'viewer/anchor.html', ...readdirSync('web/app').filter(f => f.endsWith('.js') && f !== 'debugpkg.js').map(f => 'web/app/' + f)]; // debugpkg.js writes the Debug package zip only
const hits = [];
for (const f of files) {
  const src = readFileSync(f, 'utf8'), off = [];
  let from = 0;
  src.split('\n').forEach((l, k) => { if (/ui-text-check: off/.test(l)) from = k + 1; else if (/ui-text-check: on/.test(l) && from) { off.push([from, k + 1]); from = 0; } });
  for (const [s, ln] of texts(src, /\.html?$/.test(f))) {
    if (off.some(([a, b]) => ln >= a && ln <= b)) continue;
    for (const [p, why] of BANNED) if (new RegExp('\\b' + p + '\\b', 'i').test(s)) hits.push(f + ':' + ln + ': "' + p + '" (' + why + '): ' + s.replace(/\s+/g, ' ').slice(0, 140));
  }
}
for (const h of hits) console.log(h);
console.log(hits.length ? hits.length + ' banned phrases in the page text' : 'no banned phrase in the page text of ' + files.length + ' files');
process.exit(hits.length ? 1 : 0);
