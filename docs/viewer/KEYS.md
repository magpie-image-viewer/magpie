# AF viewer key reference

This reference is taken from `onKey` and `cullKey` in `viewer/index.html`, and from the mouse handlers in `setupUI`, `setupStage`, `setupStrip` and `setupCull`. Press `?` in the viewer (or click the *?* button) for the built-in help table. That table is shorter than this page; see [Differences from the built-in help](#differences-from-the-built-in-help).

General rules:

- Keys are case-sensitive: they match the character the key produces (`KeyboardEvent.key`). `b` and `B` do different things. With Caps Lock on, most letter keys stop working, and `b` acts as Shift+B.
- Keys with Ctrl, Alt or Meta held are ignored, so browser shortcuts keep working.
- Keys are ignored while the *Show* filter list, the blur-scale reference list or a text field has the focus. The reference list gives the focus back after a choice.
- While the copy dialog is open, it takes every key (see [Copy dialog](#copy-dialog)).

## Both modes

| Key | Action |
|---|---|
| `?` | Show or hide the help table. |
| Esc | Close the help table, if it is open. |
| PageDown | First frame of the next burst. |
| PageUp | First frame of this burst; if already there, first frame of the previous burst. |
| `b` | Next best-of-burst frame (★). |
| `B` (Shift+B) | Previous best-of-burst frame. |
| Home / End | First / last frame. |
| `a` | AF box overlay on or off. |
| `p` | In-focus points overlay on or off. |
| `h` | Show or hide the focus scores (blind rating). |
| `1` | Rate *Sharp*: blur at most 1.5 px at 100 % (scale v2; see [USER-GUIDE.md](USER-GUIDE.md#rating-frames)). |
| `2` | Rate *Slight*: blur 1.5–3 px. |
| `3` | Rate *Soft*: blur 3–6 px. |
| `4` | Rate *Very soft*: blur more than 6 px. |
| `5` | Rate *Motion* (not a blur grade). |
| `6` | Rate *Wrong part in focus* (not a blur grade). |
| `7` | Rate *No subject* (not a blur grade). |
| Delete | Clear your rating. |
| `r` | Blur-scale panel on or off (remembered). |
| `R` (Shift+R) | Use the current frame as the blur reference of this folder, and show the panel. |
| `c` or `C` | Open the copy dialog for the current frame. |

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
| Rating buttons (preview summary) | Same as keys 1 to 7; *clear* is the same as Delete. |
| Blur-scale panel | Reference list: a sharp frame of the folder or one of four patterns. *Use frame* is the same as Shift+R, *Auto* drops your reference, *×* is the same as `r`. |

## Viewer mode

| Key or mouse | Action |
|---|---|
| → / Space / ↓ | Next frame. |
| ← / Backspace / ↑ | Previous frame. |
| Esc or Enter | Back to browse mode. |
| `i` | AF panel on or off (remembered). |
| `f` | 100 % centred on the AF box (or on the in-focus points). |
| `z` | At fit: 100 % on the AF box, or at the image centre if there is none. When zoomed: back to fit. |
| `x` | 200 % at the image centre. |
| `0` | Fit. |
| `l` | Follow AF on or off: when zoomed, re-centre on each frame's AF box as you move. On by default. |
| Click at fit | 100 % at the click point. |
| Click when zoomed | Fit. |
| Drag | Pan. A movement of more than 5 px is a drag, not a click. |
| Mouse wheel on the image | Zoom around the cursor, up to 8x. |
| Click a filmstrip frame | Go to that frame. |
| Mouse wheel on the filmstrip | Scroll the filmstrip. |
| Click a filmstrip burst label | Go to the burst's best frame (only when scores are shown), else its first frame. |
| *fd* button (filmstrip, right) | Focus-distance trace per burst on or off (remembered). |
| Rating buttons (AF panel) | Same as keys 1 to 7; *clear* is the same as Delete. |

## Copy dialog

While the dialog is open, every key goes to it (`cullKey`).

| Key or mouse | Action |
|---|---|
| `c`, `C` or Enter | Copy into the selected folder. With no cull root set, move to the path field instead. |
| ↑ / ↓ | Select the previous / next folder (wraps around). Leaves the name field. |
| Home / End | First / last folder. |
| Tab | Go to the new-folder name field; in the field (with a cull root set), leave it. |
| `n` or `N` | Go to the new-folder name field. |
| Enter in the name field | Create the folder and copy into it. With an empty field, copy into the selected folder. With no cull root set, the field takes the cull root path, and Enter sets it. |
| Esc | Cancel. |
| Click a folder | Select it. |
| Double-click a folder | Copy into it. |
| Click outside the dialog | Close it. |

Typing in the name field works normally, including the letter `c`. Keys are ignored while a copy is in progress, except Esc.

## Toolbar

| Control | Action |
|---|---|
| *Show* | Filter the grid and filmstrip. See [USER-GUIDE.md](USER-GUIDE.md#filters). |
| *Size* | Thumbnail width, 110 to 360 px. |
| *AF box* | Same as `a`. |
| *Points* | Same as `p`. |
| *Labels* | Box labels in the viewer on or off. No key. |
| *Scores* | Same as `h`. |
| *?* | Same as `?`. Click the help table to close it. |

## Differences from the built-in help

The help table in `viewer/index.html` (`#help`) omits some bindings:

- The viewer table does not list Enter (back to browse mode), `h`, Home/End or Shift+B, although they all work in viewer mode.
- It writes letters in upper case (`A / P`, `F`, `Z / X / 0`, `L`, `I`, `H`, `C`, `R / Shift+R`), but the bindings are for lower case. Only `c`/`C` and `n`/`N` in the copy dialog accept both.
