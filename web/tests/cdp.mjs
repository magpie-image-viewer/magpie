// SPDX-License-Identifier: GPL-3.0-or-later
// web/tests/cdp.mjs - a minimal Chrome DevTools Protocol client for the browser checks (headless Chrome, its own
// profile, stopped by PID). Node 22+ (global WebSocket).
import { spawn } from 'node:child_process';
import { mkdtempSync, rmSync } from 'node:fs';
import { join } from 'node:path';

export async function launch({ port = 9283, chrome = process.env.CHROME || 'google-chrome-stable', tmp, size = '1600,900' } = {}) {
  const prof = mkdtempSync(join(tmp, 'chrome-'));
  const proc = spawn(chrome, ['--headless=new', '--remote-debugging-port=' + port, '--user-data-dir=' + prof, '--no-first-run',
    '--no-default-browser-check', '--window-size=' + size, 'about:blank'], { stdio: 'ignore' });
  let ver;
  for (let i = 0; i < 100 && !ver; i++) {
    await new Promise(r => setTimeout(r, 100));
    try { ver = await (await fetch(`http://127.0.0.1:${port}/json/version`)).json(); } catch {}
  }
  if (!ver) throw new Error('Chrome did not start');
  const targets = await (await fetch(`http://127.0.0.1:${port}/json/list`)).json();
  const page = targets.find(t => t.type === 'page');
  const ws = new WebSocket(page.webSocketDebuggerUrl);
  await new Promise((ok, no) => ((ws.onopen = ok), (ws.onerror = no)));
  let id = 0;
  const wait = new Map(), listeners = [];
  ws.onmessage = ev => {
    const m = JSON.parse(ev.data);
    if (m.id && wait.has(m.id)) {
      const [ok, no] = wait.get(m.id);
      wait.delete(m.id);
      m.error ? no(new Error(m.error.message)) : ok(m.result);
    } else if (m.method) for (const l of listeners) l(m);
  };
  const send = (method, params = {}) => new Promise((ok, no) => { const i = ++id; wait.set(i, [ok, no]); ws.send(JSON.stringify({ id: i, method, params })); });
  const evaluate = async (expr, timeout = 600000) => {
    const r = await send('Runtime.evaluate', { expression: expr, awaitPromise: true, returnByValue: true, timeout });
    if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text);
    return r.result.value;
  };
  const close = () => {
    try { ws.close(); } catch {}
    proc.kill('SIGINT');
    setTimeout(() => { try { proc.kill('SIGTERM'); } catch {} }, 2000).unref();
    setTimeout(() => rmSync(prof, { recursive: true, force: true }), 2500).unref();
  };
  return { send, evaluate, on: f => listeners.push(f), close, pid: proc.pid };
}
