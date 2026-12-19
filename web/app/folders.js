// SPDX-License-Identifier: GPL-3.0-or-later
// web/app/folders.js - opening photo folders in the browser version (owner picks, notes/2026-12-07-browser-port-spike.md
// section 12): two ways in, "Open folder via Upload" (a folder input: every browser, any folder, not kept after a
// reload) and "Open folder" (File System Access, Chromium: remembered, refused under /run and for the home, Desktop,
// Documents and Downloads folders themselves). The default is Upload on Linux (removable drives mount under /run) and
// in browsers without folder access; Open folder elsewhere. The page's Open folder button becomes a split button with
// the other way in its menu and on Shift+click; a welcome card with a drop zone shows while no folder is open.
const UP = 'Open folder via Upload\u{2026}', FS = 'Open folder\u{2026}';
const canFs = () => typeof window.showDirectoryPicker === 'function';
const linux = () => /linux/i.test((navigator.userAgentData && navigator.userAgentData.platform) || navigator.platform || '') && !/android/i.test(navigator.userAgent);
export const defaultWay = () => (!canFs() || linux() ? 'upload' : 'fs');
const other = w => (w === 'upload' ? 'fs' : 'upload');
const label = w => (w === 'upload' ? UP : FS);
const TIP = {
  upload: 'Open this folder as a local upload in an isolated environment. Files are not sent anywhere. Not kept after a reload: open it again and its picks come back.',
  fs: 'Open the folder and remember it for the next visit. Chrome refuses some folders (anything under /run, where Linux mounts drives, and the home, Desktop, Documents and Downloads folders themselves): use Open folder via Upload for those.',
};
const HELP = '<p><b>Open folder via Upload</b> hands the folder to this browser tab the way an upload form does, but nothing is sent: Magpie reads the files here, on this computer.</p>' +
  '<p>Use it for folders Chrome will not open directly (USB drives and cards on Linux, under /run) and in browsers without folder access. The browser asks you to confirm, and forgets the folder after a reload; your picks come back when you open it again.</p>';

const css = `
#t-open-more{padding-left:6px;padding-right:6px;margin-left:-1px;border-top-left-radius:0;border-bottom-left-radius:0}
#t-open.web-split{border-top-right-radius:0;border-bottom-right-radius:0}
.web-menu{position:fixed;z-index:60;background:var(--panel,#2b2c30);border:1px solid var(--edge,#3c3d42);border-radius:6px;padding:4px;box-shadow:0 6px 24px rgba(0,0,0,.45)}
.web-menu button{display:block;width:100%;text-align:left;white-space:nowrap}
#web-welcome{position:absolute;inset:0;display:grid;place-items:start center;padding-top:8vh;z-index:5;pointer-events:none}
#web-welcome[hidden]{display:none}
#web-welcome .card{pointer-events:auto;width:min(520px,90%);background:var(--panel,#2b2c30);border:1px solid var(--edge,#3c3d42);border-radius:8px;padding:18px 20px}
#web-welcome h2{margin:0 0 10px;font-size:16px}
#web-welcome .line{opacity:.8;margin:0 0 10px}
#web-welcome .q{width:18px;height:18px;border-radius:50%;padding:0;font-weight:600;font-size:11px;margin-left:4px;vertical-align:1px}
#web-welcome .help{border:1px solid var(--edge,#3c3d42);border-radius:6px;padding:8px 10px;margin:0 0 10px;font-size:12px}
#web-welcome .help p{margin:0 0 6px}#web-welcome .help p:last-child{margin:0}
#web-welcome .drop{border:2px dashed var(--edge,#3c3d42);border-radius:8px;padding:16px;text-align:center;opacity:.8;margin-top:12px}
body.web-dragging #web-welcome .drop,body.web-dragging #web-dropall{border-color:var(--sel,#2f6fd6);opacity:1}
#web-dropall{position:fixed;inset:8px;border:3px dashed transparent;border-radius:12px;pointer-events:none;z-index:70}
`;

// the files of a dropped folder (webkitGetAsEntry: every browser), as {rel, file} under the folder's name
// the drop's entries: taken at once, inside the drop event (the items are gone after its first await)
const entriesOf = items => [...items].map(i => i.webkitGetAsEntry && i.webkitGetAsEntry()).filter(Boolean);
export const dropped = items => walkDropped(entriesOf(items));
async function walkDropped(roots) {
  const out = [];
  const readAll = r => new Promise((ok, no) => { const all = []; const next = () => r.readEntries(b => (b.length ? (all.push(...b), next()) : ok(all)), no); next(); });
  const walk = async (e, rel) => {
    if (e.isFile) out.push({ rel, file: await new Promise((ok, no) => e.file(ok, no)) });
    else if (e.isDirectory) for (const c of await readAll(e.createReader())) await walk(c, rel ? rel + '/' + c.name : c.name);
  };
  const dir = roots.find(e => e.isDirectory);
  if (!dir) return null;
  await walk(dir, '');
  return { name: dir.name, files: out };
}

export function setupFolders({ open, addList, addDirHandle }) {
  const st = document.createElement('style');
  st.textContent = css;
  document.head.append(st);
  const way = defaultWay();
  // the split button: the default way, the other in the menu and on Shift+click
  const ob = document.getElementById('t-open');
  if (ob) {
    ob.textContent = label(way);
    ob.title = TIP[way] + (canFs() ? ' Shift+click: ' + label(other(way)).replace('\u{2026}', '') + '. No hotkey' : ' No hotkey');
    if (canFs()) {
      ob.classList.add('web-split');
      const more = document.createElement('button');
      more.id = 't-open-more';
      more.textContent = '\u{25be}';
      more.title = 'The other way to open a folder: ' + label(other(way)).replace('\u{2026}', '') + '. No hotkey';
      ob.after(more);
      more.addEventListener('click', e => {
        e.stopPropagation();
        document.querySelector('.web-menu')?.remove();
        const m = document.createElement('div');
        m.className = 'web-menu';
        const r = more.getBoundingClientRect();
        m.style.left = r.left + 'px'; m.style.top = r.bottom + 4 + 'px';
        const b = document.createElement('button');
        b.textContent = label(other(way));
        b.title = TIP[other(way)];
        b.onclick = () => { m.remove(); open(other(way)); };
        m.append(b);
        document.body.append(m);
        setTimeout(() => document.addEventListener('click', () => m.remove(), { once: true }));
      });
    }
  }
  // the page's own Open folder buttons (#t-open, the tree's #t-first): the dialog opens inside the click
  window.addEventListener('click', e => {
    if (!(e.target.closest && e.target.closest('#t-open, #t-first'))) return;
    e.preventDefault(); e.stopImmediatePropagation();
    open(e.shiftKey && canFs() ? other(way) : way);
  }, true);
  // the tree's own button is drawn again with each tree: it gets the default way's label each time
  const relabel = () => { const b = document.getElementById('t-first'); if (b && b.textContent !== label(way)) { b.textContent = label(way); b.title = ob ? ob.title : TIP[way] + ' No hotkey'; } };
  const tree = document.getElementById('tree');
  if (tree) new MutationObserver(relabel).observe(tree, { childList: true });
  relabel();
  // the welcome card while no folder is open
  const main = document.getElementById('main');
  const card = document.createElement('div');
  card.id = 'web-welcome';
  card.innerHTML = '<div class="card"><h2>Open your photos</h2><p class="line"><span class="txt"></span><button class="q" title="About ' + label('upload').replace('\u{2026}', '') + '">?</button></p><div class="help" hidden>' + HELP + '</div><div class="ways"></div><div class="drop">or drop a folder here</div></div>';
  card.querySelector('.txt').textContent = way === 'upload' ? 'Open this folder as a local upload in an isolated environment. Files are not sent anywhere.' : 'Open the folder with your CR3 files.';
  card.querySelector('.q').onclick = () => { const h = card.querySelector('.help'); h.hidden = !h.hidden; };
  const ways = card.querySelector('.ways');
  const b1 = document.createElement('button');
  b1.textContent = label(way); b1.title = TIP[way]; b1.className = 'web-primary';
  b1.onclick = e => open(e.shiftKey && canFs() ? other(way) : way);
  ways.append(b1);
  if (canFs()) {
    const b2 = document.createElement('button');
    b2.textContent = label(other(way)); b2.title = TIP[other(way)]; b2.style.marginLeft = '6px';
    b2.onclick = () => open(other(way));
    ways.append(b2);
  }
  if (main) { if (getComputedStyle(main).position === 'static') main.style.position = 'relative'; main.append(card); }
  const all = document.createElement('div');
  all.id = 'web-dropall';
  document.body.append(all);
  // a folder dropped anywhere on the page
  let depth = 0;
  window.addEventListener('dragenter', e => { if ([...(e.dataTransfer?.types || [])].includes('Files')) { depth++; document.body.classList.add('web-dragging'); } });
  window.addEventListener('dragleave', () => { if (--depth <= 0) { depth = 0; document.body.classList.remove('web-dragging'); } });
  window.addEventListener('dragover', e => { if ([...(e.dataTransfer?.types || [])].includes('Files')) e.preventDefault(); });
  window.addEventListener('drop', async e => {
    if (![...(e.dataTransfer?.types || [])].includes('Files')) return;
    e.preventDefault();
    depth = 0; document.body.classList.remove('web-dragging');
    try {
      // Chromium: a dropped folder as a directory handle, which is remembered (asked for before the first await:
      // the drop's items are gone after it)
      // Linux: folder access is not the default (Chrome refuses it under /run), so a drop is read as files there
      const items = [...e.dataTransfer.items], roots = entriesOf(items);
      const hp = addDirHandle && defaultWay() === 'fs' ? items.map(i => (i.kind === 'file' && i.getAsFileSystemHandle ? i.getAsFileSystemHandle() : null)) : [];
      for (const p of hp) { const h = p && (await p.catch(() => null)); if (h && h.kind === 'directory') return await addDirHandle(h); }
      const d = await walkDropped(roots);
      if (!d) return window.toast && window.toast('Drop a folder (not single files) to open it', true);
      await addList(d.name, d.files);
    } catch (err) {
      window.toast && window.toast('Could not read the dropped folder: ' + ((err && err.message) || err), true);
    }
  });
  return {
    // the card shows while no folder is open
    sync(n) { card.hidden = n > 0; },
  };
}
