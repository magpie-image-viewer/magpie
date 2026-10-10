# Checkpoint: post-gemini-rework (2026-10-10)

Validator: jay. Asked by magpie for the user: "Merge everything once done and do a Jay pass to check that everything is still coherent."

## Scope and base

- Repository `magpie`, branch `feat-faststone-production`, HEAD `c0670d2` (main checkout, read only). Range `792a6fa..c0670d2`, 59 commits: the old compact UI with docked panels (`e08a9e7`, `dd6cd81`), the ratings rewrite removed (`f65983f`), the rating pass ungated again (`f576df5`), the runtime reverts (`612ede3`), Nearest Subject (`e8dab34`), marks and Copy picks (`24fa16b`, `9eeb43d`), tracker fixes (`e96afb1`), the ratings SQLite mirror (`581efc3`), the Edge Gated Cross black-level fix (`6e5cc52`), RAW Edge Width and `merged9` (`5fa79ec`, `48244b3`), the sharplib call for RAW Edge Width (`4f246ce`), the track size gate (`c33c134`), Compare and the dock (`8372427`), the Library View atlas (`6f6493d`). The rest are research commits under `analysis-scripts/` and `notes/`.
- Sibling repositories, interface level only: sharplib `main` (`48c5777` / `e6b05c3`: pdiff, scratch trim, rawcross ISA per call, gated-cross fallback on weighted coverage; `8c77ca9` / `5317a76`: `sharp_raw_mosaic_edge_width`), crxfast `main` (`90d4e08` / `0b359aa`: Golomb-Rice table removed, bit-exact output).
- Previous notes checked: `notes/2026-10-10-checkpoint-gemini-logic-review.md` (jay, at `792a6fa`) and `notes/2026-10-09-checkpoint-faststone-production-coherence.md` (written in a Gemini session and signed jay; its UI was replaced as a whole by `e08a9e7`).

## Summary

- 3 BREAK, 8 MISMATCH, 1 DRIFT, 16 DEBT.
- Every BREAK of the previous checkpoint (B-1 to B-14) is fixed or removed with its code. All of M-1 to M-9 are fixed. Of the DRIFT items, R-1 and R-8 are still open, but only behind the off switch. D-1, D-2, D-5, D-6, D-7 (in part), D-11 and D-17 are still open (see the status table).
- New BREAKs, all three confirmed at runtime by woodpecker:
  - **B-1**: in the Library View, a subject selected as a box only (Template, Landmark or Pan Diff tracker, or a detector frame without a mask) shows a blank pane. The server answers 404 to the atlas it named itself.
  - **B-2**: Esc with the ⋯ menu or the filter panel open in the image view closes the menu and also leaves the viewer.
  - **B-3**: `v` while Split Compare is on turns the Library View on next to Compare. `q` refuses the reverse order.
- Hard rules: `.venv/bin/python tools/check_imports.py` prints `OK: nothing from core/, analysis-scripts/, parked/ or tools/` (53 static, 51 dynamic modules). `python -m py_compile af_viewer.py af_field.py field/*.py` passes. No scipy or scikit-learn. New absolute paths are in two research scripts (D-1 below).
- Keys: `onKey` against KEYS.md, the help table and the hover tips agree, apart from the small items in M-5 and M-6. Woodpecker's checks 1 to 9 pass, except B-2 and B-3.

## Chain map

```mermaid
flowchart TD
  subgraph Page[viewer/index.html]
    K["onKey 11256: CU.open guard, common + browse/view maps"] --> MK["markFrame / heroSet -> marksPost"]
    K --> CP["cullPicks -> cullOpen -> cullBatchStart"]
    K --> CMP["cmpToggle / cmpLinkSet / cmpResetCycle / cmpPartner"]
    K --> LVT["lvToggle / lvMatch"]
    LVT --> LVU["lvUpdate: GET /api/libview mode, src, dec"]
    LVU --> LVA["lvFetchLayers: atlas url, else per-layer urls"]
    MK --> AA["advanceAfter: Auto-advance (store autoadv)"]
  end
  subgraph Server[af_viewer.py]
    PM["GET/POST /api/marks 4820-4883"] --> MJ[("marks.json in the state dir, tmp + os.replace")]
    CB["POST /api/cull/batch 5579"] --> CULL["Cull.dest_dir / copy_into: open xb, 409 on a different file, culls.csv"]
    LV["get_libview 5031"] --> LC[("LIBVIEW key lk(m)")]
    LV --> AT["send_atlas 5005"] --> AC[("ATLAS key lk(m) + dn")]
    RT["POST /api/rate"] --> RA["Ratings.add 693: CSV append + ratings_db stage/commit"]
  end
  subgraph Pass[analysis pass]
    G["rawgate.add_to_row 779"] --> F["rawgate.features 700"]
    F -->|GATED_CROSS off, default| LF["rawfeat_cpp.lum_features: ungated sums"]
    F -->|MAGPIE_RAW_GATED_CROSS=1| GX["raw_gated_cross, GATE_V g7+gx2"]
    F --> EW["rawedge.read: sharplib export, else numpy"]
    LF --> ST["rawgate.stored"] --> MG["merged.explain merged9: fa_p, fa_tile75, lum_r2post, lum_z2_log10, x_E"]
    EW --> MG
  end
  MK --> PM
  CP --> CB
  LVU --> LV
  LVA --> AT
```

Tracker reachability at HEAD:

- The page's `TK_ORDER` is combined, classic, landmark, pdiff. Landmark and pdiff are in it only while the experimental switch `S.mvx` is on (`viewer/index.html:8609-8612`).
- The server's `TRACKERS` are combined, classic, crawl, landmark, pdiff (`field/track.py:84`). Its tracker options are combined, classic, landmark, pdiff (`field/engines.py:333`).
- `enginesLoad()` runs at page setup (`viewer/index.html:11249`), so the K list no longer depends on whether Settings was opened. Woodpecker check 8: K cycles Automatic, Detector Tracker, Template Tracker.

## Findings

### BREAK

**B-1. Library View is blank for a box-only subject (verified at runtime; pre-existing for the per-layer URLs, carried into the atlas).**

- In Subject mode the page asks `GET /api/libview?...&mode=subject&src=yolo` (`viewer/index.html:9291`, `9302`).
- The server finds the selection (`af_viewer.py:5060-5062`), builds the key with it (`5066`), and with no mask it switches `asked` to `box` (`5093-5094`). The reply's URLs then carry no `&mode=` for mode `box` (`5188`, atlas `5208`).
- The follow-up `GET /api/libview/atlas?p=..&k=KEY` arrives as `asked = 'box'`, for which the selection is skipped (`5060-5062`). The server builds a key without `|sel|`, so `q.get('k') != key` gives 404 "the file or the selected subject changed; reload the view" (`5067-5068`). `/api/libview/img` has the same check (`5072-5073`).
- Woodpecker check 10 (Template Tracker, burst 2): on R52_6500 and R52_6497 the reply had mode `box`, the atlas GET returned 404 and the pane stayed black under the header "SELECTED SUBJECT (BOX, NO MASK)". The metrics panel was filled. R52_6489, which has a mask, worked (`&mode=subject&src=yolo`, 200).
- The logic dates from `29692a9` (2026-10-05). It now hits every box-only subject frame: the Template, Landmark and Pan Diff trackers, and detector-tracked frames without a mask (track `t14`: such a frame keeps the box measurement).
- Fix: put the selection into the layer and atlas URLs (for example `&sel=1`, or `&mode=selbox`) and resolve `sel` from it on the image and atlas paths. Or resolve `sel` for every non-centre mode.

**B-2. Esc with a menu open leaves the image view (verified at runtime).**

- The ⋯ menu and the filter panel each have their own `document` keydown listener that closes them on Esc (`viewer/index.html:7198`, `11229`).
- `onKey` runs too (`11247`), and in the image view Esc goes to `closeViewer()` (`11296`).
- Woodpecker check 11: with `#tmore` open, and with `#fpanel` open, one Esc closes the menu or panel and also returns to browse. This is the same class as BRK-1 of the 2026-10-09 note: a modal does not own Esc.
- Fix: in `onKey`, before the mode maps, close an open `#tmore` or `#fpanel` and return, as is already done for `#help`, `#settings` and `RX.edit` (`11264-11266`). Drop the two separate listeners.

**B-3. Library View and Split Compare can be on together (verified at runtime).**

- `cmpToggle` refuses while the Library View is on (`viewer/index.html:11551`).
- `lvToggle` does not check `CMP.on` (`9395-9402`).
- Woodpecker check 9: `v` with Compare on leaves both on, with a squeezed layout and an odd toast (`shots/05_v_with_cmp.png`).
- Fix: in `lvToggle`, leave Compare first (`cmpToggle(false)`), or refuse with the mirror toast "Close Split Compare (Q) to open the library view".

### MISMATCH

**M-1. FOCUS-MODEL.md gives the wrong noise clip and row count (pre-existing since `e936ba6`, merged7).**

- `docs/viewer/FOCUS-MODEL.md:482` says `lo` = −0.395, `hi` = 1.319 and "804 human-labelled frames".
- `field/merged.py:94-95` has `lo=-0.4918…`, `hi=1.2740…`, and the merged7, merged8 and merged9 fits use 785 rows (`field/merged.py:85-89`, `FOCUS-MODEL.md:486`).
- Fix: update the paragraph to the `MAIN` values and the 785 rows.

**M-2. The in-page help footer gives the library thresholds as the level cut-offs (pre-existing).**

- `viewer/index.html:5122-5123`: "sharp (p ≥ 0.8, ~89 % …), likely (≥ 0.5), unsure (≥ 0.2)".
- Levels of cpp rows come from the Fusion Score with `LEVELS = (0.78, 0.31, 0.14)` (`field/merged.py:75`). The page itself keeps both sets (`viewer/index.html:9629`, `LV_P_MERGED` against `LV_P_LIB`).
- Fix: state the merged cut-offs, and say that "you rated sharp" refers to the user's four grades.

**M-3. The Nearest Subject row names the wrong track version.**

- `docs/viewer/ALGORITHMS.md:57` says "`field/track.py` `VERSION` `t15`".
- Nearest Subject came with `t14` (`field/track.py:80` comment). `t15` is the Landmark and Pan Diff fix.
- Fix: `t14`.

**M-4. Copy picks reports a name conflict as "already there" (verified at runtime).**

- `Cull.batch_run` counts a 409 (a different file of that name, never overwritten: `af_viewer.py:1486-1495`, `1504`) as `skipped` (`1562`).
- The page's summary line says `skipped Y (already there)` (`viewer/index.html:8367`). KEYS.md:59 and USER-GUIDE.md:850 say the same.
- Woodpecker check 4: a different file of the same name in the destination was not overwritten (correct), but it was reported as already there. The conflict appears only in the hover tip.
- Also: an Esc that reaches a batch just as it finishes ends with "Copy cancelled. Copied 3, …" (`8367`, `CB.cancelling`), although nothing was cancelled.
- Fix: count 409 separately (`conflict`) and say "Z not copied (a different file of that name is there)". Only say "cancelled" when `st.done < st.n`.

**M-5. Small key-map differences (verified by reading `onKey`).**

- `M` (Shift+M) is bound to `mvToggle` (`viewer/index.html:11277`), the same as `n`. It is in neither KEYS.md nor the help table. Fix: remove the binding, or document it.
- `u` and Shift+U are bound in the image view only (`11298`). KEYS.md:38-39 lists them under *Both modes*. Fix: move the rows to *Viewer mode*.
- KEYS.md:91 and the comment at `11538` say "Z and X act on the active half"; the keys are `z` and `x` (Shift+Z is the reset). Fix: write `z` and `x`.

**M-6. One switch has two names, and so does one setting.**

- The experimental switch is labelled *Pan Diff overlay* in Settings (`viewer/index.html:10899`) and in KEYS.md:36. KEYS.md:37, 40, 52 and 54 call it "the experimental Motion overlay", the page comment at `8610` says "Motion overlay switch", and ALGORITHMS.md:101 and 342-344 say "Motion overlay · Pan Diff".
- The rating setting is labelled *My ratings* in Settings (`10867`). KEYS.md:14 and USER-GUIDE.md:254, 570 and 598 call it *Rating tools*.
- The Follow *Auto* tip in Settings contains "(M)" (`10855`), so `hkTip` refuses to add its own key (L) and logs `console.warn` about 59 times per session (`10246`; woodpecker W1).
- Fix: one name each, matching the Settings label. Reword the Auto tip so that it does not start with another key in parentheses.

**M-7. ARCHITECTURE.md is missing the new files and some endpoints.**

- The folder-open list (`docs/viewer/ARCHITECTURE.md:61`) omits `/api/marks`, which the page requests in the same `Promise.all` (`viewer/index.html:5692-5696`).
- The *Files the viewer writes* table (`ARCHITECTURE.md:289-297`) omits `marks.json` (`af_viewer.py:421`), `motion_anchors.json` and `defocus_view/`.
- The endpoint table has no row for `GET /api/focusmap`, `/api/blur`, `/api/exif`, `/api/motion`, `POST /api/motion/anchor`, `GET /api/engines`, `POST /api/engine`, `GET /api/caches`, `POST /api/caches/reset`, `/api/subjfallback` or `POST /api/autoseed`. All of them are routed (`af_viewer.py:3817-4014`) and called by the page. Most are older than this range.
- Fix: add the rows.

**M-8. `GATE_V` `+gx2` does not invalidate stored rows.**

- `field/rawgate.py:51-52` says a `GATE_V` change "bumps it and af_field.CACHE_V".
- The `+gx2` suffix (`58-60`) changes `GATE_V` but not `CACHE_V`, and the stored `raw_gv` is never read (only written at `rawgate.py:789`). Turning `MAGPIE_RAW_GATED_CROSS=1` on over an existing state folder mixes gated and ungated sums under `c8`.
- ALGORITHMS.md:302 tells the user to use a scratch state folder, so the docs cover it.
- `MAGPIE_RAW_GATED_CROSS` is missing from `docs/getting-started/CONFIGURATION.md`, which CLAUDE.md calls the full list. It is the only `MAGPIE_*` variable read by the runtime that is missing there (checked by grep).
- Fix: put `GATE_V` into the cache signature, or reject rows whose `raw_gv` differs. Add the variable to CONFIGURATION.md.

### DRIFT

**R-1. Two "(proposed)" algorithms decide default levels.**

- RAW Edge Width (`docs/viewer/ALGORITHMS.md:41`, `158`, `305`; `field/merged.py:13`) is the fifth input of the default Fusion Score (`merged9`, `field/merged.py:74-81`, `126-135`). The merge `48244b3` reports 9 level flips on 200 cam0929 frames.
- Nearest Subject (`ALGORITHMS.md:57`, `189`, `316`) runs on every tracked frame (`af_viewer.py:3537-3538`).
- CLAUDE.md rule 11: "marked *(proposed)* until approved".
- The adoption checklist passed (`notes/2026-10-10-raw-edge-width-spike.md:164-176`, "magpie decides"). I found no note that records the user's approval.
- The same pattern is older (Noise Anchor, Anchor Zone are marked proposed and run by default).
- Fix: record the user's approval in `notes/` and drop "(proposed)" from both rows, or say in the rule that "(proposed)" may run by default.

### DEBT

- **D-1. Absolute local paths (rule 3).**
  - New in this range: `analysis-scripts/track/det_speed_eval.py:31`, `82-83` and `analysis-scripts/track/size_eval.py:21-24`, `32-33` (`/home/...`).
  - Still open: `tools/visualize_raw_algos.py:699`, and the notes listed in the previous D-5.
  - Fix: use `field/paths.py` or the environment variables.
- **D-2.** `RawGatedCross` has no `check_struct` (`field/rawfeat_cpp.py:61`, `115` checks only `RawFeat`). Previous D-2, open.
- **D-3. Optional struct checks inside the required library load** (`field/cppbox.py:316-342`). Previous D-11, open.
  - `sharp_eye_detect` and `sharp_head_step` are now called only by the parked `field/target.py` (`131`, `157`), so a size mismatch of an unused struct still takes the box backend down.
  - Fix: move the checks into lazy probes, or drop the eye and head bindings.
- **D-4.** `field/target.py` is parked in `field/` (its docstring says "PARKED, NOT WIRED"), while `tools/check_imports.py` knows a `parked/` folder. Fix: move it to `parked/`.
- **D-5. Dead gated rows and a wrong label.**
  - `raw_gated`, `raw_gamma` and `raw_mask_px` are not in `FRAME_COLS` (`af_viewer.py:246-263`), so the AF panel's "RAW Detail · Edge Gated" rows are dead even with the switch on (`viewer/index.html:7256-7260`). Previous D-1, open.
  - γ is still called "coverage" (`7257`, `9808`, `9910`, `10026`, `10034`), and the tip at `9920` says "retained edge pixels over AF box window", but γ is the Hann-weighted share. Previous R-8, open.
- **D-6.** The RAW Mask layer is offered on every CR3 (`field/libview.py:51-57`), although Edge Gated Cross is off by default. Previous D-6, open.
- **D-7.** `PRUNE_HF` and the `plane_mask` parameter stay (`field/rawcrop.py:67`, `314-320`, `388`, `451-468`) with no caller that passes anything but 15. Previous D-7: the TypeError is fixed (B-14), the leftovers remain.
- **D-8.** sharplib `48c5777` changed the gated-cross fallback (Hann-weighted γ, floor 0.02) without a new `+gx` suffix (`field/rawgate.py:58-60`). Rows made with the switch on before and after it differ under `g7+gx2`. The switch is off by default.
- **D-9.** The `FRAME_MEAS` key and the `TRACKS` check use `track.ROW_KEYS` (`af_viewer.py:3576-3581`, `field/track.py:1918-1935`). These leave out `raw_a_used` and `raw_step`, which `measure` reads (`field/track.py:1976`). A folder whose Frame Noise chain changes (new frames) keeps old subject measurements. Pre-existing; the effect is inferred.
- **D-10. Marks are keyed by folder and file name only** (`af_viewer.py:4864-4878`). Tracked selections carry `frame_id` because the file counter wraps (`af_viewer.py:2822-2825`). A re-imported card or a wrapped counter in the same folder inherits old marks. Fix: store `frame_id` with the mark and drop a mismatch.
- **D-11.** `Ratings.history` (`af_viewer.py:643-647`) has no caller ("for a later undo").
- **D-12.** The ALGORITHMS.md diagram at `:225` uses node `PD`, which is defined only in a later block (`:267`), so mermaid draws an orphan node.
- **D-13.** The Linked button keeps U+26D3 (chains) (`viewer/index.html:11645`), which many platforms draw as a colour emoji, after "emojis removed". `★` and `✕` are plain symbols.
- **D-14.** USER-GUIDE's settings table has no row for *Auto-advance* or *Dock*. Auto-advance is described only in the marks paragraph (`USER-GUIDE.md:836`). The `#toast` element keeps its old text after it fades (woodpecker I1).
- **D-15. Provenance.** Notes written in Gemini sessions still say "Author: jay" (`notes/2026-10-08-unified-tracker-architecture.md:4`, `notes/jay/2026-10-08-transactional-culling-architecture.md:4`), and `notes/2026-10-09-checkpoint-faststone-production-coherence.md` is signed jay. Previous D-17, open.
- **D-16.** The comment at `af_viewer.py:3008` lists what a cache reset never touches but omits `marks.json`. The reset does leave marks alone (`caches_reset`, `3165-3215`).

## Version constants (value chain)

- `CACHE_V` `c8` (`af_field.py:62`). `c7` covers the rows written between `768284c` and the ungated revert (previous B-2). `c8` covers the RAW Edge Width columns. The `rawfeat_cpp` slope-overwrite fix `ca1e678` lands before `c8`, so it is covered.
- `GATE_V` `g7` (+`gx2` with the switch) (`field/rawgate.py:58-60`). It is part of `tracked_stamp` (`af_viewer.py:2815`) but not of the frame cache key (M-8).
- `merged.MODEL_V` `merged9` (`field/merged.py:74`): new weights and the `x_E` term, `LEVELS` unchanged. The code matches FOCUS-MODEL.md:488-494 to three decimals, apart from M-1.
- track `VERSION` `t16` (`field/track.py:80`): `t14` Nearest Subject, `t15` tracker fixes, `t16` size gate. Each bump matches a commit (`e8dab34`, `e96afb1`, `c33c134`).
- `SM_V` `m6`, `subject.MODEL_V`, `cppmodel.MODEL_V` `lib3g16f`, `focus_abs.MODEL_V` `fa4e`, `CAL_V` `na2`, `lensfloor.CAL_V` `lf2`, `IMAGE_V` `img3`: unchanged. No value change to them in the range. `segment_box` (Nearest Subject) is called only from the tracked path (`af_viewer.py:3538`), so `t14` covers it and `SM_V` does not need a bump. The `cppmodel.py` change is a comment only.
- `4f246ce` (sharplib RAW Edge Width): the C++ and numpy readings agree to about 1e-13, not bit for bit. No bump, which is acceptable. A row read with numpy and one read with C++ can differ in the last digits.
- No bump without a change found, and no value change without a bump found.

## Caches

- `LIBVIEW` (`af_viewer.py:2679`, 6 entries) and `ATLAS` (`2680-2682`, 12 entries / 48 MB) share the key `lk(m)` (`5129-5136`). The key holds `sig` (which carries `CACHE_V`, the size and the mtime, `af_viewer.py:469`), the selected box for mode box, the mode, the source, a hash of the mask, `|raw`, `|norej`, and `|dn` for the atlas. That is complete for what the layers depend on. Only B-1 is wrong, and B-1 is a request-side selection mismatch, not a missing key part.
- `RAWFEAT` (`2709`) is keyed by `sig`. It is used only for rows the pass did not gate (`5233-5238`).
- `FRAME_MEAS` (`2699`): see D-9. The mask source is no longer an issue (previous B-5): `track_subject` always uses `segment_box` (`af_viewer.py:3537-3540`).
- `caches_reset('views')` clears `ATLAS` with `LIBVIEW` (`3178-3179`).

## Data safety

- Ratings: one writer, `Ratings.add`. It appends to the CSV; the only rewrite is the documented header extension, through a temporary file and `os.replace` (`af_viewer.py:632-641`, `DEVELOPMENT.md:60`). It stages the same bytes in SQLite, appends, `fsync`s, then commits (`693-768`). On a mismatch it drops the mirror for the run (`649-654`, `732-734`).
  - `field/ratings_db.py` never writes the CSV. Its only file operations are the `.bak` copy (`356-365`), moving the database aside (`333-340`) and the database's own temporary file (`371-390`).
  - `POST /api/ratings*` is gone. `GET /api/ratings` reads `RATES.folder` (`af_viewer.py:3919-3923`).
- Marks: `marks.json` lives in the state folder and is written through a temporary file and `os.replace` under `MARKS_LOCK` (`2976-2982`, `4862-4882`). `d` passes `STORE.allowed`, and `name` must be a plain file name. Woodpecker check 2: the marks and the hero survive a reload.
- Copy picks: `dest_dir` creates only the last component inside an existing parent and refuses camera mounts and browsed roots (`af_viewer.py:1374-1380`, `1409-1455`). `copy_into` never overwrites (`open(target, 'xb')`, a 409 on a different file, `1486-1511`). A new folder needs a local browser (`5602-5606`). Only frames of loaded folders are copied (`5607-5620`). Woodpecker check 4: the symlink folder is unchanged (`folder_before.txt` and `folder_after.txt` match), and a different file of the same name in the destination was not overwritten (see M-4 for the wording).
- Nothing writes under the browsed roots. Every state file is in the state folder, and `culls.csv` is appended (`1589-1596`).

## sharplib and crxfast

- `cppbox.VERSION = 4` (`field/cppbox.py:20`) and sharplib `SHARP_ABI_VERSION 4` (`sharplib/include/sharp/core.h:24`). `CRX_ABI = 2` (`field/rawcrop.py:66`) and `CRXFAST_ABI_VERSION 2` (`crxfast/include/crxfast/crxfast.h:32`).
- `sharp_raw_mosaic_edge_width` is probed with `hasattr` and its struct is checked (`field/rawedge.py:407-417`). Without it, or on an error code, the reading falls back to numpy (`465-468`). This is the CLAUDE.md pattern.
- crxfast `0b359aa` removes an internal table only (no export change). sharplib `48c5777` keeps ABI 4 and changes no struct.

## Status of the previous checkpoint (2026-10-10 gemini-logic-review)

- B-1 fixed: the rating pass is ungated unless `MAGPIE_RAW_GATED_CROSS=1` (`field/rawgate.py:714-749`).
- B-2 fixed: `c7`, then `c8`.
- B-3 fixed: `stored` reads the gated columns with `_f` (`field/rawgate.py:896-906`).
- B-4 fixed: `t14`.
- B-5 fixed: the `seg` hand-over is removed (`af_viewer.py:3525-3540`).
- B-6, B-7, B-8 fixed: the Target route is removed (no `/api/target` anywhere in the page or the server); `field/target.py` is parked (D-4).
- B-9 fixed (`field/track.py:1753`).
- B-10 fixed (`1588`, `1737-1739`).
- B-11 fixed by reading: the pass runs forward and backward from the seed (`1869-1890`). Not re-run.
- B-12, B-13 fixed: `state_db` and `cull_worker` are removed with their endpoints.
- B-14 fixed: `_RawpyFrame.window` takes `plane_mask` (`field/rawcrop.py:388-390`).
- M-1 fixed (ungated in both paths). M-2 fixed (with B-5). M-3 fixed (`eye` is gone from `TRACKERS` and the options). M-4 fixed (`field/track.py:153`). M-5 fixed: motion blobs only with `motion=1` at the T press, never for Auto Seed (`af_viewer.py:3244`, `3284`, `4575`; page `8704`). M-6 fixed (see the tracker paragraph). M-7 fixed (detector candidates through `/api/trackcands`). M-8 fixed (`focus_engine` removed). M-9 fixed.
- R-1: open but behind the off switch. R-2 fixed (its own *(proposed)* row and switch, ALGORITHMS.md:37, 302). R-3 fixed (only a historical mention, FOCUS-MODEL.md:671). R-4 fixed in the runtime (the eye tracker and the default class 14 are gone; bird wording is left only in parked `field/target.py` and the `cppbox` eye binding). R-5 fixed. R-6 fixed. R-7: folded into D-15. R-8: open (D-5).
- D-1 open (D-5). D-2 open (D-2). D-3 and D-4: not re-checked (switch-on only). D-5 open (D-1). D-6 open (D-6). D-7 partly (D-7). D-8 fixed. D-9 fixed (`step_count` is gone). D-10 fixed in `track.py`; the bindings remain (D-3). D-11 open (D-3). D-12 and D-13 fixed (endpoints removed). D-14, D-15, D-16 fixed (reverted). D-17 open (D-15).
- The 2026-10-09 note (BRK-1 to BRK-5, MIS-1 to MIS-4, DRI-1 and DRI-2, DEB-1 and DEB-2) is superseded: the UI it described was replaced by `e08a9e7`. There is no capture-phase handler left (`handleGlobalKeydown`, `leftToolsStateIdx` and `rightInfoStateIdx` are absent), and `s`, `r`, `x`, `X`, `v` and Shift+V do what KEYS.md says (woodpecker check 9). Its modal-Esc class comes back as B-2.

## Verified chains

| Chain | Result | Evidence |
|---|---|---|
| Keys: `onKey` against KEYS.md and the help table | OK except M-5 | `viewer/index.html:11256-11305`, help `4796-5117`, woodpecker 1, 8, 9 |
| Hover tips (HK) | OK except M-6 (Follow Auto) | `10230-10260`, woodpecker W1 |
| CU.open guard; Esc for help, settings, copy dialog, EXIF editor | OK | `11257`, `11262-11266`, woodpecker 7 |
| Esc with ⋯ menu or filter panel | BREAK B-2 | woodpecker 11 |
| Marks P / Shift+X / Shift+H, then server, then reload | OK | `11387-11419`, `af_viewer.py:4820-4883`, woodpecker 2 |
| Auto-advance (pick, reject, grade; off in Settings) | OK | `6035`, `11423-11426`, `10869`, woodpecker 3 |
| Copy picks, then batch, then the no-overwrite rules | OK, wording M-4 | `8325-8378`, `af_viewer.py:1479-1581`, woodpecker 4 |
| Split Compare: `q`, `[` `]`, Shift+Q, Shift+Z, Esc order | OK | `11541-11651`, woodpecker 5 |
| Library View atlas: one GET, layer toggles, caching | OK | `9346-9388`, `af_viewer.py:5005-5029`, woodpecker 6 |
| Library View with a box-only subject | BREAK B-1 | woodpecker 10 |
| Library View with Compare | BREAK B-3 | woodpecker 9 |
| Stacks / Sections (`j`), default Stacks | OK | `11466-11531`, woodpecker 1 |
| Tracker cycle and the experimental gate | OK | `8609-8649`, `field/track.py:141-155`, woodpecker 8 |
| Rating pass: ungated sums, RAW Edge Width, merged9 | OK | `field/rawgate.py:700-830`, `field/merged.py:74-135` |
| Subject Fusion `x_E` | OK (the zone's own reading, FOCUS-MODEL caveat 5) | `field/track.py:1972-1998` |
| Ratings single writer and SQLite mirror | OK | `af_viewer.py:615-768`, `field/ratings_db.py` |
| check_imports, py_compile, no scipy | OK | command output in this run |
| sharplib / crxfast ABI and probes | OK | see above |

## Woodpecker runs

Scratch viewer on 127.0.0.1:8111 at `c0670d2`: 60 symlinks to park1/100EOSR5 R52_6464 to R52_6523, scratch `--state-dir` and `--ratings`, headless Chrome 1920 x 1080. No page exceptions and no console errors (one `console.warn` spam, M-6). Evidence is in `magpie-data/_scratch/post-gemini/wp/` (`shots/`, `drv/`, `viewer.log`, `folder_before.txt` and `folder_after.txt`).

- Check 1, Stacks: pass.
- Check 2, marks and their persistence: pass.
- Check 3, rating keys and Auto-advance: pass.
- Check 4, Copy picks: pass, with the warnings in M-4. Cancelling in the middle of a batch was not exercised, because the batch finished first.
- Check 5, Split Compare: pass.
- Check 6, Library View atlas: pass.
- Check 7, Esc in the modals: pass.
- Check 8, keys with Experimental off, K and Shift+D: pass.
- Check 9, s, r, x, X, v and Shift+V: pass. `v` with Compare on fails (B-3).
- Check 10, box-only selection in the Library View: atlas 404 and a blank pane (B-1). The repeat on a Detector Tracker frame without a mask was not run.
- Check 11, Esc with the ⋯ menu or the filter panel: the viewer closes too (B-2).
- The viewer and Chrome were stopped by PID.

## Not checked

- B-11 at runtime; Pan Diff and Landmark tracking quality.
- B-1 on a Detector Tracker frame without a mask (inferred, same code path).
- Cancelling Copy picks in the middle of a batch (the files were too small).
- sharplib `48c5777` "rawcross resolves the kernel per call": whether the AVX2 and scalar rawcross kernels are bit-identical when `sharp_set_isa` is used (rule 9).
- Windows paths for Copy picks (`dir + '/' + file` from the page, normalised by `os.path.abspath` on the server; inferred safe).
- D-9's effect size; the timing claims of the atlas and of `merged9` (about 20 % pass cost).
- The research commits under `analysis-scripts/` (rater kit, spikes), apart from the absolute-path grep.
