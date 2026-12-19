// SPDX-License-Identifier: GPL-3.0-or-later
// web/assemble.mjs - the page of the browser version from viewer/index.html, unchanged except at four points (the
// fourth: the Session log page's link is made relative):
// __IMAGE_V__ gets the image version (as af_viewer.py serves it), the icon links become relative (the site lives in a
// subfolder, and they load before the Service Worker maps root paths), and the viewer's main script is held back as
// text/plain behind web/app/boot.js, which runs it once the Service Worker and the backend are up.
//   node web/assemble.mjs viewer/index.html af_viewer.py OUT/index.html
import { readFileSync, writeFileSync } from 'node:fs';

const [src, server, out] = process.argv.slice(2);
let html = readFileSync(src, 'utf8');
const iv = /^IMAGE_V = '([^']+)'/m.exec(readFileSync(server, 'utf8'));
if (!iv) throw new Error('IMAGE_V not found in ' + server);
html = html.replaceAll('__IMAGE_V__', iv[1]).replaceAll('href="/icons/', 'href="icons/');
// the Session log page opens beside the page (a project site lives in a subfolder; the root would leave its scope)
if (!html.includes("window.open('/log.html'")) throw new Error("the Session log link window.open('/log.html' not found");
html = html.replaceAll("window.open('/log.html'", "window.open('log.html'");
const end = html.lastIndexOf('</body>'), open = html.lastIndexOf('<script>', end);
if (end < 0 || open < 0 || html.indexOf('</script>', open) > end) throw new Error('main script not found');
html = html.slice(0, open) + '<script src="web/app/boot.js"></script>\n  <script type="text/plain" id="magpie-main">' + html.slice(open + '<script>'.length);
writeFileSync(out, html);
console.log('page: ' + out + ' (IMAGE_V ' + iv[1] + ')');
