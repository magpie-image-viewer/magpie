# UI polish design draft (Task 7.1, Steps 1-2)

Date: 2026-10-05. Branch: `ui-design`. Status: draft for the user to decide. No runtime code was changed.

Source decision (from `2026-10-05-imgcore-handoff.md`): "UI polish is part of the rewrite: hide what is not needed, polish boxes and outlines, use icons where possible, less visual clutter, a full-screen mode."

Inputs: the full inventory is in `2026-10-05-ui-polish-inventory.md` (every control, readout, badge, overlay and hotkey, rated always / often / rare). The mockups are static HTML pages built outside the repository and screenshotted with headless Chrome. They use one real preview JPEG from the f100 test set (metadata stripped) and inline SVG icons only: no icon font, no external file. The mockups are throwaway and are not committed; the screenshots are in `ui-polish-2026-10-05/`.

Wording: this draft says "level" for what the current page still calls a band (the rename lives on branch `abi4`).

Screenshot files (all in `notes/ui-polish-2026-10-05/`). The `-16x9` files were taken at 1920x1080 and downscaled to 1280 wide to keep the folder small; the `-1280` files are 1280x800 at full size. Colours are quantised to 256, so fine colour differences are slightly off.

## What the inventory says, in short

- The top bar has 17 buttons. Rare ones (Library, Settings, Keys, EXIF editing, blur scale, copy) sit next to the ones used on every frame.
- Rating needs only: the image, the level, the grade and tag controls (keys 1-7, Delete), the burst position, and the activity area.
- Text badges are used for levels, markers and tool toggles. They cost width and read slowly.
- The HUD notes on the image are a second place for loading text. The rule says loading and progress text goes to the one activity area in the top bar.
- Nothing handles full screen today. Shift+F is free (only lowercase `f`, zoom to target, is bound).

## Area A: default view

Screenshots: `1-default-16x9.png`, `1-default-1280.png`.

What it shows: the image fills the window. The top bar keeps back, file name and position, the one activity area (centre), and a short row of icon buttons. A level chip sits on the image corner with a small plate for the probability and the rating source. Under the image: a burst tick strip (one tick per frame, level colour, current frame outlined) and a rating dock with grades 1-4 and tags 5-7 plus Clear.

Options:
- A1 (recommended): this layout as the default. Everything else (details panel, image tools, filmstrip, library) is one toggle away and remembered per user.
- A2: keep today's layout and only restyle. Least change, but the clutter complaint stays.
- A3: dock without labels (keys and icons only). Saves width, but new users lose the grade names. Fits only at narrow widths; see the dock rule below.

Recommended: A1. Dock rule: at 1280 wide and below, tag labels drop to icon only and the grade names stay (see `2-details-1280.png`). Every button's hover tip names its hotkey (the tip on the full-screen button in `1-default-16x9.png` shows the form: "Full screen  Shift+F").

Blind mode: the level chip, the plate and the tick colours hide with it. The tick strip then shows neutral ticks and the current-frame outline only.

## Area B: details panel open

Screenshots: `2-details-16x9.png`, `2-details-1280.png`.

What it shows: key `I` opens a 320 px right panel. It holds the level chip with the rating source, the blur bar, the AF-box and subject levels, the Library button, and collapsible sections (Autofocus, AF box, Focus distance, Sharpness, Exposure and lens, Burst). A 38 px left column holds only the toggles that change what is drawn on the image: tracker, follow, AF box, outline, labels, fit, focus map. The filmstrip returns under the image. Overlay drawn on the image: AF corner brackets and the subject outline.

Options:
- B1 (recommended): one right panel with accordion sections, one section open by default (Exposure and lens), the rest collapsed with a one-line summary on the header. Panel and left column are separate toggles.
- B2: keep several floating panels as today. More flexible but more clutter.
- B3: panel as an overlay on the image instead of a column. Does not shrink the image, but hides the subject when it is on the right.

Recommended: B1. At 1280 wide the image still has 920 px; the panel is the first thing to collapse if the window gets narrower.

## Area C: icons for text badges

Screenshot: `3-icons-16x9.png`.

What it shows: the nine levels as chips with an icon plus the short word, an icon-only form, the same chips in greyscale (the shape still separates the levels), top bar buttons as icons, and filmstrip markers (rated, copied, starred, frozen) as icons, plus a key to the tool icons.

Shapes: sharp = filled circle with a check; likely sharp = outlined circle with a check; unsure = half-filled circle; soft = dashed ring around a dot; no crisp edge = dashed square; wrong part sharp = small circle with an offset dot; no subject found = circle with a slash; lost = dashed diamond; no data = dashed circle with a dash.

Options:
- C1 (recommended): icon plus short word on chips (image corner, panel), icon only in tight places (filmstrip, tick strip, grid cells) with the full level name in the tooltip.
- C2: icons everywhere, no words. Smallest, but the nine shapes need learning.
- C3: keep text and only recolour. Easiest, no gain.

Recommended: C1. A side benefit is colour-blind safety: the level no longer relies on colour alone.

Caveat: the inline SVG set must be drawn once and kept in the page as a single `<symbol>` sheet, so the page stays one file.

## Area D: boxes and outlines

Screenshot: `4-boxes-16x9.png` (left: current style; right: proposed; top: fit; bottom: zoomed about 3.7x).

Current style: thin dashed AF box with 70 percent alpha, subject outline 1.5 px cyan, tracker magenta 2.5 px on a black halo.

Proposed style:
- AF box: Canon-style corner brackets, 2.2 px, level colour, with a 4.4 px dark halo under them. Brackets scale with the view, so a small box at fit does not become a closed rectangle.
- Subject outline: 2 px cyan with a 4 px dark halo.
- Mask: the outline plus a light hatch fill (45 degrees, 35 percent), so the mask is visible without covering the bird.
- Tracker: 2 px white dashed with a dark halo. White replaces magenta because the tracker magenta (#ff4fd8) is close to the wrong-part-sharp level pink (#ff6fb5) and the in-focus mark.
- Stroke widths stay constant in screen pixels when the view is zoomed (non-scaling strokes); only bracket length and the hatch spacing follow the zoom.

Options:
- D1 (recommended): the proposed style above.
- D2: keep the current style and only add the dark halo to every stroke. Smaller change.
- D3: a user setting for line weight (thin, normal, bold). Can be added to D1 later.

Finding from this mockup: the AF bracket in level colour green (#3fb950) is weak on green foliage even with a halo (see the zoomed right-hand panel). Open question below.

## Area E: full-screen mode

Screenshots: `5-fullscreen-16x9.png` (bars hidden), `5-fullscreen-bars-16x9.png` (bars shown after the mouse moved).

What it shows: the page requests full screen through the Fullscreen API. Hidden state: only the image, the level chip and a small hint (shown once). Mouse move or a key press shows the top and bottom bars with a dark gradient and fades them again after about 2 seconds. The activity area stays in the top bar, so progress is never lost. Rating keys 1-7 and Delete work in both states.

Controls: key `Shift+F` toggles, and a button in the top bar (hover tip "Full screen  Shift+F"). `Esc` leaves full screen (the browser does this itself). The button icon switches between "enter" and "exit" arrows.

Options:
- E1 (recommended): the behaviour above, with the bars shown on mouse move and hidden after about 2 seconds, and the filmstrip and panels hidden unless opened by key.
- E2: full screen keeps all current chrome. Almost no gain.
- E3: also keep the browser's own F11. The page needs no code for F11; Shift+F is only needed for the Fullscreen API with the bar logic.

Cautions: the Fullscreen API needs a user gesture (key or click) and some browsers refuse it on a key repeat; blind mode must still hide the level chip in full screen.

## Cross-cutting rules (all areas)

- Every button's hover tip names its hotkey when it has one.
- All loading and progress text goes to the one activity area in the top bar; the HUD notes on the image go away.
- Rating pages fit the window with no scroll bars. At 1280x800 the dock labels drop first, then the panel collapses.
- Blind mode hides levels, plates, tick colours and level-coloured boxes (the box then needs a neutral colour; not drawn in the mockups).
- No vendored JS or CSS, no icon font: the icons are inline SVG.

## Recommended package (one line each)

- A: default view with the image, level chip, tick strip and rating dock only (A1).
- B: one toggleable right panel with accordion sections, plus a small left column of image toggles (B1).
- C: icon plus short word on chips, icon only in tight places, tooltips with level names (C1).
- D: corner-bracket AF box, haloed 2 px outline, hatched mask, white tracker, constant screen-pixel strokes (D1).
- E: full screen on `Shift+F` and a top-bar button, bars shown on mouse move (E1).

## Open questions for the user

1. Should the default view (A1) hide the filmstrip until it is asked for, or keep it? The mockup hides it in the default view and shows it with the panel open.
2. Which keys open the details panel and the left tool column? The mockups assume `I` for the panel (as today) and a separate toggle for the left column; both would move into the "More" group otherwise.
3. Level colours: keep the current nine, or adjust? In this pass the tracker moves to white; the wrong-part pink stays. Is that acceptable?
4. AF bracket colour: level colour (as proposed) is weak on green backgrounds. Options: always white with a level-coloured inner line, or a thicker halo, or keep level colour only when the AF box is the rating source.
5. Should the icon set replace words everywhere on the tool column, or keep words in the first-run state? The mockups show icons only, with tooltips.
6. Should full screen remember its state across frames and sessions, and should the bars stay hidden while an operation runs (the activity area is part of the top bar)?
7. Should the blur-scale, copy and EXIF-edit actions move into the "More" menu, or stay as top-bar icons? The inventory marks them rare.

## Method notes

- Pages: `a` default, `b` details, `c` icons, `d` boxes, `e` full screen, plus a variant of `e` with the bars shown. Built as static HTML with inline SVG and run in headless Chrome at 1920x1080 and 1280x800.
- Colours and stroke values are taken from `viewer/index.html` (level colours, blur colours, overlay widths); see the inventory.
- Not measured: touch use, high-DPI behaviour, real zoom and pan interaction, and the animation timing of the full-screen bars. These need a real implementation to judge.

## Decisions (user, 2026-10-05)

1. Filmstrip: hidden in the default view; shown when the panel opens (A1).
2. Keys: `I` toggles the details panel, `T` toggles the left tool column (nearest free key if `T` is taken).
3. Level colours: the current nine stay; the tracker box becomes white dashed; wrong-part pink stays.
4. AF bracket: always white with a level-coloured inner line.
5. Chips and tool column: icon plus short word, icon only in tight places, tooltips name the hotkey (C1).
6. Full screen (`Shift+F`): remembered across frames and sessions; the top bar fades in while a job runs so the
   activity area stays visible.
7. Blur scale, copy and EXIF edit move into a "More" menu; their hotkeys stay.

Everything else follows the recommended package (A1, B1, C1, D1, E1).
