// SPDX-License-Identifier: GPL-3.0-or-later
// web/app/logboot.js - the Session log page (viewer/log.html, copied to the site by web/assemble_log.mjs) in the browser
// version. The page asks /api/sessionlogs and /api/sessionlog as it asks af_viewer.py; the Service Worker hands a
// request to the page that made it, and this tab has no backend, so this script answers those two from the log this
// browser keeps (sessionlog.js, IndexedDB). It also adds Export: the chosen session as a JSON-lines file (owner,
// 2026-12-19: "kept in browser storage with an export button"). A classic script, before the page's own, so the
// handler is set before the page's first request is answered (messages wait until it is).
(() => {
  const base = new URL('.', document.currentScript.src);
  let ready = null;
  const load = () => ready || (ready = Promise.all([import(new URL('sessionlog.js', base).href), import(new URL('store.js', base).href)])
    .then(async ([sl, st]) => ({ sl, db: await st.openDb() })));
  const reply = (port, status, body) => port.postMessage({ status, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  if (navigator.serviceWorker) navigator.serviceWorker.onmessage = async ev => {
    if (!ev.data || ev.data.type !== 'magpie-api') return;
    const port = ev.ports[0], u = new URL(ev.data.url, location.origin), q = Object.fromEntries(u.searchParams);
    try {
      const { sl, db } = await load();
      const fs = sl.files(), cur = fs.length ? fs[0].name : ''; // the newest session: the viewer's own while it runs
      if (u.pathname === '/api/sessionlogs') return reply(port, 200, { files: sl.files(cur), current: cur, trace: false });
      if (u.pathname === '/api/sessionlog' && ev.data.method !== 'POST') {
        const r = await sl.read(db, q.file || cur, q.since, q.limit == null ? undefined : q.limit);
        return r ? reply(port, 200, r) : reply(port, 404, { error: 'no such session file' });
      }
      reply(port, 404, { error: u.pathname + ' is not available on the log page' });
    } catch (e) {
      reply(port, 500, { error: String((e && e.message) || e) });
    }
  };
  addEventListener('DOMContentLoaded', () => {
    const sel = document.getElementById('file');
    if (!sel) return;
    const b = document.createElement('button');
    b.id = 'web-export';
    b.textContent = 'Export';
    b.title = 'Export: save the chosen session as a JSON-lines file (the log is kept in this browser only)';
    b.onclick = async () => {
      const name = sel.value;
      if (!name) return;
      b.disabled = true;
      try {
        const { sl, db } = await load();
        const url = URL.createObjectURL(new Blob([await sl.exportText(db, name)], { type: 'application/x-ndjson' }));
        const a = document.createElement('a');
        a.href = url;
        a.download = name;
        document.body.append(a);
        a.click();
        a.remove();
        setTimeout(() => URL.revokeObjectURL(url), 30000);
      } finally {
        b.disabled = false;
      }
    };
    sel.closest('label').after(b);
  });
})();
