// SPDX-License-Identifier: GPL-3.0-or-later
// web/app/boot.js - the first script of the browser version's page (web/build.sh puts it in front of the viewer's own
// script, which it holds back as text/plain): registers the Service Worker, waits until it controls the page,
// starts the backend, then runs the viewer's script, so its first /api request already has an answer.
(async () => {
  const say = m => { const el = document.getElementById('grid'); if (el) el.innerHTML = '<p class="warn">' + m + '</p>'; };
  if (!('serviceWorker' in navigator)) return say('This browser cannot run Magpie: it has no Service Worker support.');
  try {
    await navigator.serviceWorker.register('sw.js', { scope: './' });
    if (!navigator.serviceWorker.controller) {
      // a first visit (the new worker claims the page when it activates) or a hard reload (the active worker is asked to)
      const taken = new Promise(ok => navigator.serviceWorker.addEventListener('controllerchange', ok, { once: true }));
      (await navigator.serviceWorker.ready).active.postMessage('magpie-claim');
      await Promise.race([taken, new Promise((_, no) => setTimeout(() => no(new Error('the Service Worker did not take the page; reload it')), 10000))]);
    }
    const { start } = await import('./main.js'); // import() resolves against this script, register() against the page
    await start();
  } catch (e) {
    return say('Magpie could not start: ' + ((e && e.message) || e));
  }
  const held = document.getElementById('magpie-main'), s = document.createElement('script');
  s.textContent = held.textContent;
  held.replaceWith(s);
  (await import('./unported.js')).greyUnported();
  // Open folder: the browser's folder dialog, opened inside the click (main.js openFolder)
  window.addEventListener('click', e => {
    if (!(e.target.closest && e.target.closest('#t-open, #t-first'))) return;
    e.preventDefault(); e.stopImmediatePropagation();
    window.magpieWeb.openFolder(e.shiftKey);
  }, true);
  const ob = document.getElementById('t-open');
  if (ob && window.showDirectoryPicker)
    ob.title = ob.title.replace(/\.?\s*$/, '.') + ' Shift+click: upload the folder instead (for a folder Chrome will not open, such as one on a removable drive under /run; an uploaded folder is not kept after a reload).';
})();
