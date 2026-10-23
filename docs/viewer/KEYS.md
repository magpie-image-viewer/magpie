# Magpie viewer key reference

This reference is taken from `onKey` and `cullKey` in `viewer/index.html`, and from the mouse handlers in `setupUI`, `setupStage`, `setupStrip` and `setupCull`. Press `?` in the viewer (or click the *?* button) for the built-in help table. That table is shorter than this page; see [Differences from the built-in help](#differences-from-the-built-in-help).

General rules:

- Keys are case-sensitive: they match the character the key produces (`KeyboardEvent.key`). `b` and `B` (Shift+B) do different things. Letter keys go by Shift only, so Caps Lock changes nothing: `b` stays `b`.
- Keys with Ctrl, Alt or Meta held are ignored, so browser shortcuts keep working. (Shift+click and Alt+click on the image are mouse gestures, not keys; see [Viewer mode](#viewer-mode).)
- Keys are ignored while the *Show* filter list, the blur-scale reference list or a text field has the focus. The reference list gives the focus back after a choice.
- While the copy dialog is open, it takes every key (see [Copy dialog](#copy-dialog)).

## Both modes

The rating keys (1 to 7, Delete) and Shift+click work only with *Rating tools* switched on in the settings (`o`; off for a new user, on when the ratings file already holds a rating). With it off they do nothing, the rating buttons are hidden and the key help leaves them out; see [USER-GUIDE.md](USER-GUIDE.md#settings).

A rating is one optional grade (keys 1 to 3) plus any set of situation tags (keys 5 to 7). A grade key sets the grade or replaces the one you gave, and keeps the tags; pressing it again changes nothing (with Auto-advance on, the image view still moves to the next frame). A tag key switches its tag on or off and keeps the grade and the other tags. The first key on a frame with no rating, or with a scale v1 rating, starts a new scale v2 rating. See [USER-GUIDE.md](USER-GUIDE.md#rating-frames) for what the grade means with each tag.

| Key | Action |
|---|---|
| `?` | Show or hide the help table. |
| `\` | Reset display exposure to neutral (0.0 EV). |
| Esc | Close the open layer, one per press: the help table, the settings page, the Options menu, the Filter panel or the EXIF editor. With none open, Esc does what the mode's table below says (so Esc with the Options menu open does not also leave the viewer). |
| `o` | Open or close the settings page (see [USER-GUIDE.md](USER-GUIDE.md#settings)). |
| `f` | Full screen on or off (the browser's full screen; remembered). The top bar floats over the image; every bar fades after about 2 s and returns on a mouse move or a key; the top bar stays while something is loading. The sharpness card stays hidden in blind mode. If the browser wants a click to re-enter after a reload, a hint appears. Also the *Full* button in the top bar. |
| PageDown | First frame of the next burst. |
| PageUp | First frame of this burst; if already there, first frame of the previous burst. |
| `b` | Next best-of-burst frame (★). |
| `B` (Shift+B) | Previous best-of-burst frame. |
| Home / End | First / last frame. |
| `s` | Subject display: each press goes to the next state, off, box (a thin, lightly dashed box without fill), outline (the mask outline with hatching, the default), then off again. Remembered in the browser; a toast names the new state. Same choice as *Subject display* in Settings and the button in the image tools. It works in both rating modes: the subject is drawn in its own colours when the Subject is the rating target (`m`) and in thin gray when the AF box is. |
| `a` | AF box overlay on or off: the camera's AF box, in its level colour when the AF box is the rating target and in thin gray dots when the Subject is (`m`); the subject has its own key (`s`). It also shows or hides the in-focus points of frames without tracking. It only draws or hides the box: the follow target is not affected, and following the AF box works with the box hidden. |
| `e` | EXIF readout in the top-left corner of the image (viewer) and of the preview (browse mode). Cycles off → basic (file, capture time, frame in burst) → shooting (+ focal length, shutter, aperture, ISO, exposure compensation, lens, body) → settings (+ exposure mode, metering, white balance, drive, shutter type, IS, quality, RAW bit depth, AF mode, area, subject, Servo case, picture style, noise reduction; on an R5 Mark II also the camera burst number, extender, IS mode, AF subject, temperature, power-on, lens drive counts) → off. Remembered. In Split Compare both frames show it (A at the upper left, B at the upper right) and one press cycles both. See [USER-GUIDE.md](USER-GUIDE.md#the-exif-readout). |
| `Shift+E` | Edit the EXIF readout: reorder, hide, set levels, add line breaks. Done or Esc closes it. See [USER-GUIDE.md](USER-GUIDE.md#edit-the-readout). |
| `h` | Show or hide the focus scores (blind rating). |
| `m` | Rating mode: cycle *AF box*, *Subject*, *Auto* (remembered; *Auto* is the default). *Auto* rates each frame on its Subject reading when it has one, else on the AF box; a burst whose AutoSubject trace is partial uses the AF box on every frame. Zoom and follow go to the target each frame is rated on. The Rating button in the image tools is two-state like Follow: Auto has a plain border and lights the target the frame on screen is rated on (it changes from frame to frame); a fixed *AF box* or *Subject* has an amber border. Both readings are always measured, so the values do not change when you press `m`; with the *AutoSubject* button in the top bar on (default off) a subject is selected in every burst by itself in any mode; see [USER-GUIDE.md](USER-GUIDE.md#rating-mode-and-subject-source)). |
| `d` | Motion view on or off (remembered): the Blur Meter's tiles on the image, each with a stroke along its motion direction as long as the blur in full-size pixels, coloured by level, with a legend and a scale bar. It rates the AF box, or the subject in Subject mode (`m`). Hidden with the scores (`h`). Only with *Motion measurements* on (Settings, *Experimental*, off by default); otherwise the key does nothing and is not listed in the key list. Same as the *Motion* button in the image-control bar (and in **Options**). See [USER-GUIDE.md](USER-GUIDE.md#the-motion-view). |
| `n` | Experimental, off by default (Settings, *Experimental*, *Pan Diff overlay*; with it off the key does nothing): Pan Diff overlay: the pan arrow, the moving blobs with their id and the track of a seeded target on the main image, for the burst of the frame. View only. Same as the *Pan Diff* button. See [USER-GUIDE.md](USER-GUIDE.md#the-pan-diff-overlay). |
| `Shift+M` | Same as `n`: the Pan Diff overlay on or off (experimental; with the switch off the key does nothing). |
| `Ctrl+click`, `Ctrl+drag` | With the experimental Pan Diff overlay on: place a User Anchor on this frame (click: the blob or subject box under it, else a default box; drag: your own box). The motion target then follows it both ways. `Cmd` works like `Ctrl` on macOS. Shift+click and Alt+click stay the in-focus mark. |
| `Shift+N` | With the experimental Pan Diff overlay enabled: add the residual map of the frame as an inset of the Pan Diff overlay (turns the overlay on). |
| `1` | Needs *Rating tools* on (`o`; off on a fresh ratings file), as do keys 2 to 7 and Delete. Grade *Sharp*: blur at most 1.5 px at 100 % (scale v2; see [USER-GUIDE.md](USER-GUIDE.md#rating-frames)). |
| `2` | Grade *Slight*: blur 1.5–3 px. |
| `3` | Grade *Soft*: blur more than 3 px. |
| `5` | Tag *Motion* on or off. |
| `6` | Tag *Wrong part in focus* on or off. |
| `7` | Tag *No subject* on or off. |
| Delete | Clear your rating: grade, tags and in-focus point. |
| `r` | Blur-scale panel on or off (remembered). It shows in viewer mode only. |
| `R` (Shift+R) | Use the current frame as the blur reference of its burst, and show the panel. Other bursts keep their own reference. |
| Shift+G | Follow: Registered on, with zoom: the zoom goes to target fit on the frame's registered crop (the 480 px of scene that Burst Registration aligned across the burst), and ← and → keep the view pinned to each frame's crop, so the subject stays put. The fit size is the AF box's, not the crop's: the frame's AF box size centred on the registered point fills about 80 % of the view (at most 250 %), so it zooms in no further than the AF box fit of the same frame. A zoom of your own (wheel, `x`) leaves the fit (the *registered crop fit* label goes): ← and → then keep your zoom level and only re-centre on the crop; `z` or choosing Registered again fits it once more. Again: back to Auto. With no burst mate, or with Burst Registration off, it says why and does nothing. The crops are centred on the subject box (the selected subject, else the detector box; label *anchor: subject*), else on the AF box (*anchor: AF box*); the subject anchor registers the burst again on demand, in memory, display only, and changes no score. A row of tiny bars along the bottom inner edge of the crop (cut to the image area, so it never sits under the toolbars), one per frame in capture order, selects a frame by click: the colour is the level, the height follows x_rel, the outlined bar is the current frame, a white dot marks the reference, and a hatched grey bar is a frame that did not register (the view holds at the reference crop), and a dim dotted empty bar is a frame the registration pass has not reached yet (its tip says *Registration pending*). The bar row moves out of the way of the zoom navigator (to its right, else above it). The bars show only on the zoomed image, not at fit. The hover tip of a bar gives the frame name, the score, the level, the crop shift against the reference frame in sensor px, x_rel and, for a frame that did not register, the reason. With a subject anchor the bars are still those of the AF-box registration, and the tips say so. Hidden scores (`h`) hide the bars. In browse mode it opens the viewer. Same as the *Follow* target Registered (`l`). Display only (`GET /api/lineup`).
| `g` | Focus map on or off (prototype): the C++ library's p of every 512 px chunk of the whole frame, drawn over the image (red soft, green sharp, the number is 100 p; a white frame marks the sharpest chunk). A note in the top bar says how sharp the sharpest chunk is, how far it is from the AF box and the p of the AF box's chunk. Computed on demand (`GET /api/focusmap`, about 0.3 s per 45-megapixel frame on 8 threads with the library); display only, it changes no level. In browse mode it opens the viewer with the map on. |
| `t` | Select a subject on the current burst: drag a box around it or click a numbered candidate (the Subject Detector's, plus the Pan Diff motion blobs when the experimental Pan Diff overlay is on). The burst tracker (`k`) follows it forward and backward through the burst and the levels, p and ranks come from it. In browse mode it opens the viewer. From the *AF box* rating mode, the rating mode switches to *Auto* by itself when the track is done (`m`, Esc or a failed track cancels that; no subject found: it stays). In *Subject* or *Auto* the mode does not change. |
| `T` (Shift+T) | Clear the tracked target of the current burst (tracked.json): burst levels and ranks revert to stored AF-box ones. |
| `k` | Cycle the burst tracker: Automatic, Detector Tracker, Template Tracker, and, only with the experimental Pan Diff overlay on, Landmark Tracker and Pan Diff Motion Tracker. A tracker that cannot run here or is switched off in Settings is skipped. The list is the same before and after Settings opens. Remembered in browser settings. |
| `v` | Library view on or off: what the C++ sharpness library analysed (the AF box, or in the Subject mode after a selection with `t` the selected subject) and why it scored as it did (see [USER-GUIDE.md](USER-GUIDE.md#the-library-view)). In browse mode it opens the viewer with the view on. Turning it on closes Split Compare (a toast says so). Not remembered across reloads. |
| Up / Down, Esc | Library view open: Up and Down select the previous or next row of the Algorithms panel (the area that algorithm measured is outlined on the image and the rest is dimmed); A selected row paints its picture or measurement map at once; Esc clears the selection (a second Esc closes the viewer as before). `Z` zooms to the selected row's area. Left and Right still step frames. When the panel has no rows, Up and Down step frames as usual. |
| Shift+V | Match view (library view open, not On image): zoom and pan the main image to the crop's region at the crop's scale, or fit the region when it is bigger. |
| `c` or `C` | Twice within half a second: copy the current frame into the last used folder, without the dialog (if nothing was copied yet, the dialog opens). Once: open the copy dialog (after half a second). |
| `p` | Mark the frame as picked (again: clear the mark). A mark only: nothing is copied or moved. The marks are kept by the server in the persistent cache, per folder (they survive a reload, another browser and a restart), and the *Show* filter has *Picked*, *Rejected* and *Unmarked*. In the image view a mark moves on to the next frame (*Auto-advance* in Settings, on by default; clearing a mark stays on the frame). |
| Shift+P | Copy picks: copy every picked frame of the folder into a folder you choose (the copy dialog's folder list), in one background batch. Frames already in the folder are skipped; a different file of the same name there is never overwritten and counts as its own skip, and at the end a dialog offers to copy those under numbered names, `NAME (1).CR3`. Progress shows in the top bar, and the result is one line, `Copied X, skipped Y (already there), skipped Z (exists, different file), failed W` (the second skip only when it happened). Esc (or *Cancel copy* in the dock) cancels; frames already copied stay. |
| Shift+X | Mark the frame as rejected (again: clear the mark). A mark only: nothing is deleted. |
| Shift+H | Make the frame the hero of its burst: the card on top of its stack in the Stacks view (again: remove). Without a hero the best frame (rank 1) is the hero while scores are shown. |
| Shift+D | The dock under the image: each press goes to the next state, culling and rating, rating only, culling only, hidden (remembered). Same as the *Dock* button in **Options**. |
| Shift+S | RAW view (experimental): cycles the full-size image between the camera JPEG, the RAW rendered from the sensor data (full decode) and the same with the View Pass (light denoise and sharpen); the RAW views use the Exposure Tone (a fixed curve anchored to the exposure of the shot, shown in the badge); a stored pruned value reads as RAW. A RAW source uses the full-size image at every zoom, shows a corner badge (*RAW*, *RAW + pass*, or *JPEG (no RAW: reason)* when the file cannot be rendered; *lossless* is added when Settings > Browser > Lossless full view is on), and is remembered in this browser. A frame switch shows the embedded preview first and swaps the RAW render in when it is ready. Thumbnails and the preview stay the camera's. In Split Compare, B follows the same source. Same as the *RAW view* button of the image-control bar. |

## Browse mode

| Key or mouse | Action |
|---|---|
| ← / → | Previous / next frame. |
| ↑ / ↓ | The thumbnail visually above / below (by screen position, across burst headers). |
| Enter | Open the viewer. With a button, link or summary focused, Enter activates that control instead. |
| `j` | Stacks (the default) or Sections (remembered): Stacks shows one card per burst, with its hero frame on top; Sections shows every frame under the burst headers. In Stacks the arrows move between cards (← / → along a row, ↑ / ↓ across rows) and Enter opens the card's hero frame. Same as the *Stacks* and *Sections* buttons. |
| Click a thumbnail | Select it. |
| Double-click a thumbnail | Open the viewer. |
| Click a stack card (Stacks) | Select the card's hero frame; double-click opens it. |
| Click the preview (left column) | Open the viewer. |
| Click a burst header | Jump to the burst's best frame, or its first frame when it has none. |
| Click a folder in the tree | Open the folder. |
| Rating buttons (preview summary) | Same as keys 1 to 7, except that a click on the grade you gave removes the grade (the tags stay). *clear* is the same as Delete. |
| Blur-scale panel | Reference list: a sharp frame of the folder or one of four patterns. *Use frame* is the same as Shift+R, *Auto* drops your reference, *×* is the same as `r`. |

## Viewer mode

| Key or mouse | Action |
|---|---|
| → / Space / ↓ | Next frame. |
| ← / Backspace / ↑ | Previous frame. |
| Esc or Enter | Back to browse mode. While the burst tracker waits for a seed (`t`), Esc cancels the seed selection instead. While Split Compare is on, Esc leaves it first. With a button, link or summary focused, Enter activates that control instead. |
| `q` | Split Compare on or off: the frame stays on the left of a draggable divider and a partner frame (the next frame of the list, at first) fills the right with the same zoom and pan. Same as the *Compare* button. Each half has a corner label (`A · file · #position`, `B · file · #position`; `#` is the frame's position in its burst, or the frame number counted from the press on a pre-capture burst) and the filmstrip marks the two frames with A and B. The EXIF readout (`e`, Shift+E) and the compact card of the AF panel (`i`) show for both frames, A at the upper left and B at the upper right, below the labels; one `e` press cycles both. A half too narrow for them shows none. Turning it on closes the library view (a toast says so). |
| `[` / `]` | In Split Compare: the previous / next frame as the partner (the B label and the filmstrip badge follow). With Split Compare off: step display exposure down / up by 0.5 EV (-2.0 to +3.0 EV). |
| `-` / `+` (or `=`) | Step display exposure down / up by 0.5 EV (-2.0 to +3.0 EV). Works in both normal and Split Compare view. |
| `\` or `0` | Reset display exposure to neutral (0.0 EV). Clicking the Exp chip in the HUD top bar also resets. |
| Alt+click or middle click on a thumbnail | Split Compare: that frame becomes B (a plain click still moves A). The B thumbnail has an amber outline and a B badge, A a white A badge; the tick strip under the image (filmstrip hidden with `w`) works the same. Picking A's own frame is refused with a toast. With Compare off in the image view, it opens Compare with that frame as B; in browse mode nothing happens. B is not saved: a page reload starts without it. |
| Shift+Q | Split Compare: link or unlink the two halves (same as the *Linked* button in the Compare bar). Linked: one pan and zoom for both. Unlinked: a click or the wheel over a half makes it the active one (outlined), and pan and zoom move only that half. Linking again keeps the offset between the halves. |
| Shift+Z | Split Compare: reset both halves to the next target, centred at the current zoom: *Subject* (the tracked subject box, else the AF zone), *Centre*, *AF zone*. Each press goes on to the next target (same as the *Reset* buttons in the Compare bar). Unlinked, `z` and `x` act on the active half. |
| `u` | Remove the User Anchor of this frame. |
| `Shift+U` | Remove all User Anchors of the burst. |
| `i` | AF panel: each press goes to the next state, hidden, compact, extended, then hidden again (remembered; an older setting of on reads as extended, off as hidden). Hidden is the image alone. Compact is a two-line semi-transparent card at the upper right of the image (the EXIF readout is at the upper left; in Split Compare each half has its own card, A at the upper left, B at the upper right, unless the panel is hidden): the level colour, name and score, then the motion blur (`≋ 14 px` and a stroke along its direction, `?` when weak) and the source of the level (AF box, Subject, tracked, AF box (no subject)); no level and no P with the levels hidden (h). Extended is the full panel on the right. Compact and extended bring the image tools column with them until you use `y`; the filmstrip is separate (`w`). In a window narrower than 900 px it opens and closes the AF panel as an overlay instead, and `Esc` closes the overlay. |
| `Shift+I` | Zoom navigator on or off (viewer mode, remembered, on by default): a small picture of the whole frame at the lower left of the image with a rectangle for the visible part. It shows only while the view is zoomed beyond fit, and not beside the library view. A click on it (a press that does not move, inside the rectangle too) centres the view there, a drag moves the rectangle (pans), the wheel zooms by the main view's step around the spot (the spot becomes the centre). It follows every zoom, pan, frame change and window resize. In an unlinked Split Compare it follows the active half (rectangle white for A, blue for B). Same as the *Zoom navigator* setting. |
| `w` | Filmstrip on or off (viewer mode, remembered, on by default). It does not depend on the AF panel (`i`); the *Strip* button in **Options** and the *Filmstrip* setting do the same. |
| `y` | The image tools column at the left of the image: each press goes to the next state, hidden, compact (icons), extended (icons with the name and the hotkey of each button; the column is about 190 px wide and the image area is that much narrower), then hidden again. The state is remembered. Its buttons' keys work in every state. Also the *Tools* button in the top bar. |
| `z` | Cycles three zooms: Fit, then target fit (the followed target, the Subject or the AF box, fills about 80 % of the view, at most 250 %; skipped when there is no target or it would zoom in by less than 5 %), then 100 % centred on the target (the image centre with no target), then Fit again. The top-bar chip and the *Zoom* rail button name the step: `fit 17%`, `subject fit 64%` or `AF box fit 64%`, `100%`. A zoom of your own (wheel, `x`) leaves the cycle; the next `z` goes to Fit. Your saved zoom is not touched. Target fit and 100 % stay in their step when you move to another frame (target fit is fitted again to the new frame's target, so a bigger or smaller subject still fills about 80 % of the view; 100 % stays 100 %); only a zoom of your own goes back to the saved zoom on a frame switch. The target is: by default the AF box (on a frame without a single AF box, such as one with many in-focus points, nothing moves); in the Subject mode or with the Subject followed, the selected subject, or the AF box when the frame has none (see `l`). |
| `x` | 200 % at the image centre. |
| `l` / `Shift+l` | Follow has an Auto state: the zoomed view follows whatever Rating (`m`) uses. In Auto, `l` sets an override to the target Rating does not use (the AF box or the Subject, the selected subject of `t`, else the detector's box of the source in use) and re-zooms onto it; the cycle is fixed: Auto, the other target, Registered, Auto (a target that does not exist for the frame is skipped); both keys do the same. On a burst with no subject the Subject step is skipped silently (Auto, Registered, Auto); the button is greyed, and `l` says why, only when neither the Subject nor Registered exists for the frame. At fit the view zooms onto the new target at your saved zoom (else the zoom where the target fills about 80 % of the view, at most 250 %); when zoomed it keeps its zoom level and re-centres. The rail button *Follow* stands right under *Rating* and shows the target (the AF box icon or the Subject icon lit, as in the Rating button); in Auto a small tie joins the two buttons and the extended rail says *Auto · AF box* or *Auto · Subject*, an override breaks the tie, gives the button an amber border and says *Follow: AF box* or *Follow: Subject*; its tip says why the view is held. The view re-centres on the target as you move to another frame; `m` clears an override (back to Auto, which follows the new rating mode); the automatic switch to Subject at the end of a `t` or AutoSubject pass does not (an AF box, Subject or Registered choice stays, and Registered re-anchors on the new subject). Where the tracker lost the subject or it left the frame, the view stays where it was; the same while the tracker runs or the subject of a frame loads; the Subject is followed again where the track resumes, and clearing the subject (`Shift+t`) leaves the choice as it was. A zoom (wheel, click) or pan away from the target keeps what you zoomed onto instead, at your zoom level: a subject there (for example the bird next to an AF box on a leaf) is followed from frame to frame, anything else keeps its image position, until you zoom or pan back onto the target, press `l` or `z`, or switch the rating mode. `l` no longer switches following off; pan away to hold a position. On a frame without a single AF box (many points, no tracking) the view keeps its image position and zoom level. The override is remembered (an older *Track* choice becomes Subject); Auto is the default. A burst with no subject follows the AF box. |
| `l` / `Shift+l`, Registered | The cycle from any state is Auto, the other of AF box / Subject (the one Auto is not following), *Registered*, Auto. *Registered* zooms on the frame's registered crop (see Shift+G); it is greyed, with a tip, while Burst Registration is off or the frame has no burst mate. It is never remembered: a reload starts on Auto. |
| Click at fit | With a target and no saved zoom: the same as `z`. With a saved zoom: that zoom at the click point. Without a target: 100 % at the click point. |
| Click when zoomed | Fit. |
| Drag | Pan. A movement of more than 5 px is a drag, not a click. |
| Mouse wheel on the image | Zoom around the cursor, up to 8x. The zoom you reach (wheel or `x`) is saved and used by the next zoom-in and by every frame switch; fit keeps it, and it is remembered by the browser. Zoomed onto the AF box or a subject box away from its centre, the view keeps that offset (a fraction of the box size) from frame to frame; `l` or `z` centres it again. |
| Click a filmstrip frame | Go to that frame. |
| Mouse wheel on the filmstrip | Scroll the filmstrip. |
| Click a filmstrip burst label | Go to the burst's best frame (only when scores are shown), else its first frame. |
| *Focus distance* button (filmstrip, right) | Focus-distance trace per burst on or off (on by default, remembered). |
| Shift+click on the image | Mark the part of the frame that is in focus (for *Wrong part in focus* or *No subject*), in full-resolution image pixels. Works at fit and when zoomed, does not zoom or pan, and replaces an earlier mark. On an unrated frame it only shows a hint: rate first. A Shift+click within 14 px of the mark removes it. |
| Alt+click on the image | Same as Shift+click. Many Linux window managers take Alt+click (window move) before the page sees it; use Shift+click there. |
| Rating buttons (AF panel) | Same as keys 1 to 7, except that a click on the grade you gave removes the grade (the tags stay). *clear* is the same as Delete. |
| *What the library sees* (AF panel) | Same as `v`. |
| Library view buttons | A vertical column of icon buttons at the left of the view; wide windows also show the labels. Hover a button, or focus it with Tab, for a popup that says what it does. The *Algorithms* panel at the top of the explanation column: a click on a row selects it (a second click clears it); the small *?* button at the right end of a row (click only, no hotkey) shows or hides a short explanation of that row without selecting it. *Tiles*, *Edges*, *Points*, *Alias Map* and *Noise map*, *Noise blocks* (in the header of each explanation card): layers on or off. *Side by side* (default): the main image on the left, the view on the right; drag the divider to resize. *Full*: the view over the whole image area. *On image*: draw the layers on the main image (zoom and pan as usual). *Details* (on image only): the explanation column on or off. A selected Algorithms row paints its own picture or measurement map inside its outline at once (hidden while the scores are hidden); there is no Heat switch. *Help*: a help card that explains the buttons, layers, colours and numbers. *×* (in the header): same as `v`. The layers are not remembered: every load starts with them off. |

## Pair Rating page

Opened from Settings, Experimental, *Pair Rating · page*.

| Key | Action |
|---|---|
| Left arrow, 1 | The left crop is sharper. |
| Right arrow, 2 | The right crop is sharper. |
| Down arrow, 3 | Cannot tell. |
| U, Backspace | Undo the last pick. |
| M, then 1 or 2 (or the arrows) | Mark the left or right frame of the pair as motion blur; the same again takes the mark off. No judgement is stored; M or Esc cancels. |
| + , - | Zoom both crops in or out (1x to 3x, steps of 0.25; the *Zoom* slider in the top bar does the same). |
| S | Show or hide the strip of the burst's frames (sharpest in the middle; each frame has a level-coloured circle with a person (Subject) or AF-surround (AF box) glyph, grey when it has no level: clock = pending, crossed box = no target). |
| G | Gap pairs on or off (default on): rate a burst with a fixed number of judgements, ordered by Burst Octaves; the *Gap pairs* button's tip shows the count of the open set (6 by default, 9 in the top-4 sets). With 6: 3 range pairs that check the whole order (sharpest against softest, sharpest against the middle, the middle against the softest) and 3 close pairs among the sharpest frames that decide the keeper (1 against 2, 2 against 3, 1 against 3). A *top-4* set (`"gap": {"top": 4, "cap": 9}`) asks 9: the 3 range pairs and 6 close pairs among the sharpest 4 frames (1v2, 2v3, 1v3, 1v4, 2v4, 3v4; a pair the answers already imply is not asked). A validation set (mode `gapval`) asks 6 as 2 range pairs (best against worst and against the median by the mean rank of Fusion, Burst Octaves and Green Detail) and 4 decision pairs drawn where the three scorers disagree. The newer validation set (mode `gapval2`, 8 frames per burst) asks *settle the top 3 (up to 12)*: the same 2 range pairs, then the pairs that put your own top 3 in order (the top 3 follows your answers; a pair your answers already imply is not asked, a cannot-tell counts as an answer and is not asked again), then one repeat of an answered pair among them with the sides swapped, so the test-retest is on record. A re-judge item shows the Burst Octaves, Fusion and Green Detail scores in the review like the other modes; the pairs stay blind while you answer. The burst is then not fully rated: the answers are human pairs plus a check of the models' order. The *Rate fully* button (no hotkey) leaves it for the open burst; once a burst has classic judgements, G cannot turn Gap pairs on again for it (*Rerate* starts the burst afresh). |
| V | Review of the burst's crops, for a gap burst and a classic one, once the burst has a fit (it opens by itself after the last pair): cards with the crop, *You*, *Burst Octaves* and *Fusion* ranks, blur in px, a *disagree* toggle and a *skip* button. In the review: click a crop or Space = enlarge it (click or Esc closes the enlarged crop), arrows = move the selection, D = *disagree* on the hovered or selected card, K = *skip* the hovered or selected card, A = *Re-review*, Enter = order looks right (with cards marked: ask the pairs next to them first), U or Backspace = undo, Esc = skip (on a review you opened yourself, Esc only closes it and stores no row). The *sorted by* buttons (You, Burst Octaves, Fusion) have no hotkey. |
| K (in the review) | Skip the hovered or selected crop when it shows other content than the rest of the burst (another part of the bird, the branch), so you cannot rank it with the others. The card moves to the *Not comparable (different content)* tray under the grid; K on a card of the tray (*unskip*) brings it back. A skipped frame leaves your fit, the gap pairs (scores, ranks, range, sharp and validation pairs, and the cap count) and the agreement counts of Results; its old judgements stay in `picks.csv` and are ignored. The row is `skip` / `unskip` in the pick column (note `review`); the last row of a frame wins. At least two frames must stay. Works for gap, gapval and classic reviews. |
| A (in the review) | *Re-review*, enabled once a frame was skipped or unskipped since the last Re-review: asks the replacement pairs the gap rules now want among the frames left (a range pair whose best, worst or median frame was skipped is chosen again; the cap counts the judgements of the frames that stay), after scoring the frames left again, then shows the review again. When nothing is needed the review says so and stays. |
| Enter, Space (on the Preview) | Starts rating. The Preview is the first screen of a burst (Rank mode and set-file bursts alike): the crops in shot order with the file name only, no rank, no score. Nothing is written until you act. |
| K (on the Preview) | Skip the hovered or selected crop (it shows other content than the rest of the burst): no pair asks about it and it does not count, like K in the review; K on the card in the *Skipped* tray brings it back. Writes a skip row with the note `preview`. |
| X (on the Preview) | *Skip burst*: marks the whole burst not ratable (one `unratable` row with the note `preview`), asks no pair and opens the next ratable burst. Opening that burst again shows the not-ratable screen, where *Rate anyway* rates it. Not available once a pair was answered. |
| B, F (on the Preview or in the review) | Settle the whole burst with one verdict: B = *Burst Octaves is right*, F = *Fusion is right*. Every frame takes that model's rank and the grid shows the whole burst in that order, with no pair asked. Outside the review and the Preview B still opens the next burst. |
| Shift+Left, Shift+Right (verdict step) | Move the selected or hovered frame one place sharper or softer (the cards' ◀ ▶ buttons do the same). Moved frames get an outline; every other frame keeps the chosen model's rank. Arrows = move the selection, R = reset the moves, B / F = switch model (moves dropped), Space = enlarge, Enter = save the verdict (one row in `verdicts.csv`, the burst counts as finished), Esc = back to the Preview or the review. |
| *Neither is right* button | On the Preview it starts rating (the usual pairs); in the review it changes nothing and the review goes on. |
| P | Show or hide the Preview before each burst (the *Preview* button; default on, remembered in this browser). Esc on the Preview closes an enlarged crop and changes nothing else. |
| Enter (on the Burst done screen of Rank mode) | Opens the review of the crops in your order; V does the same. In Rank mode G does nothing (the burst is ranked by pairs) and R and S stay closed while you rate, so no order or score shows. |
| R | Show or hide the fit table (with Gap pairs, the agreement with Burst Octaves and the Fusion Score). |
| N | Show or hide the file names in the fit table. |
| E | Download the fit as CSV. |
| B | Open the next burst of the set that has no judgement yet and is not marked not ratable. |

The *Rerate* button has no hotkey: it needs two clicks.

## Copy dialog

While the dialog is open, every key goes to it (`cullKey`).

| Key or mouse | Action |
|---|---|
| `c`, `C` or Enter | Copy into the selected folder. With an empty list, go to the new-folder field. |
| ↑ / ↓ | Select the previous / next folder (wraps around). Leaves the new-folder field. |
| Home / End | First / last folder. |
| Tab | Go to the new-folder field; in the field, leave it. |
| `n` or `N` | Go to the new-folder field. |
| Enter in the new-folder field | Create the folder and copy into it. The field takes a full path, or a plain name for a folder next to the selected one. With an empty field, copy into the selected folder. |
| `b` or `B`, or click *Browse…* | Choose or create a folder in the desktop's folder dialog, then copy into it. |
| Delete | Remove the selected folder from the list (the folder itself is not touched). |
| Esc | Cancel. |
| Click a folder | Select it. |
| Double-click a folder | Copy into it. |
| Click outside the dialog | Close it. |

Typing in the name field works normally, including the letter `c`. Keys are ignored while a copy is in progress, except Esc.

## Image-control bar

In the viewer, a vertical bar at the left edge of the image area holds these controls; each tip shows the hotkey. In the viewer they are not in the top bar.

| Control | Action |
|---|---|
| *Select subject* | Same as `t` (on while the seed selection waits or the burst has a selected subject). |
| *Clear subject* | Same as `T` (Shift+t). |
| *Follow* | Same as `l`: a two-icon segment like *Rating*, AF box icon or Subject icon lit, standing under *Rating* in the *Subject* group. Auto: tied to *Rating* (extended rail: *Auto · AF box*); override: amber border, tie broken (*Follow: Subject*). Greyed only while the frame has neither a subject to switch to nor a registered crop. |
| *AF box* / *Subject* | Same as `m`. |
| *AF box* (overlay) | Same as `a`. Same switch as *AF box* in Settings. |
| *Subject display* | One button, off, box or outline; `s` cycles it. Greyed while the frame has no selected subject. |
| *Labels* | No key; same switch as in Settings. |
| *Fit* | Same as `z`: cycles fit, target fit and 100 %; its tip names the step it is in and the step it goes to. |
| *Focus map* | Same as `g`. |
| *Follow: Registered* | Same as Shift+G.|
| *Motion* (image-control bar, and under **Options**) | Same as `d`. |
| *RAW view* (image-control bar) | Same as Shift+S (experimental). |
| *Pan Diff* | Same as `n`. Hidden until the experimental Pan Diff overlay is enabled in Settings. |
| *Levels* | Same as `h`. |

## Toolbar

| Control | Action |
|---|---|
| *Show* | Filter the grid and filmstrip. See [USER-GUIDE.md](USER-GUIDE.md#filters). |
| *Rating*: *AF box* / *Subject* / *Auto* | The rating switch (*Rating mode* with *One term per concept* off). Same as `m`. In browse mode only; the viewer has it in the image-control bar. |
| *Stacks* / *Sections* | Same as `j`. In browse mode only; the *Cards* slider next to them sets the card width of the Stacks view. |
| *Compare* | Same as `q`. In viewer mode only. While it is on, the Compare bar under the divider has *Linked* (Shift+Q) and *Reset* *Subject* / *Centre* / *AF zone* (Shift+Z). |
| *Scores* | Same as `h`. |
| *Focus map* | Same as `g`. |
| *Follow: Registered* | Same as Shift+G.|
| *Settings* | Same as `o`: the overlay parts (AF box with the in-focus points, labels, subject display, rejected tiles, in-focus mark), the AF box line style and opacity, the EXIF readout, the AF panel, the filmstrip, follow (AF box or subject), the three analysis cards (*Subject detector*, *Burst tracker*, *Performance*), the rating controls and the thumbnail size. See [USER-GUIDE.md](USER-GUIDE.md#settings). |
| Loading bar & light (bottom right) | Status and tasks popup, no key: progress bar and green check = idle, yellow spinner = loading; click to open the tasks popup showing active loading bars, processing FPS, and drive read speed. |
| *?* | Same as `?`. Click the help table to close it. |

## Differences from the built-in help

The help table in `viewer/index.html` (`#help`) lists every key of the *Both modes*, *Browse mode* and *Viewer mode* tables above: `?` and Esc, `o`, PageUp / PageDown, Home / End, `b` / Shift+B, `a`, `e`, `h`, `m`, `1` to `7`, Delete, `r` / Shift+R, `g`, `t` / Shift+T, `k`, `v`, `c`, `i`, `f` (full screen), `z` / `x`, `l` / Shift+L, Enter, Space and Backspace. It writes the keys in the same case as this page (lower-case letters, Shift+ for the capital ones). What it still leaves out or shortens:

- Mouse gestures without a row of their own: Alt+click, the *Focus distance* button, and the buttons of the AF panel and the library view. Click, wheel and drag on the image, the filmstrip and the burst headers are listed.
- The prose inside a row (for example `O: settings`) still names some keys in capitals.
- The copy dialog: only the main keys are listed (`c`, then `c` or Enter; arrows, Tab, `b`, Esc). `n` / `N` (new-folder field) and Delete (remove a folder from the list) are only here.
