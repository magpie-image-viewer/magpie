# Magpie viewer development

Notes for changing `af_viewer.py`, `viewer/index.html` and the `field/` modules they use. Read [ARCHITECTURE.md](ARCHITECTURE.md) first.

## Contents

- [Ground rules](#ground-rules)
- [CACHE_V and MODEL_V](#cache_v-and-model_v)
- [Adding a frame column](#adding-a-frame-column)
- [Testing](#testing)
- [Headless Chrome](#headless-chrome)
- [Browsing benchmarks](#browsing-benchmarks)

## Ground rules

- **Never write raws.** No code may write, rename, touch or delete anything under the browsed roots. Test scripts must not either: no `touch` to force a re-analysis, no copies of CR3 files into `/home` (it is nearly full). If a test needs a changed file, use a copy on scratch storage outside the repository and outside `/home`.
- **Never point tests at folders that hold blind-rating keys.** The rater folders under `$MAGPIE_RAWS/archive/park1-work/` (`park_blind`, `park_blind/stage2`, `park_blind2`) have their answer keys in `park/` and `perched/`. Do not use `park1-work` or any of its subfolders as a viewer root, do not open those key files in a test, and never copy keys into the repository. Use `$MAGPIE_RAWS/groundtruth/shoots-RN/park1` (the raws) as the test root.
- **Do not touch the live viewer.** The user's viewer runs on port 8052 and writes `field/_viewer/` in the main checkout. Test on another port, with a scratch ratings file, preferably from a git worktree (which has its own `field/_viewer/`).
- **Never copy into real folders in a test.** Every copy puts its folder into `cull_recent` in `config.json`. Run tests with `--state-dir` and use empty scratch folders on tmpfs as copy folders.
- **Stop test processes by PID.** Record the PID when you start a test server or browser and kill that PID. Do not use `pkill -f` with a pattern, which can match other processes, including the live viewer.
- **Keep runtime and research apart.** The viewer's runtime is `af_viewer.py`, `af_field.py`, `field/` and `viewer/`. Research, testing and reproducer code goes in `analysis-scripts/` (shared research modules in `analysis-scripts/fieldlib/`), setup scripts in `tools/`. Runtime code never imports from `core/`, `analysis-scripts/` or `tools/`; `python3 tools/check_imports.py` checks it (see the README's layout section).
- **The owner's pair ratings are the ground truth.** Since 2026-10-17 fits and evaluations use the owner's pair picks (sets and read rules in `notes/2026-10-17-nn-training-data-handoff.md`): pair agreement per set and ISO band, with bootstrap and leave-out by scene. The 854-frame graded set is retired: do not fit, tune, early-stop or report on it. Its numbers elsewhere in the docs are history ("fitted on the retired 854 set"). The only human ratings are the user's own: the pair picks, the anchor rounds, the near-miss grades and `field/_viewer/ratings_user.csv`. The blind raters in the research documents are Claude agents; call their ratings agent ratings.

## CACHE_V and MODEL_V

| Change | Bump | Why |
|---|---|---|
| New or changed per-frame measurement in `field/frame.py`, `field/sharp.py`, `field/meta.py` or the `focus_abs` feature functions (`tile75`, `hf_snr`, `noise_sigma`, `outline_blur`, `measure`) | `CACHE_V` in `af_field.py` | Cached rows hold the old values or lack the column. The new key forces every frame to be analysed again. |
| Change in how AF boxes are decoded or scaled | `CACHE_V` | `af_boxes` is stored in the row. |
| Change in `field/fastframe.py`, `field/fastmeta.py` (or the crxfast metadata reader), `field/fastsharp.py`, `field/fastbox.py`, `field/boxbackend.py`, `field/cppbox.py` or `field/native/boxkern.c` that changes `cpp` rows | `CACHE_V` in `af_field.py` for a changed value or column; a new library model: `MODEL_V` in `field/cppmodel.py` | `boxbackend.compatible` accepts a `cpp` row only with `lib_model == cppmodel.MODEL_V`; rows of another model are analysed again in the background (pass 1b), only for the folders the user opens. A change that keeps every `cpp` value bit for bit needs no bump: show it with `af_field.py` before and after (see [Box backend checks](#box-backend-checks)). |
| Coefficients, fallback rules or `LEVELS` of the merged model (`field/merged.py`) | `MODEL_V` in `field/merged.py` | The analysis pass stores only the model's inputs (the RAW features, `rawgate.RAW_COLS`); `rawgate.score_frames` computes the merged p (`mg_p`) and `classify_row` its level on every folder build, so a restart is enough and no `CACHE_V` bump is needed. The value is returned in `merged.version`. |
| How the RAW readings are computed (`rawgate.features`, `rawgate.box_features`, `field/rawfeat_cpp.py`, `field/rawcrop.py` windows and the Scoring Tone) or the rules of which frame gets them (`rawgate.gate`, always true since `g8`; the Noise Anchor is retired) | `CACHE_V` in `af_field.py`, and `GATE_V` in `field/rawgate.py` | The RAW readings (RAW Box `rb_*`, RAW Edge Width) are stored in the row, so existing rows must be analysed again. `GATE_V` is stored in each row (`raw_gv`). `g12` (a window in place of the AF box for a multi-point frame's Subject Fusion zone) left every single-box value bit for bit and needed no `CACHE_V` bump. Current: `CACHE_V` `c19`, `GATE_V` `g15`, `MODEL_V` `merged11z`, `track.VERSION` `t21`, `RGD_V` `rgd7` (`field/regdetail.py`), `BL_V` `rb1` (`field/bandladder.py`). The constants are the source of truth; this sentence is refreshed at each checkpoint. |
| `focus_abs` coefficients (`B0`, `B_TILE`, `B_HF`, `B_N`), `LEVELS` thresholds, `OB_SOFT`, `OB_MIN_N`, or the logic of `classify` | `MODEL_V` in `field/focus_abs.py` | `rescore` recomputes `fa_p` and the level from the stored features on every folder build, so no re-analysis is needed. `MODEL_V` is stored with each new rating, so `refit.py` and later analyses can tell which model the user saw. |
| A detector model or mode that the Settings dropdowns can choose (`field/engines.py`) | none | The file name and the mode are part of the subject version: `subject.version()` is `MODEL_V` plus `subject.model_tag()`, used in `frame.source_versions()`, the `TRACKS` keys and `tracked_stamp`. The default model in `exact` mode gives an empty tag; another model gives `+<stem>`, and `fast` mode (or `MAGPIE_NCNN_FP16=1`) adds `+fast`, which also covers fast mode's own INT8 CPU model. A new model that changes numeric output needs no bump, but a new default does need `MODEL_V` in `field/subject.py`. Backend, provider and thread choices are not part of a version. |
| The subject selection (T): the trackers in `field/track.py`, `track.measure`, `subject.segment_box`, `frame.subject_sources`, the Subject-mode features (`field/subject_cpu.py`, `SM_V`) or the Subject Score (`cppmodel.classify_subject`) or Subject Fusion (`track.measure_zone`) | `VERSION` in `field/track.py` for a tracker or measurement change; `MODEL_V` in `field/subject.py` for a change of the mask network or its search; `SM_V` in `field/subject_cpu.py` for the Subject-mode features | No stored row holds a subject value: the default pass rates the AF box only, and `CACHE_V` is not involved. The in-memory track cache `TRACKS` is keyed on `track.VERSION`, `subject.version()` and `cppmodel.MODEL_V`, and the per-frame measurement cache `FRAME_MEAS` on the whole `tracked_stamp`, so a bump makes the next T run again. A selection already applied in `tracked.json` records the versions it was measured with (`stamp`, `tracked_stamp`: these three, `SM_V`, `merged.MODEL_V`, `rawgate.GATE_V`, the box backend and a hash of the Subject Score's coefficients and thresholds); when the stamp differs, the viewer measures it again from its stored boxes (`tracked_remeasure`) the next time the folder is opened. No hand-made bump is needed for the selections. |
| Change in `field/burst.py` (bursts, box behaviour, focus distance, old verdict) | none | `B.analyse` runs on every folder build. Restart the server. |
| Change in `Store.score` (ranking, best frame) | none | Runs on every folder build. |
| Change in `viewer/index.html` only | none | Served with `no-cache`; reload the page. |

Notes:

- A change that renames a stored column (the 2026-10 move of `band` to `level`) without a bump leaves old rows in `cache.json` that lack the new column. Without a `CACHE_V` bump, clear the caches by hand: reset *Focus results* in the *Caches* section of the settings page, or stop the viewer and delete `cache.json` in its state folder (`<state-dir>`, default `field/_viewer/`) and the `field/*/cache.json` files of the field tool. Never delete the ratings file.
- A `CACHE_V` bump also invalidates the field tool's caches (`field/*/cache.json`), because they share the key format. The old rows stay in the files and are ignored. The first load of each folder after the bump takes as long as a first-time analysis.
- Record each bump in the comment next to the constant: `CACHE_V = 'f5'     # f4: ...; f5: + outline blur fa_ob, fa_obn`.
- After a `MODEL_V` bump, also update the level-purity comment next to `LEVELS` and the AUC figures in the docstring of `focus_abs.py` if they changed, and update [FOCUS-MODEL.md](FOCUS-MODEL.md).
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
- The ratings file has a SQLite mirror (`ratings_user.sqlite`, `field/ratings_db.py`, [Ratings database](ARCHITECTURE.md#ratings-database)). The header extension runs on both stores in one `Ratings.add`; a new way to change the file must change both, or the next start moves the database aside (mismatch). After a change to `Ratings` or `ratings_db`, run `python tools/ratings_roundtrip.py --scratch <scratch>/ratings-check --csv <copy of a ratings file>`: round trip on edge cases and on the copy, 50 ratings database mode against CSV mode, start-up cases and a kill loop. The first start with the database backs the file up as `ratings_user.csv.bak-<time>`.
- `ratings_user.csv` holds the user's own ratings. It is local to each user, lives in `field/_viewer/` (ignored by git) and is never committed. Ask the user to back it up before a change to `RATE_COLS`, and test the change on a copy with `--ratings` (below): after the first new rating, check that only the header line changed and the new rows were appended.

## Testing

### Smoke start

Required for any change to `af_viewer.py`, `af_field.py`, `field/` or `viewer/`: `py_compile` and `check_imports.py` miss start-up crashes. Run `tools/smoke_start.py --port <8101-8119> <folder> [<folder> ...]` (options `--timeout`, `--keep-log`) and it must PASS. It starts a viewer from the current tree on a throwaway state folder and ratings file (created and removed), opens each folder, waits for done and prints PASS or FAIL per folder (state, done/total, err, Traceback count in the log); a viewer that exits at start (for example a bad `MAGPIE_LEVEL`) is a FAIL. It stops the viewer by PID and refuses the ports 8052-8054 and 8060-8061. Use `taskset -c 0-3` for agent runs, for example on a test folder under `$MAGPIE_RAWS/testsets/`.

`tools/check_target_rows.py run` treats a Burst Registration state of `idle` with 0/0 bursts (nothing to register, for example an unselected folder) as finished instead of waiting the 900 s limit; it still waits for real work.

### Folder explorer

`tools/check_folder_view.py --work <scratch>` checks RAW discovery and pruning, future-format visibility without decoding, ancestors, symlinks, rescan, preparation queue/cancellation/errors, and signature-keyed persistent preview reuse. It creates and removes only its own scratch files. `tools/check_recent_roots.py --port <agent port> --work <scratch>` covers the existing remove/undo API and source safety.

### Bad files

`tools/check_bad_files.py --url <scratch viewer> --src <two or more good CR3> --work <scratch folder> [--crash] [--hang]` builds folders with a broken link, a pipe, a file without read permission, an empty file, random bytes, a JPEG named `.CR3`, a truncated and a byte-flipped copy, and one folder with all of them, opens each in the running viewer and prints PASS or FAIL per case: the folder must be done, the good frames scored, each bad file one error row that names the truth, the image endpoints a 4xx and never a 5xx, and the viewer must still answer. For `--crash` start the viewer with `MAGPIE_TEST_CRASH_ON=crash_me.CR3`, for `--hang` with `MAGPIE_TEST_HANG_ON=hang_me.CR3 MAGPIE_TASK_TIMEOUT=8` (`docs/getting-started/CONFIGURATION.md`). Run it after any change to the first pass, the worker pool, `field/tjdec.py` or `field/cr3compat.py`.

### A test server

With `--state-dir` set, the viewer never reads the default `field/_viewer/cache.json` as a seed (other `field/*/cache.json` shoot caches still load); `MAGPIE_DEBUG_SEEDS=1` prints the seed files to stderr. Always pass a scratch `--state-dir` and `--ratings`.

Run from a git worktree, so that the test server writes its own `field/_viewer/` and not the live one:

```sh
cp field/_viewer/ratings_user.csv /tmp/scratch/ratings_test.csv       # or start from an empty file
python3 af_viewer.py $MAGPIE_RAWS/groundtruth/shoots-RN/park1 \
    --host 127.0.0.1 --port 8073 --ratings /tmp/scratch/ratings_test.csv -j 4 \
    2> /tmp/scratch/server.log &
echo $!                                                                 # note the PID, kill it by PID later
```

- `--host 127.0.0.1` keeps the test server off the LAN.
- `--port` must not be 8052.
- `--owner agent` (or `agent:<session>`) marks a viewer an agent started; see [Viewer owners](#viewer-owners).
- `--ratings` must point at a scratch copy, never the real file.

**Scratch state instead of a worktree.** `--state-dir DIR` moves every file the viewer writes (cache, config, cull log, `tracked.json`, and the ratings unless `--ratings` is given) into `DIR`. The seed caches `field/*/cache.json` are still read, read-only. With it, a test server can run from the main checkout:

```sh
PY=$MAGPIE_DATA/_venv_gpu/bin/python
$PY af_viewer.py $MAGPIE_DATA/testsel \
    --host 127.0.0.1 --port 8062 --state-dir /tmp/scratch/vstate --det-mode exact 2> /tmp/scratch/server.log &
```

Stop it with `kill PID` (SIGTERM): the server shuts its worker pool down and exits.

### Viewer owners

Every viewer writes `<scratch>/magpie-viewers/<pid>.json` (pid, port, host, owner, state folder, roots, start time) once its port is bound and removes it at a clean exit. The scratch folder is `MAGPIE_SCRATCH`, else the system temp folder. The owner comes from `--owner` or the environment variable `MAGPIE_VIEWER_OWNER`, default `user`. The startup line and `GET /api/engines` (`owner`) show it too.

Agents start test viewers with `--owner agent` (or `agent:<session>`) and stop them with the tool, which only touches registered viewers that still run `af_viewer.py`:

```sh
python tools/viewers.py list [--owner agent]
python tools/viewers.py stop --owner agent        # or --port N, or --pid N; no selector is refused
```

`stop` sends SIGINT, waits up to 15 s, then sends SIGTERM. `list` deletes entries of dead processes. Stopping by PID with `kill` still works.

**Test selection.** `analysis-scripts/viewer/make_testsel.py` builds a folder `<data>/testsel`: symbolic links to 914 frames from park1 and field0925 (every frame the user rated, with 3 frames of context on each side, plus a few whole short bursts per stratum), and a manifest `testsel_map.csv`. Use it instead of full folders for viewer tests.

### Box backend checks

The box features come from the C++ library only (`field/boxbackend.py`); the server logs `box backend: cpp (requested auto): found ...` at start. Useful switches for tests:

- `MAGPIE_SHARPLIB=DIR` or `=FILE` points the program at another build. A path that does not exist, a library that is not ABI 4 and `MAGPIE_SHARPLIB=0` all make `af_viewer.py` and `af_field.py` exit at start (exit code 1) with the reason and the build commands; test that message with `MAGPIE_SHARPLIB=/nonexistent`.
- `MAGPIE_BOX_BACKEND=numpy` (or `python`, or `--box-backend numpy`) prints `warning: the numpy box backend is removed; using cpp` and goes on with `cpp`; a saved `box_backend` in `config.json` does the same once and is then removed from the file.
- `MAGPIE_FASTBOX=0` hides `libboxkern`; the preview passes then run in numpy and the `cpp` rows stay the same.
- `analysis-scripts/viewer/cpp_equiv.py` checks the cpp rows against the library's own measurement on the evaluation manifest; run it after a change to `fastframe`'s decode region, `field/cppbox.py` or `field/cppmodel.py`, and after rebuilding the library.
- To prove that a change leaves the `cpp` values alone (rule 9): run `af_field.py <30 frames> --out A --no-plots` on the old code and `--out B` on the new, then compare `frames.csv` and `bursts.csv`. Only the timing columns `lib_ms` and `raw_ms` may differ.
- A folder whose cached rows come from another library model is analysed again in pass 1b (`box.state` `running` in `/api/folder`, "re-analysing N/M" in the toolbar).
- `--detector off` (or `MAGPIE_DETECTOR=off`, or `MAGPIE_SUBJECT=0`) gives the same levels as `--detector on`, because the default pass never runs the subject network; it only changes what T offers (see [Subject selection checks](#subject-selection-checks)).

Removal of the `python` and `numpy` backends (branch `nopy`): `af_field.py` on 30 park frames with `--box-backend cpp` gives `frames.csv` and `bursts.csv` identical to the code before the removal except the columns `lib_ms` and `raw_ms` (timings); no `CACHE_V` or `MODEL_V` bump.

### Library parity checks

A library change that must keep every value (a refactor, a new ABI, a build option) is proved in two steps, with reference data in `$MAGPIE_DATA/parity/` and builds in `<scratch>` or `$MAGPIE_DATA/build`, never in the repository:

1. Library level, in the sharplib checkout: `python tools/parity.py record --lib <reference build>/libsharp.so --isa all` once, then `python tools/parity.py check --lib <new build>/libsharp.so --isa all`. It prints `OK <case> <isa>` or `DIFF <case> <isa> <field> ...` per case and exits 0 when all match. `python tools/parity.py layout --include <sharplib>/include` compares the struct layouts of the adapter with `sharp.h`.
2. Program level, in this repository: run `af_field.py` on a fixed folder with the old code and libraries into `$MAGPIE_DATA/parity/magpie/<name>-base`, then with the new code into `<name>-new`, and compare the two `frames.csv` with a small script (standard library only) that drops the timing columns `raw_ms` and `lib_ms`, maps renamed columns and compares every cell as text; it must print `identical`. Float drifts of about 1e-8 in `box_lapn` and `ring_lapn` between machines or library builds are not a defect of the bindings: re-run the old code on the same machine to tell them apart.

Check also that the log line `box backend: cpp (requested auto): found .../libsharp.so (ABI 4, ...)` names the build you meant.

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
- `GET /api/libview` on a frame of that burst returns `selected` (`p`, `level`, `rank`, `tracker`, ...) and the subject mode; a frame of another burst still shows the AF box. `GET /api/subject` returns the selected subject's box and mask outline.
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
D=$MAGPIE_RAWS/groundtruth/shoots-RN/park1/100EOSR5
curl -s "$B/api/tree" | head -c 300
curl -s "$B/api/folder?d=$D" | python3 -c 'import json,sys; r=json.load(sys.stdin); print(r["state"], r["done"], r["total"])'
curl -s -o /dev/null -w '%{http_code} %{size_download}\n' "$B/api/thumb?p=$D/R52_6469.CR3"
curl -s -o /dev/null -w '%{http_code}\n' "$B/api/folder?d=/etc"                      # expect 403
curl -s -X POST -d '{"p":"/etc/passwd","rating":"sharp"}' "$B/api/rate"               # expect 400
```

Once `state` is `done`, the frames can be checked directly, for example the level, `fa_p`, `fa_ob`, `fa_obn` and `rank` of R52_6469.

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
# bulk copy (copy, never move; the second run skips every file; a destination whose parent is missing gives 404)
curl -s -H "$J" -d "{\"files\":[\"$D/R52_6476.CR3\",\"$D/R52_6477.CR3\"],\"dest\":\"<scratch>/cull/bulk\"}" "$B/api/cull/batch"   # {id, n}
curl -s "$B/api/cull/batch/status?id=<id>"
# marks (marks.json in the state folder): pick and reject are exclusive; the file survives a restart
curl -s -H "$J" -d "{\"d\":\"$D\",\"name\":\"R52_6476.CR3\",\"pick\":1}" "$B/api/marks"
curl -s "$B/api/marks?d=$D"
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
const r = await cmd('Runtime.evaluate', { expression: 'JSON.stringify({file: S.view[S.sel].file, level: S.view[S.sel].level})', returnByValue: true });
console.log(r.result.value);
fs.writeFileSync(out, Buffer.from((await cmd('Page.captureScreenshot', { format: 'png' })).data, 'base64'));
ws.close();
```

Run it as, for example, `node shot.mjs 'http://127.0.0.1:8073/#d=%2Fpath%2Fto%2Fraws%2Fshoot1&f=R52_6469.CR3' viewer.png`.

Tips:

- The URL fragment `#d=FOLDER&f=FILE` selects a folder and frame directly; `&v=1` also opens the Image view on it.
- `Runtime.evaluate` can read the page state (`S`, `V`, `FS`, `CU`) to check what a key did.
- To catch page errors, enable `Runtime` and listen for `Runtime.exceptionThrown`.
- `onKey` matches `e.key`, so send the key name exactly as the browser reports it (`Enter`, `Escape`, `ArrowRight`, `PageDown`, `b`, `B`).
- Screenshots for the docs go in `docs/viewer/img/`. Keep them small (quantised PNG) and the folder under about 2 MB.
- When done, kill the browser by the PID you noted and delete the profile directory.

## Browsing benchmarks

Two tools measure how fast browsing is. Both start their own scratch viewer (`--host 127.0.0.1`, `--owner agent`, a scratch state folder and ratings file), wait with timeouts, stop the viewer by PID and write a JSON report. Give them a folder of CR3 files (a folder of symbolic links in scratch storage is fine) and a test port; ports 8052-8054 are refused.

**Server side: `tools/bench_browse.py`.**

```sh
python tools/bench_browse.py <scratch>/w2 --scratch <scratch>/bench --port 8104 --stages first,requests,burst
```

- `first`: the first pass on a fresh state folder (cold) and again on the kept cache (warm): time to the first rows, time to done, frames per second. `-j` sets the analysis workers; `--repeats` runs more cold and warm pairs.
- `requests` (alias `frames`): the requests the page makes when it switches to a frame (`/api/prvw`, `/api/thumb`, `/api/full`, `/api/exif`, `/api/subject`, the Inspector endpoints), each timed on the first hit and on a repeat, with the reply size, for `--samples` frames; plus the size of `/api/folder` and `/api/status`.
- `burst`: subject selection on a burst: `/api/trackcands` and `POST /api/track`, the first call and a repeat.
- `--src` runs another source tree (a candidate worktree) with `--py` as its Python, so a baseline and a candidate can be timed in turn.

**Page side: `tools/bench_browse_page.py`.** It drives the page in headless Chrome over the DevTools protocol and times each key press.

```sh
python tools/bench_browse_page.py <scratch>/w2 --scratch <scratch>/page --port 8105 \
    --modes grid,view,viewz --cadences slow,held --n 40 --warm 6
```

- Modes: `grid` (the Library, left preview), `view` (the viewer at fit) and `viewz` (the viewer zoomed to full resolution).
- Cadences: `slow` (one press every `--slow-ms`, default 1500 ms, so prefetches finish) and `held` (one press every `--held-ms`, default 80 ms, like a held arrow key).
- Each mode and cadence runs one cold traversal (fresh browser profile and fresh viewer) and `--warm` warm ones over the same frames.
- Per press it records the time to the new frame's preview on the canvas, to the overlays and readings, and (zoomed) to the full-resolution image; previews that came late or never; the requests and bytes by endpoint; long tasks; and the main-thread cost of the page functions on the switch path (`createImageBitmap`, `drawStrip`, `afPanel`, `render`, `renderInfo`). The report gives p50, p90 and maximum per traversal.

**Worker count: `tools/bench_workers.py`.** It finds the first-pass worker count (`-j`) a machine sustains best, including power and heat throttling. It needs no viewer: it runs `af_field.first_pass` with the viewer's pool, one native thread per worker.

```sh
python tools/bench_workers.py <folder of CR3> --scratch <scratch>/bw [--jobs 2,4,6,8] [--duration 90] [--reps 2] [--cpus 0-7]
```

- Each worker count reads the folder over and over for `--duration` seconds (no cache), so the boost clocks wear off. It reports frames per second in the first 15 s and in the last half (steady state), both over whole loops of the folder, and the drop between them. It also reports the mean clock, the peak package temperature, RAPL power (when readable), AC or battery, and the peak RSS of the pool. A sensor it cannot read shows `n/a`.
- Between runs it waits for the package temperature to come back within 3 C of idle, for at most `--cooldown` s. The order alternates between reps. `--cpus` emulates a smaller machine.
- It recommends the smallest `-j` within `--tol` (5 %) of the best steady throughput and compares it with the viewer default (`usable - 2`). It exits with status 1 when the stored readings of any frame differ between runs (`rb_ms`, `raw_ms` aside).
- Its sensors (clock, temperature, RAPL, AC) and the rate helpers live in `field/workload.py`, shared with the viewer's *Find best worker count* (Settings > Performance), which is the same idea in about a minute on the open folder.

**Worker count at runtime: `tools/check_workers.py`.** Focused checks of `field/workload.py` (unit) and of `GET`/`POST /api/workers` on scratch viewers: `-j` forcing and its 409s, `workers.json` across a restart, a count changed twice during a bif pass giving the rows of a fixed `-j 4` run, Measure pausing the pass, Stop within 2.5 s, no cache or row written by Measure, *Use N*. `MAGPIE_MEASURE_S` shortens Measure.

```sh
python tools/check_workers.py --scratch <scratch>/cw [--port 8106] [--root <folder>] [--measure-s 15] [--unit-only]
```

Reading the numbers:

- The machine is often shared. Wall-clock numbers can move by 40 % or more between two runs of the same code. Run baseline and candidate interleaved (A, B, A, B), several times, and compare medians; report the spread of a baseline-against-itself run (the A/A noise) next to any gain.
- For the analysis pass, `perf stat -e instructions:u,cycles:u` on one process pinned to one core (`taskset -c N`) is much steadier than wall time: `instructions:u` does not depend on load at all, so a code change that removes work shows there even when the cycles are noisy.
- A change that should not alter any value is checked by comparing the analysis rows (`cache.json`), `/api/folder`, `/api/track` and the image bytes with a frozen copy from the baseline. Ask for `/api/track` only after the folder has settled (`/api/status` done and no background pass running); a track requested earlier measures rows that are still changing and can differ from run to run.
