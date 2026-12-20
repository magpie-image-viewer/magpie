# UI text pass, 2026-12-20

Owner: "Prepare all roots is grayed out. You're also showing "No hotkey" and "No personal ratings are assigned".
Please run all text fields in the UI through the /plain-prose skill, compact them, prevent context bleeds."

## What was done

- Every user-visible string of `viewer/index.html` (shared by the desktop app and the browser), `viewer/log.html`,
  `viewer/anchor.html` and `web/app/*.js` was reworded under LPS-100 (the plain-prose skill), in six parts by
  six agents, merged here. British spelling kept (project style).
- "No hotkey" is gone from every tip; tips name a hotkey only when the control has one (RULES.md).
- Context bleed, as read here: words from the development context in user text: library and module names (C++
  sharpness library, crxfast, rawpy, field/*.py), model tags (merged30, J5, level v3), environment variables, "native",
  "browser version", "ported", the owner, agent labels. Kept: feature names, level names, hotkeys, numbers, warnings.
- Guard: a script blanked every string literal and text node before and after and required identical code, file by
  file; `web/tests/ui_text_check.mjs` (run by `web/release.sh`) keeps the banned phrases out from now on.
- Checks: page_check (14 frames) and copy_check pass on the browser build; the desktop viewer starts and loads the
  page with no page error.

## Left open (decisions or follow-ups)

- Parity texts: the Inspector evidence "why" and weight texts (web/app/librows.js, score.js, burstcols.js, blurscale.js)
  are word-for-word copies of the desktop app's replies and are checked key by key against them (librows_check). They
  still carry internal names (es_c50, z2, J5, fa_p, "library"). Changing them means changing field/*.py and af_viewer.py
  with them.
- NO_TARGET_WHY ("Run subject detection (T) to rate it") shows in the browser, where T is greyed.
- Rows about desktop-only features stay in the shared page (Follow: Registered help row, Motion view, Bayer Denoiser,
  lossless full view "server memory", "on the command line"); most are hidden in the browser.
- Camera AF ring geometry warnings: tools/check_afring.js asserts their exact wording; unchanged.
- Docs that quote old wording: docs/viewer/USER-GUIDE.md (e.g. "rating not saved:", "Neural networks").

## Before and after (pairs by changed line; a rewrapped paragraph can show as one pair)

- viewer/anchor.html
  before: Thanks. You can still go back with &larr; and change answers.
  after:  Thanks. Press &larr; to go back and change answers.
- viewer/index.html
  before: of its frames with the hero frame on top (click: select it, double-click or Enter: open it). Grid shows every frame as a thumbnail under its burst header"><svg
  after:  of its frames with the hero frame on top. Click selects a card. Double-click or Enter opens it."><svg
- viewer/index.html
  before: e as a thumbnail under its burst header. Stacks is one card per burst"><svg
  after:  e as a thumbnail under its burst header.">
- viewer/index.html
  before: bject: selects a subject in every burst by itself (the detector runs on a seed frame of each burst, then the subject is followed through the burst; it picks the most confident detected subject). Turning it on asks you to confirm first (recognition can take a long time and may not give the best subject masks); turning it off does not. On: it works in every rating mode (AF box, Subject, Auto) and do
  after:  bject: selects a subject in every burst automatically. The detector picks the most confident subject on one frame of each burst and follows it through the burst. Turning it on asks for confirmation, because recognition can take a long time and may not give the best subject masks. It works in every rating mode (AF box, Subject, Auto) and does not change the mode. When off, only T selects a subject.
- viewer/index.html
  before: utton id="t-scores" aria-pressed="false" title="Show / hide the focus levels (h). Hide them to rate blind."><svg
  after:  utton id="t-scores" aria-pressed="false"
- viewer/index.html
  before: class="tbi" aria-hidden="true
  after:  title="Show or hide the focus levels (h). Hide them to rate blind."><svg class="tbi" aria-hidden="true
- viewer/index.html
  before: title="Compare: this frame on the left, a partner frame on the right with a draggable divider; the zoom and pan are shared (Shift+Q unlinks them). [ and ] choose the partner, Alt+click or middle click on a thumbnail of the filmstrip sets it, Esc leaves"><svg
  after:  title="Compare: this frame on the left and a partner frame on the right, with a draggable divider. Zoom and pan are shared; Shift+Q unlinks them. [ and ] choose the partner. Alt+click or middle-click a filmstrip thumbnail to set it. Esc leaves."><svg
- viewer/index.html
  before: title="Image tools: the column of image toggles at the left of the image (subject, follow, AF box, outline, labels, fit, focus map; motion too when switched on in the settings). Each press goes to the next state: hidden, compact (icons), extended (icons with names and keys)"><svg
  after:  title="Image tools: the toggles at the left of the image (subject, follow, AF box, outline, labels, fit, focus map; motion when on in Settings). Each press cycles hidden, compact (icons) and extended (icons with names and keys)."><svg
- viewer/index.html
  before: ine card at the upper right of the image: level, score; motion blur too when switched on in the settings) and extended (the full panel on the right). Hidden is the image alone. The filmstrip is separate (W)"><svg
  after:  ine card at the upper right of the image with level and score, and motion blur when on in Settings) and extended (the full panel on the right). The filmstrip is separate (W)."><svg
- viewer/index.html
  before: ound tasks and performance (Esc closes). No hotkey." aria-label="Loading bar">
  after:  ound tasks and performance (Esc closes)." aria-label="Loading bar">
- viewer/index.html
  before: <button id="t-open"
  after:  Open
- viewer/index.html
  before: title="Analyse supported RAW folders under every open root and save previews for later browsing. No personal ratings are assigned. No hotkey">Prepare
  after:  title="Analyse every RAW folder under the open folders so that they open at once later.">Prepare
- viewer/index.html
  before: can roots for RAW folders, including newly added files. No hotkey">Refresh
  after:  can roots for RAW folders, including new files.">Refresh
- viewer/index.html
  before: title="Clear the whole recent list: the next start asks for a folder. Folders open now stay open until the viewer stops; no file is touched. Click twice to confirm. No hotkey">Clear…
  after:  title="Clear the whole recent list. The next start asks for a folder. Folders open now stay open until the viewer stops. Click twice to confirm.">Clear…
- viewer/index.html
  before: a rectangle for the visible part. Click (no movement, inside the rectangle too): centre the view there. Drag: pan. Wheel: zoom around the spot. It shows only while the view is zoomed beyond fit
  after:  a rectangle for the visible part. Click to centre the view there. Drag to pan. Wheel to zoom around the spot. It shows only when the view is zoomed beyond fit
- viewer/index.html
  before: subject and follow it through the burst (on while selecting or a subject is selected). Press again to cancel the selection. From the AF box rating mode the mode switches to Auto when the track is done (M cancels that)."
  after:  subject and follow it through the burst. On while selecting or while a subject is selected. Press again to cancel the selection. In AF box mode the rating mode switches to Auto when the subject is tracked (M cancels that)."
- viewer/index.html
  before: data-tip="Clear subject (Shift+T): drop the selected subject of the burst (the burst goes back to the rating mode)"
  after:  data-tip="Clear subject (Shift+T): remove the selected subject of the burst. The burst returns to the rating mode."
- viewer/index.html
  before: ta-tip="Rating mode (M): AF box, Subject, Auto. Press (M) to switch." aria-label="Ratin
  after:  ta-tip="Rating mode (M): AF box, Subject or Auto. Press M to switch." aria-label="Ratin
- viewer/index.html
  before: after Show experimental options is on). No hotkey."
  after:  after Show experimental options is on)."
- viewer/index.html
  before: the mask outline of the selected subject, in both rating modes (gray when the AF box is the rating target, M). Press for the next one."
  after:  the mask outline of the selected subject. It works in both rating modes and is gray when the AF box is the rating target (M). Press for the next one."
- viewer/index.html
  before: data-tip="Focus map (G): the sharpness library's p of every chunk of the whole frame, over the image (red low p, green high p). On a frame without an AF box (manual focus, a stack) pressed, it shows the Stack Map (dN: depth index of the sharpest shot; outline: this shot is the sharpest). Computed on demand, display only; leave it off while rating blind
  after:  data-tip="Focus map (G): p of every chunk of the whole frame, over the image (red low p, green high p). On a frame without an AF box (manual focus, a stack) it shows the Stack Map: dN is the depth index of the sharpest shot and an outline marks where this shot is the sharpest. Leave it off while rating blind
- viewer/index.html
  before: (Shift+G): the zoomed view follows the burst-registered 480 px crop of each frame (Burst Registration), so the subject stays put while ← → step through the burst. Press again to go back to Auto."
  after:  (Shift+G): the zoomed view follows the registered 480 px crop of each frame (Burst Registration), so the subject stays put while ← → step through the burst. Press again to return to Auto."
- viewer/index.html
  before: on the image, each with a stroke along its measured motion direction, as long as the blur in full-size pixels, coloured by level; a legend and a scale bar in px. Hidden with the focus scores."
  after:  on the image, each with a stroke along the measured motion direction. Stroke length is the blur in full-size pixels and colour is the level. A legend and a scale bar in px are shown. Hidden with the focus levels."
- viewer/index.html
  before: data-tip="RAW view: experimental. Cycles the full-size image between the camera JPEG, the RAW rendered from the sensor data (full decode), and the same with the view pass (light chroma and luma denoise and a cored sharpen). The RAW source is used at every zoom; a badge in the image corner names it. Exposure Tone: a fixed curve anchored to the camera's exposure (a dark subject stays dark, a bright 
  after:  data-tip="RAW view (experimental): cycles the full-size image between the camera JPEG, the RAW rendered from the sensor data, and the same with light chroma and luma denoise and a cored sharpen. The RAW source is used at every zoom. A badge in the image corner names it. Exposure Tone is a fixed curve based on the camera's exposure, so a dark subject stays dark and a bright sky does not clip. No le
- viewer/index.html
  before: e (B): choose or create a folder in the desktop's folder dialog">Browse…</button
  after:  e (B): choose or create a folder in the folder dialog">Browse…</button
- viewer/index.html
  before: title="Focus map (G): the sharpness library's p of every chunk of the whole frame, over the image (red low p, green high p; white frame: the sharpest chunk). On a frame without an AF box (manual focus, a stack) pressed, it becomes the Stack Map: dN is the depth index of the shot that is sharpest in that chunk, a white outline marks the chunks where this frame's shot is the sharpest. Computed on de
  after:  title="Focus map (G): p of every chunk of the whole frame, over the image (red low p, green high p; white frame: the sharpest chunk). On a frame without an AF box (manual focus, a stack) it becomes the Stack Map: dN is the depth index of the sharpest shot in that chunk and a white outline marks the chunks where this frame's shot is the sharpest. It shows where the frame is sha
- viewer/index.html
  before: title="Debug package: zip this frame with its readings, target, the CR3 and images, so that the frame can be replayed offline. The zip holds the CR3 with its EXIF (camera and lens serials, maybe GPS and owner): share it deliberately">Debug
  after:  title="Debug package: a zip of this frame with its readings, target, CR3 and images, so that the frame can be replayed offline. The CR3 carries its EXIF (camera and lens serials, possibly GPS and owner), so share the zip with care.">Debug
- viewer/index.html
  before: title="Inspector (V): what the C++ sharpness library analysed in the target (your box or
  after:  title="Inspector (V): what the analysis measured in the target (your box or
- viewer/index.html
  before: on the image, each with a stroke along its measured motion direction, as long as the blur in full-size pixels, coloured by level; a legend and a scale bar in px. Hidden with the focus scores (h)">Motion
  after:  on the image, each with a stroke along the measured motion direction. Stroke length is the blur in full-size pixels and colour is the level. A legend and a scale bar in px are shown. Hidden with the focus levels (h).">Motion
- viewer/index.html
  before: title="Cull dock (Shift+D): the bar under the image cycles: culling and rating, rating only, culling only, hidden">Cull
  after:  title="Cull dock (Shift+D): cycles the bar under the image through culling and rating, rating only, culling only and hidden">Cull
- viewer/index.html
  before: Focus
  after:  <button id="t-fd" class="vonly"
- viewer/index.html
  before: n class="note">Changes apply immediately · O or Esc
  after:  n class="note">Changes apply immediately. O or Esc
- viewer/index.html
  before: closes <button data-set="close
  after:  closes. <button data-set="close
- viewer/index.html
  before: " autocomplete="off"> keys work in
  after:  " autocomplete="off"> Keys work in
- viewer/index.html
  before: age view unless tagged library or
  after:  age view unless tagged library or image view . The ? button of a row
- viewer/index.html
  before: image view · the ? button of a row opens its details <button class="hx"
  after:  opens its details. ×
- viewer/index.html
  before: Focus level = absolute rating of the subject in the AF box (any part counts), fitted on your
  after:  Focus level is the absolute rating of the subject in the AF box (any part counts), fitted on
- viewer/index.html
  before: own pair picks. The Fusion Score is an absolute score S from 0 to 100. The four levels are cut from fixed
  after:  pair picks. The Fusion Score is an absolute score S from 0 to 100. The four levels are cut from fixed bands of
- viewer/index.html
  before: bands of S:
  after:  S: Sharp from 74, Probably sharp from 45, Soft from 28, else Very soft. "Unsure" means the frame cannot be
- viewer/index.html
  before: Sharp from 74, Probably sharp from 45, Soft from 28, else Very soft. "Unsure" = the frame cannot be rated:
  after:  rated: no edge to measure, blur and noise cannot be told apart, no target or no subject, no data, or an error.
- viewer/index.html
  before: no edge to measure, blur and noise cannot be told apart, no target or no subject, no data, or an error. It has
  after:  It has no score and no rank. The note under the level and the level's tip give the reason and what would make
- viewer/index.html
  before: no score and
  after:  it rateable. A frame with motion smear is still rated, but its level is capped at Probably sharp. "Wrong part"
- viewer/index.html
  before: no rank; the note under the level and the level's tip say which reason applies and what would make it
  after:  means a missed focus target: something in the box is crisp (grass, leaf) but the subject's outline is not.
- viewer/index.html
  before: rateable. A frame with motion smear is still rated, but its level is capped at Probably sharp.
  after:  That level is off by default. The subject is found only when you ask: turn on AutoSubject, or press T and
- viewer/index.html
  before: "wrong part" = missed focus target: something in the box is crisp (grass, leaf) but the subject's outline is
  after:  select the subject (click a candidate or drag a box). The neural network then follows it through its burst and
- viewer/index.html
  before: not (the "wrong part" level is set automatically only when the server runs with MAGPIE_WRONGPART=1; off by
  after:  rates it. Levels, p, rank and best frame of that burst come from the subject. Shift+T clears it.
- viewer/index.html
  before: >AF box rates the subject inside the
  after:  >AF box rates the subject inside the camera's
- viewer/index.html
  before: camera's box;
  after:  box. Subject rates the subject's whole mask (the Subject ROI), wherever the box is, so a frame whose
- viewer/index.html
  before: Subject rates the subject's whole mask (the Subject ROI), wherever the box
  after:  box lagged behind can still pass. Auto (the default) takes the Subject reading where a frame has one
- viewer/index.html
  before: is,
  after:  and the AF box where it has not. A Subject reading needs a selected subject. T selects one by hand. With
- viewer/index.html
  before: so a frame whose box lagged behind can still pass;
  after:  AutoSubject on, the most confident detected subject is selected in every burst. Tiles where
- viewer/index.html
  before: Your ratings (scale v2) grade the size of the blur at
  after:  Your ratings grade the size of the blur at
- viewer/index.html
  before: They go to the server's ratings file with the numbers the panel showed and are used to refit the model; with
  after:  They are saved with the numbers the panel showed. With the levels hidden (h) they are recorded as blind.
- viewer/index.html
  before: (deleted, or never copied)` : '') + '. Frame counter of the R5 Mark II (BurstShotNumber).';
  after:  (deleted, or never copied)` : '') + '. This is the frame counter of the R5 Mark II.';
- viewer/index.html
  before: p = f && spOf(f) ? ` ${SP_TXT} Until it lands this frame shows its current
  after:  p = f && spOf(f) ? ` ${SP_TXT} Until it is done, this frame shows its current
- viewer/index.html
  before: sub: 'Rating mode, Subject, fixed (M): the whole subject mask, wherever it is in the frame, without the tiles something else crosses. Amber border: your choice, not Auto. Press (M) to switch to Auto.',
  after:  sub: 'Rating mode, Subject, fixed (M): rates the whole subject mask wherever it is in the frame, without the tiles something else crosses. Amber border: your choice, not Auto. Press M to switch to Auto.',
- viewer/index.html
  before: . The lit icon follows the frame. Press (M) to fix the AF box.`,
  after:  . The lit icon follows the frame. Press M to fix the AF box.`,
- viewer/index.html
  before: box: "Rating mode, AF box, fixed (M): is the subject sharp inside the camera's AF box? (the shipped rating), even when a subject is selected. Amber border: your choice, not Auto. Press (M) to switch to Subject.",
  after:  box: "Rating mode, AF box, fixed (M): rates the subject inside the camera's AF box, even when a subject is selected. Amber border: your choice, not Auto. Press M to switch to Subject.",
- viewer/index.html
  before: " title="Remove from recent folders only; keep this root open and leave its files untouched. No hotkey">× ` : '') + ' '
  after:  " title="Remove from recent folders only. An open root stays open.">× ` : '') + ' '
- viewer/index.html
  before: lders" title="Remove from this list only (the folder and its files are not touched)">× `;
  after:  lders" title="Remove from this list only">× `;
- viewer/index.html
  before: b.title = preparing ? 'Stop queueing folders and previews; a running folder analysis finishes normally. No hotkey' : 'Analyse supported RAW folders under every open root and save previews for later browsing. No personal ratings are assigned. No hotkey';
  after:  b.title = preparing ? 'Stop preparing further folders. A folder analysis already running finishes.' : 'Analyse every RAW folder under the open folders so that they open at once later.';
- viewer/index.html
  before: folders}/${j.total} folders · ${j.done} previews`, j.total ? j.folders / j.to
  after:  folders}/${j.total} folders · ${j.done} frames`, j.total ? j.folders / j.to
- viewer/index.html
  before: ${j.done} frames prepared${j.skipped ? ` · ${j.skipped} unsupported RAW
  after:  ${j.done} frames prepared${j.skipped ? `. ${j.skipped} unsupported RAW
- viewer/index.html
  before: de !== 200 || !j.ok) return forgetNote('forget recent folders failed: ' + (j
  after:  de !== 200 || !j.ok) return forgetNote('Clearing recent folders failed: ' + (j
- viewer/index.html
  before: forgetNote(`recent folders cleared (${j.cleared}); open folders stay until the viewer stops`, false); announce('Recent fo
  after:  forgetNote(`Recent folders cleared (${j.cleared}). Open folders stay in the list.`, false); announce('Recent fo
- viewer/index.html
  before: } catch (e) { forgetNote('forget recent folders failed: ' + e.
  after:  } catch (e) { forgetNote('Clearing recent folders failed: ' + e.
- viewer/index.html
  before: MK.m[d] = {}; MK.h[d] = []; toast('The folder\'s marks could not be loaded from the server', true); }
  after:  MK.m[d] = {}; MK.h[d] = []; toast('The marks of this folder could not be loaded.', true); }
- viewer/index.html
  before: diskEl.title = (bz ? `Read while busy: the drive moved ${mbs(S.busy_mb_s)} for each second it had reads in flight; it was busy reading ${Math.round(100 * S.util)} % of the last 10 s, reading ${mbs(S.read_mb_s || 0)} on a
  after:  diskEl.title = (bz ? `Speed while busy: the drive moved ${mbs(S.busy_mb_s)} for each second it was reading. It was busy reading ${Math.round(100 * S.util)} % of the last 10 s and read ${mbs(S.read_mb_s || 0)} on a
- viewer/index.html
  before: : 'Bytes read from the drive per second (the drive was not busy enough to measure its speed).') + ' MB = 10^6 bytes.';
  after:  : 'Bytes read from the drive per second. The drive was too idle to measure its speed.') + ' MB = 10^6 bytes.';
- viewer/index.html
  before: in flight
  after:  loading
- viewer/index.html
  before: l.innerHTML = ' No active background tasks (Idle) ';
  after:  l.innerHTML = ' No background tasks. ';
- viewer/index.html
  before: ound tasks and performance (Esc closes). No hotkey.';
  after:  ound tasks and performance (Esc closes).';
- viewer/index.html
  before: g(st) && b.total > 0) act.set('rebox', `re-analysing ${b.done}/${b.tota
  after:  g(st) && b.total > 0) act.set('rebox', `Re-analysing ${b.done}/${b.tota
- viewer/index.html
  before: unning' && g.total > 0) act.set('rgd', `registering bursts ${g.done}/${
  after:  unning' && g.total > 0) act.set('rgd', `Registering bursts ${g.done}/${
- viewer/index.html
  before: d' ? 'The subject detector is turned off (--detector off, MAGPIE_DETECTOR=off or MAGPIE_SUBJECT=0): T selects a subject by dragging a box and follows it with the Template Tracker (a box only, no mask).'
  after:  d' ? 'The subject detector is turned off. Press T and drag a box to select a subject. The Template Tracker follows it (box only, no mask).'
- viewer/index.html
  before: etworks are switched off in the settings: T selects a subject by dragging a box and follows it with the Template Tracker (a box only, no mask).'
  after:  etworks are switched off in the settings. Press T and drag a box to select a subject. The Template Tracker follows it (box only, no mask).'
- viewer/index.html
  before: ? 'The subject detector is not available (needs onnxruntime or ncnn and a model, docs/getting-started/DETECTOR.md): T selects a subject by dragging a box and follows it with the Template Tracker (a box only, no mask).' : '';
  after:  ? 'The subject detector is not available. Press T and drag a box to select a subject. The Template Tracker follows it (box only, no mask).' : '';
- viewer/index.html
  before: .idle = { text: st.state === 'error' ? 'analysis failed: ' + st.err : '
  after:  .idle = { text: st.state === 'error' ? 'Analysis failed: ' + st.err : '
- viewer/index.html
  before: .length} of ${tot} frames shown. ` : ''}A section with one value only is greyed. Frames not analysed yet have no EXIF here and are hidden while a filter is
  after:  .length} of ${tot} frames shown. ` : ''}Sections with one value are greyed. Frames not analysed yet are hidden while a filter is
- viewer/index.html
  before: th} frames shown` : 'EXIF filter cleared: all frames of the Show list');
  after:  th} frames shown` : 'EXIF filter cleared');
- viewer/index.html
  before: alert('rating not saved: ' + e.message);
  after:  alert('The rating was not saved: ' + e.message);
- viewer/index.html
  before: sh(' no subject selected · T or AutoSubject ');
  after:  sh(' no subject selected (T or AutoSubject) ');
- viewer/index.html
  before: const rule = 'The camera keeps ~15 frames from before the full press; the Press Mark finds the first frame taken after the press from the maker-note press counter (3 frames before its first rise at High and High+, 1 at Low; \u00b11 frame)';
  after:  const rule = 'The camera keeps about 15 frames from before the full press. The Press Mark finds the first frame taken after the press from the press counter in the file (3 frames before its first rise at High and High+, 1 at Low; \u00b11 frame).';
- viewer/index.html
  before: Pre-capture on. No press frame found: this press ended inside the buffer
  after:  Pre-capture on. No press frame found: the press ended inside the buffer
- viewer/index.html
  before: st SJ_NOT = { none: 'no subject selected: T', out: 'subject out of frame'
  after:  st SJ_NOT = { none: 'no subject selected (T)', out: 'subject out of frame'
- viewer/index.html
  before: ? 'out of frame' : 'lost'} on this frame: no Subject reading.`;
  after:  ? 'out of frame' : 'lost'} on this frame, so there is no Subject reading.`;
- viewer/index.html
  before: s burst (${taBurst(fr.burst).roi_why}): no Subject reading. Press T an
  after:  s burst (${taBurst(fr.burst).roi_why}): so there is no Subject reading. Press T an
- viewer/index.html
  before: ? 'The subject of this burst is selected; the Subject reading of this frame is not ready yet (Burst Registration is still working on it).'
  after:  ? 'The subject of this burst is selected. The Subject reading of this frame is not ready yet.'
- viewer/index.html
  before: if (v === 'overnoise') return `Beyond calibrated noise: the box has no measurable edge, and the frame's reference-exposure noise (σ ${fmt(fr.rb_sn_ref, 1)}) is above the noise the Fusion Score was fitted on${fin(S.noiseMax) ? ' (≤ ' + fmt(S.noiseMax, 1) + ')' : ''}, so the missing edge may be the noise's doing. No score.`;
  after:  if (v === 'overnoise') return `Noise beyond the calibrated range: the box has no measurable edge, and the frame's reference-exposure noise (σ ${fmt(fr.rb_sn_ref, 1)}) is above the noise the Fusion Score was fitted on${fin(S.noiseMax) ? ' (≤ ' + fmt(S.noiseMax, 1) + ')' : ''}, so noise may explain the missing edge. No score.`;
- viewer/index.html
  before: ow the evidence behind the level as ${m}. No hotkey">${m === 'cards' ? 'Cards' :
  after:  ow the evidence behind the level as ${m}">${m === 'cards' ? 'Cards' :
- viewer/index.html
  before: const tip = 'Smear detector (always on, field/merged.py motion_smear): a detected smear caps the level at likely. The Blur Meter is off: Settings, Experimental, Motion measurements';
  after:  const tip = 'The smear detector is always on. A detected smear caps the level at likely.';
- viewer/index.html
  before: : ' No subject selected · T selects one ';
  after:  : ' No subject selected. Press T to select one. ';
- viewer/index.html
  before: "toggle" title="Inspector (V): what the C++ sharpness library analysed in the target (your box or
  after:  "toggle" title="Inspector (V): what the analysis measured in the target (your box or
- viewer/index.html
  before: , 'image', 'On by default and remembered; separate from the Info panel (I). Click a thumbnail to go to it, wheel to scroll.'],
  after:  , 'image', 'On by default and remembered. Click a thumbnail to go to it. The wheel scrolls.'],
- viewer/index.html
  before: ['Click / Wheel', 'Punch in to 100 % (again: fit) / zoom at the cursor; drag pans', 'image', ''],
  after:  ['Click / Wheel', 'Zoom to 100 % (again: fit) / zoom at the cursor; drag to pan', 'image', ''],
- viewer/index.html
  before: et fills 80 % of the view, up to 250 %, re-fitted on each frame. 100 % centres on the target. With the Inspector open and an Algorithms row selected, the target is that row\'s area (for AF Box Edges it is the AF box).'],
  after:  et fills 80 % of the view, up to 250 %, and is re-fitted on each frame. 100 % centres on the target. With the Inspector open and an Algorithms row selected, the target is the area of that row (AF Box Edges: the AF box).'],
- viewer/index.html
  before: ow target: AF box / Subject', 'image', 'Switches whether zoomed view follows the camera\'s AF box or the detected subjec
  after:  ow target: AF box / Subject', 'image', 'Choose whether the zoomed view follows the camera AF box or the detected subjec
- viewer/index.html
  before: ', 'Zoom navigator on / off', 'image', 'The whole frame with a rectangle for the visible part, lower left, only while zoomed in. Click to centre, drag to pan, wheel to zoom. On by default, remembered.'],
  after:  ', 'Zoom navigator on / off', 'image', 'Shows the whole frame at the lower left while zoomed in, with a rectangle for the visible part. Click to centre, drag to pan, wheel to zoom. On by default.'],
- viewer/index.html
  before: reen', '', 'The bars fade after 2 s and come back on a mouse move or a key; the top bar stays while something loads. Remembered; the browser may need one click
  after:  reen', '', 'The bars fade after 2 s and return on a mouse move or a key. The top bar stays while something loads. The browser may need one click
- viewer/index.html
  before: ['Q', 'Compare', 'image', 'This frame on the left, a partner on the right, a draggable divider, shared zoom and pan. [ and ] choose the partner, Alt+click or middle click on a filmstrip thumbnail sets it (a plain click moves A), Shift+Q unlinks the halves, Shift+Z resets both to Subjec
  after:  ['Q', 'Compare', 'image', 'Shows this frame on the left and a partner on the right, with a draggable divider and shared zoom and pan. [ and ] choose the partner. Alt+click or middle click on a filmstrip thumbnail sets it; a plain click moves A. Shift+Q unlinks the halves. Shift+Z resets both to Subjec
- viewer/index.html
  before: en / compact / extended', 'image', 'The keys of its buttons work either way.'],
  after:  en / compact / extended', 'image', 'The button keys work in every state.'],
- viewer/index.html
  before: ['V', 'Inspector', '', 'What the sharpness library measured in the target (your box or mask, else the camera\'s AF box): the crop, its layers (Band detail and Texture: detail over grain), every feature and the grain budget, and the Details. The Algorithms panel lists every algorithm with its weight and score; click a row, or press Up / Down
  after:  ['V', 'Inspector', '', 'Shows what was measured in the target (your box or mask, else the camera AF box): the crop, its layers (Band detail and Texture: detail over grain), every feature, the grain budget and the Details. The Algorithms panel lists every algorithm with its weight and score. Click a row, or press Up / Down
- viewer/index.html
  before: rithm row', '', 'With the Inspector open: select the previous or next row of the Algorithms panel (its area is outlined on the image and the rest is dimmed). Left / Right still step frames; A selected row paints its picture or measurement map at once; Esc clears the selection. Without rows, Up / Down step frames as usual.'],
  after:  rithm row', '', 'With the Inspector open, selects the previous or next row of the Algorithms panel. Its area is outlined on the image and the rest is dimmed. Left / Right still step frames. A selected row paints its picture or measurement map at once. Esc clears the selection. Without rows, Up / Down step frames.'],
- viewer/index.html
  before: n / off', '', 'Shows or hides the camera\'s AF box and in-focus points. Style (Solid / Thin) in Setting
  after:  n / off', '', 'Shows or hides the camera AF box and in-focus points. Set the style (Solid / Thin) in Setting
- viewer/index.html
  before: : camera JPEG / RAW / RAW + pass', '', 'The full-size image rendered from the sensor data, at every zoom, in the Exposure Tone (a fixed curve anchored to the exposure of the shot, display only); no lens correction; the pass variant adds a light d
  after:  : camera JPEG / RAW / RAW + pass', '', 'Shows the full-size image rendered from the sensor data at every zoom, in the Exposure Tone (a fixed curve set by the exposure of the shot, for display only). No lens correction is applied. The pass variant adds a light d
- viewer/index.html
  before: step ±0.5 EV (-2 to +3 EV)', 'image', 'Raises or lowers display exposure in 0.5 EV steps; \\ or 0 resets (click Exp chip in top bar also resets). In Compare [ and ] navigate partners; - / + and \\ continue to adjust exposure.'],
  after:  step ±0.5 EV (-2 to +3 EV)', 'image', 'Changes display exposure in 0.5 EV steps. \\ or 0 resets it, as does a click on the Exp chip in the top bar. In Compare, [ and ] choose the partner; - / + and \\ still adjust exposure.'],
- viewer/index.html
  before: EV)', 'image', 'Resets display exposure back to neutral.'],
  after:  EV)', 'image', 'Resets display exposure.'],
- viewer/index.html
  before: ['G', 'Focus map', '', 'The library\'s p of every 512 px chunk of the whole frame: red low p, green high p, a white frame on the sharpest chunk. About 0.3 s per frame. On a fra
  after:  ['G', 'Focus map', '', 'Shows the sharpness probability p of every 512 px chunk of the whole frame: red is low, green is high, and a white frame marks the sharpest chunk. It takes about 0.3 s per frame. On a fra
- viewer/index.html
  before: : AF box / Subject / Auto', '', 'Cycles AF box, Subject, Auto, AF box. Auto rates the subject where
  after:  : AF box / Subject / Auto', '', 'Cycles through AF box, Subject and Auto. Auto rates the subject where
- viewer/index.html
  before: reject (again: clear)', '', 'Marks only, nothing is copied or deleted; kept on the server per folder. Show filters by t
  after:  reject (again: clear)', '', 'Marks only; nothing is copied or deleted. Marks are saved per folder. Show filters by t
- viewer/index.html
  before: frame into the last used folder', '', 'The second C within half a second. Copy only, never a move.'],
  after:  frame into the last used folder', '', 'Press C twice within half a second. The frame is copied, not moved.'],
- viewer/index.html
  before: const LENS_CNT_TIP = 'Canon documents none of the three lens counters; the names say what they seem to count (field/fastmeta.py)';
  after:  const LENS_CNT_TIP = 'Canon does not document the three lens counters. The names show what they appear to count.';
- viewer/index.html
  before: r.status === 'conflict' ? 'Unknown — conflicting evidence' : r.status === 'error' ? 'Unknown — read failed' : 'Unknown';
  after:  r.status === 'conflict' ? 'Unknown (conflicting evidence)' : r.status === 'error' ? 'Unknown (read failed)' : 'Unknown';
- viewer/index.html
  before: toast('Follow: no subject on this burst to follow (T selects one)');
  after:  toast('No subject to follow in this burst (T selects one)');
- viewer/index.html
  before: }`, 'Zoom of the main image' + (prvw ? ': beyond the preview resolution, the full-size decode is not loaded' : '') + '. Z
  after:  }`, 'Zoom of the main image' + (prvw ? '. The zoom is beyond the preview resolution and the full-size image is not loaded' : '') + '. Z
- viewer/index.html
  before: '); cullOpen('Pick a target folder first: nothing has been copied into yet.'); } // no last folder: as
  after:  '); cullOpen('Pick a target folder first.'); } // no last folder: as
- viewer/index.html
  before: le="padding:3px 8px">No copy folders yet: ${local ? 'type a full path below or press B to browse.' : 'add one on the viewer\'s computer.'} `;
  after:  le="padding:3px 8px">No copy folders yet. ${local ? 'Type a full path below or press B to browse.' : 'Add one on the computer running the viewer.'} `;
- viewer/index.html
  before: llDraw(); cullMsg(`Removed from the list (the folder itself is untouched): ${f.path}`);
  after:  llDraw(); cullMsg(`Removed from the list: ${f.path}`);
- viewer/index.html
  before: d}\nRegistration pending: ${f.why || 'the registration pass has not reached this frame yet'}\n${anchor}`;
  after:  d}\nRegistration pending: ${f.why || 'this frame is not registered yet'}\n${anchor}`;
- viewer/index.html
  before: nd keeps the detection that matches the chain. Gives a subject mask. The slowest, about 200 ms per frame; the most reliable through occlusi
  after:  nd keeps the detection that matches the previous frames. Gives a subject mask. Slowest at about 200 ms per frame, and most reliable through occlusi
- viewer/index.html
  before: emplate matching on a small grey image. A box only, no mask. The fastest, about 50 ms per frame; drifts when the subject chang
  after:  emplate matching on a small grey image. Box only, no mask. Fastest at about 50 ms per frame, and drifts when the subject chang
- viewer/index.html
  before: Follows a textured patch of the subject, the camera pan taken out. A box only, no mask. Non-neural, about 700 ms per frame; loses a subject that moves more than about 100 px against the background between frames and can stop with an error',
  after:  Follows a textured patch of the subject with the camera pan taken out. Box only, no mask, no neural network. About 700 ms per frame. Loses a subject that moves more than about 100 px against the background between frames, and can stop with an error',
- viewer/index.html
  before: the moving blob that holds the seed box after the camera pan is taken out. A box only, no mask. Non-neural, about 120 ms per frame; a subject that stops moving is
  after:  the moving blob that holds the seed box, with the camera pan taken out. Box only, no mask, no neural network. About 120 ms per frame. A subject that stops moving is
- viewer/index.html
  before: lows the most detailed spot of your box by template matching (the C++ Point Runner, the camera pan taken out) and moves the box with it. No neural network: works on any subject, also ones the detector does not know (a drawing, text, a texture). A frame where a second motion estimate disagrees coasts; after 5 in a row the subject counts as lost. A box only, no mask. About 40 ms
  after:  lows the most detailed spot of your box and moves the box with it, with the camera pan taken out. Uses no neural network, so it works on any subject, including ones the detector does not know (a drawing, text, a texture). A frame where a second motion estimate disagrees coasts; after 5 in a row the subject counts as lost. Box only, no mask. About 40 ms
- viewer/index.html
  before: const asClrTip = () => 'subject cleared · T selects one' + (ASET.on ? ' · switching mode re-seeds' : ''
  after:  const asClrTip = () => 'subject cleared, T selects one' + (ASET.on ? ', switching mode re-seeds' : ''
- viewer/index.html
  before: st('Subject: the neural networks are off, so no subject is found by itself. Press T to select one.', true); }
  after:  st('Subject: the neural networks are off. Press T to select a subject.', true); }
- viewer/index.html
  before: if (S.mode !== 'view') toast(BS.on ? 'blur-scale panel on: it shows when you open a frame' : 'blur-scale panel off');
  after:  if (S.mode !== 'view') toast(BS.on ? 'Blur scale on: it shows when you open a frame' : 'Blur scale off');
- viewer/index.html
  before: p', 'Expected grain σ at each grey level (the noise model the library scales)'],
  after:  p', 'Expected grain σ at each grey level'],
- viewer/index.html
  before: lot; grey = grain dominates the block). The viewer\'s own per-block computation, following the library\'s hf_n definition; display only. Computed on deman
  after:  lot; grey = grain dominates the block). Display only. Computed on deman
- viewer/index.html
  before: xture Map: the two texture bands of the library\'s tx feature per 32 px block, each minus 1.1 x its expected grain: fine b2 (G1-G2 of the image) and coarse b3 (G1-G2 of the 2x2-binned image); choose the band in the legend. Grey = grain dominates. Shown always, not only when the library falls back to texture. Computed on demand; display
  after:  xture Map: the two texture bands of the tx feature per 32 px block, each minus 1.1 x its expected grain: fine b2 (G1-G2 of the image) and coarse b3 (G1-G2 of the 2x2-binned image); choose the band in the legend. Grey = grain dominates. Computed on demand; display
- viewer/index.html
  before: The C++ sharpness library measures only the AF box (
  after:  Magpie measures only the AF box (
- viewer/index.html
  before: are the chips in the explanation column; the other buttons stand in a column beside the picture, each with an icon (and a short label when the window is big enough). Hover a button, or reach it with Tab, for a popup that says what it does. The Details<
  after:  are the chips in the explanation column. The other buttons stand in a column beside the picture, each with an icon and, in a big window, a short label. Hover a button, or reach it with Tab, to see what it does. The Details<
- viewer/index.html
  before: RAW the library measures the RAW sensor data of a CR3, the same pixels the scores come from: demosaiced and put on the Scoring Tone grey (the camera JPEG is only the display image). It has no JPEG compression and no in-camera noise reduction, so it shows grain. A file that is not a CR3 (a plain JPEG) is measured on its JPEG, and the view says so. With the experimental Denoised RAW panel switched o
  after:  RAW Magpie measures the RAW sensor data of a CR3, the same pixels the scores come from: demosaiced and put on the Scoring Tone grey (the camera JPEG is only the display image). It has no JPEG compression and no in-camera noise reduction, so it shows grain. A file that is not a CR3 (a plain JPEG) is measured on its JPEG, and the view says so. With the experimental Denoised RAW panel switched on in 
- viewer/index.html
  before: ey where grain dominates the block. It is the viewer\u2019s own per-block computation that follows the library\u2019s hf_n definition, not a number the library returns. Computed when switched on.
  after:  ey where grain dominates the block. Computed when switched on.
- viewer/index.html
  before: default): the two texture bands of the library\u2019s tx feature per 32 px block, each minus 1.1 \u00d7 its expected grain: fine b2 (G1\u2013G2 of the image) or coarse b3 (G1\u2013G2 of the 2\u00d72-binned image), chosen in the legend; grey where grain dominates. Shown always, not only when the library falls back to texture.
  after:  default): the two texture bands of the tx feature per 32 px block, each minus 1.1 \u00d7 its expected grain: fine b2 (G1\u2013G2 of the image) or coarse b3 (G1\u2013G2 of the 2\u00d72-binned image), chosen in the legend; grey where grain dominates.
- viewer/index.html
  before: The library lays the tiles 16 times, shifted +0, +40, +80 or +120 px right (x) and down (y), and averages the 16 results, so no single tile placement, and no corner of the box, decides the score. The Tiles layer shows all grids averaged, the same thing the library averages; a click on a cell under E
  after:  The tiles are laid 16 times, shifted +0, +40, +80 or +120 px right (x) and down (y), and the 16 results are averaged, so no single tile placement, and no corner of the box, decides the score. The Tiles layer shows all grids averaged; a click on a cell under E
- viewer/index.html
  before: p from 45, Soft from 28, else Very soft), from the merged30 model. It reads the AF window from the RAW file through the Scoring Tone (the library p, tile steepness, edge steepness and the RAW edge width), adds the Detail SNR (the fine and mid band detail over its noise), and estimates a blur size u in sensor pixels from the frame's own readings, read against the reference-exposure noise of the fra
  after:  p from 45, Soft from 28, else Very soft). It reads the AF window from the RAW file through the Scoring Tone (the Detail Contrast p, tile steepness, edge steepness and the RAW edge width), adds the Detail SNR (the fine and mid band detail over its noise), and estimates a blur size u in sensor pixels from the frame's own readings, read against the reference-exposure noise of the frame (the Frame Noi
- viewer/index.html
  before: Detail Contrast · library score (secondary): the library's own model on the decode shown: each number times its weight, the sum z, and p = 1 / (1 + e −z ), the library's own sharp probability, a secondary reading, with the level limits. Pa
  after:  Detail Contrast score (secondary): the model on the decode shown. Each number is multiplied by its weight, the sum is z, and p = 1 / (1 + e −z ) is the sharp probability, with the level limits. Pa
- viewer/index.html
  before: es). The headline es_c75 in Features is the library's own value, pooled over all tiles, not the
  after:  es). The headline es_c75 in Features is pooled over all tiles, not the
- viewer/index.html
  before: Features : every value the library returned for the region, each with a hover explanation; a name with a dotted underline turns its layer on when clicked. Grain budget : for each operator the grain energy measured in the flat blocks, the limit (none: the library applies no grain cap, so the column shows a dash)
  after:  Features : every value measured for the region, each with a hover explanation; a name with a dotted underline turns its layer on when clicked. Grain budget : for each operator the grain energy measured in the flat blocks, the limit (none: no grain cap applies, so the column shows a dash)
- viewer/index.html
  before: mes with that value were rated sharp on the labelled park1 frames: sharp at least 9 in 10, fairly sharp 7 in 10, slightly soft 4 in 10, soft fewer; the level limits of the scores and the library's own rules (no edge tile, 22 outli
  after:  mes with that value were rated sharp on labelled frames: sharp at least 9 in 10, fairly sharp 7 in 10, slightly soft 4 in 10, soft fewer; the level limits of the scores and fixed rules (no edge tile, 22 outli
- viewer/index.html
  before: if (d.library === false) return `Needs the C++ library: ${d.unavailable}.`;
  after:  if (d.library === false) return `Not available: ${d.unavailable}.`;
- viewer/index.html
  before: h percentile of the tiles over all grids (the library\'s pooled value)'],
  after:  h percentile of the tiles over all grids'],
- viewer/index.html
  before: me <span class="ft" title="Time the server took for this region (the ms featu
  after:  me <span class="ft" title="Time taken for this region (the ms featu
- viewer/index.html
  before: mask\'s tiles and blocks where the mask path measures them, the rest from the subject bo
  after:  mask\'s tiles and blocks where the mask is measured, the rest from the subject bo
- viewer/index.html
  before: v> RAW decode : the layers and the library score are measured on the RAW sensor data, the pixels the Fusion Score is scored on. The library model was fitted on JPEG feat
  after:  v> RAW decode : the layers and the Detail Contrast score are measured on the RAW sensor data, the pixels the Fusion Score is scored on. The Detail Contrast model was fitted on JPEG feat
- viewer/index.html
  before: e has no CR3 RAW, so the layers and the library score are measured on its JPE
  after:  e has no CR3 RAW, so the layers and the Detail Contrast score are measured on its JPE
- viewer/index.html
  before: ither a usable AF box nor a subject, so the library measured a square at the imag
  after:  ither a usable AF box nor a subject, so Magpie measured a square at the imag
- viewer/index.html
  before: ts: this frame has no single AF box, so the library measured the bounding box of
  after:  ts: this frame has no single AF box, so Magpie measured the bounding box of
- viewer/index.html
  before: c = d.score, lsh = ` Detail Contrast · library score, ${d.dec === 'raw' ? 'RA
  after:  c = d.score, lsh = ` Detail Contrast score, ${d.dec === 'raw' ? 'RA
- viewer/index.html
  before: el)}${esc(VNAME[level] || level)} library p = 1 / (1 + e −z ) =
  after:  el)}${esc(VNAME[level] || level)} p = 1 / (1 + e −z ) =
- viewer/index.html
  before: = ` Wrong part rule: off (MAGPIE_WRONGPART=1 turns it on). Outline σ median here ${lvF(
  after:  = ` Wrong part rule: off. Outline σ median here ${lvF(
- viewer/index.html
  before: s not shown. The layers still show what the library measured. ';
  after:  s not shown. The layers still show what was measured. ';
- viewer/index.html
  before: 75). The headline es_c75 in Features is the library\'s own value, pooled over all tiles of all g
  after:  75). The headline es_c75 in Features is pooled over all tiles of all g
- viewer/index.html
  before: ss under ${mp.band.k} × expected grain). The viewer's own per-block computation, following the library's hf_n definition` : 'Band detail: unavailable
  after:  ss under ${mp.band.k} × expected grain).` : 'Band detail: unavailable
- viewer/index.html
  before: fa_p: 'library p (JPEG, stored row)', es: 'b
  after:  fa_p: 'Detail Contrast p (JPEG, stored row)', es: 'b
- viewer/index.html
  before: the AF box: ${m.model === 'main' ? 'RAW Box features (the merged model with the RAW noise term)' : 'JPEG-only model J5, ' + m.why}.${m.mine ? ' Your own fusion weights (Fusion weights card) have no effect on the score since merged30.' : ''}`;
  after:  the AF box: ${m.model === 'main' ? 'RAW box features' : 'JPEG-only model, ' + m.why}.${m.mine ? ' Your own fusion weights (Fusion weights card) do not change the score.' : ''}`;
- viewer/index.html
  before: merged score: ${esc(d.merged_why)}. The library score below is the only one.<
  after:  merged score: ${esc(d.merged_why)}. The Detail Contrast score below is the only one.<
- viewer/index.html
  before: h += ` JPEG-only model (J5): ${esc(m.why)}. `;
  after:  h += ` JPEG-only model: ${esc(m.why)}. `;
- viewer/index.html
  before: 5' ? 'JPEG box terms from the stored row (J5)' : 'Box terms from the RAW Box of the stored row'}${m.raw ? (m.raw.stored ? `; RAW features from the analysis pass (${lvF(m.raw.ms, 0)} ms, ${esc(m.raw.decoder)})` : `; RAW features ${lvF(m.raw.ms.decode + m.raw.ms.features, 0)} ms (${esc(m.raw.decoder)} + ${esc(m.raw.backend)})`) + (m.model === 'J5' ? ', not used by J5' : '') : ''}. Missing values
  after:  5' ? 'JPEG box terms from the stored row' : 'Box terms from the RAW Box of the stored row'}${m.raw ? (m.raw.stored ? `; RAW features from the analysis pass (${lvF(m.raw.ms, 0)} ms, ${esc(m.raw.decoder)})` : `; RAW features ${lvF(m.raw.ms.decode + m.raw.ms.features, 0)} ms (${esc(m.raw.decoder)} + ${esc(m.raw.backend)})`) + (m.model === 'J5' ? ', not used' : '') : ''}. Missing values
- viewer/index.html
  before: the box are, on a grey made from the RAW, the 75th-percentile tile steepness of the 120 px and 240 px tile passes (fa_tile75). Level v3 turns it into a blur estimate
  after:  the box are, on a grey made from the RAW: the 75th-percentile tile steepness of the 120 px and 240 px tile passes. The level turns it into a blur estimate
- viewer/index.html
  before: at least one tile with a measurable edge; without one (a texture-only target) it is left out and the level reads the other
  after:  at least one tile with a measurable edge. A texture-only target has none and is left out, and the level reads the other
- viewer/index.html
  before: sensor pixels, from the product of the two green planes\' gradients, so the noise of each plane
  after:  sensor pixels, from the product of the gradients of the two green planes, so the noise of each plane
- viewer/index.html
  before: Box Edges and the Spectral Cutoff (w 1); at its 0.40 px floor it joins t
  after:  Box Edges and the Spectral Cutoff (w 1). At its 0.40 px floor it joins t
- viewer/index.html
  before: m: '(Advisory, not in the score: level v3 does not read it.) How steep the big outline edges are (the middle tile of the box), as against the fine edges Box Edges read
  after:  m: '(Advisory, not in the score.) How steep the big outline edges are (the middle tile of the box), compared with the fine edges Box Edges read
- viewer/index.html
  before: y frame with an edge reading. Shown only; noise steepens edges, so read i
  after:  y frame with an edge reading. Shown only. Noise steepens edges, so read i
- viewer/index.html
  before: m: 'How far the fine band of the box\'s detail stands above its own noise: the Empty Target band sum of the RAW over the noise the frame\'s Frame Noise line predicts, z_f = 10^tdf.',
  after:  m: 'How far the fine band of the box detail stands above its own noise: the Empty Target band sum of the RAW over the noise that the Frame Noise line predicts for the frame, z_f = 10^tdf.',
- viewer/index.html
  before: om a blurred one when the edges are weak: the fine band falls first when
  after:  om a blurred one when the edges are weak. The fine band falls first when
- viewer/index.html
  before: a: 'A gate, not a weight: at z_f 3 or more the frame is measured and the RAW Edge Width may join the level; below it the score comes from Box Edge
  after:  a: 'It gates the other readings. At z_f 3 or more the frame is measured and the RAW Edge Width may join the level. Below 3 the score comes from Box Edge
- viewer/index.html
  before: x of scene in every frame of the burst, against the burst\'s median.',
  after:  x of scene in every frame of the burst, compared with the burst median.',
- viewer/index.html
  before: e: 'Steady everywhere, never the best: high-ISO stacks and field bursts alike.',
  after:  e: 'Steady on high-ISO stacks and field bursts, never the best.',
- viewer/index.html
  before: e frame or an unregistered burst gets nothing from it.',
  after:  e frame or an unregistered burst gets no reading.',
- viewer/index.html
  before: in 2 × 2 tiles of the registered crop, against the burst\'s median.',
  after:  in 2 × 2 tiles of the registered crop, compared with the burst median.',
- viewer/index.html
  before: stered bursts only, at every noise level (no noise gate since merged12). A moving subject or clutter
  after:  stered bursts only, at every noise level. A moving subject or clutter
- viewer/index.html
  before: re of the target window (up to 480 px). Cycles per sensor pixel; Nyquis
  after:  re of the target window (up to 480 px). In cycles per sensor pixel; Nyquis
- viewer/index.html
  before: e: 'Fine detail the edges miss: level v3 reads it beside Box Edges, ea
  after:  e: 'Fine detail the edges miss. The level reads it beside Box Edges, ea
- viewer/index.html
  before: O 6400). A Subject frame is read on the mask\'s bounding box, not through the mask. A reading at 0.250 is only a lower bound. Its line carries the coarse-band content term; a frame without a coarse band leaves it out.',
  after:  O 6400). A Subject frame is read on the bounding box of the mask. A reading at 0.250 is only a lower bound. Its line carries the coarse-band content term, which a frame without a coarse band leaves out.',
- viewer/index.html
  before: a signal-to-noise ratio z2 against the frame\'s own noise. The Hann window makes its n
  after:  a signal-to-noise ratio z2 against the noise of the frame. The Hann window makes its n
- viewer/index.html
  before: e: 'Weak: on plain targets of the through-focus ladders (agent labels) it is detected near focus about a third of the time and far from focus about 2 to 4 % of the time; its size says little about the
  after:  e: 'Weak. On plain targets of the through-focus ladders it is detected near focus about a third of the time and far from focus about 2 to 4 % of the time. Its size says little about the
- viewer/index.html
  before: a: 'In the score since merged38, on a plain target only (no Box Edges reading, little coarse content, c_zc below 1.25), beside another reading such as the Spectral Cutoff; it never rates a frame on its own. Detected or not, its value counts; only a read at its floor (z2 0.3) counts as a censored reading. Elsewhere it shows why it is not used. Level part rd (MAGPIE_LEVEL_PARTS).',
  after:  a: 'In the score on a plain target only (no Box Edges reading, little coarse content, c_zc below 1.25), beside another reading such as the Spectral Cutoff. It never rates a frame on its own. Detected or not, its value counts; only a reading at its floor (z2 0.3) counts as censored. Elsewhere it shows why it is not used.',
- viewer/index.html
  before: m: 'Fourier cross-spectrum energy ratio (lum_r2post) between green Bayer planes and
  after:  m: 'Fourier cross-spectrum energy ratio between green Bayer planes and
- viewer/index.html
  before: m: 'The frame\'s noise at a fixed reference exposur
  after:  m: 'The noise of the frame at a fixed reference exposur
- viewer/index.html
  before: e: 'Nothing on its own: as a ranking reading it is near chance, because both frames of a pair share the noise.',
  after:  e: 'Nothing on its own. As a ranking reading it is near chance, because two frames of one burst share the noise.',
- viewer/index.html
  before: a: 'Always, on every frame the main model scores.',
  after:  a: 'Always, on every scored frame.',
- viewer/index.html
  before: a: 'Display only, no score. A layer of the Inspector: the view must be open, with a frame of the burst that has
  after:  a: 'Display only, no score. Open the Inspector on a frame of the burst that has
- viewer/index.html
  before: a: 'Display only, no score. A layer of the Inspector: the view must be open, with a frame of the burst that has
  after:  a: 'Display only, no score. Open the Inspector on a frame of the burst that has
- viewer/index.html
  before: a: 'Display only, no score. A layer of the Inspector: the view must be open, with a frame of the burst that has
  after:  a: 'Display only, no score. Open the Inspector on a frame of the burst that has
- viewer/index.html
  before: s a coarser one), less the grain energy the library expects there, scaled by the block\'s noise. Grey blocks have only grain; the others are coloured by the log of what is left. It follows the library\'s feature hf_n block by block.',
  after:  s a coarser one), less the grain energy expected there, scaled by the noise of the block. Grey blocks have only grain; the others are coloured by the log of what is left.',
- viewer/index.html
  before: ne detail survives the noise at high ISO, and which blocks the library\'s hf_n reading rests on.',
  after:  ne detail survives the noise at high ISO.',
- viewer/index.html
  before: a: 'Display only, no score. A layer of the Inspector: the view must be open, with a frame of the burst that has
  after:  a: 'Display only, no score. Open the Inspector on a frame of the burst that has
- viewer/index.html
  before: m: 'The two texture bands of the library\'s tx feature, per 32 px block: a fine one (g
  after:  m: 'The two texture bands per 32 px block: a fine one (g
- viewer/index.html
  before: a: 'Display only, no score. A layer of the Inspector: the view must be open, with a frame of the burst that has a RAW reading. It is shown always, not only when the library falls back to texture.',
  after:  a: 'Display only, no score. Open the Inspector on a frame of the burst that has a RAW reading. It is always shown.',
- viewer/index.html
  before: m: 'The library\'s noise model: the expected grain sigma at each grey level. The library subtracts the grain it expects from its feature energies, so this map shows what is taken out.'
  after:  m: 'The noise model: the expected grain sigma at each grey level. The feature energies subtract this grain, so the map shows what is taken out.'
- viewer/index.html
  before: a: 'Display only, no score. A layer of the Inspector: the view must be open, with a frame of the burst that has
  after:  a: 'Display only, no score. Open the Inspector on a frame of the burst that has
- viewer/index.html
  before: h="${esc(r.id)}" title="Explain this row (click only, no hotkey)">? ` : '';
  after:  h="${esc(r.id)}" title="Explain this row">? ` : '';
- viewer/index.html
  before: bove, the same for every row and frame: log2 sensor px: −1 halves the score, +1 doubles it; the score stops at 100.')}"><sp
  after:  bove, the same for every row and frame: in log2 sensor px. −1 halves the score and +1 doubles it. The score stops at 100.')}"><sp
- viewer/index.html
  before: bs is the blur size and u_lim the limit of this body, lens and ISO noise, in log2 sensor px; the score is 100 at the limit a
  after:  bs is the blur size and u_lim the limit set by the body, lens and ISO noise, in log2 sensor px. The score is 100 at the limit a
- viewer/index.html
  before: ength) h += `<h4 title="${esc('Readings shown for the owner, outside the score and its bars
  after:  ength) h += `<h4 title="${esc('Readings outside the score and its bars
- viewer/index.html
  before: delta') t = e.self_ref ? 'Green Detail: reference frame, nothing to compare. This frame is the burst\'s reference, so every tile reads zero; open another frame of the burst.' : bar('loss', 'gain', 'rgb(
  after:  delta') t = e.self_ref ? 'Green Detail: this is the reference frame of the burst, so every tile reads zero. Open another frame to compare.' : bar('loss', 'gain', 'rgb(
- viewer/index.html
  before: (currently ${S.ov.box ? 'on' : 'off'}). Press to toggle.`);
  after:  (currently ${S.ov.box ? 'on' : 'off'}).`);
- viewer/index.html
  before: {bmOn() ? ', motion' : ''}). Each press goes to the next state: hidden, compact (icons), extended (icons with names an
  after:  {bmOn() ? ', motion' : ''}). Each press cycles hidden, compact (icons) and extended (icons with names an
- viewer/index.html
  before: or Cobalt. The page reloads to apply it. No hotkey';
  after:  or Cobalt. The page reloads to apply it.';
- viewer/index.html
  before: off ? 'Burst Registration is off' : 'No burst mate on this frame'}"` : '';
  after:  off ? 'Burst Registration is off' : 'No other frame in this burst'}"` : '';
- viewer/index.html
  before: and the rating chips on thumbnails. Off: all of that is hidden and the keys do nothing; the ratings file is kept. Default on when the ratings file already holds ratings. Saved in the viewer
  after:  and the rating chips on thumbnails. Off hides all of that and the keys do nothing; your ratings are kept. On by default when you already have ratings. Saved in the viewer
- viewer/index.html
  before: const rn = 'Blur-scale swatches: Matched adds the noise of the frame on screen (its level, grain and brightness dependence) after the blur, so a blurred swatch looks as grainy as a real soft frame at the same ISO. Clean shows the blurred reference alone. Display only: no score changes. Saved in the viewer config';
  after:  const rn = 'Blur scale swatches. Matched adds the noise of the frame on screen after the blur, so a blurred swatch looks as grainy as a real soft frame at the same ISO. Clean shows the blurred reference alone. Display only. Saved in the viewer config';
- viewer/index.html
  before: forced}), which wins over this setting. Neural networks stay off`
  after:  forced}), which wins over this setting. The detector stays off`
- viewer/index.html
  before: : 'The neural networks: the YOLO subject detector, used only wh
  after:  : 'The subject detector, used only wh
- viewer/index.html
  before: ced)} ` : '') + ' YOLO subject masks for T. Off: boxes
  after:  ced)} ` : '') + ' Subject masks for T. Off: boxes
- viewer/index.html
  before: scored on, errors). Opens in a new tab. No hotkey';
  after:  scored on, errors). Opens in a new tab.';
- viewer/index.html
  before: const xt = 'Options that are unfinished or unproven: each is off by default. Hiding the list keeps the options as they are set';
  after:  const xt = 'Unfinished or unproven options, each off by default. Hiding the list leaves the settings as they are';
- viewer/index.html
  before: crop shows the same region denoised by the library\u2019s cross-channel Wiener filter. It removes most of the sensor noise but softens fine detail, so it does not show the true sharpness; it feeds no score. Kept in this
  after:  crop shows the same region denoised by a cross-channel Wiener filter. It removes most of the sensor noise but softens fine detail, so it does not show the true sharpness. It feeds no score. Kept in this
- viewer/index.html
  before: N, Ctrl+click and u / Shift+U do nothing and the page asks for no motion data. Kept in this browser';
  after:  N, Ctrl+click and u / Shift+U do nothing. Kept in this browser';
- viewer/index.html
  before: ver the image. Off: the button is hidden and no AF history is requested. Display only, feeds no score
  after:  ver the image. Off: the button is hidden. Display only, feeds no score
- viewer/index.html
  before: s pauses while it runs and resumes after. Nothing is saved but the result`;
  after:  s pauses while it runs and resumes after`;
- viewer/index.html
  before: ${j.n}. Applies within a second or two; no reading changes.`);
  after:  ${j.n}. Applies within a second or two; readings stay the same.`);
- viewer/index.html
  before: 200 || !j.ok) return toast(j.error || `Neural networks: HTTP ${code}`, true);
  after:  200 || !j.ok) return toast(j.error || `Subject detector: HTTP ${code}`, true);
- viewer/index.html
  before: toast(on ? 'Neural networks on: T finds the subject candidates and its mask with them'
  after:  toast(on ? 'Subject detector on: T finds the subject candidates and their masks'
- viewer/index.html
  before: : 'Neural networks off: models unloaded; T follows a dragged box with the Template Tracker, no subject mask');
  after:  : 'Subject detector off: models unloaded. T follows a dragged box with the Template Tracker, with no subject mask');
- viewer/index.html
  before: : the rating buttons and keys are hidden (your ratings are kept)');
  after:  : the rating buttons and keys are hidden');
- viewer/index.html
  before: nfirm('Subject recognition can take a lot of time and might not produce the best subject masks. Are you sure you want to proceed?'))
  after:  nfirm('Subject recognition can take a long time and may produce poor subject masks. Continue?'))
- viewer/index.html
  before: t frame (Auto-advance, Settings)' : ''}. Marks only; nothing is copied.">${SVGI('ic-pick')}Pick${KL('
  after:  t frame (Auto-advance, Settings)' : ''}.">${SVGI('ic-pick')}Pick${KL('
- viewer/index.html
  before: icked). Frames already there are skipped, a different file of the same name is never overwritten (you are offered a numbered name, NAME (1).CR3); progress shows in the top bar, Esc cancels">Copy picks…${KL(
  after:  icked). Frames already there are skipped. A different file of the same name is never overwritten; you are offered a numbered name, NAME (1).CR3. Progress shows in the top bar and Esc cancels">Copy picks…${KL(
- viewer/index.html
  before: if (!h.requestFullscreen) { toast('This browser has no full screen API.', true); return; }
  after:  if (!h.requestFullscreen) { toast('Full screen is not available in this browser.', true); return; }
- viewer/log.html
  before: } catch (e) { $('#info').textContent = 'viewer not reachable'; }
  after:  } catch (e) { $('#info').textContent = 'The viewer cannot be reached.'; }
- web/app/backend.js
  before: ly: { unavailable: 'no subject reading: the browser version has no subject detector', backend, asked, library: t
  after:  ly: { unavailable: 'no subject reading: subject detection is not available in the browser', backend, asked, library: t
- web/app/backend.js
  before: ${path} is not available in the browser version yet` }, 404);
  after:  ${path} is not available in the browser yet` }, 404);
- web/app/backend.js
  before: is of every frame, kept in this browser for this version of Magpie, so a folder opened again is not analysed again. ' +
  after:  is of every frame, kept in this browser so a reopened folder is not analysed again. ' +
- web/app/backend.js
  before: 'Reset: the results are dropped and the open folder is analysed again from the start',
  after:  'Reset drops the results and analyses the open folder again from the start.',
- web/app/backend.js
  before: det: { mode: 'off', reason: 'not in the browser version yet' },
  after:  det: { mode: 'off', reason: 'not available in the browser yet' },
- web/app/backend.js
  before: || '')) { r.why = 'the Alias Map is not in the browser version yet'; r.state = 'off'; }
  after:  || '')) { r.why = 'the Alias Map is not available in the browser yet'; r.state = 'off'; }
- web/app/backend.js
  before: ync '/api/root/prepare'() { return json({ state: 'idle', folders: 0, total: 0, done: 0, skipped: 0, errors: [] }); },
  after:  ync '/api/root/prepare'() { return json(this.prepareState()); },
- web/app/backend.js
  before: R PQ/i.test(fr.note || '')) out.note = 'No full-size JPEG in this file (HDR PQ): the image is shown at preview scale, so it does not compare with the swatches at 100 %, and t
  after:  R PQ/i.test(fr.note || '')) out.note = 'This file has no full-size JPEG (HDR PQ). The image is shown at preview scale, so it does not match the swatches at 100 %, and t
- web/app/backend.js
  before: .workers(), ok: false, error: 'workers: only the count is in the browser version' });
  after:  .workers(), ok: false, error: 'workers: Auto is not available in the browser' });
- web/app/boot.js
  before: ) => setTimeout(() => no(new Error('the Service Worker did not take the page; reload it')), 10000))]);
  after:  ) => setTimeout(() => no(new Error('the page did not finish loading; reload it')), 10000))]);
- web/app/copypicks.js
  before: ) => null)))) return toast('That folder is, holds or sits inside a photo folder. Choose anothe
  after:  ) => null)))) return toast('That folder overlaps a photo folder. Choose anothe
- web/app/copypicks.js
  before: if (job) return toast('A copy of picks is already running (Esc cancels it)');
  after:  if (job) return toast('A copy is already running. Esc cancels it.');
- web/app/copypicks.js
  before: if (!list.length) return toast('No picked frames in this folder: P picks a frame');
  after:  if (!list.length) return toast('No frames are picked in this folder. P picks a frame.');
- web/app/copypicks.js
  before: icked CR3 files into a folder you choose; a file already there is skipped, another file of the same name gets a numbered name. No hotkey';
  after:  icked CR3 files into a folder you choose. Files already there are skipped; a different file with the same name gets a numbered name.';
- web/app/copypicks.js
  before: nst zipTip = 'Download the picks as one .zip file (not compressed: it opens at once). No hotkey';
  after:  nst zipTip = 'Download the picks as one uncompressed .zip file.';
- web/app/copypicks.js
  before: canFs ? copyTip : 'Needs Chrome or Edge. No hotkey', files: 'Download each picked CR3 file; the browser may ask once to allow several downloads. No hotkey', zip: zipTip,
  after:  canFs ? copyTip : 'Needs Chrome or Edge.', files: 'Download each picked CR3 file. The browser may ask once to allow several downloads.', zip: zipTip,
- web/app/copypicks.js
  before: names of the picked files, one per line. No hotkey', script: 'Download a script that copies the picks from a folder to another: ' + (win ? 'magpie-picks.cmd SRC DEST' : 'sh magpie-picks.sh SRC DEST') + '. No hotkey',
  after:  names of the picked files, one per line.', script: 'Download a script that copies the picks from one folder to another: ' + (win ? 'magpie-picks.cmd SRC DEST' : 'sh magpie-picks.sh SRC DEST') + '.',
- web/app/copypicks.js
  before: sidecars (picks 1 star, heroes 2 stars) to put beside the CR3 files, for Lightroom, darktable and others; a sidecar of the same name there would be replaced. No hotkey' };
  after:  sidecars (picks 1 star, heroes 2 stars) for Lightroom, darktable and similar tools. Put them beside the CR3 files; sidecars of the same name there are replaced.' };
- web/app/cull.js
  before: atch(() => null)))) return 'That folder is, holds or sits inside a photo folder. Choose anothe
  after:  atch(() => null)))) return 'That folder overlaps a photo folder. Choose anothe
- web/app/cull.js
  before: ['type a full path below or press B to browse.', 'press B to choose a folder.'],
  after:  ['Type a full path below or press B to browse.', 'Press B to choose a folder.'],
- web/app/folders.js
  before: oad: 'Open this folder as a local upload in an isolated environment. Files are not sent anywhere. Not kept after a reload: open it again and its picks come back.',
  after:  oad: 'Open this folder as a local upload. Files stay on this computer. The browser forgets the folder after a reload; open it again to get your picks back.',
- web/app/folders.js
  before: r it for the next visit. Chrome refuses some folders (anything under /run, where Linux mounts drives, and the home, Desktop, Documents and Downloads folders themselves): use Open folder via Upload for
  after:  r it for the next visit. Chrome refuses folders under /run (where Linux mounts drives) and the home, Desktop, Documents and Downloads folders themselves. Use Open folder via Upload for
- web/app/folders.js
  before: ELP = ' Open folder via Upload hands the folder to this browser tab the way an upload form does, but nothing is sent: Magpie reads the files here, on this computer. ' +
  after:  ELP = ' Open folder via Upload gives the folder to this browser tab like an upload form, but nothing is sent. Magpie reads the files on this computer. ' +
- web/app/folders.js
  before: ' Use it for folders Chrome will not open directly (USB drives and cards on Linux, under /run) and in browsers without folder access. The browser asks you to confirm, and forgets the folder after a reload; your picks come back when you o
  after:  ' Use it for folders Chrome cannot open directly (USB drives and cards on Linux, under /run) and in browsers without folder access. The browser asks you to confirm and forgets the folder after a reload. Your picks come back when you o
- web/app/folders.js
  before: other(way)).replace('\u{2026}', '') + '. No hotkey' : ' No hotkey');
  after:  other(way)).replace('\u{2026}', '') + '.' : '');
- web/app/folders.js
  before: other(way)).replace('\u{2026}', '') + '. No hotkey';
  after:  other(way)).replace('\u{2026}', '') + '.';
- web/app/folders.js
  before: way); b.title = ob ? ob.title : TIP[way] + ' No hotkey'; } };
  after:  way); b.title = ob ? ob.title : TIP[way]; } };
- web/app/folders.js
  before: d' ? 'Open this folder as a local upload in an isolated environment. Files are not sent anywhere.' : 'Open the folder with you
  after:  d' ? 'Open this folder as a local upload. Files stay on this computer.' : 'Open the folder with you
- web/app/folders.js
  before: ow.toast && window.toast('Drop a folder (not single files) to open it', true);
  after:  ow.toast && window.toast('Drop a folder to open it. Single files do not open.', true);
- web/app/librows.js
  before: ort const RGD_WHY = 'Burst Registration runs in the native viewer only';
  after:  ort const RGD_WHY = 'Burst Registration is not available in the browser';
- web/app/libview.js
  before: throw new Unavailable('the library measures the AF box of single-box frames; this frame has ' + what);
  after:  throw new Unavailable('only single-box frames have an AF box to measure; this frame has ' + what);
- web/app/logboot.js
  before: b.title = 'Export: save the chosen session as a JSON-lines file (the log is kept in this browser only)';
  after:  b.title = 'Save the chosen session as a JSON-lines file. The log is kept in this browser.';
- web/app/magpiefolder.js
  before: er ' + wait.name + ' needs your OK again; picks go to this browser until
  after:  er ' + wait.name + ' needs your OK again. Picks go to this browser until
- web/app/magpiefolder.js
  before: Click to change, export or import picks. No hotkey';
  after:  Click to change, export or import picks.';
- web/app/magpiefolder.js
  before: textContent = it.label; b.title = it.tip + ' No hotkey';
  after:  textContent = it.label; b.title = it.tip;
- web/app/magpiefolder.js
  before: 'Keep picks in a folder on this computer: they stay when this browser\u{2019}s data is cleared, and another browser can use
  after:  'Keep picks in a folder on this computer. They survive clearing browser data, and another browser can use
- web/app/magpiefolder.js
  before: el: 'Keep picks in this browser', tip: 'Stop using the Magpie folder; the picks come along. The folder and its file stay as they are.', run: toBrowser });
  after:  el: 'Keep picks in this browser', tip: 'Move your picks from the Magpie folder into this browser.', run: toBrowser });
- web/app/magpiefolder.js
  before: bel: 'Reconnect folders\u{2026}', tip: 'The remembered folders the browser has not allowed again yet (' + waiting.map(r => r.name)
  after:  bel: 'Reconnect folders\u{2026}', tip: 'Folders that need your OK again (' + waiting.map(r => r.name)
- web/app/magpiefolder.js
  before: tip: 'Add the picks of an exported file; they replace marks of the same files.', run: import
  after:  tip: 'Add the picks of an exported file. They replace existing marks on the same files.', run: import
- web/app/magpiefolder.js
  before: () => null))) return toast('That folder is, holds or sits inside a photo folder. Choose anothe
  after:  () => null))) return toast('That folder overlaps a photo folder. Choose anothe
- web/app/magpiefolder.js
  before: ton class="x" title="Forget this folder. No hotkey">\u{00d7} ';
  after:  ton class="x" title="Forget this folder.">\u{00d7} ';
- web/app/magpiefolder.js
  before: he browser again for each ticked folder. No hotkey';
  after:  he browser again for each ticked folder.';
- web/app/magpiefolder.js
  before: t.querySelector('.later').title = 'Close; the Magpie folder button in the top bar offers this again. No hotkey';
  after:  t.querySelector('.later').title = 'Close. The Magpie folder button in the top bar offers this again.';
- web/app/magpiefolder.js
  before: >Choose a Magpie folder on this computer for your picks, or keep them in this browser for now. <
  after:  >Choose a Magpie folder on this computer, or keep your picks in this browser for now. <
- web/app/magpiefolder.js
  before: s are kept in this browser. Export them from the Magpie folder button in t
  after:  s are kept in this browser. Export them with the Magpie folder button in t
- web/app/magpiefolder.js
  before: Keep picks in a folder on this computer. No hotkey'; go.onclick = () => choose()
  after:  Keep picks in a folder on this computer.'; go.onclick = () => choose()
- web/app/magpiefolder.js
  before: later.title = 'Picks stay in this browser; the Magpie folder button in the top bar changes it later. No hotkey';
  after:  later.title = 'Keep picks in this browser. The Magpie folder button in the top bar changes this later.';
- web/app/pool.js
  before: when idle, so a job in flight finishes.
  after:  when idle, so a job in flight finishes. While the tab is hidden
- web/app/pool.js
  before: n = Math.max(1, Math.min(CPUS,
  after:  this.size = Math.max(1, Math.min(CPUS,
- web/app/unported.js
  before: const NOTE = 'Not in the browser version yet. ';
  after:  const NOTE = 'Not available in the browser yet. ';
- web/app/unported.js
  before: HTML('beforeend', ' not in the browser version yet ');
  after:  HTML('beforeend', ' not available in the browser yet ');
- web/app/unported.js
  before: st === 'function' ? toast(name + ': not in the browser version yet') : null);
  after:  st === 'function' ? toast(name + ': not available in the browser yet') : null);

