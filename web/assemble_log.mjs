// SPDX-License-Identifier: GPL-3.0-or-later
// web/assemble_log.mjs - the Session log page of the browser version: viewer/log.html unchanged but for
// web/app/logboot.js before its own script (it answers the page's two /api requests from this browser's log)
//   node web/assemble_log.mjs viewer/log.html OUT/log.html
import { readFileSync, writeFileSync } from 'node:fs';

const [src, out] = process.argv.slice(2);
let html = readFileSync(src, 'utf8');
const at = html.indexOf('<script>');
if (at < 0) throw new Error('the script of ' + src + ' not found');
html = html.slice(0, at) + '<script src="web/app/logboot.js"></script>\n  ' + html.slice(at);
writeFileSync(out, html);
console.log('log page: ' + out);
