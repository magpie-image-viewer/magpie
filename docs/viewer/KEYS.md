# AF viewer key reference

This reference is taken from `onKey` and `cullKey` in `viewer/index.html`, and from the mouse handlers in `setupUI`, `setupStage`, `setupStrip` and `setupCull`. Press `?` in the viewer (or click the *?* button) for the built-in help table. That table is shorter than this page; see [Differences from the built-in help](#differences-from-the-built-in-help).

General rules:

- Keys are case-sensitive: they match the character the key produces (`KeyboardEvent.key`). `b` and `B` do different things. With Caps Lock on, most letter keys stop working, and `b` acts as Shift+B.
- Keys with Ctrl, Alt or Meta held are ignored, so browser shortcuts keep working. (Shift+click and Alt+click on the image are mouse gestures, not keys; see [Viewer mode](#viewer-mode).)
- Keys are ignored while the *Show* filter list, the blur-scale reference list or a text field has the focus. The reference list gives the focus back after a choice.
- While the copy dialog is open, it takes every key (see [Copy dialog](#copy-dialog)).

## Both modes

The rating keys (1 to 7, Delete) and Shift+click work only with *Rating tools* switched on in the settings (`o`; off for a new user, on when the ratings file already holds a rating). With it off they do nothing, the rating buttons are hidden and the key help leaves them out; see [USER-GUIDE.md](USER-GUIDE.md#settings).

A rating is one optional grade (keys 1 to 4) plus any set of situation tags (keys 5 to 7). A grade key sets the grade or replaces the one you gave, and keeps the tags; pressing it again changes nothing. A tag key switches its tag on or off and keeps the grade and the other tags. The first key on a frame with no rating, or with a scale v1 rating, starts a new scale v2 rating. See [USER-GUIDE.md](USER-GUIDE.md#rating-frames) for what the grade means with each tag.

| Key | Action |
|---|---|
| `?` | Show or hide the help table. |
| Esc | Close the help table or the settings page, if one is open. |
| `o` | Open or close the settings page (see [USER-GUIDE.md](USER-GUIDE.md#settings)). |
| PageDown | First frame of the next burst. |
| PageUp | First frame of this burst; if already there, first frame of the previous burst. |
| `b` | Next best-of-burst frame (★). |
| `B` (Shift+B) | Previous best-of-burst frame. |
| Home / End | First / last frame. |
| `a` | AF box overlay on or off. |
| `p` | In-focus points overlay on or off. |
| `e` | EXIF readout in the top-left corner of the image (viewer) and of the preview (browse mode). Cycles off → basic (file, capture time, frame in burst) → shooting (+ focal length, shutter, aperture, ISO, exposure compensation, lens, body) → settings (+ exposure mode, metering, white balance, drive, shutter type, IS, quality, AF mode, area, subject, Servo case, picture style, noise reduction) → off. Remembered. See [USER-GUIDE.md](USER-GUIDE.md#the-exif-readout). |
| `h` | Show or hide the focus scores (blind rating). |
| `m` | Rating mode: switch between *AF box* and *Subject* (remembered; zoom and follow go to the AF box or the subject with it; see [USER-GUIDE.md](USER-GUIDE.md#rating-mode-and-subject-source)). |
| `s` | Subject source: the next one of *Camera*, *YOLO*, *Hybrid* that is available (remembered). Greyed sources are skipped. |
| `1` | Grade *Sharp*: blur at most 1.5 px at 100 % (scale v2; see [USER-GUIDE.md](USER-GUIDE.md#rating-frames)). |
| `2` | Grade *Slight*: blur 1.5–3 px. |
| `3` | Grade *Soft*: blur 3–6 px. |
| `4` | Grade *Very soft*: blur more than 6 px. |
| `5` | Tag *Motion* on or off. |
| `6` | Tag *Wrong part in focus* on or off. |
| `7` | Tag *No subject* on or off. |
| Delete | Clear your rating: grade, tags and in-focus point. |
| `r` | Blur-scale panel on or off (remembered). It shows in viewer mode only. |
| `R` (Shift+R) | Use the current frame as the blur reference of its burst, and show the panel. Other bursts keep their own reference. |
| `g` | Focus map on or off (prototype): the C++ library's p of every 512 px chunk of the whole frame, drawn over the image (red soft, green sharp, the number is 100 p; a white frame marks the sharpest chunk). The HUD says how sharp the sharpest chunk is, how far it is from the AF box and the p of the AF box's chunk. Computed on demand (`GET /api/focusmap`, about 0.3 s per 45-megapixel frame on 8 threads with the library, about 4 s with the numpy fallback, whose p comes from another model and does not compare with the library's); display only, it changes no band. In browse mode it opens the viewer with the map on. |
| `d` | Defocus map on or off (prototype): the Defocus Map of the AF box and half its long side around it, drawn over the image: the blur sigma of every 4 px cell (log colour scale, blue 0.5 px sharp to red 16 px blurred). Cells without evidence (flat sky, smooth plumage, strong blur) stay clear. The HUD gives the AF box's median sigma, and, when the Lens Floor of the frame's setting is calibrated, its distance from the focus plane in mm (thin lens; the blur does not tell front from behind). Hover a cell for its sigma and mm. Without a Lens Floor the HUD says why there is no mm readout. Computed on demand (`GET /api/defocus`, about 0.1 s for a typical box, cached in the state folder); display only, it changes no band. In browse mode it opens the viewer with the map on. |
| `t` | Burst tracker (prototype): mark the subject on the current frame and follow it through the frame's burst. The frame's subject candidates are drawn as numbered yellow boxes (the stored Camera, YOLO and Hybrid subject boxes, and with neural networks on the detector's boxes on the whole frame). Drag a box around the subject, or click a candidate; Esc cancels. The viewer then tracks the subject forward and backward through the burst (`POST /api/track`: YOLO detections with a classic template-matching fallback when neural networks are on, the classic tracker alone when they are off; a few seconds per burst) and measures focus inside the tracked box on every frame. The tracked box is drawn in magenta on each frame of the burst (dashed where the tracker coasted). When the subject leaves the frame or the tracker loses it, those frames get no box and no band, and the HUD and the AF panel say "subject out of frame" or "subject lost"; with neural networks on, the detector takes the subject up again if it comes back. The HUD and the AF panel show its band and P(sharp) next to the AF box's band, with how much of the AF box lies on the subject. Press `t` again to re-seed. Display only: it changes no band and is not saved, unless you apply it to the burst with `u`. In browse mode it opens the viewer. |
| `T` (Shift+T) | Clear the burst track. |
| `k` | Pick the burst tracker for the next `t`: automatic (the Detector Tracker with neural networks on, else the Template Tracker), Detector Tracker, Template Tracker, Nano Tracker (proposed: NanoTrack on the CPU, with the detector re-finding the subject when its score drops; needs neural networks on and the NanoTrack model files), or Crawl Tracker (parked: offered only while the *Crawl Tracker* option under Experimental in Settings is on; follows the subject without a neural network by growing its mask from frame to frame; it follows fewer frames than the Detector Tracker on the test bursts). Remembered in the browser. The *Burst tracker* dropdown in Settings shows and sets the same choice. |
| `u` | Apply the shown burst track to its burst: each frame's band, P(sharp) and rank then come from the tracked box instead of the camera's AF box, frames without a tracked box get *no subject*, and the burst's best frame and counts follow. The thumbnails mark such bands with a magenta T and the AF panel says "tracked". The stored results are not changed; the overlay is kept per burst in the state folder (`tracked.json`) until it is undone. |
| `U` (Shift+U) | Undo the applied burst track of the current frame's burst. |
| `v` | Library view on or off: what the C++ sharpness library analysed (the AF box or the subject, by rating mode) and why it scored as it did (see [USER-GUIDE.md](USER-GUIDE.md#the-library-view)). In browse mode it opens the viewer with the view on. Not remembered across reloads. |
| `c` or `C` | Twice within half a second: copy the current frame into the last used folder, without the dialog (if nothing was copied yet, the dialog opens). Once: open the copy dialog (after half a second). |

## Browse mode

| Key or mouse | Action |
|---|---|
| ← / → | Previous / next frame. |
| ↑ / ↓ | The thumbnail visually above / below (by screen position, across burst headers). |
| Enter | Open the viewer. |
| Click a thumbnail | Select it. |
| Double-click a thumbnail | Open the viewer. |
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
| Esc or Enter | Back to browse mode. While the burst tracker waits for a seed (`t`), Esc cancels the seed selection instead. |
| `i` | AF panel on or off (remembered). |
| `f` | 100 % centred on the followed target (`l`): by default the AF box (or the in-focus points); in the Subject mode the subject box of the active source, or the AF box when the frame has no subject; with the tracked subject followed, the tracked box. |
| `z` | At fit: 100 % on the same target as `f`, or at the image centre if there is none. When zoomed: back to fit. |
| `x` | 200 % at the image centre. |
| `0` | Fit. |
| `l` / `Shift+l` | Cycle the follow target and re-zoom onto it: AF box, then the subject of the source in use, then the tracked subject (the box of the burst tracker, `t`), then the AF box again; `Shift+l` goes backwards. A target that does not exist on the current frame is skipped. At fit the view zooms in to 100 % on the new target; when zoomed it keeps its zoom level and re-centres. The HUD names the target while zoomed (`follow AF box`, `follow subject`, `follow tracked subject`). The view re-centres on the followed target as you move to another frame and on a source switch; `m` returns the target to the rating mode's (AF box or subject). Where the tracker lost the subject or it left the frame, the view falls back to the AF box and the HUD says why (`follow AF box (track: subject lost)`); the tracked subject is followed again where the track resumes, and clearing the track (`Shift+t`) returns to the rating mode's target. A zoom (wheel, click) or pan away from the target keeps what you zoomed onto instead, at your zoom level: a subject there (for example the bird next to an AF box on a leaf) is tracked from frame to frame (HUD: `follow zoomed subject`), anything else keeps its image position (HUD: `zoom point held`), until you zoom or pan back onto the target, press `l`, `f`, `z` or `0`, or switch the rating mode. `l` no longer switches following off; pan away to hold a position. The AF box and subject choice is remembered. |
| Click at fit | 100 % at the click point. |
| Click when zoomed | Fit. |
| Drag | Pan. A movement of more than 5 px is a drag, not a click. |
| Mouse wheel on the image | Zoom around the cursor, up to 8x. |
| Click a filmstrip frame | Go to that frame. |
| Mouse wheel on the filmstrip | Scroll the filmstrip. |
| Click a filmstrip burst label | Go to the burst's best frame (only when scores are shown), else its first frame. |
| *fd* button (filmstrip, right) | Focus-distance trace per burst on or off (on by default, remembered). |
| Shift+click on the image | Mark the part of the frame that is in focus (for *Wrong part in focus* or *No subject*), in full-resolution image pixels. Works at fit and when zoomed, does not zoom or pan, and replaces an earlier mark. On an unrated frame it only shows a hint: rate first. A Shift+click within 14 px of the mark removes it. |
| Alt+click on the image | Same as Shift+click. Many Linux window managers take Alt+click (window move) before the page sees it; use Shift+click there. |
| Rating buttons (AF panel) | Same as keys 1 to 7, except that a click on the grade you gave removes the grade (the tags stay). *clear* is the same as Delete. |
| *What the library sees* (AF panel) | Same as `v`. |
| Library view header | *Noise map*, *Noise blocks*, *Tiles*, *Edges*, *Points*: layers on or off. *Fine* / *Outline*: which steepness measure the tiles and edges show. *Side by side* (default): the main image on the left, the view on the right; drag the divider to resize. *Full*: the view over the whole image area. *On image*: draw the layers on the main image (zoom and pan as usual). *Details* (on image only): the explanation column on or off. *?*: a help card that explains the buttons, layers, colours and numbers. *×*: same as `v`. All are remembered. |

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

## Toolbar

| Control | Action |
|---|---|
| *Show* | Filter the grid and filmstrip. See [USER-GUIDE.md](USER-GUIDE.md#filters). |
| *Rating*: *AF box* / *Subject* | Rating mode. Same as `m`. |
| *Source*: *Camera* / *YOLO* / *Hybrid* | Subject source. `s` cycles through them. A greyed, crossed-through button cannot run in this viewer (the tooltip says why); `…` marks a source that is still computing. Below 1600 px window width the group labels *Rating* and *Source* are hidden. |
| *Scores* | Same as `h`. |
| *Focus map* | Same as `g`. |
| *Defocus map* | Same as `d`. |
| *Settings* | Same as `o`: the overlay parts (AF box, points, labels, subject outline, subject parts, rejected tiles, in-focus mark, frame line), the AF box line style and opacity, the EXIF readout, the AF panel, the filmstrip, follow (AF box or subject), the rating controls, the thumbnail size and the experimental subject-parts switch. See [USER-GUIDE.md](USER-GUIDE.md#settings). |
| *?* | Same as `?`. Click the help table to close it. |

## Differences from the built-in help

The help table in `viewer/index.html` (`#help`) omits some bindings:

- The viewer table does not list Enter (back to browse mode), `h`, Home/End or Shift+B, although they all work in viewer mode.
- It writes letters in upper case (`O`, `A / P`, `E`, `F`, `Z / X / 0`, `L`, `I`, `H`, `C`, `R / Shift+R`, `V`, `M / S`), but the bindings are for lower case. Only `c`/`C`, `n`/`N` and `b`/`B` in the copy dialog accept both.
