# Viewer UI inventory (Task 7.1, Step 1)

Date: 2026-10-05. Source: `viewer/index.html` on `main` at `d881245` (9110 lines: CSS 12-3169, body 3172-3665, script 3665-9108) and `docs/viewer/KEYS.md`. No runtime file was changed.

Wording: the focus "band" is called **level** here (branch `abi4`, not merged). On `main` the page still says "band" in many tips and labels (`Bands` button, `Band: sharp` filter options, `Band legend` setting); the polish work should use "level" everywhere.

How often rating needs a thing, from the point of view of one person culling bursts by rating frames:

- **always**: used on nearly every frame.
- **often**: used several times per session.
- **rare**: set once, used for research, debugging or special cases.

Line numbers are for `main` and are only a pointer.

## 1. Top bar (`#toolbar`, 3174-3237)

- Title "Magpie Image Viewer" (3175): rare (identity only).
- *Show* filter select (3177, 15 options: all, best, top 3, level filters, lost, frozen, five "My ratings" filters): often in browse mode, rare in the viewer.
- *Filter* button (EXIF filter panel, 3195, label becomes "Filter · n"): rare.
- *Scores* button (3197, key `H`; blind rating switch): often (a rater who rates blind needs it every session; others never).
- *Focus map* button (3199, key `G`): rare (prototype; opens itself on stacks).
- Rating switch *AF box* / *Subject* (3203, key `M`, browse mode only; the viewer has it in the left bar): often.
- *Track* (3211, key `T`): often when rating a burst in Subject mode, else rare.
- *Library* (3213, key `V`, viewer only): often to explain a level, rare otherwise.
- *Pan Diff* (3215, key `N`, hidden unless Experimental is on): rare.
- *Motion* (3218, key `D`, viewer only): rare.
- *Blur scale* (3220, key `R`): often at the start, then rare.
- *EXIF* (3221, key `E`, cycles four levels): often.
- *Info* (3223, key `I`, AF panel on or off, viewer only): often.
- *Strip* (3225, filmstrip on or off): rare.
- *fd* (3226, focus-distance trace on or off in the strip): rare.
- *Fit* (3228, key `0`): often.
- Activity area `#act` (3229: spinner, text, progress bar, count; the one place for loading and progress text): always (read, not clicked).
- `⋯` menu (3233, "More: Filter, Focus map, Keyboard help"; only with *Toolbar menu ⋯* on): rare.
- *Settings* (3234, key `O`): rare after setup.
- `?` (3236, key `?`): rare.
- Observation: 17 buttons plus a select sit in one bar at 1920 px; at 1280 px the bar wraps or hides items into `⋯` (setting *Toolbar menu*, off by default).

## 2. Browse mode (`#main`, 3238-3255)

- Folder tree (`#tree`) with *Open folder…* (3241): often at the start of a session, then rare.
- Preview (`#pcanvas`, `#pexif`): often (click opens the viewer).
- Preview summary (`#pinfo`): level chip, AF box line, rating buttons: always (rating buttons) / often.
- Thumbnail grid (`#grid`, thumb size 110-360 px, `Thumbnail size` setting): always.
- Cell overlays: AF box outline in the level colour, in-focus points in white (4609): always.
- Burst headers (4581): "Burst n", "n frames (m shown)", "still analysing", "fps · ms", "shots a-b · k missing", start time, level counts ("sharp n · likely n · wrong part n of t tracked", scores on), "subject cleared", "no subject found", "lost n", "frozen n", "★ best file": often the first two; the rest rare.
- Splitters (3 drag handles): rare.
- Status bar (`#status`, 5565): file count and bursts, file name, level chip with p, rating mode, Auto Seed progress, your rating chip, rating count, Servo text, optional level legend, folder: often (read).
- Keys: arrows, Enter, PageUp/PageDown, Home/End, `b`/`B`: always; everything else as in the viewer.

## 3. Viewer mode (`#viewer`, 3257-3339)

### 3.1 Image area

- Main canvas (`#vcanvas`) with click, drag, wheel, Shift+click (in-focus mark), Ctrl+click and Ctrl+drag (User Anchor): always (view), rare (mark, anchor).
- Image-control bar (`#ltools`, left edge, 12 icon buttons in 5 groups, 3264-3332; tips name the hotkey):
  - Track (`T`), Clear tracking (`Shift+T`): often.
  - Follow target (`L`): often.
  - Rating mode AF box / Subject (`M`): often.
  - AF box (`A`), Labels, Subject outline overlays: often (`A`), rare (the other two, no key).
  - Fit (`0`): often.
  - Focus map (`G`), Levels (`H`, labelled *Bands* on main): rare, often (blind raters).
- HUD (`#hud`, top-left, 6004): zoom ("fit" or percent, "preview res"), frame index, burst badge (`burst n · shot a/b`, `miss` when shots are missing), "copied → folder" badge, the three selectors "Follow [L]", "Rating [M]", "Tracker [K]" with their current value, extra stacked lines (focus map, defocus, tracker, Auto Seed status, follow notes such as "follow tracked subject (track: subject lost; view held)"): often (zoom, frame index), rare (the rest).
- EXIF readout (`#vexif`, top-left under the HUD; four levels off / basic / shooting / settings; 24 selectable fields; `Shift+E` editor): often (basic, shooting), rare (settings, editor).
- Toasts (`#toast`, 2.6 s, 5 s for errors): always (feedback). These are not loading text.
- Library view (`#libview`, `V`): often to understand a level, rare otherwise. Header "Library view · mode · JPEG/RAW", `P(sharp)`, "fallback", close ×. Left icon column: Side by side, Full, On image, Details, Match view (`Shift+V`), Help, layer toggles Tiles, Edges, Points, Grain, Noise blocks, Level map, Texture, Defocus (16 icons in `LV_ICON`). All remembered.
- Motion view (`D`, experimental overlay): legend (212x106 px) "Motion view · Blur Meter", level swatches (none, slight, visible, heavy), scale bar; overlay strokes along the motion direction: rare.
- Pan Diff overlay (`N`, `Shift+N` residual inset, off by default): blobs in white, target trail `#2ee06a`, User Anchor `#ff3df0` dashed: rare (experimental).
- Focus map overlay (`G`): chunk fill hue by p (red 0, green 1), number = 100 p (or `dN` on a stack), white grid, 3 px white outline on the sharpest chunk: rare.
- Defocus layer (library view): colour map with legend ("σ 0.5-16 px, log", "clear: no evidence"), hover readout "Defocus: σ 1.42 px · 19 mm", Lens Floor badge: rare.
- Blur-scale panel (`#bscale`, `R`): reference select (sharp frame of the folder or four patterns), seven swatches, table of in-front / behind distances, DOF bar, *Use frame* (`Shift+R`), *Auto*, ×: often at the start of a session, rare after.
- Busy texts (all go to `#act`, already one place, priority 1-4): "finding candidates…", "measuring the subject…", "tracking the burst…", "finding the subject n/m", "computing the focus map…", "computing the defocus map…", "loading the subject…", "loading the library view…", "computing the level detail / texture map…", "measuring the blur scale…": always (read).

### 3.2 AF panel (`#afpanel`, right, `I`; `Narrow layout` makes it an overlay)

- File name (bold) and folder path (note line): often (path is also a privacy leak in screenshots).
- Pre-capture line (press / buffered / after markers): rare.
- Score block: level chip with name, `p`, motion-blur bar (none, slight, visible, heavy), rank, AF-box level and Subject level, warnings, Subject score: always (level chip), often (the rest).
- Note under the chip explaining the level in a sentence: often for new users, rare later.
- *Library view* button (`V`): often.
- Rating controls (4547): grade buttons 1-4 (Sharp, Slight, Soft, Very soft), tag buttons 5-7 (Motion, Wrong part, No subject, check mark when on), *Clear* (Delete), grade meaning line, in-focus point status line: always (only when *Rating tools* is on).
- Folding sections (all closed or open per `UI.fold`; the screenshot shows Exposure & lens open): Autofocus (Servo characteristics), AF box (size, kind, frozen, jump, speed), Focus distance (at exposure, DoF, magnification, speed, reversals), Sharpness (level, p, motion blur, Fusion Score, fine-detail contrast, outline blur σ, noise, texture; Library numbers and Detector in secondary details), Exposure & lens (shutter, aperture, ISO, lens, IS, drive, picture style, level roll/pitch, body; *Edit rows*), Burst (frame n of m, length, sharp / likely counts, lost, frozen, jumps, first lost, focus-distance range, best frame): rare each; Exposure & lens is often.

### 3.3 Filmstrip (`#strip`, bottom, virtual, 120 px items)

- Per-frame item: thumbnail, serial, `#n` shot marker, star (best), your-rating circle, `C` copied badge, level bar (level colour; grey for no data), motion-blur bar (colour per blur level, white outline when unrated), frozen marker, no-subject `×`, shot gap marker (missing shots), focus and blur icons when wide enough: always (level bar, selection), often (the rest).
- Burst label: wide "Burst n · count/n fr · duration · fps · shots a-b (k missing)", narrow "B# · count/total": often.
- Focus-distance trace (SVG polyline `#5aa2ff` 1.5 px on a dark 3.5 px halo, labels in m; dashed when only the tag is known): rare.
- Wheel scrolls, click goes to a frame, burst label click goes to the best frame.

### 3.4 Image overlays drawn by `drawFrame` (4824-4960) and `tkDrawOver` (6995)

- AF box: level colour, `max(1.5, 2*dpr)` px with a dark under-stroke, alpha `AF box opacity` (default about 0.7), dashed `[8,5]` by default or solid or Canon corner brackets (when the box is over 60 px and the line style is solid); frozen box dotted `[1.5,3.5]`; label "BODY no edge" style text with a black 72 % plate (12 px, bold).
- In-focus points (no tracking): white `rgba(255,255,255,.9)`, 1 px.
- Subject outline (mask polygon): source colour `#00e5ff` (YOLO), 1.5 px, alpha 0.9, solid; fallback subject box dashed `[5,4]` 1 px; label "SUBJECT" plate (11 px).
- Tracker: colour `#ff4fd8` (magenta); tracked box 2.5 px on a 4.5 px black 60 % halo, dashed `[4,4]` when coasting; crawl mask outline 1.8 px; drag box while selecting 2 px; candidate boxes yellow `#ffe14d` 1.5 px dashed `[6,4]` on a 3.5 px halo with a numbered label; label "TRACK how level p" in magenta.
- Rejected tiles (Subject mode): red diagonal hatching.
- In-focus mark: ring and cross, pink `#ff6fb5` 2 px on a 4 px black halo, radius 9 px.
- Level colours (`VCOL`, 3668): sharp `#3fb950`, likely sharp `#a3d65c`, unsure `#e3c341`, soft `#e5534b`, no crisp edge `#d9822b`, wrong part sharp `#ff6fb5`, no subject found `#a58fd6`, lost `#8d8f96`, no data `#6b6d73`. Blur colours (`BCOL`): none `#6fb7c9`, slight `#8fa0ff`, visible `#c98bff`, heavy `#ff7a3d`. Rating grade and tag colours come from `RATES`.
- Observation: line widths are in CSS px times dpr, so they stay constant on screen when zoomed, but the dash pattern and four different halo widths (3.5, 4, 4.5) are chosen per kind with no shared rule. Pink is used for both the tracker (`#ff4fd8`) and the in-focus mark and wrong-part level (`#ff6fb5`): two near-identical colours for unrelated things.

### 3.5 Copy dialog (`#cull`, `C`)

- Folder list with name, parent, "last used", file count, free space, unavailable rows greyed; new-folder field; *Browse…* (`B`); hint line; messages. `C C` copies without the dialog: rare to often depending on workflow (copying keepers is the end goal of culling).

## 4. Overlays and pages

- Settings (`#settings`, `O`, two columns, kept in the browser): rare after setup.
  - On the image: AF box (`A`), Labels, Subject outline, Rejected tiles, Your in-focus mark, Frame line, AF box line (dashed / solid), AF box opacity (15-100 %), EXIF readout level (`E`).
  - Interface: Collapsible details, Reorder shooting info, One term per concept, Toolbar menu ⋯, Compact HUD, Sticky burst headers, Level legend (labelled *Band legend* on main), Narrow layout, Collapsible settings.
  - Viewer layout: AF panel (`I`), Filmstrip, Follow target (`L`), Show levels (`H`), Rating mode (`M`).
  - Rating: Rating tools, Reference noise (Matched, Clean).
  - Browser: Thumbnail size.
  - Cards: Subject detector, Burst tracker (the `K` cycle contents), Performance, Caches, Experimental (Pan Diff overlay, Residual map).
- Help table (`#help`, `?`, about 300 lines of table in two columns): rare.
- EXIF filter panel (`#fpanel`): rare. EXIF row editor (`#rxed`, `Shift+E`): rare.
- Toolbar menu (`#tmore`): rare. Tooltip layer (`#tip`): always (hover text; the data-tip system).

## 5. Keys (all of `onKey`, 9058-9104)

Keys match `KeyboardEvent.key`; letters by Shift state so Caps Lock does not matter; Ctrl, Alt and Meta are ignored; text inputs and selects are skipped; the copy dialog takes all keys.

- Both modes: `?`, Esc, `o`; PageDown/PageUp, Home/End, `b`/`B`; `a`, `h`, `e`, `E`, `m`, `d`, `n`, `N`, `u`, `U`, `1`-`7`, Delete, `r`, `R`, `g`, `t`, `T`, `k`, `v`, `V`, `c`/`C`.
- Browse: arrows, Enter.
- Viewer: arrows, Space, Backspace (frames); Esc, Enter (leave); `i`, `f`, `z`, `x`, `0`, `l`, `L`.
- Frequency: always: arrows, Space, `1`-`7`, Delete, Esc/Enter, `0`; often: `a`, `b`, `B`, `f`, `z`, `i`, `e`, `t`, `T`, `c`, `h`, `m`, `l`; rare: `d`, `n`, `N`, `u`, `U`, `g`, `k`, `r`, `R`, `v`, `V`, `E`, `o`, `x`.
- Free keys relevant to Task 7.1: `F` (Shift+F) is **not handled anywhere** (verified by `grep`: no `'F'`, no `F11`; lower-case `f` is "zoom to target" in the viewer). `F11` is the browser's own full-screen key and is not intercepted. `s`, `p`, `w`, `y`, `j`, `q` are also free.
- Hotkey tips: every icon in `#ltools` has `data-tip` text; the top-bar buttons have `title` text with the key in parentheses. A few buttons without a key (Strip, Labels, Subject outline, *fd*) say so by having none.

## 6. Observations for the design pass

- The rating job needs on screen: the image, the level (chip with colour and name), the rating controls (grades 1-4, tags 5-7, clear), the frame position, and some way to step. Everything else is optional.
- Today the viewer shows at once: 17-button top bar, 12-icon left bar, HUD with three selectors, EXIF readout, a 280 px AF panel with six folding sections, a filmstrip with two bars and a trace, and a status bar in browse mode. Rare items (Motion, Pan Diff, Focus map, fd, Strip, Blur scale, Library, Filter) occupy the same top bar as the always items.
- Text-only badges that could be icons: level chip names (nine levels), burst header counts, strip markers (`C`, `×`, frozen, star), tracker label ("TRACK how level p"), HUD selectors, the Scores / Info / Strip / Fit / Library / Filter / EXIF buttons.
- Loading and progress text is already routed to `#act` for the busy texts; HUD notes such as "subject loading; view held" and `fmHud` messages are a second place and would move to `#act` or toasts.
- Blind mode (`Scores` off) hides levels and score bars; any new level icon must be hidden with it.
- Nothing in the page handles full screen today.
