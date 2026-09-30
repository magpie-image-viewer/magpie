# Magpie viewer development

Notes for changing `af_viewer.py`, `viewer/index.html` and the `field/` modules they use. Read [ARCHITECTURE.md](ARCHITECTURE.md) first.

## Contents

- [Ground rules](#ground-rules)
- [CACHE_V and MODEL_V](#cache_v-and-model_v)
- [Adding a frame column](#adding-a-frame-column)
- [Testing](#testing)
- [Headless Chrome](#headless-chrome)

## Ground rules

- **Never write raws.** No code may write, rename, touch or delete anything under the browsed roots. Test scripts must not either: no `touch` to force a re-analysis, no copies of CR3 files into `/home` (it is nearly full). If a test needs a changed file, use a copy on scratch storage outside the repository and outside `/home`.
- **Never point tests at folders that hold blind-rating keys.** The rater folders under `$MAGPIE_RAWS/park1-work/` (`park_blind`, `park_blind/stage2`, `park_blind2`) have their answer keys in `park/` and `perched/`. Do not use `park1-work` or any of its subfolders as a viewer root, do not open those key files in a test, and never copy keys into the repository. Use `$MAGPIE_RAWS/park1` (the raws) as the test root.
- **Do not touch the live viewer.** The user's viewer runs on port 8052 and writes `field/_viewer/` in the main checkout. Test on another port, with a scratch ratings file, preferably from a git worktree (which has its own `field/_viewer/`).
- **Never copy into real folders in a test.** Every copy puts its folder into `cull_recent` in `config.json`. Run tests with `--state-dir` and use empty scratch folders on tmpfs as copy folders.
- **Stop test processes by PID.** Record the PID when you start a test server or browser and kill that PID. Do not use `pkill -f` with a pattern, which can match other processes, including the live viewer.
- **Keep runtime and research apart.** The viewer's runtime is `af_viewer.py`, `af_field.py`, `field/` and `viewer/`. Research, testing and reproducer code goes in `analysis-scripts/` (shared research modules in `analysis-scripts/fieldlib/`), setup scripts in `tools/`. Runtime code never imports from `core/`, `analysis-scripts/` or `tools/`; `python3 tools/check_imports.py` checks it (see the README's layout section).
- **User ratings are the ground truth.** The only human ratings are the user's own: the anchor rounds and `field/_viewer/ratings_user.csv`. The blind raters in the research documents are Claude agents; call their ratings agent ratings.

## CACHE_V and MODEL_V

| Change | Bump | Why |
|---|---|---|
| New or changed per-frame measurement in `field/frame.py`, `field/sharp.py`, `field/meta.py` or the `focus_abs` feature functions (`tile75`, `hf_snr`, `noise_sigma`, `outline_blur`, `measure`) | `CACHE_V` in `af_field.py` | Cached rows hold the old values or lack the column. The new key forces every frame to be analysed again. |
| Change in how AF boxes are decoded or scaled | `CACHE_V` | `af_boxes` is stored in the row. |
| Change in `field/fastframe.py`, `field/fastmeta.py`, `field/fastsharp.py`, `field/fastbox.py` or `field/native/boxkern.c` (the `python` box backend) that keeps its rows within the tolerances of `numpy` | none | The two backends share cache rows (`field/boxbackend.py`). Check the tolerances on test frames first (see [Box backend checks](#box-backend-checks)). |
| A change that makes one box backend's rows differ from another's beyond those tolerances | move the backend to its own family in `boxbackend.FAMILY` | Rows of the other family are analysed again in the background (pass 1b), and only for the folders the user opens; no `CACHE_V` bump, so the other backends' rows stay valid. A backend with its own features, like `cpp`, gets its own family from the start. |
| Coefficients, fallback rules or `BANDS` of the merged model (`field/merged.py`) | `MODEL_V` in `field/merged.py` | The analysis pass stores only the model's inputs (the RAW features, `rawgate.RAW_COLS`); `rawgate.score_frames` computes the merged p (`mg_p`) and `classify_row` its band on every folder build, so a restart is enough and no `CACHE_V` bump is needed. The value is returned in `merged.version`. |
| The noise gate (`field/rawgate.py`: `ANCHOR_T`, `DEFAULT_ISO_EQ`, `gate`, `merged.ISO_MIN_RAW`) or how the RAW features are computed (`rawgate.features`, `field/rawfeat_cpp.py`, `field/rawcrop.py` windows) | `CACHE_V` in `af_field.py`, and `GATE_V` in `field/rawgate.py` for a gate change | The gate decides in the worker which rows get RAW features, and the features are stored in the row, so existing rows must be analysed again. `GATE_V` is stored in each row (`raw_gv`). |
| `focus_abs` coefficients (`B0`, `B_TILE`, `B_HF`, `B_ISO`), `BANDS` thresholds, `OB_SOFT`, `OB_MIN_N`, or the logic of `classify` | `MODEL_V` in `field/focus_abs.py` | `rescore` recomputes `fa_p` and the band from the stored features on every folder build, so no re-analysis is needed. `MODEL_V` is stored with each new rating, so `refit.py` and later analyses can tell which model the user saw. |
| A detector model that the Settings dropdowns can choose (`field/engines.py`) | none | The file name is part of the subject source's version string: `subject.model_tag()` in `frame.source_versions()`. The default model gives an empty tag; the fast-mode INT8 model is in `subject.UNTAGGED_MODELS`, because it is the same model as the default. A new model that changes numeric output needs no bump, but a new default does need `MODEL_V` in `field/subject.py`. Backend, provider and thread choices are not part of a version. |
| The subject selection (T): the trackers in `field/track.py`, `track.measure`, `subject.segment_box`, `frame.subject_sources`, the Subject-mode features (`field/subject_cpu.py`, `SM_V`) or the Subject Score (`cppmodel.classify_subject`) or Subject Fusion (`track.measure_zone`) | `VERSION` in `field/track.py` for a tracker or measurement change; `MODEL_V` in `field/subject.py` for a change of the mask network or its search; `SM_V` in `field/subject_cpu.py` for the Subject-mode features | No stored row holds a subject value: the default pass rates the AF box only, and `CACHE_V` is not involved. The in-memory track cache `TRACKS` is keyed on `track.VERSION`, `subject.MODEL_V` and `cppmodel.MODEL_V`, so a bump makes the next T run again. A selection already applied in `tracked.json` records the versions it was measured with (`stamp`, `tracked_stamp`: these three, `SM_V`, `merged.MODEL_V`, `rawgate.GATE_V`, the box backend and a hash of the Subject Score's coefficients and thresholds); when the stamp differs, the viewer measures it again from its stored boxes (`tracked_remeasure`) the next time the folder is opened. No hand-made bump is needed for the selections. |
| Change in `field/burst.py` (bursts, box behaviour, focus distance, old verdict) | none | `B.analyse` runs on every folder build. Restart the server. |
| Change in `Store.score` (ranking, best frame) | none | Runs on every folder build. |
| Change in `viewer/index.html` only | none | Served with `no-cache`; reload the page. |

Notes:

- A `CACHE_V` bump also invalidates the field tool's caches (`field/*/cache.json`), because they share the key format. The old rows stay in the files and are ignored. The first load of each folder after the bump takes as long as a first-time analysis.
- Record each bump in the comment next to the constant: `CACHE_V = 'f5'     # f4: ...; f5: + outline blur fa_ob, fa_obn`.
- After a `MODEL_V` bump, also update the band-purity comment next to `BANDS` and the AUC figures in the docstring of `focus_abs.py` if they changed, and update [FOCUS-MODEL.md](FOCUS-MODEL.md).
- The server holds each folder's analysis in memory until its files change. Every change above except the page needs a server restart to take effect.

## Adding a frame column

A frame column travels through up to five places. Take them in order:

1. **Compute it.**
   - A pixel or metadata measure goes in `field/frame.py` (`analyse`) or a helper it calls, and needs a `CACHE_V` bump.
   - A value derived from other columns in the burst context goes in `field/burst.py` (`analyse`) and needs no bump.
   - A value derived from the stored `focus_abs` features that must follow refits goes in `rescore` in `af_viewer.py`.
2. **Rescore, if it depends on model constants.** `rescore` fills in missing feature columns with NaN (its first loop), so old cache rows do not break it. Add the new stored feature to that loop if `classify` needs it, and pass it to `classify`. Remember that a row from an older cache will have NaN there.
3. **Send it to the page.** Add the column name to `FRAME_COLS` in `af_viewer.py`. `Store.score` sends only the listed columns that exist. For a burst-level value, add it to `BURST_COLS` and compute it in `B.summarise`.
4. **Show it.** Add a row in `afPanel` (and, if useful, `renderInfo`) in `viewer/index.html`. Use `fmt` and `esc`. Rows whose value is `undefined`, `null` or empty are dropped by `kv`. Put model outputs inside the `sc ? ... : ''` part so they stay hidden in blind mode.
5. **Snapshot it with ratings, if it matters for refits.** Add the column to `RATE_COLS`. `Ratings.add` copies every `RATE_COLS` entry from the frame row, except `t`, `path`, `dir`, `file`, `rating`, `shown` and `model`.

**The ratings header extension.** `Ratings` never rewrites or reorders existing rows. When `RATE_COLS` has columns the file lacks, the first new rating appends them to the end of the header line and replaces only that line (`Ratings._extend_header`, temporary file and `os.replace`, the file's own line ending kept). Starting the viewer does not touch the file. Older rows keep their bytes and simply have fewer fields; `csv.DictReader` and pandas read the missing fields as empty. Be careful:

- Add new columns at the end of `RATE_COLS` (or of a list appended to it, like `SCALE_COLS`). A column that exists in the file keeps its place, so the order of `RATE_COLS` does not matter for old files, but new columns always go to the end of the header.
- Do not remove or rename a column: the file keeps it, and new rows write it empty.
- `ratings_user.csv` is the user's ground truth. It is local to each user, lives in `field/_viewer/` (ignored by git) and is never committed. Ask the user to back it up before a change to `RATE_COLS`, and test the change on a copy with `--ratings` (below): after the first new rating, check that only the header line changed and the new rows were appended.

## Testing

### A test server

Run from a git worktree, so that the test server writes its own `field/_viewer/` and not the live one:

```sh
cp field/_viewer/ratings_user.csv /tmp/scratch/ratings_test.csv       # or start from an empty file
python3 af_viewer.py $MAGPIE_RAWS/park1 \
    --host 127.0.0.1 --port 8073 --ratings /tmp/scratch/ratings_test.csv -j 4 \
    2> /tmp/scratch/server.log &
echo $!                                                                 # note the PID, kill it by PID later
```

- `--host 127.0.0.1` keeps the test server off the LAN.
- `--port` must not be 8052.
- `--ratings` must point at a scratch copy, never the real file.

**Scratch state instead of a worktree.** `--state-dir DIR` moves every file the viewer writes (cache, config, cull log, `tracked.json`, and the ratings unless `--ratings` is given) into `DIR`. The seed caches `field/*/cache.json` are still read, read-only. With it, a test server can run from the main checkout:

```sh
PY=$MAGPIE_DATA/_venv_gpu/bin/python
$PY af_viewer.py $MAGPIE_DATA/testsel \
    --host 127.0.0.1 --port 8062 --state-dir /tmp/scratch/vstate --det-mode exact 2> /tmp/scratch/server.log &
```

Stop it with `kill PID` (SIGTERM): the server shuts its worker pool down and exits.

**Test selection.** `analysis-scripts/viewer/make_testsel.py` builds a folder `<data>/testsel`: symbolic links to 914 frames from park1 and field0925 (every frame the user rated, with 3 frames of context on each side, plus a few whole short bursts per stratum), and a manifest `testsel_map.csv`. Use it instead of full folders for viewer tests.

### Box backend checks

`--box-backend` (or `MAGPIE_BOX_BACKEND`) selects the implementation of the box features, and the server logs which one it uses and why (`box backend: ...`). Useful switches for tests:

- `MAGPIE_FASTBOX=0` hides `libboxkern`, so `auto` and `python` fall back to `numpy`. The same happens when `field/native/build` is empty.
- `MAGPIE_SHARPLIB=0` turns the C++ library off (`auto` then picks `python`); `MAGPIE_SHARPLIB=DIR` or `=FILE` points it at another build, and a path that does not exist shows the not-found fallback.
- Switching between `cpp` and `python` / `numpy` re-analyses the folder in pass 1b without any switch, because `cpp` is its own family.
- `analysis-scripts/viewer/cpp_equiv.py` checks the cpp rows against the library's own measurement on the evaluation manifest; run it after a change to `fastframe`'s decode region, `field/cppbox.py` or `field/cppmodel.py`, and after rebuilding the library.
- `MAGPIE_BOX_SHARE=0` gives every backend its own cache family. Switching between `numpy` and `python` then re-analyses the folder in the background, which exercises pass 1b (`box.state` `running` in `/api/folder`, "re-analysing N/M" in the toolbar) without a second real backend.
- `--detector off` (or `MAGPIE_DETECTOR=off`, or `MAGPIE_SUBJECT=0`) gives the same bands as `--detector on`, because the default pass never runs the subject network; it only changes what T offers (see [Subject selection checks](#subject-selection-checks)).

Checks done on 2026-09-26 (branch `box-backend`, scratch state, 48 park1 frames and a 400-frame folder, symbolic links only):

- `python` against `numpy` on the same frames: largest differences `bdesc` 0.3, `gdesc` 0.1, `fa_hf` 5.6e-16, `fa_p` 4.5e-16; no band change. `af_field.py` `frames.csv` from both backends agrees within 1e-6 relative in every column.
- `numpy` then `python` on the same state: no re-analysis. With `MAGPIE_BOX_SHARE=0`: all 48 rows re-analysed in the background and marked `python`, bands unchanged.
- `MAGPIE_FASTBOX=0` with `auto`: `numpy`. `--box-backend cpp` without the library: falls back to `python` with the reason in the log and in the toolbar tooltip.
- (Branch `cpp-backend`, 24 park1 frames, port 8095.) `cpp`, `python`, `auto`, `numpy`, `cpp` in turn on one state: each switch across families re-analysed all 24 rows in pass 1b and the published rows came from the new backend; `MAGPIE_SHARPLIB=0`, a missing library and `MAGPIE_FASTBOX=0` fell back with the reason in the log. Headless Chrome (CDP port 9336): the AF panel shows the library features for a cpp row and the `fa_*` features for a python row.
- SIGTERM during pass 1b: clean stop, no leftover processes. The rows re-analysed since the last save (every 60 s) are analysed again on the next start.
- First-pass time at `-j 8` for 400 frames: `python` 8 to 11 s, `numpy` 18.5 to 20 s (machine load 3 to 10).

**Reusing the analysis.** A fresh worktree has no cache, so every folder would be analysed from scratch. The server reads every `field/*/cache.json` as a read-only seed. To reuse the main checkout's field-tool cache, create an ignored folder in the worktree whose `cache.json` is a symbolic link to it, for example `field/park1/cache.json` pointing at `<repo>/field/park1/cache.json`. The server never writes seed files; its own rows go to the worktree's `field/_viewer/cache.json`. Remove the link when you are done.

### Blur scale checks

`field/blurscale.py` needs no server for the numbers:

```sh
python3 -c "from field import blurscale as b; o = b.optics(dict(fl=500, fnum=7.1, fd_img=14081), b.LIMITS_PX, 4.3997); print(o['airy_px'], o['miss'])"
# 2.166 [(51.6, 51.9), (71.3, 72.1), (141.9, 144.8)] (mm, rounded): Sharp at the diffraction limit
```

On a test server (a folder of symbolic links, scratch `--state-dir` and `--ratings`):

```sh
curl -s "$B/api/scale?p=$D/R52_6470.CR3&s=96&blind=0" | python3 -m json.tool | head -40
curl -s -o star.png "$B/api/scale/swatch?ref=pattern:star&s=96&d=4.5&k=x"
curl -s -X POST -d "{\"d\":\"$D\",\"p\":\"$D/R52_6492.CR3\"}" "$B/api/scale/ref"     # override
curl -s -X POST -d "{\"d\":\"$D\",\"p\":\"\"}" "$B/api/scale/ref"                      # back to automatic
curl -s -X POST -d '{"source":"pattern","pattern":"lines"}' "$B/api/scale/config"
```

Check in the page (headless Chrome, 1920x1080 and 1366x768): R shows the panel; every swatch's `naturalWidth` equals its rendered width × `devicePixelRatio` (1:1); `document.documentElement` and `#bscale` have no overflow; the swatches step visibly from Sharp to Very soft; the reference list and Shift+R change `BS.data.ref`; a key 1–7 appends a row with `scale = v2` and the `bs_*` and `miss_*` columns to the scratch ratings file; with H the automatic reference's `file` is null. The panel settings go to the scratch `config.json` (`blur_source`, `blur_pattern`, `blur_ref`); delete it afterwards.

### Subject selection checks

The default pass rates every frame on its AF box and never opens the subject network. On a test server with the detector installed (scratch `--state-dir` and `--ratings`):

- The start-up log says `subject networks: on demand (...)`, and `/api/folder` reports `nn.loaded` false after the first pass has finished.
- `GET /api/trackcands?p=FILE` runs the detector on that frame only and returns numbered candidates; `nn.loaded` is true afterwards.
- `POST /api/track` on one frame of a burst tracks the whole burst, gives every tracked frame a mask and a Subject Score, and writes the overlay to the scratch `tracked.json` (the reply's `applied`). `GET /api/tracked?d=DIR` lists it.
- `GET /api/libview` on a frame of that burst returns `selected` (`p`, `band`, `rank`, `tracker`, ...) and the subject mode; a frame of another burst still shows the AF box. `GET /api/subject` returns the selected subject's box and mask outline.
- `POST /api/track/undo` removes the overlay: `/api/tracked` is empty for that burst again, and `/api/libview` shows the AF box.
- With `--detector off`, `/api/trackcands` returns no candidates, `POST /api/track` with a dragged box runs the Template Tracker (`classic`), and every tracked frame's subject entry in `applied.frames` (its ninth item, `{src, mask, box, conf}`) has `src` `box` and an empty mask.

```sh
F=$D/R52_6469.CR3
curl -s "$B/api/trackcands?p=$F" | python3 -m json.tool | head -20
curl -s -H 'Content-Type: application/json' -d "{\"p\":\"$F\",\"box\":[2000,1200,3200,2400]}" "$B/api/track" \
    | python3 -c 'import json,sys; r=json.load(sys.stdin); print(r.get("error") or (r["tracker"], r["burst"], r["applied"]["best"]))'
curl -s "$B/api/libview?p=$F&blind=0" | python3 -c 'import json,sys; r=json.load(sys.stdin); print(r["mode"], r.get("selected"))'
curl -s "$B/api/subject?p=$F" | head -c 300; echo
curl -s -H 'Content-Type: application/json' -d "{\"d\":\"$D\",\"burst\":BURST}" "$B/api/track/undo"     # BURST from the track reply
```

Use a box on the subject of that frame (a candidate's `box` from `/api/trackcands` works). Delete the scratch state afterwards.

### API checks with curl

```sh
B=http://127.0.0.1:8073
D=$MAGPIE_RAWS/park1/100EOSR5
curl -s "$B/api/tree" | head -c 300
curl -s "$B/api/folder?d=$D" | python3 -c 'import json,sys; r=json.load(sys.stdin); print(r["state"], r["done"], r["total"])'
curl -s -o /dev/null -w '%{http_code} %{size_download}\n' "$B/api/thumb?p=$D/R52_6469.CR3"
curl -s -o /dev/null -w '%{http_code}\n' "$B/api/folder?d=/etc"                      # expect 403
curl -s -X POST -d '{"p":"/etc/passwd","rating":"sharp"}' "$B/api/rate"               # expect 400
```

Once `state` is `done`, the frames can be checked directly, for example the band, `fa_p`, `fa_ob`, `fa_obn` and `rank` of R52_6469.

### Culling checks

Use empty scratch folders on tmpfs (not under `/home`) as copy folders, a server started with `--state-dir`, and `--host 127.0.0.1` (new folders are accepted only from a loopback client). POSTs need the JSON content type:

```sh
J='Content-Type: application/json'
mkdir -p /tmp/scratch/cull
curl -s -H "$J" -d "{\"path\":\"$D/R52_6476.CR3\",\"last\":true}" "$B/api/cull"                                   # 412: nothing copied yet
curl -s -H "$J" -d "{\"path\":\"$D/R52_6476.CR3\",\"dest\":\"/tmp/scratch/cull/keepers\",\"new\":true}" "$B/api/cull"  # copied
curl -s -H "$J" -d "{\"path\":\"$D/R52_6476.CR3\",\"last\":true}" "$B/api/cull"                                   # already
curl -s -H "$J" -d "{\"path\":\"$D/R52_6477.CR3\",\"dest\":\"picks\",\"new\":true,\"near\":\"/tmp/scratch/cull/keepers\"}" "$B/api/cull"  # copied, next to keepers
curl -s -H "$J" -d "{\"path\":\"$D/R52_6476.CR3\",\"dest\":\"$D/x\",\"new\":true}" "$B/api/cull"              # 403: inside a root
curl -s -H "$J" -d "{\"path\":\"$D/R52_6476.CR3\",\"dest\":\"../x\",\"new\":true}" "$B/api/cull"              # 400
curl -s "$B/api/cull/folders"
```

The folder must have been loaded through `/api/folder` first, otherwise the copy returns 403. Afterwards:

1. Kill the server by PID.
2. Delete the scratch copy folders and the scratch state dir.

## Headless Chrome

The page can be driven and screenshotted with headless Chrome and the DevTools protocol. Use a profile directory and a debugging port of your own:

```sh
google-chrome-stable --headless=new --no-first-run --no-default-browser-check --disable-gpu \
    --user-data-dir=/tmp/scratch/chrome --remote-debugging-port=9377 --window-size=1366,768 about:blank &
echo $!                                                    # the browser PID, kill it by PID later
```

A minimal driver for Node 22 or later, which has a global `WebSocket`:

```js
// shot.mjs: node shot.mjs URL OUT.png
import fs from 'fs';
const [url, out] = process.argv.slice(2);
const tabs = await (await fetch('http://127.0.0.1:9377/json')).json();
const ws = new WebSocket(tabs.find(t => t.type === 'page').webSocketDebuggerUrl);
await new Promise(r => (ws.onopen = r));
let id = 0; const pend = {};
ws.onmessage = m => { const d = JSON.parse(m.data); if (pend[d.id]) { pend[d.id](d.result); delete pend[d.id]; } };
const cmd = (method, params = {}) => new Promise(r => { pend[++id] = r; ws.send(JSON.stringify({ id, method, params })); });
const sleep = ms => new Promise(r => setTimeout(r, ms));
const KC = { Enter: 13, Escape: 27, PageDown: 34, PageUp: 33, ArrowRight: 39, ArrowLeft: 37, ArrowUp: 38, ArrowDown: 40 };
const key = async k => { for (const type of ['keyDown', 'keyUp'])
  await cmd('Input.dispatchKeyEvent', { type, key: k, code: k, windowsVirtualKeyCode: KC[k] || k.toUpperCase().charCodeAt(0),
                                        text: type === 'keyDown' && k.length === 1 ? k : undefined }); };
await cmd('Emulation.setDeviceMetricsOverride', { width: 1366, height: 768, deviceScaleFactor: 1, mobile: false });
await cmd('Page.navigate', { url: 'about:blank' }); await sleep(300);     // a hash-only change would not reload
await cmd('Page.navigate', { url }); await sleep(6000);                  // wait for the folder to load
await key('Enter'); await sleep(2500);                                   // open the viewer
const r = await cmd('Runtime.evaluate', { expression: 'JSON.stringify({file: S.view[S.sel].file, band: S.view[S.sel].band})', returnByValue: true });
console.log(r.result.value);
fs.writeFileSync(out, Buffer.from((await cmd('Page.captureScreenshot', { format: 'png' })).data, 'base64'));
ws.close();
```

Run it as, for example, `node shot.mjs 'http://127.0.0.1:8073/#d=%2Fpath%2Fto%2Fraws%2Fshoot1&f=R52_6469.CR3' viewer.png`.

Tips:

- The URL fragment `#d=FOLDER&f=FILE` selects a folder and frame directly.
- `Runtime.evaluate` can read the page state (`S`, `V`, `FS`, `CU`) to check what a key did.
- To catch page errors, enable `Runtime` and listen for `Runtime.exceptionThrown`.
- `onKey` matches `e.key`, so send the key name exactly as the browser reports it (`Enter`, `Escape`, `ArrowRight`, `PageDown`, `b`, `B`).
- Screenshots for the docs go in `docs/viewer/img/`. Keep them small (quantised PNG) and the folder under about 2 MB.
- When done, kill the browser by the PID you noted and delete the profile directory.
