// SPDX-License-Identifier: GPL-3.0-or-later
// web/tests/serve.mjs - a static file server for the browser build and its checks (never part of the site).
//   node web/tests/serve.mjs PORT PREFIX DIR [PREFIX2 DIR2 ...]
// serves DIR under the URL prefix PREFIX (for example /magpie/ as GitHub Pages does for a project site), on
// 127.0.0.1 only. Cache-Control: no-store, so a rebuilt file is always fetched again.
import { createServer } from 'node:http';
import { readFile, stat } from 'node:fs/promises';
import { extname, join, normalize } from 'node:path';

const [port, ...pairs] = process.argv.slice(2);
const mounts = [];
for (let i = 0; i < pairs.length; i += 2) mounts.push([pairs[i], pairs[i + 1]]);
mounts.sort((a, b) => b[0].length - a[0].length);
const TYPES = { '.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.mjs': 'text/javascript', '.wasm': 'application/wasm',
  '.json': 'application/json', '.png': 'image/png', '.css': 'text/css', '.md': 'text/plain; charset=utf-8', '.txt': 'text/plain; charset=utf-8', '.svg': 'image/svg+xml' };
createServer(async (req, res) => {
  const url = decodeURIComponent(new URL(req.url, 'http://x').pathname);
  for (const [pre, dir] of mounts) {
    if (!url.startsWith(pre)) continue;
    let rel = normalize(url.slice(pre.length)).replace(/^([.][.][/\\])+/, '');
    if (rel === '.' || rel === '' || rel.endsWith('/')) rel = (rel === '.' ? '' : rel) + 'index.html';
    const p = join(dir, rel);
    try {
      if (!(await stat(p)).isFile()) break;
      res.writeHead(200, { 'Content-Type': TYPES[extname(p)] || 'application/octet-stream', 'Cache-Control': 'no-store' });
      return res.end(await readFile(p));
    } catch {
      break;
    }
  }
  res.writeHead(404, { 'Content-Type': 'text/plain' });
  res.end('not found');
}).listen(Number(port), '127.0.0.1', () => console.log('serving on http://127.0.0.1:' + port));
