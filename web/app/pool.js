// SPDX-License-Identifier: GPL-3.0-or-later
// web/app/pool.js - the engine workers (web/engine/worker.js), one per core up to a cap: image jobs (thumb, prvw,
// full, render) go before the metadata reads of a folder, so the Library shows pictures while a big folder is read.
// Settings > Performance, Analysis workers sets the count (resize; owner, 2026-12-19: one slider over the pool, 1 to the
// CPU count): new workers start at once, surplus ones end when idle, so a job in flight finishes. While the tab is hidden
// one worker runs (background): a hidden tab that keeps every core busy is what Chrome's "this tab is slowing down your
// browser" alert reports; the count comes back when the tab is shown.
export const CPUS = Math.max(1, navigator.hardwareConcurrency || 4);
export const DEFAULT_SIZE = Math.max(1, Math.min(8, CPUS - 1));

export class Pool {
  constructor(url, size = DEFAULT_SIZE) {
    this.url = url;
    this.size = 0;
    this.all = new Set();
    this.idle = [];
    this.hi = [];
    this.lo = [];
    this.seq = 0;
    this.heap = 0; // the largest WebAssembly memory a worker reported, bytes
    this.max = CPUS;
    this.dflt = DEFAULT_SIZE;
    this.bg = false;
    this.resize(size);
  }
  spawn() {
    const w = new Worker(this.url, { type: 'module' });
    const free = () => {
      w.job = null;
      if (w.retire) { this.all.delete(w); w.terminate(); } else this.idle.push(w);
      this.pump();
    };
    w.onmessage = e => { const j = w.job; if (e.data && e.data.heap > this.heap) this.heap = e.data.heap; free(); j.done(e.data); };
    w.onerror = e => { const j = w.job; free(); if (j) j.done({ ok: false, error: e.message || 'worker error' }); };
    this.all.add(w);
    this.idle.push(w);
  }
  resize(n) {
    this.size = Math.max(1, Math.min(CPUS, Math.round(n)));
    this.apply();
    return this.size;
  }
  background(on) {
    this.bg = !!on;
    this.apply();
  }
  apply() {
    const n = this.bg ? 1 : this.size;
    // a busy worker told to end is kept instead of starting a new one
    for (const w of this.all) if (w.retire && [...this.all].filter(x => !x.retire).length < n) w.retire = false;
    const live = [...this.all].filter(w => !w.retire);
    for (let i = live.length; i < n; i++) this.spawn();
    for (const w of live.slice(n)) {
      w.retire = true;
      const k = this.idle.indexOf(w);
      if (k >= 0) { this.idle.splice(k, 1); this.all.delete(w); w.terminate(); }
    }
    this.pump();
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
