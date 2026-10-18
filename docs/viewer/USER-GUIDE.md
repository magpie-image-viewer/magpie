# Magpie viewer user guide

This guide covers everyday use of `af_viewer.py`. Every behaviour described here was checked against the code at commit `05f1564`. Function names in `af_viewer.py` and `viewer/index.html` are given so that the code can be found quickly.

## Contents

- [Starting the viewer](#starting-the-viewer)
- [Browse mode and viewer mode](#browse-mode-and-viewer-mode)
- [The AF overlay](#the-af-overlay)
- [The EXIF readout](#the-exif-readout)
- [Settings](#settings)
- [The AF panel](#the-af-panel)
- [Focus levels](#focus-levels)
- [Rating mode and subject source](#rating-mode-and-subject-source)
- [Best of burst and burst headers](#best-of-burst-and-burst-headers)
- [Filters](#filters)
- [Hidden scores (blind rating)](#hidden-scores-blind-rating)
- [The filmstrip](#the-filmstrip)
- [Rating frames](#rating-frames)
- [The blur-scale panel](#the-blur-scale-panel)
- [The image-control bar](#the-image-control-bar)
- [The top bar](#the-top-bar)
- [The library view](#the-library-view)
- [Debug package](#debug-package)
- [The motion view](#the-motion-view)
- [Culling (C and C C)](#culling-c-and-c-c)
- [LAN access](#lan-access)

## Starting the viewer

```sh
PY=$MAGPIE_DATA/_venv_gpu/bin/python
$PY af_viewer.py [ROOT ...] [--host HOST] [--port PORT] [--ratings CSV] [-j N] \
    [--det-mode exact|fast] [--detector on|off] [--box-backend auto|cpp] [--state-dir DIR] [--owner NAME]
```

`python3 launch.py [ROOT ...] [-- OPTIONS]` runs it in the foreground after setting up the backends: it picks or creates the Python environment, builds the compiled libraries and checks the detector (see [INSTALL.md section 0](../INSTALL.md#0-quick-start-launchpy)). It always passes `--det-mode fast` and listens on `127.0.0.1` unless `--lan` or `MAGPIE_HOST` says otherwise. On Linux and macOS, `./viewer.sh start [ROOT ...] [-- OPTIONS]` runs `launch.py` in the background with a log (`field/_viewer/viewer.log`) and a PID file; `./viewer.sh stop` stops it cleanly. The script's header lists its commands and environment variables (`MAGPIE_PY`, `MAGPIE_PORT`, `MAGPIE_HOST`, `MAGPIE_STATE`).

The viewer works for any subject. The box-based sharpness measurement is the core, and it is all that the analysis of a folder runs. The subject detector (YOLO11, the camera's subject types: people, animals (COCO classes 14–23) and vehicles (1–8); `MAGPIE_SUBJECT_CLASSES` overrides the list) runs only when you select a subject with T: it offers the candidates on the frame and finds the subject's mask in every frame of the tracked burst (see [Selecting the subject (T)](#selecting-the-subject-t)). For that it needs a Python with onnxruntime, optionally ncnn for the GPU, and the model file (see [INSTALL.md section 6](../INSTALL.md#6-optional-subject-detector-onnxruntime)). Without them, with `--detector off`, or with *Neural networks* off in [Settings](#settings), everything else works the same: T then follows a box you drag with the Template Tracker and measures the box only, without a subject mask.

| Option | Default | Meaning |
|---|---|---|
| `ROOT ...` | recent folders | Folders to browse. Without any, the viewer browses the last 4 folders opened with *Open folder…* (saved as `roots_recent` in `field/_viewer/config.json`), and listens on `127.0.0.1` unless `--host` is given. When there are none, the page asks you to choose a folder. A folder given inside another one is dropped. The folders are read-only: the viewer never writes, renames or deletes anything under them. Every subfolder is shown in the tree, except folders whose names start with a dot. Symbolic links to folders are not followed when the tree is built. The server exits with `not a folder: ...` if a root is not a folder. A folder on a camera mount (a PTP or MTP camera opened in the file manager, Linux GVFS) is refused, in the page and on the command line, and dropped from the recent folders: copy the files to a local folder or use a card reader. |
| `--host` | `0.0.0.0` with `ROOT`, else `127.0.0.1` | Bind address. `0.0.0.0` listens on every interface, so the whole LAN can read the files under the roots. Use `127.0.0.1` to keep it local. See [LAN access](#lan-access). |
| `--port` | `8052` | TCP port. |
| `--ratings` | `field/_viewer/ratings_user.csv` | CSV file that your ratings (keys 1 to 7) are appended to. Point it at a scratch file when you test. Next to it the viewer keeps a SQLite copy, `ratings_user.sqlite`: the first start with a ratings file backs it up as `ratings_user.csv.bak-<date-time>` and checks that the copy gives the file back byte for byte before using it. The CSV stays complete and current after every rating (research scripts read it); the database only adds the full history. If the database is missing, locked, damaged or no longer matches the CSV, the viewer warns in its log, keeps working on the CSV alone and rebuilds the database at the next start. `MAGPIE_RATINGS_DB=0` turns the copy off. |
| `-j` | CPU count minus 2 (at least 1) | Number of worker processes for the box-only analysis. |
| `--det-mode` | `fast` | The subject detector used by T: `fast` runs ncnn in fp16 on the GPU (without an ncnn GPU, the INT8 model on the CPU); `exact` runs fp32. The choice is saved in `config.json`. The environment variable `MAGPIE_DET_MODE` overrides the saved value; `--det-mode` overrides both. See [Detector mode](#detector-mode). |
| `--detector` | `on` | The subject networks. `off`: no neural network is loaded, and T tracks with the Template Tracker and a box only. The environment variable `MAGPIE_DETECTOR=off` does the same, and so does the older `MAGPIE_SUBJECT=0`. Not saved in `config.json`. `on` only means the networks can be used: without ncnn or onnxruntime and the model they stay off. |
| `--box-backend` | `auto` | `auto` or `cpp`, the same: the box features of the analysis pass come from the C++ sharpness library, the only implementation. `python` and `numpy` (here, in `MAGPIE_BOX_BACKEND` or in an old saved setting) were removed: they print a warning and mean `cpp`. See [Box backend](#box-backend). |
| `--owner` | `user` | Who started this viewer: `user`, `agent` or `agent:<session>`. Environment variable `MAGPIE_VIEWER_OWNER` sets the default. Recorded in `<scratch>/magpie-viewers/<pid>.json` so `python tools/viewers.py` can list and stop viewers by owner. `launch.py` accepts and passes it on. |
| `--state-dir` | `field/_viewer` | Folder for the viewer's own files: cache, config, cull log, subject selections (`tracked.json`), marks (`marks.json`) and (unless `--ratings` is given) ratings. Point it at a scratch folder for tests. |

At startup the server prints to stderr:

- the box backend in use, the one requested, and why (for example `box backend: cpp (requested auto): found .../libsharp.so (ABI 4, avx512)`); without the library the server exits here with the build commands instead;
- the subject networks: `subject networks: on demand (fast)`, opened at the first subject selection, or `off` with the reason, or that this Python has no onnxruntime / ncnn or no model file; when they cannot run, the line adds that T tracks with the Template Tracker and a box;
- how many cached rows it found under the roots;
- how many frames are rated in the ratings file;
- the copy folders: how many are in the list and the last used one (`copy folders (C): 3 in the list, last used: …`), with `(NOT FOUND: drive not mounted?)` when that folder is missing;
- the URL to open. With the default host this uses the machine's LAN address.

The viewer serves files whose names end in `.cr3`, `.jpg` or `.jpeg` (case does not matter). A JPG with the same base name as a CR3 in the same folder is hidden, so a RAW+JPEG pair shows once (`frame_files`).

### First load of a folder

A folder is analysed in one pass, the box-only analysis. You can browse and view frames while it runs.

Frames are analysed in file-name order, with the [box backend](#box-backend) and without the subject detector: AF overlay, box behaviour, bursts and the box-only level. The first results show after about 3 s. Every 2 s the frames analysed so far are grouped into bursts and scored, and the grid, panels and filmstrip update in place. Your selection and scroll position stay where they are. The activity area of the [top bar](#the-top-bar) shows `analysing N/M` with a percentage and a thin bar, which goes when the pass is done. A frame that is not analysed yet can still be viewed; its panel says *Not analysed yet*. The pass takes about 2 minutes for a 3,500-frame folder. No subject is looked for: the subject of a burst is the one you select with T ([Selecting the subject (T)](#selecting-the-subject-t)).

Cached rows from the removed `python` and `numpy` backends, or from an older library model, are analysed again in the background once the analysis pass is done (see [Box backend](#box-backend)): the activity area shows `re-analysing N/M`, each frame keeps its old values until its new row arrives.

The pass is cached, so a later load is quick:

- Rows go to `cache.json` every 60 s and at the end of the pass.
- Subject selections go to `tracked.json` in the state folder, one per burst (see [Selecting the subject (T)](#selecting-the-subject-t)).
- A frame is analysed again only when its size or modification time changes, or after a cache-version bump (see [ARCHITECTURE.md](ARCHITECTURE.md#cache)).

### Detector mode

| Mode | Engine | Speed (AMD RDNA 3.5 iGPU) | Levels |
|---|---|---|---|
| `fast` (default) | ncnn fp16 on the GPU; without an ncnn GPU, the INT8 model `yolo11m-seg_int8_mmx.onnx` on the CPU | about 7.8 frames/s | On the 836 single-box frames of the test selection: 28 levels differ from fp32 (1 detection flip); accuracy on the 249 frames you rated 0.827 (fp32: 0.819). |
| `exact` | ncnn fp32 on the GPU, or fp32 onnxruntime on the CPU | about 4 frames/s | Identical to `subject_park1.py`, value for value. |

The mode applies to the detector that T runs: the candidates and the subject masks of the tracked burst. The speeds and level figures above were measured when the detector still ran on every frame of a folder. The mode is part of the subject version, so the two modes' results are never mixed: after a switch, a stored selection is measured again from its stored boxes in the new mode the next time its folder is opened.

### Box backend

The box features of the analysis pass (AF box, edge sharpness, the focus features) come from one implementation, the C++ sharpness library `libsharp` (repository sharplib, ABI 4), with its own focus model (`field/boxbackend.py`, `field/cppmodel.py`). The earlier `python` and `numpy` backends were removed, and so was the Box backend setting of the Settings page. The library is required: `af_viewer.py` and `af_field.py` exit at start, printing the build commands, when it is missing or is not ABI 4 ([INSTALL.md section 6b](../INSTALL.md#6b-c-sharpness-library-libsharp-required)). There is no fallback, and `MAGPIE_SHARPLIB=0` is an error, not "off".

The viewer looks for the library in the environment variable `MAGPIE_SHARPLIB` (the file, or the folder that holds it), else in `../sharplib/build` (and `build/Release` on Windows, where the file is `sharp.dll`) next to the repository. `--box-backend` and `MAGPIE_BOX_BACKEND` still accept `auto` and `cpp` so that old command lines work; `python` and `numpy` print a warning and mean `cpp`, and a saved `box_backend` of an older version is dropped from `config.json` at start. The analysis pass of 400 frames at `-j 8` takes 5 to 7 s.

**Levels of `cpp` frames.** The library has its own measurement and its own focus model (details and accuracy in [FOCUS-MODEL.md](FOCUS-MODEL.md#cpp-box-backend)). Box only, it compares how much steeper the fine detail in the box is than its outlines. It is stricter than the removed `python` / `numpy` model: fewer frames reach *likely* or *sharp*, and more end in *unsure*. Out of fold on your ratings it scores 0.747 box only (the removed box model: 0.695 when refitted the same way). The subject stage of the bird model (0.811 with the detector) applies only to rows from before the rework that still carry the detector's subject features; new rows are box only.

Each frame row records the backend that produced it; the AF panel shows it as *Box features*. For `cpp` frames, the *Algorithms* panel of the Library view (V) shows the library's features instead of the `fa_*` ones:

- *Fine-detail contrast*: fine-detail steepness minus outline steepness, both values, and how many tiles qualified.
- *Outline blur σ*: the median and 25th percentile of the outline blur and the number of outline points (the *wrong part* level, only with `MAGPIE_WRONGPART=1`, needs at least 3 px with at least 22 points).
- *Noise σ*: the noise level the library measured.

Rows from older caches (`python`, `numpy`, or none, which counts as `numpy`) and `cpp` rows of an older library model are analysed again in the background when their folder opens; the old levels stay visible until the new rows arrive.

## Browse mode and viewer mode

### Browse mode

![Browse mode](img/browse-grid.png)

The window has four parts:

- **Top bar.** One static bar, see [The top bar](#the-top-bar): filters, the *Scores* toggle, the *Rating* group, the mode switches, one activity area, *Settings* and *?*.
- **Left column.** The *Open folder…* button, the folder tree (each folder shows its frame count; click the arrow to expand or collapse a folder), a preview of the selected frame with its AF overlay, and a short summary (`renderInfo`): the focus gauge, your rating buttons, AF mode, area and subject, box kind and size, focus distance and depth of field, exposure, burst position and capture time. Click the preview to open the viewer.
- **Grid.** Thumbnails grouped under burst headers. Each thumbnail shows the AF box (in the level colour when scores are shown), the in-focus points, ★ or ☆, a `frozen` or `error` tag, your rating as coloured letter chips, one per part, each in its own colour (the grade first, then one chip per tag, for example `X` `M` `?` for Soft + Motion + No subject; a rating with tags and no grade shows only the tag chips; see [Rating frames](#rating-frames)), and a `C` badge if the frame was copied by culling. Under each thumbnail two bars show the focus level (left, in the level colour) and the motion blur (right, in the blur colour, grey hatching when not rated), the same bars as under a thumbnail in the filmstrip; they fill the thumbnail's width. P(sharp), the level and the blur in pixels are in the hover tips, and a tip also tells when the level comes from the selected subject or the AF box. With the scores hidden (h) the row is not drawn. The thumbnail's bottom edge is a neutral grey. Bursts of up to 3 shown frames (and single frames) are packed side by side in one wrapping row, each burst inside its own thin outline (dashed for a single frame) with no header; hover an outline for the burst number, frame count, fps and time, and click it (not a thumbnail) to select the burst's best frame, as a click on a header does. Longer bursts keep their header and their own rows. On an R5 Mark II the burst header adds `shots 1–20 · 2 missing` (the camera's shot counter range, amber when frames are missing), each file name carries its shot number (`#3`), and a thumbnail with deleted frames before it has an amber left edge. The filmstrip shows the same `#3` and an amber bar.
- **Status bar.** Frames shown out of total and the number of bursts, the file name, the level and `p` (when scores are shown), `you:` and your rating, the number of frames rated in this folder, the Servo settings, and the folder path.

**Stacks and Sections (J).** The *Stacks* and *Sections* buttons at the left of the toolbar (and `j`) switch the grid between two views; the choice is remembered in this browser, and Stacks is the default. Sections is the grid above. Stacks shows one card per burst (a frame outside any burst is a card of its own): a deck of the burst's frames with the hero frame on top and two plain layers behind it, fanned out while the pointer is on it, the frame count in the corner and a few facts beside it (time, rate and length, how many frames are sharp, your marks, the hero's name). The hero is the frame you chose with Shift+H, else the best frame of the burst while scores are shown, else the first frame. The *Cards* slider sets the card width. A click selects the hero frame, a double-click or Enter opens it, the arrows move between cards, and the *Show* filter, the selection and the preview follow the same frame as in Sections. With the scores hidden (blind rating) a card shows no level, no star and no sharp count.

Arrow keys move the selection. Up and down move to the thumbnail visually above or below (`moveVert`). Enter or a double-click opens the viewer. The last folder, the settings and a few other preferences are kept in the browser's local storage. The URL fragment `#d=FOLDER&f=FILE` follows the selection, so a reload or a bookmark returns to the same frame.

*Open folder…* opens your desktop's folder dialog: `zenity` or `kdialog` on Linux, the system picker on macOS and Windows, else a plain tkinter dialog. The folder you pick is added to the tree and remembered for the next start (the last 4 are kept). A folder inside a folder already shown adds nothing new; a folder that contains shown folders replaces them. After you pick a folder, the viewer opens the first folder at or under it that holds frames. When no dialog program works, the page asks you to type the folder's full path instead. The button is shown only in a browser on the computer that runs the viewer; the server refuses new folders from other devices. Large folder trees are listed a few levels deep at first; deeper folders load when you expand them. *Forget recent* (next to it, click twice to confirm) empties the saved list, so the next start asks for a folder; the folders open now stay open until the viewer stops. It is greyed out when nothing is saved.

### The image-control bar

In the viewer, a narrow vertical bar of icon buttons stands at the left edge of the image area, full height; the main image starts right of it. Y (or *Tools* in the top bar) cycles it through three states: hidden, compact (icons only) and extended, where the bar is about 190 px wide and shows the name of each button with its hotkey at the right (the name of *Follow target* shows the current target); the image area is that much narrower and the image is fitted again. The icon on the *Tools* button shows the state: a window with a strip at the left, empty when hidden, thin when compact, wide when extended (the *Info* button is the same window with the strip at the right). The state is remembered; an older setting of on reads as compact, off as hidden. It holds the controls of the main image:

- The buttons stand in titled groups, each title a small caps line on a rule: *Subject* (select, clear, *Rating* and *Follow*), *Overlays* and *View*. The compact bar uses the short forms *Subj*, *Show* and *View*, and on a window shorter than 600 px only the rules.
- *Select subject* (T): on while the subject selection waits for a seed, or while the burst has a selected subject. *Clear subject* (Shift+T) removes the selected subject of the burst.
- *Follow* (L), right under *Rating*: a three-icon segment, the AF box (grid icon lit), the Subject (person icon lit) or *Registered* (aligned-crops icon lit). In *Auto* the zoomed view follows whatever *Rating* uses and a small tie joins the two buttons; the extended bar says *Auto · AF box* or *Auto · Subject*. L sets an override to the other target: the tie breaks, the button gets an amber border and the extended bar says *Follow: Subject*. L goes on to *Registered* (Shift+G does the same and zooms), the third target: the frame's Burst Registration crop, so the subject stays put while ← and → flip the burst; L again, or M, goes back to Auto. *Registered* is greyed, with a tip, while Burst Registration is off or the frame has no burst mate. It is greyed, and stays on Auto, only while the frame has neither a subject nor a registered crop to switch to; its tip says so, or why the view is held.
- *Rating mode* (M): one toggle button that shows the mode in use and switches to the other on a click or on M. Its icon is a two-icon segment: Canon's surround symbol (a filled centre point with the eight points around it) for the AF box and a head and shoulders for the Subject; the side in use is lit blue and the other is dim. In the extended column it reads *Rating: AF box* or *Rating: Subject*. The button always follows the mode, also in a burst with a selected subject (T): AF box mode rates on the AF box, Subject mode on the selection.
- *AF box* (A) and *Labels*: two overlay switches, the same as the switches of the same name in Settings; the two sync both ways. *AF box* is a bracketed rectangle, *Labels* a tag; *Labels* has no hotkey.
- *Subject display* (S): one button with three states that S and a click cycle, off, box, outline, off. Off shows no subject drawing (its icon is a dotted circle); box draws the selected subject as a thin, lightly dashed box (a dashed box icon); outline draws the outline of its mask (its box when there is no mask; an outline icon). Its tip names the current state and the next one. The button is greyed while the frame has no tracked or selected subject (a detector box alone does not count, and neither does a grid without a frame open); it stays clickable and keeps its state.
- *Fit* (Z), *Focus map* (G), *Follow: Registered* (Shift+G), *Motion* (D) and *Levels* (h). *Follow: Registered* is the third Follow target (see *Follow*): it zooms on the registered crop of the frame, so ← and → flip the burst with the subject staying in place. The zoom is the AF box fit (the frame's AF box size, centred on the registered point, fills about 80 % of the view, at most 250 %), not a tighter one. A wheel or X zoom of your own leaves the fit and is kept on every frame switch (the view only re-centres on the crop); Z or choosing Registered again fits it once more. The crop is centred on the subject box when the burst has one (*anchor: subject*, registered again on demand, shown in the top bar while it runs), else on the AF box; a row of tiny bars along the bottom edge of the crop, one per frame, selects a frame by click (colour: level; outline: the current frame; hatched grey: not registered; dotted and empty: not reached yet, still pending; with a subject anchor the bars stay those of the AF-box registration), and their hover tips give P(sharp), the level and the shift against the reference. The row keeps clear of the zoom navigator, and shows only on the zoomed image (not at fit). The levels (h) hide the bars. *Motion* is the [Motion view](#the-motion-view) (the Blur Meter's tiles with their motion strokes); it stays in **Options** as well.

Every button shows its hotkey in the hover tip, for example `Follow target, now AF box (L)`. In the viewer these controls are not in the top bar. In browse mode (the grid) the top bar keeps *Levels* and *AutoSubject* with its *Detailed* checkbox; T still selects a subject from the grid. The library view's own buttons stand right of its crop and are separate.

### The top bar

The top bar sits above the grid and above the viewer; the image view starts below it and never covers it. It holds, left to right: the *Show* filter and *Filter* (Filter in both modes), *AutoSubject* with its *Detailed* checkbox, *Levels* (h), and at the right *Options*, *Settings* (O) and *?*. Focus map (G), Blur scale (R), EXIF (E) and the other less used buttons are in the **Options** menu (the image-only ones only in viewer mode). In viewer mode the bar changes, see below. A switch that is on is highlighted. Every button carries its hotkey in its hover tip, written the same way: `Focus map (G)`.

**Detailed subject.** The checkbox at the right end of the *AutoSubject* button (two joined buttons, one hover tip), with AutoSubject on or off. A switch for the Part Stage (Settings, *Eye / head / body parts (Subject)*, off by default). On: T and AutoSubject measure the subject's eye, or its head when no eye is found, instead of the whole subject. It is slower, because a second detector runs on every selected subject. Greyed, with the reason in its tip, until a part model is installed (`python launch.py --get-part-models`).

**Activity area.** A single spinner and one short line replace the separate progress bars and busy badges. It shows the most important running job (first analysis pass with a percentage, re-analysis, loading the full-size image, the tracker stages after T, AutoSubject, the focus map, the library view, the blur scale, the EXIF read, the folder scan). When more jobs run, a `+N` badge counts them and the hover tip lists all of them. A job with a known share shows its percentage; the others show the seconds they have run. When nothing runs it is empty, or shows the failure of the analysis in red; its tip has the details of the failure. With reduced-motion set in the system, the spinner does not turn.

The same jobs also show a small spinner where you are looking, so a wait is never silent: a ring at the top centre of the image after 150 ms (loading the full-size image, the focus or defocus map, the library view, the subject or the tracker), a ring in an info card while its data is computed, and a ring with a thin progress line at the left of the burst ticks while a burst is analysed, tracked or seeded (with `n/m` in the activity area when the count is known). Spinners take no clicks, never move the layout, follow the theme colours and stand still with reduced motion. All wording stays in the activity area.

The rarely used buttons are under **Options**: *Copy to folder…* (C), *Edit EXIF rows…* (Shift+E), *Debug package…* (no key; see [Debug package](#debug-package)), and in the viewer *Focus map* (G), *Follow: Registered* (Shift+G), *Blur scale* (R), *EXIF* (E), *Library* (V), *Motion* (D), *Strip* (W), *Focus distance*, *Fit* (Z). Their hotkeys work as before. In viewer mode the bar shows *‹ Back* (Esc), the file name with its place in the list and the burst chip, the activity area in the middle, and at the right *Levels* (h), *Tools* (Y; hidden, compact, extended), *Info* (I), *Full* (F), **Options**, *Settings* (O) and *?*.

**Full screen** (F or the *Full* button, in the browser and in the viewer) uses the browser's full screen. The top bar floats over the image, and after about 2 s without a mouse move or key every bar fades out; the next move or key brings them back, and the top bar stays while something is loading. The choice is remembered; after a reload the browser may ask for one click, shown as a hint under the top bar. In blind mode the sharpness card stays hidden, in full screen too.

### Viewer mode

![Viewer mode with the AF panel and the filmstrip](img/viewer-mode.png)

The default view is the image alone, with a thin row of burst ticks under it (one tick per frame of the burst, in its level colour, the shown frame outlined; a click goes to the frame). The top bar names the file, its position in the list and, on an R5 Mark II burst, a chip `burst 12/40` (the frame's in-camera shot number over the last shot of the burst, `· 3 missing` in amber when frames of that burst are not in the folder). Next to it are chips, each with its long text in the hover tip: the zoom (`fit 17%`, `subject fit 64%` or `AF box fit 64%` for the target fit (Z), `100%`, or a percentage for a zoom of your own, with `preview res` while you look at the preview at a zoom it cannot resolve), with a selected subject a `subject sharp` chip and an `AF box sharp` chip with the level and P(sharp) of each (the tip has the tracker, the library p and the share of the AF box on the subject), a note for the state of the subject selection (T: `select the subject: drag a box or click a candidate (N candidates), Esc cancels`, `no neural network: Template Tracker, box only, no mask`, `tracking the burst …`, or `subject out of frame, no level` / `subject lost, no level` on a frame without a tracked box), the focus map and defocus readouts, and `copied → FOLDER` if the frame was culled. Chips that do not fit are cut with an ellipsis; below 1250 px the tracker and level chips are left out. The AF panel (I) has three states, hidden, compact and extended, and I cycles them: extended is the accordion of sections on the right; compact is a two-line card at the upper right of the image (see [The AF panel](#the-af-panel)); both bring the filmstrip with them. The column of image toggles at the left (Y) follows the panel until you choose it once; both are remembered, and the filmstrip can also be changed in [Settings](#settings). With *Rating tools* on, the grade and tag buttons are in a dock under the image. E shows the [EXIF readout](#the-exif-readout) at the upper left of the image. While the detector or the tracker works for you (after T: *finding candidates…*, then *measuring the subject…* and *tracking the burst…*; or AutoSubject on the burst on screen: *finding the subject…*), a small spinner with the stage and the seconds elapsed shows at the top centre of the image. It does not take mouse clicks, so you can already drag a box, and it disappears when the work ends, on Esc, Shift+T, a folder switch, or a frame change that makes the pending work irrelevant. With reduced motion set in the system, the spinner stands still.

The image and the zoom change together, in one step (`present`, `commit`):

1. A frame switch or a zoom first waits until everything the new picture needs is known: the frame's analysis (size, rotation, boxes), the new view (and, when you are zoomed onto the subject, the new frame's subject, at most 0.8 s) and the decoded image. Meanwhile the old frame stays on the screen with its old zoom and its own boxes, and after 150 ms the activity area in the top bar says what is awaited (`loading R52_0590.CR3 (full size)…`, `waiting for its analysis`, `waiting for its subject`). Then the new frame appears at its final zoom and position at once, with no jump or jitter. Later arrows or clicks replace an earlier wait.
2. The preview JPEG (about 1620 px wide) is what a fit view needs. A zoom that magnifies the preview needs the full-size embedded JPEG: a zoom-in on the frame on screen waits for it, a frame switch while zoomed waits up to 0.8 s for it and then shows the preview at the same zoom and position (the HUD says `preview res`), and the full size replaces it when it arrives with no change of geometry. The full-size JPEG of the frame you are on is fetched 180 ms after you stop, so a later punch-in is quick.

The previews of the next and previous frames are prefetched and decoded, and while you are zoomed so are their full-size images, so stepping through a burst at a high zoom does not wait for a decode. The page keeps the last 7 preview bitmaps and 3 full-size bitmaps (about 180 MB each at 45 MP) in memory; with a fast key repeat the downloads for frames you have passed are cancelled. When you are zoomed onto the subject, the image loads while the subject is awaited. Holding an arrow key flips through previews without waiting for full-size images.

### Split Compare (Q)

`q` or the *Compare* button splits the image: the frame stays on the left of a vertical divider and a partner frame, the next one of the list at first, fills the right with the same zoom and pan (a zoom or a pan moves both). Drag the divider to move it. `[` and `]` pick the previous and the next frame as the partner. A corner label on each half names it (`A · file · #position` on the left, `B · file · #position` on the right; the `#` is the position in the burst, or on a pre-capture burst the frame number counted from the press), and the filmstrip carries an A and a B badge on the two frames; both follow `[` and `]`. To choose B directly, Alt+click or middle click a thumbnail of the filmstrip (or a tick of the tick strip when the filmstrip is hidden): that frame becomes B, with an amber outline and a B badge on its thumbnail, while a plain click still moves A. B must be another frame than A (a toast says so). With Compare off, the same click opens it with that frame as B. B is kept in the page only and is not saved across a reload. Below the labels each half shows the EXIF readout of its frame (the same fields and level as the main viewer: `e` cycles both, Shift+E edits them), and, while the AF panel is compact or extended and the scores are shown, the compact sharpness card (level, P(sharp), motion blur, source); A sits at the upper left and B at the upper right, so moving the divider does not move them, and a half narrower than the readouts shows none. The bar under the divider has the link and reset controls: *Linked* (Shift+Q) unlinks the halves, so a click or the wheel over a half makes it the active one (drawn with an outline) and a drag, the wheel or Z and X move only that half; linking again keeps the offset (pan and zoom ratio) the halves have. *Reset* with *Subject*, *Centre* and *AF zone* (Shift+Z cycles them) puts both halves on that target at the current zoom: *Subject* is the tracked subject box when there is one, else the AF zone; a half without the target falls back to the next one and a note says so. Esc (or `q` again) leaves the comparison before it leaves the viewer. The partner is drawn from the same preview and full-size images as the main frame, so it is as sharp when you zoom in.

### Zoom and pan

| Action | Result |
|---|---|
| Click at fit | With a target (the AF box or subject) and no saved zoom: zoom onto it so that its box fills about 80 % of the view, at most 250 % (the same as the target-fit step of Z). With a saved zoom: that zoom at the click point. Without a target: 100 % at the click point. |
| Click when zoomed | Back to fit. |
| Drag | Pan (a drag of more than 5 px is not a click). |
| Mouse wheel | Zoom around the cursor, up to 8x (800 %). The zoom you reach is saved (see below). |
| Shift+click (or Alt+click) | Mark the in-focus point of your rating; no zoom, no pan. See [Rating frames](#rating-frames). |
| Z | Cycles fit, target fit (the followed target, the Subject or the AF box, fills about 80 % of the view, at most 250 %; skipped without a target) and 100 % centred on the target (the image centre without one), then fit again. The *Fit* button (the *Zoom* button of the Tools rail) does the same and names the step. A wheel or X zoom leaves the cycle; the next Z goes to fit. The saved zoom is not changed, and target fit and 100 % stay in their step on a frame switch (target fit is fitted again to the new frame's target; 100 % stays 100 %). |
| F | Full screen on or off (not a zoom key). |
| X | 200 % at the image centre (saved as your zoom). |
| L, Shift+L | Follow has an Auto state: the zoomed view follows whatever Rating (M) uses. In Auto, L sets an override to the other target, the AF box or the Subject (the selected subject, with its box from the subject selection or the burst tracker, else the detector's box), and re-zooms onto it; the cycle is fixed from any state: Auto, the other target, Registered, Auto (a target that does not exist for the frame is skipped); both keys do the same. On a burst with no subject the Subject step is skipped silently (Auto, Registered, Auto); the button is greyed, and L says why, only when neither the Subject nor Registered exists for the frame. At fit the view zooms onto the target first, at your saved zoom (else the zoom where the target fills about 80 % of the view, at most 250 %); when zoomed it keeps its zoom level. While zoomed, moving to the next frame re-centres the view on that frame's target, so you can step through a burst at 100 % and watch the subject. M clears an override (back to Auto, which follows the rating mode). When the Subject of a frame is still loading, the view stays where it was and moves to the subject when it arrives, unless you panned or zoomed meanwhile; it never jumps to the AF box on the way. On a frame where the tracker has no box (the subject left the frame, or the tracker lost it) the view stays where it was, and the tip of the rail switch says why; where the track resumes the view follows it again. The same holds for a Subject wanted on a frame of a burst that has a subject selection, a YOLO box or a track but no subject box on this frame. Only a burst with no subject at all follows the AF box. **Zooming away from the target:** when you zoom (wheel, click) or pan onto a point more than 32 px outside the target's box, follow keeps what you zoomed onto instead of going back to the target, always at your zoom level. On a subject (inside the selected subject's box), for example the bird when the AF box sits on a leaf next to it, follow tracks that subject: each frame keeps the same offset from the subject's Subject zone, so the spot you zoomed onto (the head, say) stays under the same place on the screen as the subject moves. On anything else, follow holds the image position. Zooming or panning back onto the target, L, Z, fit or switching the rating mode goes back to following the target. **No AF box:** a frame with several AF areas (`multi`, the camera was not tracking) or no AF has no AF box, so it has no target: the view keeps the image position and the zoom level of the previous frame, also when the follow target is the Subject and that one is missing too. The zone of points is never followed. The AF box switch (A) only shows or hides the box: following the AF box works with the box hidden. Following cannot be switched off; pan away to hold a position. |

The zoom level is kept from frame to frame.

**Zoom navigator.** While the view is zoomed beyond fit, a small picture of the whole frame (at most 160 by 107 px) stands at the lower left of the image, with a rectangle for the part you see. It moves with every zoom, pan, frame change and window resize. Click the picture (press and release without moving, inside the rectangle too) to centre the view on that spot, drag it (or its rectangle) to pan, or turn the wheel over it to zoom by the same steps as the main view, with the spot as the new centre. It hides at fit and beside the library view. Shift+I or the *Zoom navigator* setting turns it off and on; the choice is remembered. In an unlinked Split Compare it shows the active half (the rectangle is white for A, blue for B); linked, it shows A.

**Saved zoom.** A zoom you make while zoomed (wheel, click, X) is saved as your zoom level: the browser remembers it (`localStorage` key `afv.zpct`), going back to fit keeps it, and the next click at fit or frame switch zooms to it (Z does not use it, and a view in a Z step keeps its step on a frame switch). Until you have saved one, a click at fit chooses the zoom so that the target's box fills about 80 % of the view (not below fit, not above 250 %).

**Box offset.** When you zoom or pan onto a point inside the AF box (or the subject box of the follow target) away from its centre, say the head of a bird whose body fills the box, follow keeps the view centre at the same fraction of the box's width and height from the box's corner. The next frame therefore shows the same part of the subject even though the box moved or changed size. L or Z centres the view on the box again. A point more than 32 px outside the box keeps the subject or point anchors described under L.

![100 % view of R52_6469: the AF box on a soft robin head with a crisp grass blade in it](img/r52_6469-100pct.png)

## The AF overlay

The overlay is drawn from the AF data in the maker notes (`field/meta.py`, `af_boxes`). The frame's `af_mode` decides what is drawn:

| `af_mode` | What the camera recorded | What is drawn | Label |
|---|---|---|---|
| `single` | One AF area: the subject box of the tracking system. | The box. | `HEAD/EYE` for a square box (width and height within 2 %), else `BODY`. |
| `multi` | Several AF areas: no subject was tracked. With a selected subject (T or AutoSubject) the frame is scored on that target, the subject's mask zone or the tracked box when it has no mask; without one it is unrated and the panel asks you to run subject detection (T). A box as wide as the whole frame leaves no pixels outside it to read the frame's noise from, so it has no RAW readings, no Green Detail and no Band Ladder: draw a tighter box. | The in-focus points as thin white rectangles, controlled by the AF box switch (A). | none (the panel says `POINTS`) |
| `none` | No AF areas. | Nothing. | none (`NO AF`) |

The target. The rating works on a box or a mask, whichever you provide: select a subject (T) or run AutoSubject and the frame is scored on that box or mask, labelled `TARGET BOX` or `TARGET MASK`, whatever the camera's AF mode was. The camera's own AF box stays as a thin dotted outline beside it. A frame with several AF boxes, no AF data or manual focus and no selection has no target: it is left unrated (no level, no rank) and the info panel, the library view and the burst say "run subject detection (T)". A frame with one camera AF box and no selection is scored on that box.

Box drawing (`drawFrame`):

- The box is always white, with a dark halo. With scores shown, a thin line in the level colour runs inside the white line; with scores hidden (blind mode) and in the Subject mode that line is neutral grey. The strokes keep the same width in screen pixels at every zoom.
- The box has Canon-style corner brackets (the default *Solid* style) when it is larger than 60 px on screen, and is a plain rectangle when smaller; the *Dashed* line style gives a dashed rectangle. The brackets are white at full opacity with a dark halo. A thin level-coloured line (1 px) runs just inside them (grey in blind mode). The 60 % opacity setting applies only to the faint full-box rectangle, so the subject under the box stays visible. Both are set in [Settings](#settings); the thumbnails follow them too.
- A frozen box (see below) is drawn dotted.
- The label above the box gives the kind, the level (when scores are shown), `FROZEN` when frozen, and the star.
- With scores shown and a subject selected (T), the outline of the selected subject's mask is drawn in cyan (2 px, dark halo) around it, and the mask is filled with a thin cyan hatching. The outline and the hatching carry no level, so blind mode keeps them. Without a mask (no neural network, or none found in the tracked box), its box is drawn dashed. The tracker's box is white and dashed.
- When the selected subject sets the level (in the Subject mode, on the frames of a burst with a selection), the subject is labelled `SUBJECT <level>` under its box, and the AF box is drawn white without the level in its label. With *Occluder Rejection* on (experimental), the tiles the level leaves out because something else crosses the subject (a leaf, a twig, a grass blade) are hatched in red, and the label adds `N TILES REJECTED`.

Each part of the overlay can be switched off in [Settings](#settings): the AF box with the in-focus points (key A), the labels, the subject outline, the rejected tiles and your in-focus mark.

## The EXIF readout

E cycles a small readout in the top-left corner of the image, in the viewer and over the preview in browse mode. It has three levels, and E goes off → basic → shooting → settings → off. The level is remembered across reloads (`afv.exif` in the browser's local storage). You can reorder the readout field by field, see [Edit the readout](#edit-the-readout).

| Level | Lines |
|---|---|
| basic | The file name. The capture time to hundredths of a second (`SubSecDateTimeOriginal`), the burst number and the frame's position in it (`frame 3 / 7`). A frame the analysis could not read shows `not analysed` instead of the burst. |
| shooting | Focal length, shutter speed (`1/1600 s`), aperture, ISO, and the exposure compensation when it is not 0. The lens (`LensModel`) and the body (`Model`). |
| settings | Exposure mode (`CanonExposureMode`), exposure compensation, metering mode and white balance. Drive mode, shutter type (`ShutterMode`: Electronic, Electronic First Curtain or Mechanical), image stabilization, the raw quality (`CRAW` or `RAW`) and the RAW bit depth (`RAW 14-bit`, read from the CR3 header; the RAW noise model assumes 14-bit, see the Bit Depth Guard in [ALGORITHMS.md](ALGORITHMS.md)). The AF mode, AF area, subject to detect, the Servo case (`Case Auto` or `TS`/`AD` values) and whole-area tracking. Picture style, its sharpness and the high-ISO noise reduction. On an R5 Mark II, two more lines: the camera's own burst shot number (`camera burst #2`), the extender (`ext RF2x`), the IS mode (`Mode 1` to `Mode 3`) and what the AF saw (`AF sees Animal (dog or bird) / Eye / Left`: detected subject, tracking target, eye used; the AF panel shows them as small chips under *AF box*). The extender (`+ RF2x`) and the IS mode (`· mode 2`) also join the *Lens* and *IS* rows of *Exposure & lens*; the camera temperature in degrees Celsius (two sensors), the power-on time and power-on file number, the lens drive counts (focus drive, second drive counter, lens power-on count), the exit pupil code and blackout-free shooting. A field the file lacks is left out. |

Every value comes from the CR3 maker notes that the analysis reads anyway (read by crxfast through `field/fastmeta.py`, the frame rows of `/api/folder`), so the readout follows the arrow keys without any request per frame. Frames analysed before the camera-settings tags were added to the cache lack the settings line in their rows; the page then asks `GET /api/exif?p=FILE` once for the frame (under a millisecond on the server) and shows `reading settings…` until the answer arrives. A tag the camera did not write is left out of its line. The R5 Mark II tags (crxfast) come from the CMT3 maker notes in the header and from the CameraInfo block of the CR3's timed-metadata track, which a small read of about 17 KB per frame fetches; the same request fills them for a row of an older cache. The same values are columns of the frame rows and of `frames.csv` from `af_field.py` (empty for other bodies), see [R5 Mark II maker-note tags](../CR3-COMPATIBILITY.md#r5-mark-ii-maker-note-tags).

The readout is semi-transparent, sits at the upper left of the image, and long lines are cut with an ellipsis rather than wrapped, so it stays small; on the browse preview the settings level is cut short, open the viewer to read it in full.

![Viewer mode with the EXIF readout at the settings level](img/viewer-exif-readout.png)

### Edit the readout

*Settings, EXIF readout order, Edit* (or Shift+E) opens a list of the readout's fields. The readout stays visible next to the list, updates as you edit and shows the settings level meanwhile; *Done* (or Esc) restores the level you had. The list has its own order, independent of the AF panel:

- Drag a field by its handle, or use the arrow buttons, to move it.
- *Hide* or *Show* a field.
- The *E1*, *E2* or *E3* button sets the level from which the field appears (click to cycle 1, 2, 3). The default levels are the ones described above.
- *Add line break* appends a break; drag it to where a line should end, and *Remove* deletes it. Fields between two breaks share a line, joined with ` · `.
- *Reset* restores the original order, lines and levels.

The exposure compensation appears twice in the default readout: on the shooting line only when it is not 0, and on the settings line always. Both are separate entries. The order, hidden fields, levels and breaks are kept in the browser (`afv.ui.rorder`, `afv.ui.rhidden`, `afv.ui.rlevel`). With the switch off the readout is the fixed default.

## Settings

Press O or click *Settings* in the toolbar to open the settings page (`setRender`). Every change applies at once and is kept in the browser's local storage. The *Experimental* section at the bottom shows only its switch, *Show experimental options*, until you turn it on; every experimental option is off by default, and hiding the list keeps them as they are set. O, Esc, *Close* or a click outside the page closes it. The keys named next to an entry do the same thing without opening the page. The sections flow into one column in a narrow window, two columns from a window 760 px wide and three from 1200 px; a section is never split across columns, and the page scrolls inside itself when the sections do not fit the window's height.

| Section | Entry | What it does |
|---|---|---|
| On the image | *AF box* (A) | The camera's AF box, and on frames without tracking the in-focus points. Off: the box and the points are hidden; the follow target is not affected. |
| | *Labels* | The text next to the AF box and under the subject: box kind, level, `FROZEN`, the star, `SUBJECT <level>`. |
| | *Subject display* (S) | *Off*, *Box* or *Outline* (default). *Outline*: the selected subject (T or AutoSubject) as the outline of its mask with hatching, or its box when it has none; else the detector's dashed box on a frame without a selection. *Box*: a thin, lightly dashed box without fill (the rejected-tile hatching is not drawn then). *Off*: no subject drawing. The S key and the button in the image tools cycle off, box, outline, and a toast names the result. A Crawl Tracker track draws the tracker's own mask outline in the pink track colour. An older stored pair (outline on or off, outline or box) maps on: off stays off, on with box is *Box*, else *Outline*. |
| | *Rejected tiles* | The red hatching of the tiles the Subject level leaves out. Listed only while *Occluder Rejection* is on. |
| | *Your in-focus mark* | The pink ring set with Shift+click (see [Rating frames](#rating-frames)). |
| | *AF box line* | *Solid* (default: corner brackets on big boxes) or *Dashed*. A frozen box is dotted either way. |
| | *AF box opacity* | 15 to 100 %, default 60 %. The labels stay opaque. |
| | *EXIF readout* (E) | See [The EXIF readout](#the-exif-readout). |
| Viewer layout | *Theme* (no hotkey) | The colours of the viewer: *Dark* (default, the original look), *OLED black*, *Light* or *Cobalt*. Layout, sizes and fonts stay the same; the data colour scales of the maps and the level colours keep their meaning (the level colours are darker in *Light*). Kept in the browser (`afv.theme`), applied before the page is drawn, and shared with Pair Rating and the anchor page. The page reloads when you pick one. |
| | *AF panel* (I) | Hidden, compact (a two-line card on the image) or extended (the panel on the right). |
| | *Filmstrip* | The strip under the image (W). On by default and independent of the AF panel (I). Without it the image uses the full height. |
| | *Zoom navigator* (Shift+I) | The whole frame in the lower left corner of the image with a rectangle for the visible part, while the view is zoomed beyond fit. On by default. See [Zoom and pan](#zoom-and-pan). |
| | *Follow target when zoomed* (L) | Auto, AF box or Subject, the same choice as the *Follow* button of the rail (Auto follows *Rating*). See [Zoom and pan](#zoom-and-pan). |
| Scores | *Focus levels* (h), *Rating mode* (M) | Same as the toolbar controls. |
| Rating | *Subject mode · AF box level when no subject* | A frame with no subject measurement shows its AF-box level in the Subject mode, marked *AF box*, instead of no data. A subject selected with T or by AutoSubject replaces it. Default: on. A viewer setting saved in `field/_viewer/config.json` (`subject_af_fallback`). |
| Rating | *Rating tools* | The tools for rating frames yourself, to build a labelled set: the grade and tag buttons in the AF panel and the summary, keys 1 to 7 and Delete, the Shift+click in-focus mark, the *Your in-focus mark* overlay entry, the *My ratings* section of the Filter panel, the rating chips on thumbnails and in the filmstrip, `you:` and the rated count in the status bar, the automatic blind mode of folders named `blind`, and their rows in the key help. Off: all of these are hidden, and the rating keys and Shift+click do nothing (they do not fall through to other keys). The focus levels, P(sharp), the rating mode and everything else stay. Your ratings file is kept as it is, and the blur-scale panel's automatic reference still uses your Sharp ratings. Default: off for a new user, on when the ratings file already holds a rating. Your own choice, once made, holds for every browser and after a restart: a viewer setting saved in `field/_viewer/config.json` (`rating_tools`). |
| | *Reference noise* | *Matched* (default) or *Clean*: whether the [blur-scale swatches](#the-blur-scale-panel) carry the noise of the frame on screen. Display only. A viewer setting saved in `field/_viewer/config.json` (`blur_noise`). |
| Browser | *Thumbnail size* | Thumbnail width, 110 to 360 px, default 170. |
| Browser | *Lossless full view · local* | Off by default, kept in this browser. On, the full-size RAW views of Shift+S (*RAW*, *RAW + pass*) reach the browser as uncompressed pixels instead of a JPEG, so they are exact (the JPEG changes pixels by tens of grey levels at the worst places). Only for a browser on the server's computer: about 134 MB of pixels per frame (180 MB sent as RGBA), about 0.5 GB more server memory, about 180 MB per frame in the browser. Any other computer gets the JPEG, and the badge says so. The camera JPEG source is not affected. |
| Subject detector | *Detector* | On by default. The neural networks: the YOLO subject detector, used only when you press T (the candidates on the whole frame, the subject mask of every frame of the tracked burst). Off: no model is loaded; T follows a dragged box with the Template Tracker and measures the box only, without a subject mask. The Detector Tracker is then greyed, and the detector settings say *no effect*. A viewer setting saved in `field/_viewer/config.json` (`neural_networks`). Greyed (*forced off by* the variable) when `--detector off`, `MAGPIE_DETECTOR=off` or `MAGPIE_SUBJECT=0` turned the detector off. |
| Subject detector, Performance | *Detector mode*, *Detector model* (card *Subject detector*); *Detector backend*, *onnxruntime provider*, *onnxruntime threads* (card *Performance*, shut by default) | Dropdowns for the detector's engine. An option that cannot run on this computer is greyed, and its tooltip gives the reason (the ncnn package or the model's ncnn files missing, a provider not in your onnxruntime build, no model file in the models folder). *Detector mode*: Fast or Exact, see [Detector mode](#detector-mode). *Detector backend*: Automatic, ncnn (Vulkan GPU) or onnxruntime; the Automatic entries of this tab name what they choose now in brackets, for example `Automatic (ncnn)` (from the open detector session, else from what is installed), `Automatic (CPU)` for the onnxruntime provider, `Automatic (Detector Tracker)` for the burst tracker, and `Automatic (…)` when that is not known yet; *onnxruntime provider* and *threads* apply when onnxruntime runs the detector. *Detector model*: the YOLO file in the models folder; the next subject selection uses it; the model is part of the subject version, so a stored selection is measured again from its stored boxes with the new model the next time its folder is opened. Backend, provider and threads change only the speed. Every change restarts the detector in the background. All five are saved in `field/_viewer/config.json` (`det_mode`, `det_backend`, `det_model`, `ort_provider`, `ort_threads`). When `MAGPIE_DET_MODE`, `MAGPIE_DET_BACKEND`, `MAGPIE_SUBJECT_MODEL`, `MAGPIE_ORT_PROVIDERS` or `MAGPIE_ORT_THREADS` was set when the viewer started (for the mode, without `--det-mode`), the variable wins: the dropdown is disabled and names it. With Neural networks off the choices are saved and marked *no effect now*. | Under each label a one-line description says what the choice does and costs (Fast about 42 ms per call on ncnn fp16 and 71 ms on the INT8 model, Exact about 209 ms); a control an environment variable forces says *forced by NAME*, and one without effect (the detector is off) says *no effect*.
| Burst tracker | *Burst tracker* (K) | Automatic, Detector Tracker or Template Tracker, and the Landmark Tracker and Pan Diff Motion Tracker when *Pan Diff overlay* (Experimental) is on. K cycles Automatic and the trackers left on that can run, the same list before and after the settings open. A stored Crawl Tracker choice from an older version becomes Automatic. Automatic names what it picks now, for example `Automatic → Detector Tracker`: the first tracker left on and able to run. A tracker that cannot run (the Detector Tracker needs *Detector* on) or is switched off is greyed with the reason. The same choice as the K key, which moves the dropdown too. Kept in this browser. |
| Burst tracker | *Detector Tracker*, *Template Tracker*, *Landmark Tracker*, *Pan Diff Motion Tracker* (the last two only with *Pan Diff overlay* on) | One on/off switch each, with a hover description and the cost per frame (Template about 50 ms, Detector about 200 ms, Pan Diff about 120 ms, Landmark about 700 ms). K and the dropdown use only the trackers left on; at least one stays on. Kept in this browser (`afv.tkoff`). |
| Experimental | *Show experimental options* | Off by default. Shows or hides the experimental entries below; kept in the browser. |
| Experimental | *Occluder Rejection · tiles* | Off by default. On: the Subject mode leaves out the tiles where a sharp twig, leaf or blade crosses the subject (they are hatched red, and the label under the subject counts them); off, every qualifying tile of the subject counts and nothing is hatched. A viewer setting saved in `field/_viewer/config.json` (`occluder_reject`). Switching it measures the Subject mode of the analysed frames again, in the background. |
| Subject detector | *Eye / head / body parts (Subject)* | Off by default; the same switch as the *Detailed* checkbox of the *AutoSubject* top-bar button. On: after the subject mask the viewer looks for the subject's eye, then its head, then its upper body (a person with RTMPose and YuNet, a mammal with RTMPose AP-10K, a bird with the Bird Eye Pose model, else the library's eye detector), draws the boxes on the subject, and the Fusion zone moves to the first one found (eye, else head, else body, else the subject zone as before); the Subject Score stays on the whole subject. Library View names the part measured. Needs the models: `python launch.py --get-part-models`. With the bird model (`python tools/export_bird_eye.py`, see DETECTOR.md) the bird eye lands within one eye-box unit of the eye on about 79 % of the frames where the user tapped one (146 frames, one session); an eye the model is less than 90 % sure of is dropped and the head box is measured instead; the classical detector it replaces hit none of them. Treat it as a prototype. A viewer setting saved in `field/_viewer/config.json` (`part_stage`). Switching it measures the selected subjects again when asked for. |
| Experimental | *Bayer Denoiser · RAW panel* | Off by default. On: the library view's RAW decode shows a second, denoised panel under the crop. It feeds no score. Kept in the browser. |
| Experimental | *Motion measurements* | Off by default. On: the Blur Meter and the smear estimate are measured and shown (badges, filmstrip bar, AF panel and Library rows, the Motion view, key D); the frames already analysed are measured again in the background, shown in the activity area. Off: nothing is measured (the first pass skips it) and every motion reading, button and the D key is hidden; the AF panel and Library rows say *Disabled*. It feeds no level and no score, so levels are the same either way. Saved in the viewer config. |
| Experimental | *Pan Diff overlay* | Off by default. On: key N and the toolbar *Pan Diff* button draw the [Pan Diff overlay](#the-motion-overlay); Ctrl+click, Ctrl+drag, u and Shift+U place and remove User Anchors. Off: the button is hidden and those keys do nothing. Kept in the browser. |

### Caches

The *Caches* section of the settings page (closed at first) lists what the viewer keeps in its state folder and in memory, one row per section with what it holds, where it lives (a path inside the state folder, or *memory*), how many entries and how many bytes, and a reset button. Use it to see where a file is, to free space, or to make the viewer measure again after a change of camera, lens or model.

- *Focus results*: the analysed rows, `cache.json` and their copy in memory. Reset drops them and analyses the open folders again from the start; the activity area in the top bar shows the pass. A pass that is running is cancelled first.
- *Previews*: thumbnails, preview images and EXIF readouts, in memory only.
- *Image views*: the library view, focus map, Defocus map and RAW feature results of the last frames, and the Defocus map files in `defocus_view/`.
- *Subject tracks*: the selections in `tracked.json` and the track results in memory. *Automatic tracks* removes only the selections AutoSubject made and leaves the ones you made with T; *All tracks* removes those too. AutoSubject then selects the subjects again.
- *Calibrations*: `lens_floor.json` (Lens Floor); it is measured again at the next folder pass.

*Reset all* does all of the above. It never touches your ratings, the culled-copy log, the viewer config or the settings kept in the browser. The buttons that lose something ask first. The result shows in the activity area.

### Page behaviour

These behaviours are fixed (earlier versions had a switch for each):

- *Shooting-info rows*: *Edit rows* under the Autofocus and Exposure & lens sections of the AF panel opens an editor: drag a row by its handle (or use the arrow buttons), *Hide* or *Show* a field, *Done* (or leaving the image view) to leave. This order applies to the AF panel only. *Reset order* (also in the settings) restores the original order with every field shown. The E overlay readout has its own editor, *EXIF readout order, Edit* (or Shift+E), see [Edit the readout](#edit-the-readout).
- *Collapsible details*: the AF panel groups its tables into sections (*Exposure & lens*, *Rating*, *Autofocus*, *AF box*, *Focus distance*, *Burst*, *Subject*). Each section header is a band across the panel, and the key / value tables of all sections share one label column. Each section shows a one-line summary and opens on a click. *Exposure & lens* and *Rating* are open at first; each section remembers open or closed. The file head at the top (name, folder, burst position bar, pre-capture mark) is always visible.
- Compact style: small toolbar and buttons, tight rows, a narrow AF panel.
- One term per concept: *Levels* (toolbar), *Focus levels* (settings), *My in-focus mark*, *My ratings* (Filter panel section), *Library view*. The rating switch is *Rating* everywhere, the follow switch is *AF box / Subject*, and the AF panel calls the tracker's rectangle *Subject box*.
- Sticky burst headers: the burst header stays at the top of the thumbnail list while you scroll through its frames.
- Collapsible settings: each section of the settings page has a title you click to open or close it. *Performance* and *Caches* start closed; every section remembers open or closed in this browser.
- Narrow layout: in a window narrower than 900 px the AF panel leaves the side of the image and becomes an overlay: the **Info** button of the top bar or `i` cycles hidden, compact (the card stays) and extended (the overlay), `Esc` closes the overlay, and the *AF panel* setting is left alone; the state is kept for the session only and starts as compact when the setting is extended. The filmstrip burst labels are short (*B3 · 12*).
- Level legend: the status bar shows the level colours (*Sharp*, *Probably sharp*, *Not sure*, *Nothing to judge*, *Too noisy to judge*; wrong part only with `MAGPIE_WRONGPART=1`) while the focus levels are shown.

Pink marks the selected or tracked subject only (its box, its label and the status text that says its levels come from it). Other status text uses the dim or the warning colour: the tracker prompts and the *no neural network* note, the AutoSubject progress and the follow note.

## The AF panel

I (or *Info*, or *Settings, Viewer layout, AF panel*) cycles three states. *Hidden*: the image alone. *Compact*: no panel, and a small semi-transparent two-line card at the upper right of the image (it stays in the image pane beside the library view, is left out under a full-size library view, and takes no mouse clicks). Line one: the level colour and name and `p_sharp`. Line two: the Blur Meter value (`≋ 14 px`, with a stroke along the motion direction; `≋ ?` when the reading is weak, `≋ –` when the zone has no reading), `·`, and where the level comes from (*AF box*, *Subject*, *tracked*, *AF box (no subject)*). With the levels hidden (H, blind mode) the card is not drawn. *Extended*: the full panel described below.

The panel on the right in viewer mode (`afPanel`) has these parts, in this order:

- *The file head*, always visible: the file name, the folder, the **burst position bar** and the pre-capture mark (when there is one). The bar has one tick per frame of the burst: grey before this frame, white on it, dim after it. It reads `frame k of n` and the burst's frame rate. A burst of more than 60 frames gets a continuous fill bar instead (the ticks would be too thin). On a pre-capture burst whose press frame is known, frames count from the press: frame 0 is the first frame taken after the full press, the buffered frames before it are negative and amber, and a gap (a notch on the fill bar) marks the press. A pre-capture burst without a found press frame is numbered from 1. A small amber triangle above the press tick (frame 0), or above the notch on the fill bar, marks the press.
- *Exposure & lens*, the shooting-info table.
- *Rating*, below. Its summary line reads `<Level> · <source>` in the level colour, for example `Sharp · Subject`, and stays visible when the section is open.
- *Autofocus*, *AF box*, *Focus distance*, *Burst* and, once you selected a subject, *Subject*.
- The numbers behind P(sharp) (the method, Fusion Score, RAW detail, the Subject Detector) are no longer a section of this panel: the Library view (V) lists them as the *Algorithms* panel, with the weight of each.

**The Rating section** follows the Rating mode (M) and shows what the viewer applies to this frame, in three groups:

- *Sharpness*: the source (*AF box* or *Subject*), a four-step indicator (sharp lights four segments, likely three, unsure two; a level outside these lights none), the verdict pill (below). Under it the other measurement, when there is one (*AF box* when the level is the Subject's, *Subject* when the level is the AF box's), the *Box offset* (marked *lagged* from 0.65 box sizes) and the *Sharpness rank* `k of n in burst`.
- *Motion*: the Blur Meter of the same region as the level (the AF box, or the subject in the Subject mode) as a four-step indicator of its own (none four segments, slight three, visible two, heavy one) in the blur colours, the length in px, the arrow along the blur direction and *limited by 1/N s* when the exposure caps it. States without a value say why (*not measured (no subject selected: T)*, *no subject to rate*, *not rated*, *blur ?* when too few tiles were rated).
- *Tracking*: the tracker and its note, or *No subject selected · T selects one*.

A note follows for the *wrong part*, *no edge*, *beyond calibrated noise*, *no data*, *no subject found* and *points* cases; in the Subject mode a frame without a selection says *Press T to select the subject of this burst*. The Library view button and, with Rating tools on, the rating buttons close the section. Switching the mode with M refreshes the section at once, in viewer mode and also in the panel of the overview grid. In AF box mode a burst with a selected subject is rated on the AF box (grid badges, chips, burst counts, Best, filters and ranking follow M); the selection stays drawn and the Rating section lists the Subject measurement as its second sharpness row.

The headline and the rows read the measurement the viewer applies to the frame. The *Subject* level of a frame whose burst has a selected subject is the selection's, not the level of the subject finder's own measurement, which can be absent (older versions showed `Subject: no data` next to a sharp headline for this reason).

The *Subject* section shows a one-line summary on the right: it says selected, seed, lost or none. The text *following the subject through the burst…* shows only in the activity area of the top bar, never in the panel.

With scores hidden, the Rating section says that the levels are hidden and shows the rating buttons. Rows with no value are left out.

**Pre-capture mark *(proposed: Press Mark)*.** On a CR3 shot with pre-capture on, a small *PRE* icon (the stopwatch with the arrow pointing back) sits above the score block, in this panel and in the left column. Muted amber: the frame was written from the camera's buffer, before the full press. Bright with a *press* tag: the first frame taken after the full press. Dim: taken after it. The tooltip gives the number of buffered frames; the press frame is found from a counter in the maker notes, with +-1 frame uncertainty. A press with no rise in the counter (it ended inside the buffer) shows the icon alone. Nothing shows with pre-capture off. The icon is display only: it changes no score, and `precap` in the frame data of `/api/folder` carries the same values.

### Subject

This section appears after you select a subject with T ([Selecting the subject (T)](#selecting-the-subject-t)):

| Row | Meaning |
|---|---|
| Selected subject | The tracker, the frame you selected the subject on and the time, and whether the level came from the subject mask (*mask*) or the subject box (*box only*). This frame's level, p and rank are in the score block above. Shift+T clears the selection. |
| Tracker | The tracker and how it placed this frame's box, with its confidence values (NCC, detector) where it has them, and the seed frame. |
| Subject box level | The merged model's level and P(sharp) of the subject box (*RAW* or *JPEG only*). Scores shown only. |
| Detail Contrast · library p | The library's box-only p of the subject box and its level. Scores shown only. |
| AF box on the subject | How much of the AF box lies on the subject box, with the IoU of the two. |

### Autofocus

The camera settings, read from the maker notes with exiftool:

| Row | Meaning |
|---|---|
| Focus mode | One-shot or Servo. |
| Servo | Servo AF characteristics: Case Auto or a Case. |
| Case Auto | The Case Auto setting (shown only in Case Auto). |
| Tracking sensitivity | Servo tracking sensitivity (shown with a sign). |
| Accel/decel tracking | Servo acceleration/deceleration tracking (shown with a sign). |
| AF area | AF area mode. |
| Subject to detect | Subject detection setting. |
| Eye detection | Eye detection setting. |
| Whole-area tracking | On or off. |
| Subject switching | Subject switching setting. |
| Servo 1st / 2nd image | Servo first-image and second-image priority. |
| Initial AF point | Initial Servo AF point. |
| Action priority | Action priority setting. |

### AF box

| Row | Unit | Meaning |
|---|---|---|
| Mode | | `subject box` (single), `N in-focus points` (multi) or `none`. |
| Kind | | `HEAD/EYE` or `BODY`. If the smoothed kind (majority over 5 frames, `KIND_WIN`) differs, it is shown as `(smoothed: ...)`. Canon's head and eye boxes are square, which is how head is detected. |
| Size | % of image width · px | Box width as a share of the image width, and the box size in pixels. |
| Frozen / jump | | *Frozen*: the box coordinates stayed identical for at least 3 frames while more than 2.5 % of the frame outside the box changed (`FREEZE_RUN = 2`, `FREEZE_OUT = 0.025`, measured on a 32 × 22 grey grid with a change threshold of 6 grey levels). It means the camera probably left the box where it last had the subject. A whole-frame change from panning also passes the test. *Jump*: the box centre moved more than the mean size of the two boxes since a frame at most 0.1 s earlier. `same for N frames` counts identical boxes in a row. |
| Box speed | px/s | Speed of the box centre in image pixels per second, from the previous tracked frame at most 100 ms earlier. |

In the park1 field data, *frozen* was a specific but insensitive flag: when set it usually meant a lost subject, but most losses were not flagged (see `notes/FIELD-PARK1-BOX.md`).

### Focus distance

| Row | Unit | Meaning |
|---|---|---|
| At exposure (lag-corrected) | m | The lens focus distance at the moment of exposure. The camera's focus-distance tag lags the image by about 2.5 frames (`FD_LAG`), so the value is interpolated from later frames of the burst. |
| Tag / bracket | m | The raw tag value (`fd_mm`), the lens distance bracket (lower to upper, in m), and the source: the float value from tag 0x4058 if it is plausible, else the bracket midpoint. |
| Depth of field | mm | Total depth of field at the lag-corrected distance, from 2·N·c·s²/f² with a circle of confusion `c` of 0.03 mm. |
| Focus speed | m/s | Rate of change of the focus distance. |
| Direction reversal | | `yes` at a turning point of the focus distance with swings of at least half the depth of field on both sides (`REV_DOF = 0.5`). Swings under a quarter of the depth of field are treated as noise (`REV_NOISE = 0.25`). This flags hunting. |

### Sharpness

This section appears only when scores are shown. The first four rows are the absolute focus model; see [FOCUS-MODEL.md](FOCUS-MODEL.md) for the details.

| Row | Unit | Meaning |
|---|---|---|
| Level / p_sharp | 0 to 1 | The level in the active rating mode and source, and the model probability that the subject is sharp. |
| Motion blur (Blur Meter) | level, px, degrees, La, Lc, tiles | The motion blur of the frame: *none*, *slight*, *visible* or *heavy*, the blur length in full-resolution px and its direction (0° horizontal, 90° vertical), the smooth lengths along (La) and across (Lc) that direction and the number of tiles rated. Measured in the AF box (the union box of the in-focus points on a multi-box frame; its surroundings too when the box is too small to give 3 tiles). *unsure* when fewer than 3 tiles were rated. See [Motion blur badge](#motion-blur-badge). |
| Tile edge steepness | ratio, 0 to about 1 | `fa_tile75`: the 75th percentile, over 160 px tiles of the box, of the steepness of coherent edges (gradient divided by the local grey-level range). In brackets: the number of tiles with enough edges. |
| Detail over grain | natural log | `fa_hf`: log of the fine-detail power in the box over the power that sensor noise alone would give. In brackets: the noise sigma in grey levels. |
| Outline blur σ | px | `fa_ob`: median blur sigma of the major step edges in the box (bird outline, markings), and the number of edge points used. A frame with at least 50 points and σ ≥ 3 px is marked *wrong part*. |
| Old: es / reference | ratio | The older, burst-relative edge steepness `es`, the burst reference it is divided by, and the contrast floor used (25, 40 or 60 grey levels). |
| Old: es_rel | ratio | `es / reference`, the scope of the reference (burst, or a fallback group: optics, style, folder), and the old verdict. Kept for comparison. |
| Ring vs box (bg_rel) | ratio | Edge steepness of a ring around the box over that of the box (`bg_ratio`), divided by its median over the burst's sharp frames. High values suggest that focus went to the surroundings. |
| Motion blur excess | ratio | Direction imbalance of edge widths in the box, minus the burst median of the sharp frames. A motion-blur indicator. |
| Smear estimate | px | Predicted motion smear: box speed times exposure time. |

The "Old" rows, ring, motion and smear rows come from `field/sharp.py` and `field/burst.py`. They are not part of the level.

#### Motion blur badge

With *Motion measurements* on (Settings, *Experimental*; off by default, then no badge), on every frame with an AF box a second badge sits under the level badge on the thumbnail: the blur length in px (*no blur* when it is below 15 px), in a colour scale of its own (blue-green none, blue slight, violet visible, orange heavy) so that it is not mistaken for a level. The levels are none below 15 px, slight 15 to 30, visible 30 to 60 and heavy from 60 px. A grey *blur ?* means fewer than 3 tiles of the box could be rated, so no level is given; a frame with no AF box has no badge. A small box (an eye box) is rated on smaller tiles and, if that is not enough, on the box and its surroundings; a smear longer than the tiles can read shows as *≥ N px* (at least N px). A smear cannot be longer than the image moves during the exposure, so the value is limited to the shutter time times 30,000 px/s (about 120 px at 1/250 s, 30 at 1/1000, 9 at 1/3200); when the limit applies, the tooltip says "limited by the 1/N s exposure" and gives the measured length. Hover the badge for the level, the length, the direction, La and Lc (the smooth length along and across the blur direction; a large Lc means the box is soft whatever the cause) and the number of tiles used. The Sharpness section of the panel has the same in its *Motion blur* row. The Blur Meter reads the AF box, finding along which direction the image is smooth and for how long, and rates only the excess along over across. It is a display aid: it does not change a level, P(sharp) or any stored value, and the levels were set against shutter-speed proxies and synthetic smears, not against human ratings. Readings below about 20 px are noisy. A subject that is out of focus can still read as blur, mainly a large, heavily defocused subject, so read it next to the level: a soft level with *none* blur is defocus, a sharp or likely level with a long blur is a subject that moved. With scores hidden (h) the badge and the row are hidden. The values are cached with the frame row, so folders analysed before this version are measured again once.

### Exposure & lens

| Row | Meaning |
|---|---|
| Shutter | Exposure time and shutter mode. |
| Aperture / ISO | f-number and ISO. |
| Lens | Lens model at the focal length in mm. |
| IS | Image stabilisation mode. |
| Drive | Continuous drive mode. |
| Picture style | Picture style and its sharpness setting (the embedded JPEG is processed with it). |
| Level (roll / pitch) | Camera level in degrees. |
| Body | Camera model. |

### Burst

| Row | Unit | Meaning |
|---|---|---|
| Burst | ms | Burst number, frame i of n, and the time since the first frame. |
| Length | ms · fps | Burst duration and frame rate. |
| Sharp / likely (level) | frames | Frames in the *sharp* and *likely* levels, out of the tracked (single-box) frames. Shown only with scores. |
| Head/eye box share | % | Share of tracked frames with a square head or eye box. |
| Lost / frozen / jumps | frames | Frames without a subject box, frozen frames, box jumps. |
| First lost | ms | Time of the first frame without a subject box. |
| Head↔body flips | per s | Rate of changes between head and body box. Some flicker is normal in flight. |
| Focus distance | m | Lag-corrected focus distance at the start and end of the burst, and the number of direction reversals. |
| Best frame | | The ★ frame of the burst. Shown only with scores. |

## Focus levels

The level is the main verdict for each frame. It is computed in `field/focus_abs.py` (`classify`) and `field/burst.py` (`analyse`). `p_sharp` is the model probability that the bird in the AF box is sharp; any part of the bird counts.

**The verdict pill and the level words.** Wherever a frame's level is shown (info panel, Rating section, status bar, Library view header and headline, the label on the image) it is one coloured pill: the score as a percentage first, then the level word, for example *93% · Probably sharp*. The percentage has a fixed width, so it does not move when you step through frames. There is no separate score number; the hover tip of the pill gives the score to three decimals. A frame whose level is withheld (*Nothing to judge*, *Too noisy to judge*) shows the model's indicative percentage in the pill. A frame that is not scored yet shows the word alone, and the pill is hidden with the scores (h, blind mode): the level word would give the verdict away (see *Hidden scores*). The words are plain: sharp is *Sharp*, likely *Probably sharp*, unsure *Not sure*, no edge *Nothing to judge*, beyond calibrated noise *Too noisy to judge*, wrong part sharp *Wrong part is sharp*, no subject found *No subject found*, lost *No target*, no data *No data*. The names in the API and in the tables below are unchanged.

**The evidence cards.** Under the verdict, in the info panel and in the Rating section, up to four cards say why the level is what it is. Each has a 64 px picture, a heading, one plain sentence and a strength bar (strong, good, neutral or weak; the bar says how much the measurement argues for a sharp frame). *Edge crispness* shows the AF box (or the subject zone) with its edge heat; *Fine detail* is RAW Detail and Green Detail together; *Noise* describes the noise itself, from the frame's noise reading against the Noise Ceiling: *Low noise (ISO N).* (green bar, under half the ceiling), *High noise (ISO N), still within the range the rating can judge.* (amber, up to the ceiling) or *Very high noise (ISO N), above the range the rating was fitted on: the score is rough.* (red, over it); the bar length is the share of the ceiling. *Against the burst* has no picture and reads *Sharper than N of the other M frames*. A card needs the rows behind it and is left out when its algorithms are off. On a frame whose level is withheld there are no cards; the existing grey note says why. The *Cards* / *Rows* switch (no hotkey, remembered) shows the same Algorithms rows as a list with their signed contributions instead. The cards come from the same data as the Library view's Algorithms panel, fetched when a frame is shown; they are hidden with the levels (h) and in blind mode.

**Level colours.** The four levels run cool to warm: Sharp teal, Probably sharp blue, Soft amber, Very soft rose. The other states keep to styles that are not on that spectrum:

| State | Look |
|---|---|
| Sharp, Probably sharp, Soft, Very soft | solid, in the four colours |
| Not sure (an errored frame, no score) | dashed outline in neutral grey; a dashed bar |
| Nothing to judge, Too noisy to judge (withheld) | diagonal slate stripes |
| Wrong part is sharp | solid violet |
| No subject found | dotted violet outline; a dotted bar |
| No target (lost) | solid mid grey |
| No data | faint grey |

The film strip, the burst ticks and the thumbnail bars sit on one neutral grey (`#4a4c52`) in every theme, so the colours read the same on Dark, OLED, Light and Cobalt. Each theme keeps the four hues and shifts only the lightness where a hue would fall under 3:1 non-text contrast (WCAG 1.4.11): Light uses darker hues on its white panels, and the strip uses a lighter Very soft. The contrast of every bar against its background is in the table below.

| Level | Dark, OLED, Cobalt and the strip | on the strip `#4a4c52` | on Dark panel | on OLED | on Cobalt | Light | on white | on Light cell `#e4e5e7` |
|---|---|---|---|---|---|---|---|---|
| Sharp | `#2fb9a6` | 3.52 | 5.72 | 8.36 | 6.57 | `#0f7a6c` | 5.22 | 4.14 |
| Probably sharp | `#7fb6e8` | 3.99 | 6.48 | 9.47 | 7.45 | `#1f6fb5` | 5.25 | 4.17 |
| Soft | `#e8a33d` | 3.98 | 6.47 | 9.45 | 7.43 | `#a85d00` | 4.96 | 3.94 |
| Very soft | `#f0738a` | 3.08 | 5.00 | 7.30 | 5.74 | `#c0233f` | 5.91 | 4.69 |

The same look is on the grid bars, the filmstrip bars, the burst ticks, the legend, the level chips and the filter, the verdict pill, Library view, the AF panel and the Fusion weights card; the shapes inside the old bars are gone, the hover tips name the level.

| Level | Colour | Rule | Meaning |
|---|---|---|---|
| sharp | green `#3fb950` | `p_sharp ≥ 0.80` | Out of fold, you rated 89 % of the frames in this level sharp (85 to 96 % in every ISO level). |
| likely | light green `#a3d65c` | `0.50 ≤ p_sharp < 0.80` | 68 % rated sharp. |
| unsure | yellow `#e3c341` | `p_sharp < 0.50` | Out of fold, 40 % of the frames from 0.20 to 0.50 and 4 % of those below 0.20 were rated sharp (the separate *soft* level below 0.20 was dropped on 2026-10-15: the shot is unusable either way). |
| no edge (`noedge`) | orange `#d9822b` | No 160 px tile of the box has enough crisp, coherent edges, while the noise could be measured. | Nothing in the box is sharp enough to measure: usually defocus, sometimes featureless plumage. |
| beyond calibrated noise (`overnoise`) | grey `#b4bac4` | The box would be *no edge*, but the frame's measured noise is above the range the Fusion Score was fitted on (about 6.4 on the noise scale; the server sends the number). | No score: at this noise a missing edge may be the noise's doing, so the frame is not called soft. It ranks like *no edge* (last). A scored frame above that noise keeps its level and shows a small *extrapolated* note; its hover tip gives the measured noise and the limit. |
| wrong part sharp (`wrongpart`) | pink `#ff6fb5` | A *sharp* or *likely* frame whose outline blur σ is ≥ 3.0 px from at least 50 edge points. | Missed focus target: something in the box is crisp (often a grass blade or leaf) but the bird's outline is soft. **Off by default** (user decision 2026-10-10): set `MAGPIE_WRONGPART=1` before starting the viewer to get this level; without it no frame has it, and the filter and the legend hide it. |
| lost | grey `#8d8f96` | No single subject box (`af_mode` is `multi` with no selected subject, or `none`). | The camera had no subject and none was selected. No focus rating. |
| no data (`nodata`) | dark grey `#6b6d73` | A subject box, but the features could not be computed. | The box is too small (under 32 px, or under 128 px in either direction for the detail feature), or the noise could not be estimated. |

The level purity figures come from 250 frames rated in the two anchor rounds (your own blind ratings). They are stored as a comment next to `LEVELS` in `field/focus_abs.py`. Motion blur is not separated from defocus: a motion-blurred bird usually lands in *unsure*.

**Four levels since `merged12` (2026-10-18).** For a CR3 frame the level list is *sharp*, *likely*, *soft*, *very soft*. The level is the worse of two reads: how much blurrier the frame is than the sharpest frame of its burst, and how wide its blur is in sensor pixels against a scale that follows camera, lens, aperture and noise (the sensor pitch and f-number come from the file, so a 20 MP body is not judged by a 45 MP body's scale). *Unsure* now means only that the frame errored out. A frame with no measurable edge, or with noise above the fitted range, is still ranked but is never rated above *likely*; the *no edge* and *beyond calibrated noise* levels are gone. RAW Detail no longer feeds the score. Starting the viewer with `MAGPIE_LEVELS=A` uses the second, coarser level set (cuts and caps in [ALGORITHMS.md](ALGORITHMS.md), Fusion Score). The text below on 0.82 / 0.45 cuts and the older levels is history of `merged11z`.

**With the C++ library (`cpp` box backend).** In the AF-box mode, `p_sharp` of a single-box frame is the merged model's P(sharp) ([FOCUS-MODEL.md](FOCUS-MODEL.md#merged-model-levels)): the RAW Box, RAW Detail and RAW Edge Width features of the CR3's RAW data with the RAW noise, plus the burst terms for a complete burst, computed once in the analysis pass (no JPEG pixel enters the score of a CR3). Its levels have their own thresholds. Since `merged11t` there are three levels: *sharp* = sharp, *likely* = slight, *unsure* = soft or very soft (the former *soft* level below 0.10 is dropped; a frame that was *soft* reads *unsure*). The cuts came from a fit over the four grades (835 graded frames of the retired 854 set, leave one burst out; history, the set is retired as ground truth since 2026-10-17); the table is from that fit, with its two lowest rows merged:

| Level | Rule | Graded sharp |
|---|---|---|
| sharp | `p_sharp ≥ 0.82` | 91 % |
| likely | `0.45 ≤ p_sharp < 0.82` | 59 % |
| unsure | `p_sharp < 0.45` | 19 % between 0.10 and 0.45, 6 % below 0.10 (older fit, split at 0.10 for the record) |

Since `merged11s` (2026-10-14, your decision) the cuts are 0.82 / 0.45 / 0.10, and since `merged11t` (2026-10-15, your decision) only 0.82 and 0.45 (before: 0.67 / 0.34 / 0.10, and 0.78 / 0.31 / 0.14 in `merged8`); the *Graded sharp* column above is from the older fit and has not been re-measured. On your 347 Pair Rating frames 90 % of the frames in *sharp* have an edge-width blur under 3 px (87 % before), and *sharp* holds 65 % of the frames under 3 px (84 % before); the 0.45 *likely* cut sits at your 3 px sharp / slight line. The *Previous* preset of the Model Weights page restores the cuts 0.67 / 0.34. A weight set saved with three cuts still loads; its third cut is ignored. Against the cuts of `merged7` (0.90 / 0.70 / 0.40) the balanced accuracy over the four grades rises from 0.405 to 0.540, the *sharp* level holds 67 % of your sharp frames instead of 36 %, and 91 % of its frames are graded sharp instead of 97 %. The ranking is the same, because the p is the same. The older figures of the Fusion Score's levels (96 % rated sharp in *sharp*) are in [FOCUS-MODEL.md](FOCUS-MODEL.md#merged-model-levels).

**Burst registration.** After the first pass of a folder the viewer registers the frames of each burst on one reference frame (the status line shows *registering bursts n / N*) and compares the fine green detail of the same patch of scene across the burst. A frame with more detail than the burst median gains P(sharp), a frame with less loses it, so it separates frames the Fusion Score alone rates alike. The Library View lists the step as the *Registered Green Detail* row of the merged model's table (x_rel and the change of the logit) and the headline P(sharp) includes it; the Model Weights page shows the same row. A frame that could not be registered, or a burst with fewer than two registered frames, shows *not registered* with the reason and keeps the Fusion Score. `MAGPIE_RGD=0` turns it off.

*No edge*, *no data* and the subject stage's *wrong part* (rows from before the rework that still carry subject features) work as before. The side panel shows *merged · RAW* or *merged · JPEG only* next to `p_sharp`; the *Merged model* line of the table says why a frame has no RAW reading and uses the JPEG only. Rows of the other backends keep the rule of the table above.

## Rating mode and subject source

The levels above answer one question: is the subject sharp inside the camera's AF box? When the AF box lags behind a subject that is still inside the depth of field, the box holds background, and a frame you would call sharp fails. The **Subject** rating mode answers a second question: is the subject sharp, wherever the AF box is? There is one subject source: the subject you select with T in a burst. The analysis of a folder does not look for subjects.

The *Rating* mode (*AF box*, *Subject*; M switches) chooses the level in use, and the choice is remembered in the browser. The *AutoSubject* button in the top bar sets the mode too: off is *AF box*; on starts its pass and the mode becomes *Subject* when the pass is done (see below). *AF box*: the subject inside the AF box (the rating described above). *Subject*: all of the selected subject. The mode also sets what zoom (Z) and follow (L) start from: the AF box, or the selected subject. In the Subject mode, T selects the subject of a burst by hand; with *AutoSubject* on (top bar), the viewer also selects one in every burst by itself (below), and T replaces the automatic choice. AutoSubject is off by default. A burst with no selection shows the level of its AF box (or *no data* with that setting off), and the AF panel says to press T.

**Automatic switch to Subject.** Whenever you start a subject pass from the *AF box* mode, the rating mode switches to *Subject* by itself when the pass is done, so the levels do not jump while the subject loads: after T, when the track ends with a subject (with *AutoSubject* on the other bursts are seeded as M does); after turning *AutoSubject* on, when its queue has ended and at least one burst has a subject. The toast says *Rating mode: Subject (the subject pass is done)*. The switch is cancelled by M (by hand at any time), Esc or Shift+T during the T track, turning *AutoSubject* off or opening another folder. If the pass fails or finds no subject, a toast says so and the mode stays *AF box*. Already in *Subject*: nothing changes. The *Detailed* checkbox starts no pass of its own (T measures again). Switching the mode shows no score that the scores switch (h) or a blind folder hides.

**AutoSubject.** Off by default: with *AutoSubject* off (the top-bar button) the viewer never looks for subjects by itself, in any situation, and the detector runs only when you press T. With it on, switching to the Subject mode (M, or the *AutoSubject* button), turning *AutoSubject* on while in that mode, and opening a folder or receiving new analysed bursts while in it, starts a queue: the burst on screen first, then the others in order, one at a time. For each burst without a selection, the viewer (1) takes a seed frame (the frame on screen if it has a single AF box, else the burst's first such frame, else its first frame) and runs the detector on it, (2) picks the detected subject that holds the AF box centre (the smallest one if several do), else the one nearest to it, (3) detects and measures that subject on the seed frame and shows the result at once, and (4) tracks it through the burst as T does, which replaces the seed result. Progress (*Subject: seeding 3 / 12*) shows in the status bar and the viewer line, not in toasts, so bursts that arrive while the analysis pass runs are seeded quietly. Only a run you started (switching to the Subject mode, opening a folder) ends with one toast that counts the selected bursts. Bursts that already have a selection are skipped, and a selection you make with T is never replaced. If the detector finds nothing on the seed frame, AutoSubject tries further frames spread evenly through the burst, stopping at the first frame with a detection (that frame becomes the seed and the track runs from it) or after 30% of the burst's frames (at least one). A burst where none has a detection stays unselected, and its header and the AF panel say *no subject found*; it is tried again only when you press T, when the neural networks are switched on, or when you open the folder again; Shift+T clears a burst the same way, and in the Subject mode the status line and the AF panel then say *subject cleared · T selects one · switching mode re-seeds* (without the last part when AutoSubject is off): AutoSubject leaves the burst empty until you select a subject with T or switch the rating mode to Subject again (also from Subject to AF box and back), which seeds every burst without a selection anew. The queue needs the neural networks; with them off, one toast says so. Turning *AutoSubject* off stops a running queue and removes the partial seed results it showed. Every frame of a selected burst draws the subject's pink tracked box (with its *TRACK* label when labels are on), as after T; the box appears with the seed result, and after a reload it comes from the stored selection. An automatic selection sets the levels in the Subject mode only, and the AF panel marks it *automatic*; switching back to AF box shows the AF-box levels at once. In the AF box mode an automatic selection is invisible everywhere (levels, follow target, subject box, Defocus map, status line and Burst track section); it is kept for the Subject mode, and the status line says *auto subject kept for Subject mode*. A selection made with T works the same way: it sets the levels in the Subject mode only, and AF box mode rates on the AF box.

### Selecting the subject (T)

1. Press T in the viewer (in browse mode T opens the viewer first). A message says *Select the subject: drag a box around it, or click a numbered candidate. Esc cancels.* With the neural networks available, the detector looks at the whole frame once and numbers the subjects it finds; a click picks the smallest candidate under the pointer. Without them there are no candidates, and the HUD says *no neural network: Template Tracker, box only, no mask*: drag a box around the subject (at least 32 px a side).
2. The seed frame is measured at once and shown with its pink box (the same measurement AutoSubject shows first; the burst track later gives the seed frame the same values). The burst tracker then follows that box through the burst (K picks the tracker: Automatic, Detector or Template Tracker, and with the Pan Diff overlay on also the Landmark and Pan Diff Motion Trackers; Detector needs the neural networks). Every choice is sent to `POST /api/track` and returns levels. The HUD says `tracking the burst …`.
3. Every frame with a tracked box is measured: the detector finds the subject's mask in the box, and the Fusion Score rates the sharpest zone of the mask's tiles (the Subject Score is kept as a secondary row). When there is no network, or no mask in the box, the frame is rated on the tracked box itself (*box only* in the AF panel). A frame where the subject left the frame or the tracker lost it gets *no subject found* and no rank.

The result applies to the whole burst at once, in the Subject rating mode (AF box mode rates on the AF box and keeps the selection drawn): the levels, p, the ranks, the best frame, the stars and the burst header's counts all come from the selected subject while the selection exists. The tracker shows in the `Tracker [K]` selector of the HUD, and the AF panel shows the [Burst track](#burst-track) section. Each burst keeps its own selection; they are kept in `tracked.json` in the state folder and come back after a restart. Each selection remembers its frames by file name and capture time, so it stays with its burst when files are added to the folder, and a file replaced by another image of the same name (the camera's counter wraps after 9999) drops out of it. After an update that changes how the subject is measured, the viewer measures the stored selections again from their tracked boxes when you open the folder; their levels can change then. Shift+T clears the selection of the current burst. The stored rows never change, so clearing it brings back the levels from before.

The library view and the main image use the same subject. The main image marks it with the pink tracked box; the mask outline is not drawn.

In the Subject mode, the library measures the edge steepness in 160 px tiles that lie at least half inside the subject's mask (grown by 8 px so the outline counts). The level rates all of these tiles. With *Occluder Rejection* on (experimental, off by default), it leaves out the tiles where a foreign object in focus crosses the subject: the library looks for sharp edges just outside the mask, follows them along their line into the subject, and drops the tiles whose strongest edges are mostly that object's. The dropped tiles are hatched in red on the image and in the library view. Details: [FOCUS-MODEL.md](FOCUS-MODEL.md#occluder-rejection). The levels are *sharp*, *likely* and *unsure* as in the AF-box mode, plus:

| Level | Colour | Meaning |
|---|---|---|
| no subject found (`nosubject`) | lavender `#a58fd6` | The burst has a selection, but the tracker has no box on this frame (the subject left the frame, or the tracker lost it). It filters like *unsure*. |
| no edge (`noedge`) | orange `#d9822b` | No tile of the subject qualified, or every tile was dropped because something crosses the subject everywhere (a fence in front of a small subject, for example). |
| no data (`nodata`) | dark grey `#6b6d73` | No subject is selected in this frame's burst, and the setting *AF box level when no subject* is off. With it on (the default) such a frame shows its AF-box level instead; see below. |

**AF box level when no subject.** A frame on which no subject detection or measurement ran shows the level of its AF box in the Subject mode, instead of `nodata`. That covers a burst with no selection yet (AutoSubject has not reached it, AutoSubject or the neural networks are off, AutoSubject found nothing on its probe frames) and a burst cleared with Shift+T. The AF panel says *AF box (no subject)* and keeps the hint to press T to select the subject of this burst. The thumbnail badge gets a grey *AF*, the burst header says *AF box levels*, and the AF box is drawn in the level colour. Where the tracker ran on the frame and had no box, the frame stays `nosubject`; a `lost` frame stays lost. When the subject arrives (AutoSubject, or T), the frame switches to the subject level. Thumbnails, stars, the best frame of the burst, the filters, culling and the disagreement filter all use the level shown. The switch is in the settings page, *Subject mode · AF box level when no subject*, on by default; it is a viewer setting saved in `field/_viewer/config.json` (`subject_af_fallback`). Off brings `nodata` back.

When you switch, the thumbnails, the stars and the best frame of each burst, the burst headers, the filters, the AF panel and the library view follow the level in use.

**How well the Subject level agrees with your ratings.** Measured before the selection with T existed, on the 249 frames you rated, with the detector's mask on the whole frame and occluder rejection on (pass = *sharp* or *likely* against your *sharp*, cross-validated by burst except the shipped row). These frames have been scored many times during development, so the figures are somewhat optimistic: AF box with the detector's subject stage (shipped then) 83 %, Subject 76 %. The masks of a tracked box have not been evaluated yet.

The Subject mode does not replace the AF-box mode. Use it on bursts whose AF box lagged. The AF panel line *AF box: X · Subject: Y (box lagged)* points at such frames where both levels exist. Details, intervals and the evaluation of the removed Camera and Hybrid sources: [FOCUS-MODEL.md](FOCUS-MODEL.md#subject-mode-and-subject-sources).

## Best of burst and burst headers

Frames are grouped into bursts (`field/burst.py`). A new burst starts after a gap of more than 0.3 s between frames, in a new folder, or when the drive or Servo settings change.

Within each burst, frames with a single subject box are ranked by the RAW model's P(sharp) (`mg_rank`) when they have a RAW reading, also when their level is withheld (*beyond calibrated noise*): the rank line then adds "ranked by the RAW model within the burst; level withheld: beyond calibrated noise". A frame with no RAW reading is ranked by its `p_sharp` as before. Frames in the *wrong part* level (none unless `MAGPIE_WRONGPART=1`) are ranked below all other frames (`Store.score`). Ties are broken by order.

- ★ marks rank 1, the best frame of the burst.
- ☆ marks ranks 2 and 3.
- Stars appear only when scores are shown and the burst has at least two ranked frames (`starOf`).

The **burst header** above each group in the grid (`burstHeader`) shows:

- the burst number and its frame count (`(k shown)` when a filter hides some frames);
- frame rate and duration;
- the start time;
- with scores shown, `sharp N · likely M · wrong part W of K tracked`;
- the number of lost and frozen frames;
- with scores shown, `★ FILE`, the best frame.

Click a burst header to jump to its best frame (or its first frame when it has none). B and Shift+B jump to the next and previous best frame. PageDown and PageUp jump between bursts.

## Filters

The *Show* list in the toolbar filters the grid and the filmstrip (`passes`). The level sections and the rating sections of the *Filter* panel (see [EXIF filters](#exif-filters)) do the rest. Filters apply only after the folder analysis has finished. The best-of-burst filters, the level sections and *disagree with level* use the levels of the rating mode in use (and of the selected subject in a burst that has one).

| Filter | Shows |
|---|---|
| All frames | Everything. |
| Best of each burst ★ | Rank 1 in bursts with at least two ranked frames. |
| Top 3 of each burst | Ranks 1 to 3 in such bursts. |
| Picked / Rejected / Unmarked | The frames you marked with `p`, with Shift+X, or with neither (see [Culling](#culling-c-and-c-c)). |

The disagreement test uses the question your rating answers for the focus model (its *focus class*): a tag decides it, *No subject* first, then *Wrong part in focus*, then *Motion*; without a tag, the grade decides it. For example, *Sharp + Wrong part in focus* counts as *wrong part*, and *Slight + Motion* counts as *motion*. A frame counts as a disagreement when:

- you rated it *sharp* and its level is *unsure*, *no edge* or *wrong part*; or
- you rated it anything other than *sharp* or *no subject*, and its level is *sharp*; or
- you rated it *soft*, *very soft*, *motion* or *wrong part*, and its level is *likely*; or
- you rated it *wrong part*, and its level is not *wrong part* or *no edge*.

Ratings tagged *No subject* (and the older v1 *no bird* ratings) never count as disagreements.

### EXIF filters

The *Filter* button next to *Show* opens a panel of chips, one section per property: *Focal length*, *Aperture*, *Shutter*, *ISO*, *Camera*, *Lens* and *Date*, then the two sections *Level* and *My ratings*. Each chip shows how many frames of the folder have that value. Only values that occur are listed. A section with a single value is greyed out.

- *Level*: *sharp*, *likely*, *soft*, *very soft*, *unsure* (errored frames), *no edge* and *beyond calibrated noise* (older rows only), *wrong part sharp* (listed only with `MAGPIE_WRONGPART=1`), *no subject found* (in a burst with a selected subject, the frames where the tracker has no box), *lost (no box)* and *frozen box* (frames with a frozen box). The chips are greyed out and ignored while the scores are hidden (h).
- *My ratings* (shown with *Rating tools* on): *rated*; *tracked, not rated* (single-box frames you have not rated, useful for rating a folder systematically); *disagree with level* (greyed out and ignored while the scores are hidden, see below); *with a situation tag* (frames whose scale v2 rating has at least one tag: Motion, Wrong part in focus, No subject); *wrong part / no subject, no point* (frames tagged *Wrong part in focus* or *No subject* whose in-focus point is not marked yet, useful for adding the points in one pass).
- Chips in one section combine with OR; sections combine with AND, and with the *Show* list. A frame can carry several chips of one section (a frozen box with its level, a rating with its tags). *Clear* resets all the filter sections. The button reads *Filter · N* for N sections in use, and a message names how many frames are shown.
- Buckets, so a zoom lens or a wide ISO range does not give one chip per value:
  - Focal length: steps of about 1.4x on the lens ladder 10, 14, 18, 24, 28, 35, 50, 70, 85, 105, 135, 200, 300, 400, 500, 600, 800, 1200 mm, for example *300–399 mm*.
  - Aperture: full stops f/1, 1.4, 2, 2.8, 4, 5.6, 8, 11, 16, 22. A chip covers one stop up to the next and shows the real range seen, so f/7.1 is in *f/5.6–7.1*.
  - Shutter: one stop wide from 1/8000 s, *[t, 2t)*. The first chip is faster than 1/4000 s, the last is 1/16 s or slower.
  - ISO: one stop wide from 100, *[ISO, 2 ISO)*.
  - Camera, lens, date: one chip per value. The date is the local capture date.
- Frames not analysed yet carry no EXIF in the viewer and are hidden while a filter is on. The filters reset when you open another folder.

## Hidden scores (blind rating)

Press `h` or click *Scores* in the toolbar to hide the focus model's output (`toggleScores`). While scores are hidden:

- boxes and thumbnail edges are drawn without level colours;
- badges, stars, `p_sharp`, the level dot, the *Rating* section are hidden, and the Library view shows its algorithm rows without values (see *The library view*);
- the *Focus map* (G) and the *Motion view* (D) are hidden and their buttons greyed; your choice comes back with the levels;
- Level picks in the Filter window are kept but ignored, and the *Filter* count leaves them out;
- the burst header and panel leave out the level counts and the best frame;
- the filmstrip focus bar becomes plain grey without its icon, and the motion-blur bar and the Motion view are hidden;
- every rating you give is stored with `shown = 0`.

![Score block with scores hidden](img/scores-hidden-panel.png)

With *Rating tools* on, a folder whose path contains `blind` (any case) always opens with scores hidden, and the Scores choice is not remembered for it. In other folders the choice is kept in the browser.

Ratings given with scores hidden cannot be biased by the level, so they are the most useful for checking the model. `refit.py` reports them separately.

Hidden mode does not hide everything. The [library view](#the-library-view) shows its algorithm rows and outlines while scores are hidden, without bars, numbers, levels or rule states, and the filters still select by level and rank, and B, Shift+B and a click on a burst header still jump to the best frame. If you want truly blind ratings, leave the filter on *All frames* (or *tracked, not rated*) and do not use those jumps.

## The filmstrip

The filmstrip (`stripRender`) runs along the bottom of viewer mode. W, the *Strip* button in **Options** and the *Filmstrip* setting turn it on or off; it is on by default and I (the AF panel) does not change it. It shows every frame of the current filter in order. Frames are 120 px wide with 3 px between them, and 18 px extra space between bursts. Only the part near the visible window is built, so folders with thousands of frames scroll smoothly.

Each frame shows:

- the thumbnail and the frame number (the digits at the end of the file name);
- one row of two thin bars under it (7 px high, outside the image), each half the frame width with a small gap. Only the colour carries the value. The left bar is in the level colour (see *Level colours*; a grey bar for a frame without a score, lighter grey for single-box frames; the tooltip gives the level and `p_sharp`). The right bar is the Blur Meter, in the blur colour (blue-green none, blue slight, violet visible, orange heavy), or grey hatching for a frame that is unrated or has too few tiles; the tooltip gives the px, the level and *limited by 1/N s* when the exposure caps it. The bars carry no icons;
- ★ or ☆, your rating as the same coloured letter chips as in the grid (the grade, then each tag, each in its own colour; tags alone when there is no grade), and `C` if copied;
- a tick for a frozen box and `×` for a frame without a subject box.

Each burst has a label (`Burst N · k/n fr · duration · fps`), a separator line and a bracket. The label stays visible at the left edge while its burst is partly scrolled out.

- Click a frame to go to it.
- Scroll with the mouse wheel.
- Click a burst label to go to the burst's best frame (when scores are shown) or to its first frame.
- The blue line under the bars is the focus distance of each burst, each burst on its own scale: farther up, nearer down, with the range in metres at the burst's first frame. The line is solid where the lag-corrected distance is known and dashed where only the camera's focus-distance tag is (usually the last frames of a burst, which have no later frames to correct from). Hover over the line for the range. The *Focus distance* button at the right turns it on or off; it is on by default and the setting is remembered.

The strip keeps the current frame centred.

## Rating frames

The rating tools described here are shown only with *Rating tools* switched on in the [settings](#settings) (off for a new user; on when the ratings file already holds a rating).

Since 2026-10-17 the ground truth for fits and evaluation is the owner's pair ratings (Pair Rating); the 854-frame graded set is retired and is neither fitted nor reported on any more. Your ratings are the only human ground truth for the focus model. The ratings of the blind raters in the research documents come from Claude agents; they are agent ratings, and the focus model was not fitted on them.

Rating scale v2 grades the blur you see at 100 % by its size: the diameter of the blur disc, in pixels of the frame. A rating is **one optional grade plus any set of situation tags**. The three grades describe the blur (earlier ratings may hold a fourth, Very soft, more than 6 px; the grade was removed 2026-10-15, such rows still load and show); the three tags describe the situation, and they combine with a grade and with each other. The wording is subject-neutral: *subject* is whatever you photographed.

| Key | Rating | Letter | Use when |
|---|---|---|---|
| 1 | Sharp (`sharp`), grade | `S` | Blur at most 1.5 px: as crisp as the lens and the f-number allow. |
| 2 | Slight (`slight`), grade | `s` | Blur 1.5–3 px: a little soft at 100 %, fine at smaller sizes. |
| 3 | Soft (`soft`), grade | `X` | Blur more than 3 px: clearly soft at 100 %. |
| 5 | Motion (`motion`), tag | `M` | Motion blur (streaks in one direction). |
| 6 | Wrong part in focus (`wrongpart`), tag | `W` | Something other than the subject (grass, a twig, the background) is crisp, but the subject is not. |
| 7 | No subject (`nosubject`), tag | `?` | No subject in the box, or you cannot tell. |
| Delete | clear | | Removes the grade, the tags and the in-focus point. |

Keys 1–3 set the grade, or replace the one you gave, and keep the tags. Keys 5–7 switch a tag on or off and keep the grade. A click on the grade button you gave removes the grade and keeps the tags. A rating with tags only (no grade) is valid. Several tags can be on at once, for example *Motion + No subject*.

The grade always describes the sharpest thing the tags point you at:

| Tags | The grade measures |
|---|---|
| none | the sharpness of the intended subject, in the AF box |
| Motion | the size of the motion blur, on the same disc scale |
| Wrong part in focus | the sharpness of the part that *is* in focus |
| No subject | the sharpness of whatever is in focus |

With several tags, the first of *No subject*, *Wrong part in focus*, *Motion* sets the meaning. The note under the rating buttons and their tooltips repeat it. A grade on a *Wrong part in focus* or *No subject* frame is still useful: the part of the library that estimates sharpness from noise and fine detail learns from any crisp area, whatever it shows.

**In-focus point.** On a frame tagged *Wrong part in focus* or *No subject*, Shift+click (or Alt+click) the part that is in focus in the viewer. The page stores the point in full-resolution image pixels of the CR3 (the coordinate system of the AF boxes, `img_w` × `img_h`), draws it as a pink ring with a cross, and the note under the rating buttons shows its coordinates. The click works at fit and when zoomed, and does not zoom or pan. Shift+click near the mark (within 14 px) removes it; a Shift+click elsewhere moves it. Rate the frame first: on an unrated frame the click only shows a hint. The point is optional, and any rating may carry one. Many Linux window managers take Alt+click for moving windows, so Shift+click is the reliable gesture there.

The limits are the defaults in `field/blurscale.py` (`LIMITS_PX`); `blur_limits` in `config.json` overrides them (see [ARCHITECTURE.md](ARCHITECTURE.md#configjson)). Press R for the [blur-scale panel](#the-blur-scale-panel), which shows what each grade looks like on this shoot and what focus miss it means.

Ratings given before scale v2 keep their v1 labels (sharp, slightly soft, soft, motion blur, no bird, wrong part sharp). The page shows them with `(v1)`, for example *you: soft (v1)*, and v1 *no bird* as *no subject*. A key 1–7 rates such a frame again on scale v2, starting from an empty rating.

The rating buttons in the preview summary and the AF panel do the same thing. Ratings work in both modes.

What happens (`saveRating`, `POST /api/rate`, `Ratings.add`):

1. The rating is shown at once on the thumbnail, in the filmstrip and in the status bar.
2. The server appends one row to the ratings CSV. The row holds the time, the path, your rating (a single label for older readers: the situation tag when there is one, in the order no subject, wrong part, motion, else the grade, so `sharp` there always means in focus; the grade, the tags and the in-focus point are in their own columns), whether scores were shown, the rating mode and subject source in use (`mode` is `box` or `sub`, `source` is `camera`, `yolo` or `hybrid`), all six levels with their probabilities (`band_box.yolo`, `p_sub.camera` and so on), the model version, a snapshot of the frame's features and level, `scale = v2`, and the numbers the blur-scale panel showed for the frame: the grade limits, the diffraction floor, the pixel pitch, focal length, f-number and focus distance, the reference, and the focus miss in front and behind at each grade limit (see [ARCHITECTURE.md](ARCHITECTURE.md#ratings-csv)). These are recorded whether or not the panel is open.
3. If the server rejects the rating, it is rolled back in the page and an alert says `rating not saved: ...`.

The file is append-only. The last row for a path wins, and a clear is a row with an empty rating, grade, tags and point. Nothing is lost when you change your mind.

### Why rating matters

`analysis-scripts/focus_abs/refit.py` reads this file:

- It tests the current model on your viewer ratings, which the model has not seen. It prints the AUC, the rating mix per level, split by scores shown or hidden and by ISO, and the worst disagreements.
- It refits the model on the anchor ratings plus your viewer ratings, and prints a new coefficient line.

`refit.py` also writes a table of sharp-detail samples: every rating with a grade, with the region the grade refers to (the AF box, or the marked in-focus point). See [FOCUS-MODEL.md](FOCUS-MODEL.md#sharp-detail-samples).

Frames in the *disagree* filter and frames tagged 6 (wrong part) are the most valuable, because they show where the model fails. Hidden-score ratings are the least biased. See [FOCUS-MODEL.md](FOCUS-MODEL.md#fitting-and-refitting).

## The blur-scale panel

Press R (or Shift+R) to show the panel, R again or *×* to hide it. The setting is remembered. The panel shows in viewer mode, left of the AF panel; on the overview grid it is hidden and comes back when you open a frame. It always fits the window, without scroll bars.

![The blur-scale panel in viewer mode](img/blur-scale.png)

**Swatches.** One swatch per grade, at 100 %: one pixel of the swatch is one pixel of your screen, like the viewer at 100 %. Each swatch is the reference blurred by a disc of the grade's middle size (Sharp 0.75 px, which leaves the reference as it is; Slight 2.25 px; Soft 4.5 px) or, for Very soft, of its lower limit (6 px). Under each swatch are the key, the grade and its range in px. Compare the frame at 100 % (Z) with the swatches.

**Reference noise.** Blurring a reference also blurs away its noise, so without help a Soft swatch looks smooth while a real soft frame at ISO 6400 is still grainy, and grain can pass for detail. With *Reference noise* set to *Matched* (the default, under Rating in Settings), each swatch gets the noise of the frame on screen after the blur: the same strength (from the frame's noise estimate `fa_sn`), the same grain (the noise spectrum of the flattest parts around the AF box) and the same dependence on brightness (JPEG noise is strongest in the mid-tones). The noise the reference still has after the blur is taken into account, so the swatch is not noisier than the frame. The grain pattern is fixed per frame, so it does not flicker between grades. On 54 soft frames from 36 bursts of a field shoot, the matched swatches had 0.94 times the noise of the real soft frames (median, Soft grade), against 0.29 times without it. *Clean* shows the blurred reference alone. It only changes what the swatches look like: no score, level or rating column depends on it. With a pattern as the reference the pattern gets the frame's noise too. Measuring a frame's noise takes about 50 ms, once per frame (the first swatch of a new frame arrived in 0.13 to 0.2 s in a test); later swatches come from a cache.

**Reference.** By default the reference follows the burst: it is the AF-box area of a sharp frame of the current burst, so it changes when you move to another burst. When you have selected the subject of the burst with T, the reference comes from that subject instead: the frame where the selected subject scores highest (level *sharp* first, then *likely*), cropped on the most detailed, that is sharpest, part of the subject's mask (of its tracked box when it has no mask). Shift+T brings back the AF-box reference. Without a selection, within the burst, a frame you rated Sharp comes first, then frames in level *sharp*, preferring a similar focal length (within about 20 %) and the highest `p`. When the burst has no such frame, the panel takes one from another burst of the folder with the same preferences, and says so. The panel names the frame and why it was chosen. The reference already carries the blur of the lens, diffraction and the camera's JPEG, so each swatch shows that blur plus the grade's defocus.

- *Use frame* (Shift+R) makes the current frame the reference for its own burst; the other bursts keep their automatic (or chosen) reference. The choices are stored per folder in `config.json`; the raws are never written. *Auto* goes back to the automatic choice for the current burst. A choice saved by an older viewer (one frame per folder) now applies to that frame's burst only.
- The list in the panel header switches to a pattern: *Siemens star*, *Small print*, *Line pairs / fine checker* (1-, 2-, 4- and 6-px periods) or *Natural texture*. The choice is stored in `config.json`. Choose *Sharp frame here* to go back to frames.
- When the folder has no frame rated Sharp or in level *sharp* yet, the panel uses the chosen pattern (Siemens star by default) and says so.
- While you rate blind (h), the panel does not name an automatic reference frame, because that would reveal its level, and the frame you are rating is never its own reference.

**Focus miss.** From the frame's focal length, f-number and focus distance (the lag-corrected distance when the frame has one, else the camera's focus-distance tag), the panel shows how far the focus missed the subject for each grade, in front and behind. For example, at 500 mm f/7.1 and 14.08 m: Sharp up to 5.2 cm, Slight 5.2–7.1 cm in front and 5.2–7.2 cm behind, Soft 7–14 cm, Very soft more than 14 cm. The bar under the table draws the same levels around the focus point: nearer to the left, farther to the right. Near the hyperfocal distance a level behind can reach infinity; the table then says *to infinity*, and the bar draws its two sides to different scales and says so. Without a focus distance (manual focus, a lens without distance data) or focal length, the panel shows the px ranges only and gives the reason.

**Diffraction.** The panel gives the diffraction blur at the frame's f-number as the diameter in px of the blur disc that has the same width as the Airy pattern (Gaussian sigma 0.42 × 0.55 µm × N / pixel pitch, disc diameter 4 sigma, the same convention as the Diffraction Correction), from the pixel pitch (EXIF focal-plane resolution, or the sensor width divided by the image width; 4.40 µm on the R5 Mark II). Every grade limit then includes that blur in quadrature, sqrt(limit² + Airy²), and so do the focus miss distances (at f/11 on the R5 Mark II the Sharp limit is ≤ 2.8 px, not 1.5 px). When the Airy diameter is larger than the Sharp limit (above about f/7.1 on the R5 Mark II), *Sharp* means *at the diffraction limit*, marked with `*`.

## The library view

Press V, or click *What the library sees* under the rating buttons of the AF panel, to see what the C++ sharpness library analysed in the current frame and which pixels decide its score (`lvToggle`). In browse mode, V opens the viewer with the view on. Press V again or click *×* to close it. The view stays on while you move between frames and while you go back to browse mode, until you close it or reload the page.

**The Algorithms panel.** The headline score verdict (P(sharp) pill, score bar, source subtitle) anchors the very top of the sidebar. Directly beneath it, the Algorithms panel lists every algorithm the score is made of, one row each, in the order of their weight: its two-word name, a small `w` weight (hover for why it has that weight), a bar for its signed contribution to the score and the number at the end. *Rules* (Noise Ceiling, No-Edge Rule) are non-interactive status rows with status badges and hover reasons; they cannot be clicked to select or outline, but their inline *?* help button toggles their explanatory brief. *Display maps (no score)* features 8 unified visual layers: Tile Map, Edge Map, Blur Points, Defocus Map, Noise Map, Band Detail, Texture Map and Alias Map (a ninth row, RAW Mask, appears only when the proposed Edge Gated Cross is on with `MAGPIE_RAW_GATED_CROSS=1`, because the layer exists only then). Each has a bar and a number on its own scale (the good end of the bar is on the right: Tile Map es_c50 0.15 to 0.32, Edge Map es_n50 0.12 to 0.30, Blur Points sigma 4.0 to 0.6 px log scale, Defocus Map blur sigma 16 to 0.5 px log scale, Noise Map grain sigma 8 to 1, Band Detail hf_n 0 to 5, Texture Map tx 0.2 to 0.65, Alias Map tile share 0 to 1, RAW Mask edge coverage 0 to 100 %). Clicking a display map row outlines its region on the image and activates its overlay across both canvases; Esc or clicking again clears it. The header line beside the title says what is scored: `AF box`, `Subject zone (Subject Fusion)` or `Subject mask box (Subject Score)`. In Subject mode with a selected subject the panel switches with the Library View: the rows, rules, p and heat describe the subject's zone, and the p is the one on the overlay (Subject Fusion). Green Detail, Band Ladder and the display maps read the AF box, so they are off there with that reason; a zone without Fusion inputs shows the Subject Score and greys the score rows with the reason. The footer line `det · motion · model` says which detector, motion reading and model were used; hover for details. Click an algorithm row, or press Up / Down, to select it: the area that algorithm measured is outlined on the image (a dashed line marks the shrunken box where there is one) and the rest of the frame is dimmed. The selection stays on the same algorithm when you step frames with Left / Right. Esc clears it, a second click on the row too, and Z zooms to the selected area. With the scores hidden (`h`) the rows and outlines stay in a fixed order, but bars, numbers, the weights and every state are hidden: the rules show a neutral `•` instead of `within range` or `FIRED`, and no row is greyed or gives a reason on hover, so a row that is off looks like any other. **Heat.** The *Heat* button (Shift+W, remembered; shown unpressed and dimmed while the scores are hidden, and back as you left it when they return) paints the selected row's measurement map inside its outline. Every map comes from the same sharpness-library exports as the scored value, so it shows what was measured and where; it is a diagnostic map, not the score, and nothing in it changes a score. *Box Edges*: the exact tile grid behind the edge strength (coloured by tile strength blue to red; grey outline: tiles that did not qualify; one tile for a small AF box). *RAW Detail*: a smooth heat of the fine-band detail density per 32 px tile of the RAW box (blue low, red high, relative to the frame's top 1 %). *Edge Width*: the edge dots, coloured by the width of their 16 px block (red narrow, blue wide); grey squares are blocks with no solved width. *RAW Noise*: light-blue outlines of the 16 px flat blocks that enter the noise sigma. *Green Detail*: signed tiles, green where the frame has more Green Detail than the burst reference and red where it has less (counted tiles only). *Band Ladder*: outlines of the measured zone (it reads the zone in 2 x 2 equal tiles and averages them) and the registered crop, with a note in the legend. The two rules (*Noise Ceiling*, *No-Edge Rule*) have no heat map or interactive outline. Rows that are off and a library build without the heat exports keep the outline and the footer says why. The legend sits under the panel's footer line; the maps are computed on demand (RAW Detail and AF box edges about half a second, the others well under 100 ms) and the wait shows in the activity area at the top. Up / Down repaint the heat for the new row. Esc removes the row's overlay (outline and heat); the Heat button stays as it is, because it is a mode and not an overlay, so the next row you select is painted again. The overlay is not drawn in the *Full* layout. Every row ends in a small *?* button: it shows or hides a short explanation under the row (up to five sentences on what the algorithm or map measures and how); it does not select the row or change the overlay. The explanations describe the method only, so they stay visible with the scores hidden.

**Buttons.** The buttons stand in one vertical column directly right of the crop, between the crop and the explanation column, in every layout (in *On image* the column sits at the right of the image, next to the explanation card). The main image and the crop touch, with only the divider between them. The bar at the far left of the image area belongs to the main image, see [The image-control bar](#the-image-control-bar). Each has an icon (the *Full* layout on a wide window adds the label). Hover a button or focus it with Tab and a popup explains it; the popup stays inside the window. The active layers and choices are highlighted.

**The explanation column** reads top to bottom: the verdict (one bar from unsure to sharp with a marker at P(sharp), the level and the score that sets it), then the *Algorithms* and *Rules* panel, followed by *Display maps (no score)*, the status footer, legend, and the collapsible *Fusion weights* card. The legacy feature cards (Fine tiles, Outline edges, Blur points, etc.) are tucked away inside the collapsible *Details* section at the bottom to maintain a clean, uncrowded sidebar while preserving deep inspection capabilities. The *Details* section also holds the model terms, the tile-grid tables, the grain budget, the full feature list and the source notes.

**Fusion weights card.** Below the layer cards, a collapsible *Fusion weights* card lets you steer the Fusion Score for the shoot at hand. The score reads the RAW only. It weighs two groups of inputs: *Edges* (the edge readings of the RAW box, shown as the rows *Edge tiles* and *Edge width*) and *Detail* (the row *Fine detail*, the RAW detail features). How much each group should count depends on the noise of the frame, so the card has four bands of RAW noise, one slider each, from *Edges* (left) to *Detail* (right) in the range -1 to +1; 0 is the shipped model. A band header shows the range of the RAW noise sigma of the AF box that defines it and the typical ISO of the frames of the open folder that fall in it (the ISO only describes this folder; the model works from the measured noise). The table gives the shipped weight of each input in each band, with your effective weight under it in amber where it differs. The line *This frame* names the open frame's noise, ISO and band. Frames scored by the JPEG-only model (J5: plain JPEG, ORF, a CR3 whose RAW read failed) are not touched by the bands, and the card says so when you are on one. Moving a slider updates the *Preview* at once: 12 frames of the folder from low to high noise, with their P(sharp) before and after, and the level change when there is one (click a row to go to that frame). Releasing a slider saves a new weight set (double-click a slider, or *Reset*, returns it to 0). Nothing changes in your levels until you press *Apply to levels*: then the levels, the burst ranking and the filters of every folder use your weights, the top bar shows a *my weights* badge (click it to open the card) and the Library view's merged line says *my weights*. Every rating you give records the id of the weight set in force, so your weights per noise band can later be compared with your ratings; the saved sets are in `fusion_user.json` in the state folder. Sets saved by an older version (JPEG / RAW balance) are kept there but not used; the card notes how many. The shipped model is not changed, and the Subject-mode level keeps the shipped weights. With the scores hidden (h), the preview is hidden too.

**Model Weights page (experimental).** Not ported to `merged12` yet: it shows a notice instead of the weights. (Older text follows.) With *Show experimental options* on, Settings, Experimental has *Model Weights · page*, which opens a page for the burst of the open frame. It lists each input of the Fusion Score with its value, weight and share of the score, draws the P(sharp) of every frame of the burst as a bar and the frame's edge blur in px against the Blur Scale limits, and compares the AF box p with the Subject p. The sliders (balance per noise band, weight per input, intercept, noise prior, box weight at high noise, the two level cuts (sharp and likely; below is unsure) with Strict / Lenient / Previous presets (0.82 / 0.45, 0.75 / 0.45, 0.67 / 0.34; Strict is the shipped default, a saved set keeps its own cuts) and, next to them, the approximate edge-width blur in px at the shipped cuts from your Pair Rating picks (about 2.4 / 3.1 px)) preview the burst at once; double-click a slider to reset it. *Save set* stores a named set; *Use in viewer* (or *Save and use*) scores the viewer with it, and *Reset to fitted* returns to the shipped model. The page is hidden in blind folders.

**Pair Rating page (experimental).** With *Show experimental options* on, Settings, Experimental has *Pair Rating · page*. It opens a page where you compare two crops of the same part (the head or the eye of the subject when the Part Stage's models are installed, else the subject zone, else the AF box; the top bar names it; it is worked out once per frame and stored, so a burst always shows the same part) of two frames of one burst, side by side at 100 % (the *Zoom* slider in the top bar, 1x to 3x, or + and -, enlarges both crops together without smoothing; it is remembered), registered, each frame centred on the part wherever it moved to (a frame the camera drifted off by up to about 450 px, as in an AF pulse, is found by a wide coarse search; a frame whose part changed too much, for example a turned head, is not paired) and with the same noise, and say which one is sharper. The sides are random and the page shows no file name, score or ISO. Press the left arrow (or 1) when the left crop is sharper, the right arrow (or 2) for the right one, and the down arrow (or 3) when you cannot tell; U or Backspace undoes the last pick. If a frame of the pair is blurred by motion rather than focus, press M and then 1 (left) or 2 (right), or use the *Left is motion* / *Right is motion* buttons: the frame is marked as motion (a row of `picks.csv`), stays in the fit, shows *motion* in the table, and the CSV has a `motion` column and a `focus_gt` column (0 for a marked frame: leave it out of a focus ground truth); the same mark again takes it off. Some pairs are against anchors, the burst's base crop (the frame the machine reads sharpest) blurred by a known 1 to 6 px (1.5 to 8.5 px from ISO 3200). Dark bursts are brightened by one gain for every crop in the burst (the progress line shows it as *gain ×1.8* when it is not 1). A burst opens with a content check (if the part has no detail the next part is tried; none passing, the window is read once more against its own noise, which lets faint high-ISO detail through; still none, the other frames are tried as the reference, the nearest first, and only when none passes is the burst marked not ratable) and 4 calibration pairs: the base against a 4.2 and a 6 px blur, twice each. If you see the base as sharper in fewer than 3 of the 4, the page offers *Skip this burst* (it shows as not ratable in the list) or *Rate anyway*. The page picks the next pair itself and tells you the progress in the top bar (frames finished out of the registered frames, and how many did not register); a frame is finished when its grade (below 1.5 px, 1.5 to 3, 3 to 6, above 6) is clear, and the burst is finished after 10 judgements in a row that change no grade. *Results* (R) shows the fit: each frame's total blur diameter in px with a 95 % band against the 1.5 / 3 / 6 px limits, and *Export CSV* (E) saves it. The px are the whole blur of the crop, read from the anchors and the base crop's fitted own blur; the machine column is relative to the base crop and negative for a frame sharper than it. The table names frames by an id until the burst is finished; *Names* (N) shows the file names before that, and showing results or names while you rate can bias later picks. *Rerate* (top bar, no hotkey) restarts the open burst: click it once (it turns yellow and reads *Confirm?* for 4 s; the button keeps its width, so the top bar does not move), then again. Your picks stay in `picks.csv` as superseded rows (a `rerate` row marks the restart; opening the burst later replays only the picks after it, and the burst list counts only those), the pairs start again from the calibration pairs and the strip and the fit table clear; motion marks stay. *Strip* (S) shows the frames of the burst as thumbnails of the crop, the sharpest by your picks in the middle and the next ones alternately to its right and left, so the order falls off both ways. Under each thumbnail are four bars, each scaled from the lowest to the highest value in the burst: your picks' fit (Bradley-Terry), the Fusion Score p, Band Ladder (`bl_rel`) and Green Detail (`gd_rel`) of the viewer. A hollow marker instead of a bar means the frame has no score (a folder the viewer has not loaded, or a frame not scored yet); it is never drawn as zero. A frame is outlined red when one of those algorithms ranks it 3 or more places away from the fit (the bar of that algorithm is outlined too). Frames without a fit yet stand at the right end. A click on a thumbnail shows its numbers in the top bar. The strip is hidden while you rate, like the results, because it can bias later picks; it shows itself when the burst is finished and updates after each pick while it is open. In a blind folder Settings does not offer this page or Model Weights. The burst list has the near-miss set (or the set file named by `MAGPIE_PAIR_SET`), each burst with its number, frame count and judgements so far (or *not ratable*), and the bursts of the loaded folders. *Next burst* (B) opens the next burst of the set, after the chosen one, that has no judgement yet and is not marked not ratable. *Gap pairs* (top bar, hotkey G, on by default and remembered; it needs the burst's frame scores and no classic judgement yet) cuts the number of decisions: the page first reads every frame of the burst once on the same registered crop you judge (a few seconds, shown in the activity area; a burst without scores is rated the classic way) with the Fusion Score, Band Ladder and the other readings, then asks exactly 6 judgements (plus the extra pairs from frames you mark in the review, below), ordered by Band Ladder (the ordering follows the validation of the readings against your pair answers, where Band Ladder agrees most; the page does not use the Fusion Score for it): 3 range pairs that check the whole order (the sharpest frame against the softest, the sharpest against the middle frame, the middle frame against the softest), then 3 close pairs among the sharpest frames that decide the keeper (rank 1 against 2, 2 against 3, 1 against 3). A pair your earlier answers already settle is never asked: it is replaced, by the next largest gap among the range pairs, by the next pair among the sharpest frames (rank 1 against 4, 2 against 4, 3 against 4, 1 against 5) among the close ones. A cannot-tell settles nothing and counts as one of the 6. There is no early stop. The burst is then not fully rated: the answers are human pairs plus a check of Band Ladder's coarse order, and a disagreement offers *Rate fully* (no hotkey), which rates the whole burst the classic way, keeping your answers. The strip (S) of a gap-only burst needs the full rating for its px fit. Band Ladder is read over every registered frame of the burst, not only the ones you answer. Neither model's choice shows while you rate; the header reads *gap pairs: N of 6* while you rate, and *gap pairs: 6 of 6 · Band Ladder agrees a/b* once the burst's 6 are done (the server sends no agreement count earlier either, so it cannot bias the next answer). After the last pair, in a gap burst after the 6 and in a classic burst when it is finished, the page shows the *review* (the same page for both modes; a burst with a fit can reopen it any time with *Review* or V; Strip and Results stay available and close it without saving). It is a grid of cards, up to 12 per burst (an even sample for a longer one), sorted by *You* (default), *Band Ladder* or *Fusion*; the ranks on the cards do not change with the sort. Each card has the registered crop with its file name, *You: Nth* (your order from the picks; *not placed* for a frame your answers do not place), *Band Ladder Nth* and *Fusion Nth* (a dash, with the reason in the tip, for a frame without that score), the blur in px with its 95 % range (*blur 60 px (17–210)*, one decimal under 10 px; an upper end over 4 times the value reads *blur ≥ 17 px (uncertain)*; only when the fit has its px scale, which needs the anchor pairs, so a gap burst usually shows a dash) and the small scores. A warning mark shows where an algorithm's rank differs from yours by 2 or more places. Under the grid one sentence explains the hovered or selected crop, for example *You rated IMG_1234 1st of 8 for sharpness (blur 2.4 px (1.9–3.1)). Band Ladder rated it 3rd (score 5.1), the Fusion Score 2nd (logit 1.3). ⚠ Band Ladder differs from you by 2 places or more.* Click a crop (or Space on the hovered one) to enlarge it over the page; a click or Esc closes it. A click never marks anything: each card has a *disagree* toggle (D on the hovered or selected card; the arrow keys move the selection). *Order looks right* (Enter) stores the review and opens the next burst; with cards marked it asks the pairs next to each marked frame first (against the frame one rank above and the one below in the order shown, skipping pairs already answered or implied), in the normal pair view with no model choice, then shows the review again with no card marked (the stored row keeps them); when no pair is left to ask, the review stays open with the marks and says so. *Skip review* (Esc; *Close review* when you opened it yourself, which stores no row) skips it. The review is a row of `picks.csv` (`pick` and `mode` `review`; the order shown in column `a`, the marked frames in `b`; note `ok=1` for Enter, `ok=` for Esc, `ok=0` for a review with marks, then `;by=you`, `;by=bl` or `;by=fu` for the sort that was shown) and no judgement; *Review* (V, shown once the burst has a fit, and in Results) opens it later. Each gap answer's note column says whether it was a `range` or a `sharp` pair (`review` for the extra pairs). Each answer is a normal row of `picks.csv` with the extra columns `mode` (`gapbl`) and, for Band Ladder (`bl_`, which orders the pairs) and for the Fusion Score on the crop (`fu_`, recorded only), the score of the left frame (`_a`) and of the right one (`_b`), the |gap| (`_gap`), the model's side (`_choice`, L or R) and `_agree` (1 or 0, blank for cannot-tell). The fit reads only the old columns. *Results* (R) then shows the agreement with Band Ladder and with the Fusion Score overall and per burst, by size of the Band Ladder gap (four bands of equal answer count), and both models' choice for every pair you answered. Every pick is stored in `picks.csv` of the viewer's state folder; the page changes no rating and no level.

**Skipping crops that cannot be compared.** In the final review, the *skip* button of a card (key K, on the hovered or selected card, like D) moves the crop into the dashed *Not comparable (different content)* tray below the grid, for example when a registered crop shows another part of the bird or the branch. A skipped frame leaves the pair fit, the Gap Pairs choice and counts, the review order and the Results agreement; your earlier judgements of it stay in the file and are ignored. *unskip* (K again on a tray card) brings it back. *Re-review* (key A, in the review header, enabled after a skip or unskip) asks the replacement pairs the gap rules now want among the frames left, then shows the review again; when none is needed the message line says so. At least two frames stay in the review.


**Layout.** Three buttons in the column choose where the view goes. The choice is remembered in the browser.

- *Side by side* (the default): the main image keeps the left part of the image area and the library view takes the right part, so you can compare the frame and what the library saw. Drag the divider between them to change the split; the width is remembered. The main image refits when the split changes, and zoom and pan work as usual. In a portrait window (taller than wide) the two stack instead: the main image on top and the library view under it at the full width of the image area, each about half of the height, and the divider is off. Rotating the window or resizing it switches between the two without a reload.
- *Full*: the view covers the whole image area.
- *On image*: the layers are drawn on the main image (see below).

**Match view** (Shift+V, or the button above *Help*) zooms and pans the main image once to show exactly the region of the crop at the same on-screen scale as the crop; when the region is bigger than the image area at that scale, it fits the region instead. It is off when the view has no region, and in *On image* (the layers are already on the image).

The *Help* button opens a help card over the view: what each button and layer does, what the colours and numbers mean, and how to read the explanation column. Press *Help* again to close it.

**The Defocus layer.** The *Defocus* layer (proposed, display only, off by default, remembered) draws how blurred every coarse block of the analysed crop is (a square of 16 to 48 px, sized so that the crop is about 16 blocks across; the median of the measured 4 px cells inside it): the blur sigma in pixels on a log colour scale from blue (0.5 px, sharp) through green and yellow to red (16 px and more, blurred). Blocks where the image shows no evidence stay clear: flat sky, smooth plumage without texture and very strong blur carry no edges to measure. A 4 px cell is also dropped before the blocks are made when the blur measured again in a small window around it disagrees with the map, as happens with faint shading and dark, textureless feathers next to an edge; that is how a dark eye box no longer reads as heavily blurred. A block with too few measured cells stays clear. The map is deliberately coarse: read the pattern, not single blocks. The map covers the AF box and half its long side around it, or, when you have selected a subject in the burst (T), the subject's box with a small margin, as the library view shows it. It can be larger or smaller than the library's crop; only the overlap is drawn. A subject is always measured at full resolution, so a large one can take two seconds the first time.

The legend shows the colour scale, the median sigma of the AF box (or of the selected subject) and, when it can, the distance from the focus plane in mm. Move the pointer over a cell to see its sigma and distance. The blur tells how far a part is from the focus plane, not on which side.

**The Alias Map layer.** The *Alias Map* layer (proposed, display only, off by default, remembered, CR3 only) paints magenta the 32 px tiles of the region (the AF box plus 32 px around it) where the RAW certainly resolves beyond the pixel grid: the lens delivered detail finer than one green plane can sample, so it shows up as aliasing (moire, stair-steps) in the two green planes of the mosaic. It compares the two green planes against the frame's noise model (the slope the Frame Noise chain resolved; a frame with no usable slope shows no tiles) and draws a tile only when the excess is at least 3 standard errors above noise (z >= 3) and at least 2 of its 8 neighbouring tiles are certain too, so single specks of noise do not show. Many tiles on a hard edge mean the frame is resolving at the sensor limit; none do not mean blur, because a smooth subject has nothing to alias. The map traces the focal plane (whatever sits at the focus distance), which helps when AF missed the subject; at ISO >= 6400 there is little signal. A thin pink outline marks the measured area (drawn even when no tile is certain); tiles snap to a 32 px grid, so the block can overhang the AF box by a few px. It is a rating aid and changes no level or score. The legend reads *RAW resolves beyond the pixel grid here: detail the lens delivers and the sensor cannot place*.

**The Band detail and Texture layers.** Two display-only layers (proposed, off by default, remembered), computed when you switch them on. *Band detail* shows, per 16 px block, the band-pass energy left after the expected grain is taken off, on a log scale like the feature `hf_n` (dark purple little, pale yellow a lot); grey blocks are dominated by grain. *Texture* shows the two texture bands of the `tx` feature per 32 px block, fine `b2` or coarse `b3` (chosen in the legend), each minus 1.1 times its expected grain, with the same grey. Both are the viewer's own per-block computation that follows the library's definitions; the library returns one number for the whole box.

The explanation column also lists every library feature (*Features*: hover a name for what it is, click one that has a layer to turn the layer on), and a *Grain budget*: for each operator the grain energy measured in the flat blocks, the limit (a dash: the library applies no grain cap, so none is shown) and the energy actually subtracted, which is the measured one. A box with no flat block reads its fine texture as grain, as the library has no camera table to cap it. The *Median / 75th* switch beside *Edge steepness* shows each grid's median or 75th percentile tile; the headline `es_c75` in Features is the library's own pooled value, not the mean of those cells.

The readouts all use one form, `label: value unit · value unit`:

| Where the pointer is | Readout |
|---|---|
| A measured cell | `Defocus: σ 12.30 px · 296 mm` |
| A cell within the Lens Floor | `Defocus: σ 0.90 px · in floor` |
| A cell too blurred to measure | `Defocus: σ 29.10 px · beyond range (> 578 mm)` |
| A cell without evidence | `Defocus: no evidence` |
| Outside the map | `Defocus: outside map` |

Without a Lens Floor or lens data the readout is the sigma alone. *Beyond range* means that the map cannot tell how blurred the cell is: it measures blur only up to about 28 px, and a far background reads at that limit whatever its true distance. The mm value after `>` is a lower bound, not a distance. The same applies where the blur circle reaches half of the one an infinitely distant point would make; the first-order distance is no longer valid there. The hover box in the explanation column has a fixed height of six lines and cuts long lines with an ellipsis (the full text is the tooltip), so the column does not change layout while the pointer moves. The main viewer no longer has a Defocus map overlay and D is unbound.

**The mm readout and the Lens Floor.** Even a perfectly focused subject shows some blur in the camera's JPEG: demosaicing, noise reduction and sharpening set a floor well above diffraction. The viewer measures this floor per camera, lens, f-number, picture style and sharpness strength from the frames of the opened folders that its analysis rates sharp (an analysis level, not a rating of yours), and keeps it in `lens_floor.json` in the state folder. A setting needs 6 such frames with one AF box; frames of every folder you open count together. Until a setting has its floor, the legend shows no mm and says why. The floor is never below the diffraction value 0.42 × 0.55 µm × N / pixel pitch, and no other lens or aperture stands in for a missing one. The mm value also needs the focal length, the f-number and the focus distance from the file. `MAGPIE_LENS_FLOOR=0` turns the calibration off; delete the file to measure again.

The map takes about 0.1 s for a typical AF box and is kept in `defocus_view/` in the state folder. It shows where the frame is sharp, so leave it off while rating blind.

![The library view: the analysed crop with steepness tiles, selected edge pixels and outline points, and the explanation column](img/library-view.png)

The view needs the C++ library with its debug API (`MAGPIE_SHARPLIB`, see [Box backend](#box-backend)). The server reruns the library's measurement on the frame's AF box and returns the pixels it used (`GET /api/libview`). The features are the same as the ones stored for the frame. The first request of a frame takes about 35–60 ms; the server keeps the results of the last six frames.

**The headline: P(sharp).** The blue pill in the header, *P(sharp) 0.85*, is the merged model's probability that the AF box is sharp ([FOCUS-MODEL.md](FOCUS-MODEL.md#merged-model-jpeg--raw)). It is read from the RAW of the AF box only (the RAW Box and the RAW Detail), with weights that follow the RAW noise of the AF box (its measured noise σ, not the ISO setting); the JPEG is not read for it. With the `cpp` box backend it is also the frame's `p_sharp` in the grid, and the analysis pass has already computed the RAW features, so the view shows them as *from the analysis pass*. For rows of another backend the server decodes the AF box's sensor window the first time a frame is shown (about 50–100 ms with crxfast) and keeps the features of the last 64 frames. The model scores the AF box of single-box frames only; for AF-point frames and before the folder is scored the column says why there is no merged score.

The pill turns grey and reads *P(sharp) 0.94 · JPEG only* when the JPEG-only model J5 is used instead, which happens only when the frame has no RAW reading: it is not a CR3, the RAW cannot be decoded, or the AF box is too small. There is no noise gate any more: every CR3 gets the RAW model, and a very noisy frame is shown *beyond calibrated noise* (no level) instead of being sent to J5. A yellow note in the explanation column says why a frame is JPEG only.

**The crop.** The library analyses the AF box plus a 32 px margin (at most 1200 px of box, clipped to the image). The view shows this region at 100 % (one image pixel per screen pixel) when it fits its part of the window, otherwise it scales the region down to fit. It never scrolls. A portrait frame is shown upright, as in the viewer. The dashed white rectangle is the box that the library measured.

**Layers.** The chips in the card headers of the explanation column turn the layers on and off. The choice is remembered in the browser.

| Button | What it draws |
|---|---|
| *Tiles* | The 160 px steepness tiles of one grid, coloured and labelled by their top-10 % edge steepness (colour scale 0.05 to 0.40). A dashed tile with a cross had too few edge pixels and does not count. |
| *Edges* | Candidate edge pixels (dim blue) and the pixels selected into their tile's top 10 % (bright; brighter when a pixel is selected at more grids). |
| *Points* | The outline-blur points, coloured by their blur sigma (green 0.5 px to pink 4 px). Grey points failed the amplitude or step-edge test. |
| *Noise map* | The grain sigma that the noise model expects at each grey level, from blue (0.4 × the reference) to yellow (1.6 ×). |
| *Noise blocks* | The flattest quarter of the 16 px blocks. The median high-pass sigma of these blocks is the measured noise sigma. |

The tiles and edges show the fine measure `es_c50` (fine, coherent detail) by default; a click on an `es_n` name (major outlines) in *Features* switches them to the outline measure, and a click on an `es_c` name switches back. The library lays its 160 px tiles 16 times, shifted by 0, 40, 80 or 120 px right and down (every pair), and averages the 16 medians, so no single placement and no corner of the box decides the score. The *Edge steepness* table in the explanation column shows each grid's median as a 4 × 4 matrix (columns x, rows y; the fine or outline value, as picked in *Features*); by default the *Tiles* layer shows all 16 grids at once, each spot coloured by the mean of the tiles covering it (fainter where fewer grids had enough edge pixels there), which is what the library averages. A click on a cell shows that one grid's tiles and their values; a click on the *Mean* line, or the next frame, goes back to all grids.

Move the mouse over the crop to read the image position, the tile under the cursor (steepness and candidate count for both measures) and the noise block under the cursor.

**The explanation column.** From the top:

- *Fusion Score · merged model*: the headline P(sharp) with its level word, the model used (RAW, or JPEG only with the reason), the ISO and, for the RAW model, the measured RAW noise σ, and each term: the feature value (*missing* when it is not available; the model then uses the median of the training set) and its contribution to the logit `z`, with the intercept (plus the noise term for the RAW model). The RAW model has five terms; the last, `x_E`, is the RAW edge width (how narrow the edges of the box are on the sensor, read from the RAW mosaic; higher is narrower), shown without a word because its limits are not measured yet. The side panel's *RAW edge width* row gives its state (*edge*, *texture*, *none*, *lowsnr*), the width in sensor px with its standard error, `x_E` and the share of the box that held confirmed edges; a frame with no reading takes the median. With crxfast it also shows how long the RAW features took and which decoder and backend computed them.
- *Detail Contrast · library score, RAW decode (secondary)* (*JPEG decode* for a file with no CR3 RAW): the library's own score on the decode shown: each term of the model (feature value times coefficient), their sum `z`, `p = 1 / (1 + e^−z)`, the level and its thresholds, the *pass line* (the `es_c50` at which `p` would reach 0.5 with the other terms unchanged) and the *wrong part* rule. It then says whether the features are the same as the stored ones.
- *Edge steepness*: the median tile value of each grid for both measures, the number of tiles that count, and the mean over the grids (the features `es_c50` and `es_n50`).
- *Noise* and *Outline blur*: the measured noise sigma and the grain reference; the number of outline points that pass and the sigma quantiles.
- *Legend* for the layers that are on.

[FOCUS-MODEL.md](FOCUS-MODEL.md#reading-the-library-view) explains how to read the view.

**Words next to the numbers.** Each number a reader acts on carries a short coloured word, such as *sharp*, *slightly soft*, *crisp outlines* or *noisy*, so the column can be read at a glance. The words are display only: no stored value, level or score changes. Green is the best level, then yellow-green, yellow and red (orange for noise). The limits are in one table in the page script (`LV_WORDS` in `viewer/index.html`), with their sources:

- For the P values the words are the level limits of the model itself: the Fusion Score levels 0.82 / 0.45 (`field/merged.py`) and the library levels 0.8 / 0.5 (`field/cppmodel.py`); below the last cut the word is *unsure*.
- The noise limit 2.3 is the JPEG noise limit of the R5 Mark II that the retired noise gate used (`field/rawgate.py`); the higher limits and the RAW-decode limits are the median noise σ at ISO 3200–8000 and above, and the same quantiles mapped to the RAW decode. The Fusion Score itself reads the RAW noise σ of the box (the *beyond calibrated noise* ceiling is about 6.8 on that scale).
- The limits for the single features were measured on the 854 park1 frames that the Fusion Score was fitted on (the set is retired as ground truth since 2026-10-17; these limits are history), with the user's own grades (human grades, not agent ratings; positive = graded sharp): where the smoothed isotonic share of sharp frames reaches 0.40, 0.70 and 0.90. The RAW decode has its own limits, because its values run on another scale.

| Number | Words (best first) | JPEG decode limits | RAW decode limits |
|---|---|---|---|
| Fusion Score P(sharp) | sharp, likely sharp, unsure | 0.82 / 0.45 (history of `merged11z`; the level of `merged12` comes from its blur width, see *Four levels*) | same |
| Library p | sharp, likely sharp, unsure | 0.8 / 0.5 | same |
| `es_c50` (fine) | sharp, fairly sharp, slightly soft, soft | ≥ 0.286 / 0.244 / 0.217 | – / 0.241 / 0.204 |
| `es_n50` (outline) | crisp outlines, fairly crisp, slightly soft, soft outlines | ≥ 0.265 / 0.230 / 0.201 | – / 0.217 / 0.182 |
| Contrast fine − outline | strong, some, weak, little fine detail | ≥ 0.031 / 0.019 / 0.009 | – / 0.024 / 0.018 |
| `ob_q25` outline blur σ25, px | crisp outlines, fairly crisp, slight blur, blurred | – / ≤ 0.852 / 1.564 | – / 0.976 / 1.759 |
| `ob_med` median outline blur, px | crisp outlines, fairly crisp, slight blur, blurred, very blurred | ≤ 1.019 / 1.259 / 2.239 / 3.0 | 0.957 / 1.665 / 2.379 / 3.0 |
| Texture ratio `tx` | rich, some, little, faint texture | ≥ 0.557 / 0.472 / 0.313 | – / 0.434 / 0.359 |
| Noise σ | clean, some grain, noisy, very noisy | ≤ 2.3 / 3.4 / 5.0 | 5.0 / 7.2 / 13.0 |
| Tiles that count | no edge tile, few tiles, enough tiles | 0 / 1–3 / ≥ 4 | same |
| Outline points | too few points, enough points | < 22 / ≥ 22 | same |
| Fusion Score terms `fa_tile75`, `lum_r2post`, `lum_z2_log10` | `fa_tile75`, `lum_r2post`: sharp … soft; `lum_z2_log10`: strong, clear, some, weak detail | `fa_tile75` ≥ 0.301 / 0.258 / 0.205; `lum_r2post` ≥ −0.641 / −0.869 / −0.950; `lum_z2_log10` ≥ 2.547 / 2.150 / 1.340 | same |

A dash means that no value reached that share of sharp frames, so the best word is not used. The pass line reads *above the line* or *short by* the missing `es_c50`.

Read a single word as a hint, not a verdict. One feature alone separates sharp from soft frames much less well than the model (area under the ROC curve on the same frames: `es_c50` 0.81, texture 0.80, `lum_r2post` 0.89, the Fusion Score 0.92), and at ISO 6400 and above most single edge and blur features are weak (0.50–0.66); there the JPEG texture ratio (0.88), `lum_r2post` (0.89) and `lum_z2_log10` (0.88) still hold, while the texture ratio of the RAW decode does not (0.34), so trust its word least at high ISO. The limits are fitted on the same frames, pooled over ISO 400–12800, on one R5 Mark II body and one kind of scene, and below ISO 1600 the labelled set holds no soft frames.

**Subject mode.** After you select a subject (T), the view measures that subject instead of the AF box, in the Subject rating mode (AF box mode keeps measuring the AF box): its mask in the burst's frames, or the tracked box when no network is available. The header says *Selected subject*, or *Selected subject (tracked box, no mask)*; the Fusion Score measured on the subject's sharpest zone replaces the AF-box headline (the model is fitted on AF-box frames, not refitted on the zone); the subject's Subject Score is shown as secondary in the Burst track panel, and becomes the headline only where the zone has no Fusion inputs (the panel says so). With a mask, the tiles are those of the subject's mask; with *Occluder Rejection* on, the rejected ones are hatched in red (in the all-grids view a spot is hatched when at least half of the tiles covering it were rejected), and the explanation column says how many of the tiles were rejected. The *Edge steepness* medians there are over the kept tiles. Press M to go back to the AF-box view.

**What the library measures.** The library view measures the RAW: for a CR3 the grey levels are made from the sensor data, the pixels the frame's score comes from (`field/rawcrop.py`), without the JPEG's compression artefacts and without the camera's own smoothing. The server demosaics the region, converts it to luma and gives it the Scoring Tone (a gain that puts the median at 0.18, then the sRGB gamma), the same grey the Fusion Score measures. The detail and the grain come from the sensor, so at high ISO the crop looks grainier than the JPEG (about 3 times the high-pass noise at ISO 8000). The header says *· RAW*. The camera JPEG is only the display image and the fallback for a file that has no CR3 RAW (a plain JPEG): the view then measures the JPEG, the header says *· JPEG* and the Details section says *JPEG decode: this file has no CR3 RAW*. There is no switch between the two.

The RAW decode needs a CR3 file and either the crxfast library ([INSTALL.md section 6c](../INSTALL.md#6c-optional-fast-cr3-decoder-libcrxfast)) or the `rawpy` package ([INSTALL.md](../INSTALL.md#1-python-and-a-virtual-environment)); otherwise the view says why it cannot decode, and the header still shows the merged P(sharp), as the JPEG-only J5 with the reason. With crxfast, the first request of a frame takes about 90 ms (median, AF-box view) against about 50 ms for the JPEG; with rawpy about 350 ms. The box and Subject views of one frame share one decode.

**Bayer Denoiser · RAW panel.** With *RAW* in the *Side by side* and *Full* layouts, the crop area splits in two: the RAW grey crop the library measures on top, and below it, labelled *RAW · denoised (cross-channel Wiener, display only)*, the same region with the sensor noise taken out. Both halves show the region at the same scale and position, turned the same way, and hovering either one reads out the same pixel. The panel helps you judge fine detail at high ISO, where the grain of the RAW crop hides it. It is only for looking: no score, level or feature uses it, and the layers are drawn on the upper half only.

The filter is the sharplib RAW denoiser (`sharp_raw_denoise_grey`). It works on the Bayer mosaic of the region. It compares the green photosites with the red and blue ones, whose noise is independent, to tell detail from grain in each 64 px tile, and keeps the detail. The result is put on the grey levels of the RAW crop above it, so the two halves differ in noise, not in brightness. Flat colours come out as grey, and flat dark areas (a shaded background, smooth sky at high ISO) can show faint streaks ("worms"); strong outlines can carry a faint halo. Neither is in the photograph.

The panel needs sharplib with the denoiser (`sharp_denoise_version()` 1); with an older library the lower half says why it is missing. A JPEG file, the *On image* layout and blind rating show no panel. The server makes the panel once per frame, view and decode, and keeps it with the view; the first one takes one more RAW decode of the region plus the filter, about 0.1 to 0.2 s for an AF box on a Zen 5 (4 threads).

**Fallback.** The view is never left empty when another view can be shown. When the asked view has nothing to show, the server tries the next one and the page says so: a message at the bottom of the screen when the fallback starts or ends (once per change, not on every frame of a run of such frames), an orange *fallback* badge in the header with the reason as its tooltip, and a note in the explanation column. The order is:

| Asked | Then |
|---|---|
| AF box | The selected subject (when it has a mask), then the frame centre |
| Subject | AF box, then the frame centre (a frame without a selected subject has no mask, so it falls back to the AF box) |

Some frames have an AF box of 0 x 0 px: Canon writes one when it had no AF area on that frame, for example for a frame or two while tracking drops and picks up the subject again. The library view treats such a box as missing and falls back, with the reason *the camera recorded no AF area on this frame*. Frames with in-focus points only and no single AF box are shown as *AF points*: the library measures the bounding box of the in-focus points. The frame's level does not come from that measurement. The last fallback, *Frame centre*, measures a 1024 px square at the image centre; it shows only whether the frame has sharp detail there, not whether the subject is in focus. The view is still empty when the frame is not analysed yet, while scores are hidden, and when the library or its debug API is missing.

**On image.** *On image* draws the same layers on the main image, so they follow zoom, pan and rotation exactly. Press Z to cycle fit, target fit and 100 % on the follow target, or zoom with the wheel. *Details* shows or hides the explanation column, which then floats at the right of the image.

**Hidden scores.** While scores are hidden (h), the view shows only a note and the server returns no measurements: the layers would hint at the level (steep, well-covered tiles suggest a sharp frame). Show scores (h) to open it.

**When there is no view.** The view explains why it has nothing to show: the frame is not analysed yet (the view appears when the analysis reaches it), the frame has no subject box (for example in-focus points only), or the C++ library or its debug API is missing. The last message names the backend that computed the frame's box features instead.

## Debug package

**Options > Debug package…** zips the frame on screen so that an agent can replay what the viewer measured, offline. It works in the image view and in the library view, and has no hotkey. The top bar's activity area says *Building debug package…*, then *Debug package: magpie-debug-<h>.zip*; the browser saves the file. The viewer also keeps the newest five packages in `debug/` of its state folder.

The zip (format `magpie-debug/1`) holds:

- `manifest.json`: the CR3's name, size, SHA-256 and time, the viewer's git commit, every version constant, the library versions, the `MAGPIE_*` settings (a path value shows as `<path>`), the viewer settings that can change a reading, and `gaps`: what could not be filled, with the reason.
- `target.json` and, for a subject mask, `target_mask.png`: what was measured (an AF box, a subject mask, or no target), in RAW sensor pixels, with every AF point of the camera.
- `readings/frame.json`: every reading the viewer holds for the frame (the Library rows with their numbers, the heat maps, the level and why, the scores, Frame Noise, Green Detail registration, the Noise Ceiling, the AF maker-note data). `readings/burst.json`: the summary row of every frame of its burst.
- `raw/<name>.CR3`: the CR3, byte for byte. `images/preview.jpg` (the frame with the target drawn), `images/target_crop.png` (16-bit linear luma of the target) and `images/target_crop_display.png` (8 bit, as scored).
- `README.txt`: what each file is.

The name is a hash of the CR3, the target and the code versions: the same frame, target and code give the same name. **Privacy:** the CR3 carries its EXIF, with the camera and lens serial numbers and possibly the GPS position and the owner name. `frame.json` leaves those tags out, the CR3 does not. Share the package deliberately. The command is off while scores are hidden (blind mode), because the package holds them.

## The Motion view

The Motion view needs *Motion measurements* (Settings, *Experimental*; off by default): until it is on, the button and key D are absent. The *Motion* button in the top bar, or key D, draws the Blur Meter's tiles on the main image: a thin rectangle for every tile it rated and, inside it, a stroke along the tile's measured motion direction whose length is the tile's blur in full-resolution pixels, drawn to scale (it grows and shrinks with the zoom like the image). The colour is the level (blue-green none, blue slight, violet visible, orange heavy); a tile that was dropped (flat, did not fit the model, or beyond the 12-tile cap) is a faint grey rectangle. What is rated follows the rating mode (M). In AF-box mode it is the AF box, drawn dashed. In Subject mode it is the tracked subject (its outline, else its box); a frame of a burst with no selection uses the box the detector found; a tile counts when at least half of it is on the subject, and the legend says `rated: subject (tracked)`, `subject (detector box)` or `AF box`. A frame with no subject shows a note and no tiles; the AF box is not used instead. The heavier outline marks the median tile that gives the frame's value. The legend at the top right gives the levels, the frame's number, *limited by 1/N s* when the exposure caps it, and a scale bar in px of the full-size image. The tiles are computed on demand from the file (about 20 ms of server time, then kept for a few frames) and are not stored. The request is sent only after the frame has stayed on screen for 0.4 s (until then the note says *waiting…*), is cancelled when you move on, and the server runs one at a time and lets the image requests go first, so switching frames never waits for it. In Subject mode the blur row of the info panel does not use this request: it shows the Blur Meter of the zone the Subject mode rates (the subject zone of the Subject Score and Fusion Score, else the tracked box), measured together with the track (key T) and stored with the selection, so a frame without a selection reads *not measured* (the filmstrip bars and the badges stay AF-box based); whether the view is on is remembered in the browser. It is a display aid, hidden with the scores (h), and changes no value. See [Motion blur badge](#motion-blur-badge).

## The Pan Diff overlay

**Experimental, off by default.** Switch it on first: in Settings, turn on *Show experimental options*, then *Pan Diff overlay* (kept in the browser). Until then the *Pan Diff* button is hidden, N, Shift+N, Ctrl+click and u / Shift+U do nothing and the page asks for no motion data. The tracking does not follow the subject reliably yet. With it on, the Pan Diff blobs also join the numbered candidates of T (never AutoSubject's pick) and the *Pan Diff Motion Tracker* joins the K cycle.

Press N, or click *Pan Diff* in the top bar (or use the Settings row), to draw how the camera and the subject moved over the current burst on top of the main image. It is a view only: it does not change the tracker, the subject finder, any focus value or any level. Press N again to turn it off. It follows pan, zoom and rotation, and stays on when you go to another frame (the burst is computed once and reused).

The viewer compares each frame with the one before it after undoing the pan of the camera (sharplib, no OpenCV needed). What does not match is motion in the scene: it is grouped into blobs, and a target is followed from a seed box through the burst.

**Reading the overlay.**

- A faint box with `#id` per moving blob. The id stays the same from frame to frame while the blob is tracked; a blob that has lived 3 frames or more is a little brighter.
- The target: a box with `T1 #id state`, coloured by its state. Green: ok. Cyan: held (no blob matched: the box is the prediction, shifted by the pan). Grey and dashed: lost (the box of its last position). Orange: reacquired (a blob of a fitting size found the target again, under a new id). A trail of the last 8 box centres follows it.
- The seed of the target is the subject you tracked (T) on the first frame of the window, if there is one; otherwise, with no detector boxes and no anchor, the *Motion Seed* picks the blob that moves most against the background over the whole burst and seeds the target at its largest box (HUD `anchor: motion (whole burst)`). If the moving thing is not your subject (a leaf in the wind, or the bird is still), the target is on the wrong thing: select the subject (T) or place a User Anchor. `MAGPIE_MOTION_WBSEED=0` brings back the library's own seed, the most moving blob of the first frames (`auto`); with no blob track, only blobs are drawn (`none`). The bottom left HUD shows the seed, the target state, id and the time in ms per frame.
- The target follows the burst's detector boxes where there are enough of them (*Detector Anchor*, HUD `anchor: detector (selection)`); between those frames the moving blobs carry the box. Without them it is the Motion Seed, or with `MAGPIE_MOTION_WBSEED=0` the library's own track (`anchor: motion (seed ...)`).
- *User Anchors*: Ctrl+click (Cmd on macOS) on a frame puts the target there: the click snaps to the moving blob under it, else the subject box, else a small default box. Ctrl+drag draws your own box (at least 16 px). The anchored frame gets a magenta dashed box and the label `user anchor`; the HUD says `anchor: user x N`. The target is tracked from your anchors in both directions, and detector boxes that disagree with them are ignored; when the track dies it can re-acquire on something else. `u` removes the anchor of the frame, Shift+U all anchors of the burst. Anchors are kept in `motion_anchors.json` in the state folder (not in the ratings file) and survive a reload. Press N first: the click needs the computed window.
- Bottom left, an arrow with the pan of the step into this frame in pixels per frame of the full image (`pan 1120 px/fr`), the pan quality `z` and the blob count. On the first frame it shows the step to the next one.
- Shift+N adds the residual map of the frame as an inset at the bottom right: bright is what moved against the pan.
- In blind mode no level colour appears: the overlay uses its own colours only.

**Progress and limits.** The first look at a burst takes a moment; the activity area in the top bar shows `Motion: X of Y steps`. Results are cached. A burst longer than 48 frames is processed in blocks of 32 frames. Frames are decoded at 1/4 scale. If sharplib has no Pan Diff (`sharp_pdiff_open`), the overlay says "rebuild sharplib" and the rest of the viewer works as usual. Only one subject seed is cached per frame, so the overlay follows one target at a time; the code takes up to 4 seed boxes when the cache holds them.

## Culling (C and C C)

Culling copies keepers to another folder without touching the raws. It works like FastStone's *Copy to* and in both modes.

**Marks and the dock.** Under the image in viewer mode, and at the bottom of the window, the dock has a culling row, *Pick* (`p`), *Reject* (Shift+X), *Hero* (Shift+H), *Copy…* (C) and *Copy picks…* (Shift+P), and the grade bar of the rating tools when they are on. Every dock button shows its key as a small dim label inside it. A mark is only a label: nothing is copied, moved or deleted by it. Pick and Reject are exclusive (again clears), a rejected thumbnail is dimmed, and the *Show* filter can list the picked, the rejected or the unmarked frames. Marks and heroes are kept by the server in the persistent cache, per folder (`GET` and `POST /api/marks`), so they survive a reload and a restart; marks an older page kept in the browser move to the server the first time their folder is opened. **Auto-advance** (Settings, on by default): in the image view a pick, a reject or a grade (1 to 3) moves on to the next frame, so one key per frame takes you through a folder; clearing a mark, the tags and the hero stay on the frame. Shift+D cycles the dock: culling and rating, rating only, culling only, hidden (the *Dock* button in **Options** does the same).

![The copy dialog](img/cull-dialog.png)

- **C C** (the second C within half a second) copies the current frame straight into the last used folder. No dialog opens. If nothing has been copied yet, the dialog opens instead.
- **C** once opens the *Copy FILE to folder* dialog after half a second (`cullOpen`). It lists the folders you copied into, the most recently used first, with the last used one selected and marked *last used*. Each row shows the folder name, its parent folder and how many files it holds. The line under the list shows the selected folder's full path and the free space on its drive.
  1. Press C or Enter to copy into the selected folder. Use ↑ and ↓ (or Home and End) to choose another folder, or double-click one.
  2. To copy into a new folder, press Tab or N and type either a full path (for example `/media/disk/keepers` or `D:\keepers`; `~` means your home folder) or a plain name, which puts the new folder next to the selected one. Press Enter to create the folder and copy. Enter in an empty field copies into the selected folder.
  3. Press B (or click *Browse…*) to choose or create a folder in your desktop's folder dialog; the frame is copied there when you confirm it.
  4. Delete removes the selected folder from the list. The folder and its files stay where they are.
  5. Esc cancels. A click outside the dialog closes it.

The frame that is copied is the one shown when you pressed the first C, even if the selection moved while the dialog was loading. While the dialog is open it takes every key, so you cannot rate or move by accident. A message at the bottom of the screen confirms `Copied FILE → FOLDER` or `FILE was already in FOLDER`, or shows the error. When a different file of the same name is already in the folder (another card that reuses the file names), a dialog offers a numbered name, `NAME (1).CR3` (the first free number); OK copies under that name, Cancel copies nothing. Copied frames get a `C` badge in the grid and the filmstrip and `copied → FOLDER` in the viewer HUD.

**Copy picks (Shift+P).** The *Copy picks…* button of the dock (or Shift+P) copies every frame you picked in the current folder in one batch. The same dialog opens to choose the folder (its title says how many picked frames go). The batch runs on the server (`POST /api/cull/batch`); the page reads `GET /api/cull/batch/status` about every 500 ms and shows the progress only in the activity area at the top, then one line: `Copied X, skipped Y (already there), skipped Z (exists, different file), failed W` (the second skip only when it happened; the names of those files and the first failures are in its hover tip). A different file of the same name is never overwritten: when the batch ends with such files, a dialog offers to copy them under numbered names (`NAME (1).CR3`), and the result line then counts them as copied *under a numbered name*. Esc, or *Cancel copy* in the dock, cancels (`POST /api/cull/batch/cancel`); frames already copied stay, and the line says *Copy cancelled* only when the batch stopped before its last frame. The same rules as for one frame apply (copy only, no overwrite, space check). Only the last folder of the destination is created, and every attempt is added to the cull log.

### The copy list

The list keeps the last 20 folders you copied into, saved as `cull_recent` in `field/_viewer/config.json`, and survives restarts. A folder joins the list, at the top, when you copy into it. A folder on a drive that is not mounted stays in the list, struck through and marked *not found*; copies into it are refused until the drive is back. Older viewers used a single cull root set with `--cull-root`: on the first start of this version, the subfolders of that saved root seed the list, and the option is gone.

New folders (typed or with *Browse…*) can be chosen only in a browser on the computer that runs the viewer, because they can be anywhere on its disks. A phone or another computer on the LAN can still copy into the folders already in the list, and use C C.

Rules enforced by the server (`Cull`):

- **Copy only.** The source is never moved, renamed or deleted.
- **No overwrite.** If a file with the same name is already in the folder and has the same size and a modification time within 2 s, the result is *already copied*. If it differs, the copy is refused (HTTP 409) with a suggested free name, `NAME (n).EXT`; the page asks, and with your OK the copy goes in under that name (`rename`). A numbered name that already holds the same file counts as *already copied*. The target is opened with exclusive create, so a file that appears during the copy is not overwritten either. A partial copy is removed if the copy fails.
- **Space check.** The copy is refused (HTTP 507) when the free space is less than the file size plus 256 MB.
- **Browsed folders can take copies.** A copy can go into a browsed folder or a folder inside one, for example another folder on the same card; the source files are still only read. Only a camera connected as a PTP or MTP mount is refused.
- **Only the last folder is created.** For a new folder, its parent must exist; only the last part of the path is created. A drive that is not mounted therefore cannot turn into a folder tree on the system disk.
- **Folder names.** The name of a new folder must be a plain name: at most 100 characters, no `/ \ : * ? " < > |`, no control characters, no leading dot, no trailing dot or space, and not a reserved Windows name (`CON`, `NUL`, `COM1` and so on).
- **Only loaded frames.** Only a frame of a folder the viewer has loaded can be copied.
- **Log.** Every attempt, including refusals, is appended to `field/_viewer/culls.csv`.

## LAN access

With `--host 0.0.0.0` (the default when you pass `ROOT` folders), the server listens on every network interface. Without `ROOT` the default is `127.0.0.1`, because folders are then chosen in the page. Anyone on the local network who can reach the port can then:

- browse the folder tree and download every CR3 and JPG under the roots;
- add ratings;
- copy frames into the folders already in the copy list (not into new folders).

They cannot add folders with *Open folder…*; only a browser on the viewer's own computer can.

There is no login. The server prints a warning at startup when bound to all interfaces. Use `--host 127.0.0.1` unless you want to view from another device, such as a laptop or tablet on the home network. The server never writes under the roots in either case. See [ARCHITECTURE.md](ARCHITECTURE.md#security-model).
