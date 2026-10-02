// SPDX-License-Identifier: GPL-3.0-or-later
// Formatter for the viewer pages (viewer/index.html, viewer/anchor.html).
//
// It reproduces what the VS Code HTML formatter writes: js-beautify (markup and <style>, options in .jsbeautifyrc)
// and the TypeScript formatter (the inline <script>, options in tsformat.json, the settings VS Code uses for
// JavaScript with two-space indentation). The script keeps its line breaks: the TypeScript formatter changes
// whitespace only, so long lines stay long and the token stream of the script never changes. Lines that belong to a
// multi-line string or template literal are left exactly as they are.
//
// Usage (from the repository root, after `npm ci --prefix tools/htmlfmt`):
//   node tools/htmlfmt/format.mjs --check <files>   list the files that would change, exit 1 if there are any
//   node tools/htmlfmt/format.mjs --write <files>   rewrite them in place
//   node tools/htmlfmt/format.mjs --check-stdin     the same check for a page read from standard input (the hook)
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import beautify from 'js-beautify';
import ts from 'typescript';

const HERE = path.dirname(fileURLToPath(import.meta.url));
const BEAUTIFY = JSON.parse(fs.readFileSync(path.join(HERE, '.jsbeautifyrc'), 'utf8'));
const TSOPT = JSON.parse(fs.readFileSync(path.join(HERE, 'tsformat.json'), 'utf8'));
const SCRIPT_RE = /^([ \t]*)<script(?![^>]*\bsrc\s*=)[^>]*>([\s\S]*?)<\/script>/gm;

/** the set of line numbers (0-based) that start inside a multi-line string or template literal of `text` */
function protectedLines(text) {
  const sf = ts.createSourceFile('a.js', text, ts.ScriptTarget.Latest, true, ts.ScriptKind.JS);
  const lines = new Set();
  const K = ts.SyntaxKind;
  const visit = (node) => {
    if (node.kind === K.NoSubstitutionTemplateLiteral || node.kind === K.TemplateHead || node.kind === K.TemplateMiddle ||
      node.kind === K.TemplateTail || node.kind === K.StringLiteral) {
      const a = sf.getLineAndCharacterOfPosition(node.getStart(sf)).line;
      const b = sf.getLineAndCharacterOfPosition(node.end).line;
      for (let l = a + 1; l <= b; l++) lines.add(l);
    }
    ts.forEachChild(node, visit);
  };
  visit(sf);
  return lines;
}

/** `text` formatted by the TypeScript language service with the options of tsformat.json */
function tsFormat(text) {
  const opt = { ...TSOPT, indentStyle: ts.IndentStyle.Smart, semicolons: ts.SemicolonPreference.Ignore };
  const host = {
    getCompilationSettings: () => ({ allowJs: true }),
    getScriptFileNames: () => ['a.js'],
    getScriptVersion: () => '1',
    getScriptSnapshot: (n) => (n === 'a.js' ? ts.ScriptSnapshot.fromString(text) : undefined),
    getCurrentDirectory: () => '/',
    getDefaultLibFileName: (o) => ts.getDefaultLibFilePath(o),
    fileExists: (n) => n === 'a.js',
    readFile: (n) => (n === 'a.js' ? text : undefined),
  };
  const edits = ts.createLanguageService(host).getFormattingEditsForDocument('a.js', opt)
    .sort((x, y) => y.span.start - x.span.start);
  let out = text;
  for (const e of edits) out = out.slice(0, e.span.start) + e.newText + out.slice(e.span.start + e.span.length);
  return out;
}

/** the body of one <script>: indent `base` removed, formatted, indent put back (literal lines untouched) */
function formatScript(body, base) {
  const rows = body.split('\n');
  const keep = protectedLines(body);
  const dedented = rows.map((r, i) => (!keep.has(i) && r.startsWith(base) ? r.slice(base.length) : r));
  const formatted = tsFormat(dedented.join('\n')).split('\n');
  const keep2 = protectedLines(formatted.join('\n'));
  return formatted.map((r, i) => (r === '' || keep2.has(i) ? r : base + r)).join('\n');
}

/** the whole page `src` (LF line ends) formatted */
export function formatHtml(src) {
  const html = beautify.html(src, BEAUTIFY);
  return html.replace(SCRIPT_RE, (all, ind, content) => {
    const m = /^([ \t]*\n)([\s\S]*?)(\n[ \t]*)$/.exec(content);
    if (!m) return all;
    return `${ind}<script>${m[1]}${formatScript(m[2], ind + '  ')}${m[3]}</script>`;
  });
}

function main(argv) {
  const mode = argv[0];
  if (mode === '--check-stdin') {
    const src = fs.readFileSync(0, 'utf8').replace(/\r\n/g, '\n');
    return formatHtml(src) === src ? 0 : 1;
  }
  const files = argv.slice(1);
  if (!['--check', '--write'].includes(mode) || !files.length) {
    console.error('usage: node tools/htmlfmt/format.mjs --check|--write <files>  or  --check-stdin');
    return 2;
  }
  let changed = 0;
  for (const f of files) {
    const raw = fs.readFileSync(f, 'utf8');
    const crlf = raw.includes('\r\n');
    const src = raw.replace(/\r\n/g, '\n');
    const out = formatHtml(src);
    if (out === src) continue;
    changed++;
    if (mode === '--write') fs.writeFileSync(f, crlf ? out.replace(/\n/g, '\r\n') : out);
    else console.log(f);
  }
  return mode === '--check' && changed ? 1 : 0;
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) process.exitCode = main(process.argv.slice(2));
