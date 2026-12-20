// SPDX-License-Identifier: GPL-3.0-or-later
// web/app/sources.js - the photo folders the user opened, as the page's absolute paths ('/<folder name>/...').
// HandleSource: a File System Access directory handle (Chromium; opened for reading only). FileListSource: the files
// of a folder input or a drop (every browser; gone after a reload). The browser never writes to either.

export class Sources {
  constructor() { this.all = []; }
  list() { return this.all.slice(); }
  add(src) {
    src.base = src.base || src.name; // the folder's own name; name gets ' (2)' when it is taken
    let name = src.name, k = 2;
    while (this.all.some(s => s.name === name)) name = `${src.name} (${k++})`;
    src.name = name;
    src.path = '/' + name;
    this.all.push(src);
    return src;
  }
  // the open source of the same folder as handle (the browser's own check), else null: a folder opened again keeps its
  // place and name instead of a second root named '<name> (2)'
  async same(handle) {
    for (const s of this.all) if (s.kind === 'handle' && (await s.handle.isSameEntry(handle).catch(() => false))) return s;
    return null;
  }
  remove(path) { this.all = this.all.filter(s => s.path !== path); }
  // {source, rel: [names]} of an absolute page path; throws 403 when no source holds it
  resolve(p) {
    for (const s of this.all) if (p === s.path || p.startsWith(s.path + '/')) return { source: s, rel: p.slice(s.path.length).split('/').filter(Boolean) };
    throw Object.assign(new Error('not under a root'), { status: 403 });
  }
}

class Base {
  join(rel) { return [this.path, ...rel].join('/'); }
}

export class HandleSource extends Base {
  constructor(handle) { super(); this.handle = handle; this.name = handle.name; this.kind = 'handle'; }
  async dir(rel) { let h = this.handle; for (const n of rel) h = await h.getDirectoryHandle(n); return h; }
  async entries(rel) {
    const out = [];
    for await (const [name, h] of (await this.dir(rel)).entries()) out.push({ name, kind: h.kind === 'directory' ? 'dir' : 'file' });
    return out;
  }
  async file(rel) { return (await (await this.dir(rel.slice(0, -1))).getFileHandle(rel[rel.length - 1])).getFile(); }
}

// files: [{rel: 'sub/x.CR3' (inside the folder), file: File}]
export class FileListSource extends Base {
  constructor(name, files) {
    super();
    this.name = name; this.kind = 'files';
    this.tree = { dirs: new Map(), files: new Map() };
    for (const { rel, file } of files) {
      const parts = rel.split('/').filter(Boolean);
      let t = this.tree;
      for (const p of parts.slice(0, -1)) { if (!t.dirs.has(p)) t.dirs.set(p, { dirs: new Map(), files: new Map() }); t = t.dirs.get(p); }
      t.files.set(parts[parts.length - 1], file);
    }
  }
  node(rel) { let t = this.tree; for (const n of rel) { t = t.dirs.get(n); if (!t) throw Object.assign(new Error('no such folder'), { status: 404 }); } return t; }
  async entries(rel) { const t = this.node(rel); return [...[...t.dirs.keys()].map(name => ({ name, kind: 'dir' })), ...[...t.files.keys()].map(name => ({ name, kind: 'file' }))]; }
  async file(rel) { const f = this.node(rel.slice(0, -1)).files.get(rel[rel.length - 1]); if (!f) throw Object.assign(new Error('no such file'), { status: 404 }); return f; }
}

// the FileListSource of an <input webkitdirectory> or a dropped folder: name = the top folder of the relative paths
export function fromFileList(files, fallbackName = 'Photos') {
  const list = [...files].map(f => ({ path: f.webkitRelativePath || f.name, file: f }));
  const top = list.length && list.every(x => x.path.includes('/')) ? list[0].path.split('/')[0] : null;
  return new FileListSource(top || fallbackName, list.map(x => ({ rel: top ? x.path.slice(top.length + 1) : x.path, file: x.file })));
}
