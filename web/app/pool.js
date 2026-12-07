// SPDX-License-Identifier: GPL-3.0-or-later
// web/app/pool.js - the engine workers (web/engine/worker.js), one per core up to a cap: image jobs (thumb, prvw,
// full, render) go before the metadata reads of a folder, so the Library shows pictures while a big folder is read.
export class Pool {
  constructor(url, size = Math.max(1, Math.min(8, (navigator.hardwareConcurrency || 4) - 1))) {
    this.size = size;
    this.idle = [];
    this.hi = [];
    this.lo = [];
    this.seq = 0;
    for (let i = 0; i < size; i++) {
      const w = new Worker(url, { type: 'module' });
      w.onmessage = e => { const j = w.job; w.job = null; this.idle.push(w); j.done(e.data); this.pump(); };
      w.onerror = e => { const j = w.job; w.job = null; this.idle.push(w); if (j) j.done({ ok: false, error: e.message || 'worker error' }); this.pump(); };
      this.idle.push(w);
    }
  }
  run(op, file, opts = {}) {
    return new Promise((ok, no) => {
      const job = { msg: { id: ++this.seq, op, file, ...opts }, done: d => (d.ok ? ok(d) : no(new Error(d.error))) };
      (op === 'meta' ? this.lo : this.hi).push(job);
      this.pump();
    });
  }
  pump() {
    while (this.idle.length && (this.hi.length || this.lo.length)) {
      const w = this.idle.pop(), job = this.hi.shift() || this.lo.shift();
      w.job = job;
      w.postMessage(job.msg);
    }
  }
}
