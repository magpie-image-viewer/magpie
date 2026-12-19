// SPDX-License-Identifier: GPL-3.0-or-later
// web/app/copypicks.js - Copy picks (Shift+P) in the browser version: the picked frames of the open folder, as the
// native Copy picks. Owner picks (notes/2026-12-07-browser-port-spike.md section 12, layout B): one button for the best
// way, the others under "Other ways":
//   - Copy into a folder (File System Access, Chromium): a file already there with the same size is skipped, another
//     file of that name is never overwritten (NAME (1).CR3); never into a photo folder
//   - Download: separate files, or one uncompressed .zip (ZIP64 when it passes 4 GB)
//   - Pick list: the names (.txt), a copy script (.sh, .cmd on Windows), XMP sidecars (a .zip of NAME.xmp: 1 star, a
//     hero 2 stars) to put beside the CR3 files
// Copy first in Chromium; Download first elsewhere, where Copy is greyed ("Needs Chrome or Edge"). Progress goes to the
// page's activity area (act.set); Esc cancels a copy. The photo files are only read.

// ---- zip (STORE, no compression: CR3 files do not compress) ----
const CRC = (() => { const t = new Uint32Array(256); for (let n = 0; n < 256; n++) { let c = n; for (let k = 0; k < 8; k++) c = c & 1 ? 0xedb88320 ^ (c >>> 1) : c >>> 1; t[n] = c >>> 0; } return t; })();
export async function crc32(blob) {
  let c = 0xffffffff;
  const r = blob.stream().getReader();
  for (;;) { const { done, value } = await r.read(); if (done) break; for (let i = 0; i < value.length; i++) c = CRC[(c ^ value[i]) & 0xff] ^ (c >>> 8); }
  return (c ^ 0xffffffff) >>> 0;
}
const dosTime = ms => { const d = new Date(ms || Date.now()); return { time: (d.getHours() << 11) | (d.getMinutes() << 5) | (d.getSeconds() >> 1), date: (Math.max(1980, d.getFullYear()) - 1980 << 9) | ((d.getMonth() + 1) << 5) | d.getDate() }; };
// entries: [{name, blob, mtime?}] -> a Blob of the zip; the file data are parts of the Blob, not copied.
// opts.force64: write the ZIP64 records even when not needed (the check uses it); onProgress(i, n) after each CRC.
export async function zipBlob(entries, opts = {}) {
  const enc = new TextEncoder(), parts = [], central = [];
  let off = 0;
  const M32 = 0xffffffff;
  for (let i = 0; i < entries.length; i++) {
    const e = entries[i], name = enc.encode(e.name), size = e.blob.size;
    if (size >= M32) throw new Error(e.name + ' is 4 GB or more');
    const crc = await crc32(e.blob), { time, date } = dosTime(e.mtime);
    if (opts.onProgress) opts.onProgress(i + 1, entries.length);
    if (opts.cancelled && opts.cancelled()) throw Object.assign(new Error('cancelled'), { cancelled: true });
    const h = new DataView(new ArrayBuffer(30));
    h.setUint32(0, 0x04034b50, true); h.setUint16(4, 45, true); h.setUint16(6, 0x0800, true); h.setUint16(8, 0, true);
    h.setUint16(10, time, true); h.setUint16(12, date, true); h.setUint32(14, crc, true); h.setUint32(18, size, true); h.setUint32(22, size, true);
    h.setUint16(26, name.length, true); h.setUint16(28, 0, true);
    parts.push(h.buffer, name, e.blob);
    central.push({ name, crc, size, time, date, off });
    off += 30 + name.length + size;
  }
  const cdStart = off, cd = [];
  const z64 = !!opts.force64 || cdStart >= M32 || entries.length >= 0xffff;
  for (const c of central) {
    const big = z64 && (opts.force64 || c.off >= M32), x = big ? 12 : 0, h = new DataView(new ArrayBuffer(46 + x));
    h.setUint32(0, 0x02014b50, true); h.setUint16(4, 45, true); h.setUint16(6, 45, true); h.setUint16(8, 0x0800, true); h.setUint16(10, 0, true);
    h.setUint16(12, c.time, true); h.setUint16(14, c.date, true); h.setUint32(16, c.crc, true); h.setUint32(20, c.size, true); h.setUint32(24, c.size, true);
    h.setUint16(28, c.name.length, true); h.setUint16(30, x, true); h.setUint16(32, 0, true); h.setUint16(34, 0, true); h.setUint16(36, 0, true); h.setUint32(38, 0, true);
    h.setUint32(42, big ? M32 : c.off, true);
    const out = new Uint8Array(h.buffer);
    if (big) { const t = new DataView(h.buffer, 46); t.setUint16(0, 1, true); t.setUint16(2, 8, true); t.setBigUint64(4, BigInt(c.off), true); }
    cd.push(out.subarray(0, 46), c.name, out.subarray(46));
  }
  const cdSize = cd.reduce((s, p) => s + p.byteLength, 0), tail = [];
  if (z64) {
    const r = new DataView(new ArrayBuffer(56 + 20));
    r.setUint32(0, 0x06064b50, true); r.setBigUint64(4, 44n, true); r.setUint16(12, 45, true); r.setUint16(14, 45, true); r.setUint32(16, 0, true); r.setUint32(20, 0, true);
    r.setBigUint64(24, BigInt(entries.length), true); r.setBigUint64(32, BigInt(entries.length), true); r.setBigUint64(40, BigInt(cdSize), true); r.setBigUint64(48, BigInt(cdStart), true);
    r.setUint32(56, 0x07064b50, true); r.setUint32(60, 0, true); r.setBigUint64(64, BigInt(cdStart + cdSize), true); r.setUint32(72, 1, true);
    tail.push(r.buffer);
  }
  const e = new DataView(new ArrayBuffer(22));
  e.setUint32(0, 0x06054b50, true); e.setUint16(4, 0, true); e.setUint16(6, 0, true);
  e.setUint16(8, z64 ? 0xffff : entries.length, true); e.setUint16(10, z64 ? 0xffff : entries.length, true);
  e.setUint32(12, cdSize, true); e.setUint32(16, z64 ? M32 : cdStart, true); e.setUint16(20, 0, true);
  return new Blob([...parts, ...cd, ...tail, e.buffer], { type: 'application/zip' });
}

// ---- pick lists ----
export function pickScript(names, windows, dir) {
  if (windows) return ['@echo off', 'rem Magpie picks of ' + dir + ': copy them from SRC to DEST; a file already in DEST is kept', 'rem usage: magpie-picks.cmd SRC DEST',
    'if "%~2"=="" (echo usage: %~nx0 SRC DEST & exit /b 2)', 'if not exist "%~2" mkdir "%~2"',
    ...names.map(n => 'if not exist "%~2\\' + n + '" copy "%~1\\' + n + '" "%~2\\" >nul'), ''].join('\r\n');
  const q = s => "'" + s.replace(/'/g, "'\\''") + "'";
  return ['#!/bin/sh', '# Magpie picks of ' + dir + ': copy them from SRC to DEST; a file already in DEST is kept', '# usage: sh magpie-picks.sh SRC DEST', 'set -e',
    'SRC=${1:?usage: sh magpie-picks.sh SRC DEST}', 'DEST=${2:?usage: sh magpie-picks.sh SRC DEST}', 'mkdir -p "$DEST"',
    'for f in ' + names.map(q).join(' ') + '; do', '  [ -e "$DEST/$f" ] || cp -p "$SRC/$f" "$DEST/"', 'done', ''].join('\n');
}
export const xmpOf = stars => '<?xml version="1.0" encoding="UTF-8"?>\n<x:xmpmeta xmlns:x="adobe:ns:meta/">\n <rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">\n  <rdf:Description rdf:about="" xmlns:xmp="http://ns.adobe.com/xap/1.0/" xmp:Rating="' + stars + '"/>\n </rdf:RDF>\n</x:xmpmeta>\n';

// ---- copy into a folder ----
const exists = async (dir, n) => { try { return await (await dir.getFileHandle(n)).getFile(); } catch (e) { if (e && (e.name === 'NotFoundError' || e.name === 'TypeMismatchError')) return null; throw e; } };
// files: [{name, file}] -> {copied, skipped, renamed: [[from, to]]}; job: {cancel: false, abort: AbortController | null}
export async function copyInto(dest, files, onProgress, job = {}) {
  const out = { copied: 0, skipped: 0, renamed: [] };
  for (let i = 0; i < files.length; i++) {
    if (job.cancel) break;
    const { name, file } = files[i];
    let n = name, k = 1, ex;
    const dot = name.lastIndexOf('.'), base = dot > 0 ? name.slice(0, dot) : name, ext = dot > 0 ? name.slice(dot) : '';
    while ((ex = await exists(dest, n)) && ex.size !== file.size) n = base + ' (' + k++ + ')' + ext;
    if (ex) { out.skipped++; onProgress && onProgress(i + 1, files.length); continue; }
    const w = await (await dest.getFileHandle(n, { create: true })).createWritable();
    job.abort = new AbortController();
    try { await file.stream().pipeTo(w, { signal: job.abort.signal }); } catch (e) {
      if (job.cancel) { await dest.removeEntry(n).catch(() => {}); break; } // the half-written swap file is dropped by the abort
      throw e;
    }
    out.copied++;
    if (n !== name) out.renamed.push([name, n]);
    onProgress && onProgress(i + 1, files.length);
  }
  return out;
}

// ---- the dialog ----
const css = `
#web-copy{position:fixed;inset:0;display:grid;place-items:start center;padding-top:12vh;z-index:50;background:rgba(0,0,0,.45)}
#web-copy[hidden]{display:none}
#web-copy .card{width:min(520px,92%);background:var(--panel,#2b2c30);border:1px solid var(--edge,#3c3d42);border-radius:8px;padding:18px 20px;box-shadow:0 8px 30px rgba(0,0,0,.4)}
#web-copy h2{margin:0 0 4px;font-size:16px}#web-copy .sub{opacity:.7;margin:0 0 14px}
#web-copy .best{font-size:14px;padding:6px 14px}
#web-copy details{margin-top:14px}#web-copy summary{cursor:pointer;opacity:.85}
#web-copy .row{display:flex;align-items:center;gap:6px;margin:8px 0 0}#web-copy .row .k{width:90px;opacity:.7}
#web-copy button[disabled]{opacity:.45;cursor:not-allowed}
#web-copy .x{float:right}
`;
export function setupCopyPicks({ backend }) {
  const st = document.createElement('style');
  st.textContent = css;
  document.head.append(st);
  const canFs = typeof window.showDirectoryPicker === 'function', win = /win/i.test(navigator.userAgentData?.platform || navigator.platform || '');
  const toast = (m, bad) => window.toast && window.toast(m, bad);
  const dlg = document.createElement('div');
  dlg.id = 'web-copy'; dlg.hidden = true;
  document.body.append(dlg);
  let job = null;
  const picks = () => {
    if (!(typeof S === 'object' && S && S.dir)) return [];
    const m = (MK.m || {})[S.dir] || {}, heroes = new Set((MK.h || {})[S.dir] || []);
    const order = (S.list && S.list.length ? S.list.map(f => f.file) : Object.keys(m));
    return order.filter(n => m[n] === 'p').map(n => ({ name: n, hero: heroes.has(n) }));
  };
  const filesOf = async list => Promise.all(list.map(async p => ({ ...p, file: (await backend.fileOf(S.dir + '/' + p.name)).f })));
  const save = (blob, name) => { const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = name; document.body.append(a); a.click(); a.remove(); setTimeout(() => URL.revokeObjectURL(a.href), 60000); };
  const base = () => (S.dir.split('/').filter(Boolean).pop() || 'photos');
  // the page's job list (a global const of its script, shown in the top bar's activity area)
  const A = () => (typeof act === 'object' && act ? act : null);
  const progress = (label, i, n) => A() && A().set('web-copy', label + ' ' + i + '/' + n, i / n, 1);
  const done = text => { const a = A(); if (a) { a.clear('web-copy'); a.idle.text = text; a.draw(); } toast(text); };

  async function doCopy(list) {
    let dest;
    try { dest = await window.showDirectoryPicker({ id: 'magpie-copy', mode: 'readwrite' }); } catch (e) { if (!(e && e.name === 'AbortError')) toast('Could not open that folder: ' + ((e && e.message) || e), true); return; }
    // never into a photo folder (open sources with a handle)
    for (const s of backend.sources.list()) if (s.handle && ((await s.handle.resolve(dest).catch(() => null)) || (await dest.resolve(s.handle).catch(() => null)))) return toast('That folder is, holds or sits inside a photo folder. Choose another folder for the copies.', true);
    close();
    job = { cancel: false, abort: null };
    try {
      const r = await copyInto(dest, await filesOf(list), (i, n) => progress('Copying picks', i, n), job);
      done((job.cancel ? 'Copy cancelled: ' : '') + r.copied + ' picks copied to ' + dest.name + (r.skipped ? ', ' + r.skipped + ' already there' : '') + (r.renamed.length ? ', ' + r.renamed.length + ' under a numbered name (' + r.renamed.map(x => x[1]).slice(0, 3).join(', ') + ')' : ''));
    } catch (e) { A() && A().clear('web-copy'); toast('Copy failed: ' + ((e && e.message) || e), true); } finally { job = null; }
  }
  async function doZip(list) {
    close();
    job = { cancel: false };
    try {
      const fs = await filesOf(list);
      const blob = await zipBlob(fs.map(f => ({ name: f.name, blob: f.file, mtime: f.file.lastModified })), { onProgress: (i, n) => progress('Preparing the .zip', i, n), cancelled: () => job.cancel });
      save(blob, 'magpie-picks-' + base() + '.zip');
      done(list.length + ' picks in one .zip (' + (blob.size / 1e9).toFixed(2) + ' GB): the browser saves it');
    } catch (e) { A() && A().clear('web-copy'); toast(e && e.cancelled ? 'Download cancelled' : 'Download failed: ' + ((e && e.message) || e), !(e && e.cancelled)); } finally { job = null; }
  }
  async function doFiles(list) {
    close();
    const fs = await filesOf(list);
    for (let i = 0; i < fs.length; i++) { save(fs[i].file, fs[i].name); progress('Downloading picks', i + 1, fs.length); await new Promise(r => setTimeout(r, 300)); }
    done(fs.length + ' picks handed to the browser\u{2019}s downloads (it may ask once to allow several files)');
  }
  const doTxt = list => { close(); save(new Blob([list.map(p => p.name).join('\n') + '\n'], { type: 'text/plain' }), 'magpie-picks-' + base() + '.txt'); };
  const doScript = list => { close(); save(new Blob([pickScript(list.map(p => p.name), win, S.dir)], { type: 'text/plain' }), 'magpie-picks-' + base() + (win ? '.cmd' : '.sh')); };
  async function doXmp(list) {
    close();
    const ents = list.map(p => ({ name: p.name.replace(/\.[^.]*$/, '') + '.xmp', blob: new Blob([xmpOf(p.hero ? 2 : 1)]) }));
    save(await zipBlob(ents), 'magpie-picks-' + base() + '-xmp.zip');
  }

  function close() { dlg.hidden = true; }
  function open() {
    if (job) return toast('A copy of picks is already running (Esc cancels it)');
    const list = picks();
    if (!list.length) return toast('No picked frames in this folder: P picks a frame');
    const copyTip = 'Copy the ' + list.length + ' picked CR3 files into a folder you choose; a file already there is skipped, another file of the same name gets a numbered name. No hotkey';
    const zipTip = 'Download the picks as one .zip file (not compressed: it opens at once). No hotkey';
    dlg.innerHTML = '<div class="card"><button class="x" title="Close (Esc)">\u{00d7}</button><h2>Copy ' + list.length + ' pick' + (list.length > 1 ? 's' : '') + '</h2><p class="sub"></p>' +
      '<div class="first"></div><details><summary>Other ways</summary>' +
      '<div class="row"><span class="k">Copy</span><button data-w="copy">Copy into a folder\u{2026}</button></div>' +
      '<div class="row"><span class="k">Download</span><button data-w="files">Separate files</button><button data-w="zip">One .zip</button></div>' +
      '<div class="row"><span class="k">Pick list</span><button data-w="txt">Names (.txt)</button><button data-w="script">Copy script (' + (win ? '.cmd' : '.sh') + ')</button><button data-w="xmp">XMP sidecars</button></div></details></div>';
    dlg.querySelector('.sub').textContent = 'from ' + S.dir;
    const tips = { copy: canFs ? copyTip : 'Needs Chrome or Edge. No hotkey', files: 'Download each picked CR3 file; the browser may ask once to allow several downloads. No hotkey', zip: zipTip,
      txt: 'Download the names of the picked files, one per line. No hotkey', script: 'Download a script that copies the picks from a folder to another: ' + (win ? 'magpie-picks.cmd SRC DEST' : 'sh magpie-picks.sh SRC DEST') + '. No hotkey',
      xmp: 'Download a .zip of NAME.xmp sidecars (picks 1 star, heroes 2 stars) to put beside the CR3 files, for Lightroom, darktable and others; a sidecar of the same name there would be replaced. No hotkey' };
    const run = { copy: doCopy, files: doFiles, zip: doZip, txt: doTxt, script: doScript, xmp: doXmp };
    for (const b of dlg.querySelectorAll('[data-w]')) { b.title = tips[b.dataset.w]; if (b.dataset.w === 'copy' && !canFs) b.disabled = true; b.onclick = () => run[b.dataset.w](list); }
    // the best way first: Copy in Chromium, one .zip elsewhere
    const best = document.createElement('button');
    best.className = 'web-primary best';
    best.textContent = canFs ? 'Copy into a folder\u{2026}' : 'Download as one .zip';
    best.title = canFs ? copyTip : zipTip;
    best.onclick = () => (canFs ? doCopy : doZip)(list);
    dlg.querySelector('.first').append(best);
    dlg.querySelector('.x').onclick = close;
    dlg.onclick = e => { if (e.target === dlg) close(); };
    dlg.hidden = false;
    best.focus();
  }
  // Shift+P and the Cull dock's Copy picks button open it; Esc closes it, or cancels a running copy
  window.addEventListener('keydown', e => {
    const t = e.target, typing = t && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName));
    if (e.key === 'Escape' && (!dlg.hidden || job)) { e.preventDefault(); e.stopImmediatePropagation(); if (!dlg.hidden) close(); else { job.cancel = true; job.abort && job.abort.abort(); } return; }
    if (typing || e.ctrlKey || e.metaKey || e.altKey || !e.shiftKey || e.key !== 'P') return;
    e.preventDefault(); e.stopImmediatePropagation();
    open();
  }, true);
  window.addEventListener('click', e => {
    if (!(e.target.closest && e.target.closest('[data-copypicks]'))) return;
    e.preventDefault(); e.stopImmediatePropagation();
    open();
  }, true);
  return { open };
}
