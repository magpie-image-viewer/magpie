// SPDX-License-Identifier: GPL-3.0-or-later
// web/tests/nodedir.mjs - a folder on disk as a FileSystemDirectoryHandle stand-in for the Node checks (rate_check.mjs,
// cull_check.mjs): files, subfolders, entries, permissions (always granted), and writables that take write / seek /
// close (as FileSystemWritableFileStream) or a pipeTo (a WritableStream)
import { readFileSync, writeFileSync, mkdirSync, existsSync, statSync, readdirSync, rmSync } from 'node:fs';
import { resolve, basename } from 'node:path';

export class NodeDir {
  constructor(p) { this.p = p; this.name = basename(p); this.kind = 'directory'; mkdirSync(p, { recursive: true }); }
  async isSameEntry(o) { return !!o && o.p === this.p; }
  async queryPermission() { return 'granted'; }
  async requestPermission() { return 'granted'; }
  async getDirectoryHandle(name, o = {}) {
    const fp = resolve(this.p, name);
    if (!existsSync(fp)) { if (!o.create) throw Object.assign(new Error('not found'), { name: 'NotFoundError' }); mkdirSync(fp); }
    if (!statSync(fp).isDirectory()) throw Object.assign(new Error('not a folder'), { name: 'TypeMismatchError' });
    return new NodeDir(fp);
  }
  async *values() { for (const e of readdirSync(this.p, { withFileTypes: true })) yield { kind: e.isDirectory() ? 'directory' : 'file', name: e.name }; }
  async removeEntry(name) { rmSync(resolve(this.p, name), { recursive: true, force: true }); }
  async getFileHandle(name, o = {}) {
    const fp = resolve(this.p, name);
    if (!existsSync(fp)) { if (!o.create) throw Object.assign(new Error('not found'), { name: 'NotFoundError' }); writeFileSync(fp, ''); }
    if (statSync(fp).isDirectory()) throw Object.assign(new Error('a folder'), { name: 'TypeMismatchError' });
    return {
      kind: 'file', name,
      getFile: async () => new File([readFileSync(fp)], name, { lastModified: statSync(fp).mtimeMs }),
      createWritable: async (w = {}) => {
        let buf = w.keepExistingData ? Buffer.from(readFileSync(fp)) : Buffer.alloc(0), pos = 0;
        const put = b => { const out = Buffer.alloc(Math.max(buf.length, pos + b.length)); buf.copy(out); b.copy(out, pos); buf = out; pos += b.length; };
        const ws = new WritableStream({ write: c => put(Buffer.from(c)), close: () => writeFileSync(fp, buf) });
        ws.seek = async n => { pos = n; };
        ws.write = async s => put(Buffer.from(s, 'utf8'));
        ws.close = async () => writeFileSync(fp, buf);
        return ws;
      },
    };
  }
}
