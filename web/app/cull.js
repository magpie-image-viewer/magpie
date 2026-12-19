// SPDX-License-Identifier: GPL-3.0-or-later
// web/app/cull.js - Copy to folder (C, C C) in the browser: af_viewer.Cull for the page's copy dialog (owner,
// 2026-12-19: a granted folder on Chromium, a download elsewhere). The folders are directories the user grants
// (showDirectoryPicker), kept in IndexedDB ('handles', kind 'copy') newest first, at most 20; a folder's path is its
// name (two of one name: 'name (2)'). A file is never overwritten: a file of that name and size there is 'already', a
// different one gives 409 with a free NAME (n).EXT, and with rename the copy goes there. Every attempt is a row of the
// copy log in native culls.csv columns (web-culls.csv in the Magpie folder, else IndexedDB 'culls'); the copy marks
// of a folder's frames come from it. Differences from native, all from what a browser can do: the browser cannot set a
// copy's date, so "the same file" is the same name and size; a new folder typed in the dialog is made inside the
// selected folder (native: next to it), any other place is chosen with Browse (B); no free-space check (the browser
// does not tell); a file that appears between the check and the copy is replaced (no exclusive create).
import { stamp, sameFile } from './ratings.js';

export const CULL_COLS = ['time', 'path', 'dest', 'status', 'name', 'size', 'mtime'];
export const LOG_FILE = 'web-culls.csv';
export const RECENT = 20; // af_viewer CULL_RECENT
const BAD = /[\/\\:*?"<>|]/;

export class CullError extends Error {
  constructor(status, msg, suggest) { super(msg); this.status = status; this.suggest = suggest; }
}
const notFound = e => e && (e.name === 'NotFoundError' || e.name === 'TypeMismatchError');
const fileIn = async (dir, n) => { try { return await (await dir.getFileHandle(n)).getFile(); } catch (e) { if (notFound(e)) return null; throw e; } };
const split = n => { const i = n.lastIndexOf('.'); return i > 0 ? [n.slice(0, i), n.slice(i)] : [n, '']; };

// the folder list: {key, path, handle, at (last use or add), used (time of the last copy, '' before one)}
export class MemFolders {
  constructor() { this.l = []; this.n = 0; }
  async list() { return this.l.slice().sort((a, b) => b.at - a.at); }
  async put(e) { if (!e.key) e.key = 'copy:' + ++this.n; this.l = this.l.filter(x => x.key !== e.key).concat([e]); }
  async drop(key) { this.l = this.l.filter(x => x.key !== key); }
}
export class IdbFolders {
  constructor(db) { this.db = db; }
  tx(mode, fn) {
    return new Promise((ok, no) => {
      const t = this.db.transaction('handles', mode), r = fn(t.objectStore('handles'));
      t.oncomplete = () => ok(r && r.result); t.onerror = () => no(t.error); t.onabort = () => no(t.error || new Error('IndexedDB transaction aborted'));
    });
  }
  async list() {
    const [ks, vs] = await Promise.all([this.tx('readonly', s => s.getAllKeys()), this.tx('readonly', s => s.getAll())]);
    return ks.map((key, i) => ({ ...vs[i], key })).filter(e => e.kind === 'copy').sort((a, b) => b.at - a.at);
  }
  async put(e) {
    if (!e.key) e.key = 'copy:' + Date.now() + ':' + Math.random().toString(36).slice(2, 8);
    const { key, ...v } = e;
    await this.tx('readwrite', s => s.put({ ...v, kind: 'copy', name: e.handle.name }, key));
  }
  async drop(key) { await this.tx('readwrite', s => s.delete(key)); }
}

export class Cull {
  // folders: MemFolders | IdbFolders; log: ratings.js RowLog of the copy log; pick(): a granted directory handle, null
  // when cancelled (null pick: this browser cannot choose folders); refuse(handle): why it cannot take copies, or ''
  constructor({ folders, log, pick = null, refuse = async () => '' }) { Object.assign(this, { folders, log, pick, refuse }); }
  get local() { return !!this.pick; }
  async entries() { return (await this.folders.list()).slice(0, RECENT); }
  async last() { return (await this.entries()).find(e => e.used) || null; }
  async find(path) { return (await this.entries()).find(e => e.path === path) || null; }
  // add a folder (or move it to the front when it is listed): the entry
  async add(handle) {
    const all = await this.entries();
    for (const e of all) if (await e.handle.isSameEntry(handle).catch(() => false)) { e.at = Date.now(); await this.folders.put(e); return e; }
    let path = handle.name, k = 2;
    while (all.some(e => e.path === path)) path = handle.name + ' (' + k++ + ')';
    const e = { path, handle, at: Date.now(), used: '' };
    await this.folders.put(e);
    for (const x of all.slice(RECENT - 1)) await this.folders.drop(x.key); // at most RECENT
    return e;
  }
  // Cull.folders: the dialog's list
  async list() {
    const out = [];
    for (const e of await this.entries()) {
      const f = { path: e.path, name: e.handle.name, parent: '', exists: true, n: 0, free: null, used: e.used || '', blocked: '' };
      try { for await (const h of e.handle.values()) if (h.kind === 'file') f.n++; } catch (err) {
        if (err && err.name === 'NotAllowedError') f.n = 0; // not allowed yet: asked at the copy
        else f.exists = false; // gone: an unplugged drive, a deleted folder
      }
      out.push(f);
    }
    const l = await this.last();
    return { folders: out, last: l ? l.path : null };
  }
  async forget(path) {
    const e = await this.find(path);
    if (!e) throw new CullError(404, 'that folder is not in the copy list');
    await this.folders.drop(e.key);
    return this.list();
  }
  // POST /api/cull/pick: the folder dialog; -> {path} or {cancelled: true}
  async choose() {
    if (!this.pick) throw new CullError(501, 'this browser cannot choose folders: a frame is downloaded instead');
    const h = await this.pick();
    if (!h) return { cancelled: true };
    const why = await this.refuse(h);
    if (why) throw new CullError(403, why);
    return { path: (await this.add(h)).path };
  }
  async writable(e) {
    const o = { mode: 'readwrite' };
    let p = await e.handle.queryPermission(o).catch(() => 'denied');
    if (p !== 'granted') p = await e.handle.requestPermission(o).catch(() => 'denied');
    if (p !== 'granted') throw new CullError(403, e.path + ': no permission to write there (allow it when the browser asks)');
  }
  // Cull.dest_dir: the entry a copy goes to
  async target({ dest, isNew, near, last }) {
    if (last) {
      const l = await this.last();
      if (!l) throw new CullError(412, 'no folder has been copied into yet');
      return l;
    }
    if (!dest || typeof dest !== 'string') throw new CullError(400, 'no folder given');
    const e = await this.find(dest);
    if (e) return e;
    if (!isNew) throw new CullError(404, 'that folder is not in the copy list');
    const name = dest.trim(), base = near && (await this.find(near));
    if (!name || BAD.test(name) || name.startsWith('.')) throw new CullError(400, 'bad folder name ' + JSON.stringify(name) + ' (no / \\ : * ? " < > |, no leading dot): type a name to make inside the selected folder, or press B to choose a folder');
    if (!base) throw new CullError(400, 'select a folder to make the new one in, or press B to choose a folder');
    await this.writable(base);
    let h;
    try { h = await base.handle.getDirectoryHandle(name, { create: true }); } catch (err) { throw new CullError(403, base.path + '/' + name + ': ' + ((err && err.message) || err)); }
    return this.add(h);
  }
  async row(src, e, status, name = '', file = null) {
    const base = src.slice(src.lastIndexOf('/') + 1);
    await this.log.add({ time: stamp(), path: src, dest: e.path, status, name: name === base ? '' : name, size: file ? String(file.size) : '', mtime: file ? (file.lastModified / 1000).toFixed(6) : '' });
  }
  // Cull.copy: src: the page path of the file (the copy log's path), file: its File
  async copy(src, file, { dest, isNew = false, near = null, last = false, rename = false }) {
    const e = await this.target({ dest, isNew, near, last }), d = e.handle, base = src.slice(src.lastIndexOf('/') + 1);
    await this.writable(e);
    let name = base, status = null;
    const there = await fileIn(d, name);
    if (there && there.size === file.size) status = 'already';
    else if (there) {
      const [stem, ext] = split(base);
      let alt = null, st = null;
      for (let n = 1; n < 10000 && !alt; n++) {
        const nm = stem + ' (' + n + ')' + ext, t = await fileIn(d, nm);
        if (!t) alt = nm;
        else if (t.size === file.size) [alt, st] = [nm, 'already'];
      }
      if (!alt) throw new CullError(409, 'no free name for ' + base + ' in ' + e.path);
      if (!rename && st !== 'already') {
        await this.row(src, e, 'error: a different file of that name exists');
        throw new CullError(409, 'a different file named ' + base + ' is already in ' + e.path, alt);
      }
      [name, status] = [alt, st];
    }
    if (!status) {
      const w = await (await d.getFileHandle(name, { create: true })).createWritable();
      try { await file.stream().pipeTo(w); } catch (err) {
        await d.removeEntry(name).catch(() => {});
        await this.row(src, e, 'error: ' + ((err && err.message) || err));
        throw new CullError(500, 'the copy failed: ' + ((err && err.message) || err));
      }
      status = 'copied';
    }
    await this.row(src, e, status, name, file);
    e.used = stamp(); e.at = Date.now();
    await this.folders.put(e);
    return { status, file: name, dest: d.name, dest_path: e.path, size: file.size };
  }
  // Cull.culls: {file name: [copy folder names]} of a folder's files: copies logged for a file of the same size and date
  async culls(base, files) {
    const by = new Map();
    for (const r of await this.log.rows()) if (r.status === 'copied' || r.status === 'already') { if (!by.has(r.path)) by.set(r.path, []); by.get(r.path).push(r); }
    const out = {};
    for (const [n, f] of files) {
      const rs = (by.get(base + '/' + n) || []).filter(r => sameFile(r, f));
      if (rs.length) out[n] = [...new Set(rs.map(r => r.dest.slice(r.dest.lastIndexOf('/') + 1)))].sort();
    }
    return out;
  }
}

// never into a photo folder (copypicks.js): refuse(handle) for a Cull, from the open sources with a directory handle
export const photoRefuse = sources => async h => {
  for (const s of sources.list()) if (s.handle && ((await s.handle.resolve(h).catch(() => null)) || (await h.resolve(s.handle).catch(() => null)))) return 'That folder is, holds or sits inside a photo folder. Choose another folder for the copies.';
  return '';
};
// the dialog's texts that name what a browser cannot do (the page is the native one): a new folder is a name made
// inside the selected folder, any other place comes from Browse
const TEXT = [
  ['new folder: a full path, or a name to put next to the selected folder (Tab)', 'new folder: a name to make inside the selected folder (Tab); B: any folder'],
  ['new folder: a full path (Tab)', 'press B to choose a folder'],
  ['type a full path below or press B to browse.', 'press B to choose a folder.'],
];
export function setupCopyText() {
  const fix = () => {
    const inp = document.getElementById('cull-new');
    for (const [a, b] of TEXT) if (inp && inp.placeholder === a) inp.placeholder = b;
    const l = document.getElementById('cull-list'), n = l && l.querySelector('.note');
    if (n) for (const [a, b] of TEXT) if (n.textContent.includes(a)) n.textContent = n.textContent.replace(a, b);
  };
  const c = document.getElementById('cull');
  if (c) new MutationObserver(fix).observe(c, { subtree: true, childList: true, attributes: true, attributeFilter: ['placeholder'] });
}
// browsers without folder access (Firefox, Safari): C and the Copy buttons download the frame's file instead of
// opening the dialog (owner, 2026-12-19: a download elsewhere); Copy picks (Shift+P) offers its own downloads
export function setupCopyDownload({ backend }) {
  const typing = () => { const a = document.activeElement; return a && (a.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName)); };
  const go = async () => {
    const fr = typeof curFrame === 'function' ? curFrame() : null, d = typeof S === 'object' && S ? S.dir : null; // the page's globals
    if (!fr || !fr.file || !d) return;
    try {
      const { f } = await backend.fileOf(d + '/' + fr.file), u = URL.createObjectURL(f), a = document.createElement('a');
      a.href = u; a.download = fr.file; document.body.append(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(u), 60000);
      window.toast && window.toast('Downloaded ' + fr.file + ' (this browser cannot copy into a folder)');
    } catch (e) { window.toast && window.toast('Not downloaded: ' + ((e && e.message) || e), true); }
  };
  window.addEventListener('keydown', e => {
    if ((e.key !== 'c' && e.key !== 'C') || e.ctrlKey || e.metaKey || e.altKey || e.shiftKey || typing()) return;
    e.preventDefault(); e.stopImmediatePropagation();
    if (!e.repeat) go();
  }, true);
  document.addEventListener('click', e => {
    const b = e.target.closest && e.target.closest('#t-copy, [title^="Copy to folder"]');
    if (!b) return;
    e.preventDefault(); e.stopImmediatePropagation();
    go();
  }, true);
}
