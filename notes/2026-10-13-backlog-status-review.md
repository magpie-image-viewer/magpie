# BACKLOG "unclear" items: status review

> **Historical review (2026-11-03).** The findings below describe the tree at the date of this review, not today's
> runtime or priorities. See the [later backlog review](BACKLOG.md#review-2026-11-03) and [current status](../docs/STATUS.md).

Date 2026-10-13. Repo: magpie, branch main, HEAD 1b66738. Read only: code, git log, notes. One script run (test_final_sharp.py, item 5g). Paths are relative to ../magpie unless absolute.

## 1. FastStone preview UI (Frontend backlog "UI" item 7)

Verdict: done / superseded. The user is right that most of it was reverted.

What happened:
- The prototype page `viewer/preview_faststone_ui.html` was built on 2026-10-09 (commit 43dfe7f, later 12 more commits up to e9cfcbf). Gemini sessions ported its architecture into `viewer/index.html` (e9cfcbf "port FastStone UI architecture and interaction engine into production index.html").
- Commit e08a9e7 (2026-10-10, "Viewer page: old compact look, docked panels, Stacks, Compare, marks") rewrote index.html back to the old compact look (818 insertions, 2116 deletions). Its message lists what was removed: pin strips, PiP navigator (restored later by e556cb8, Shift+I), overlay-cycle button, brand badge, duplicate tier buttons, colour emoji (now monochrome sprite icons).
- What landed and stayed in index.html (e08a9e7 message, then 8372427, 6f6493d): Stacks / Sections (J) cards with hero frame and deck; marks (P, Shift+X) and hero (Shift+H) saved per folder on the server (`/api/marks`, marks.json); Split Compare (Q) with partner bitmap and divider; dock with Shift+D modes; hover tips that name hotkeys; Library View cards and atlas; Copy picks batch (`/api/cull/batch`).
- The FastStone-style C C culling existed before all of this (4a33154, 03b8284) and is still in index.html (`viewer/index.html:8467`).
- The checkpoint notes `notes/2026-10-09-checkpoint-faststone-*.md` described a page that no longer exists; `notes/2026-10-10-checkpoint-post-gemini-rework.md` re-checked the new page and found no capture-phase hijack handler.

Is the preview file still there and referenced:
- Still present: `viewer/preview_faststone_ui.html`, 5959 lines, tracked (last touched e9cfcbf).
- Not served: `af_viewer.py` serves only index.html (4212), weights.html (4218), pairs.html (4222) and icons (4229). No route, no code, no doc mentions it. Only the two checkpoint notes (and BACKLOG.md) name it.

Recommendation: delete the file in a normal commit (history keeps it). It is a dead prototype of a UI that was rolled back. Keep the two checkpoint notes as history. Close BACKLOG UI item 7.

## 2. Follow vs Rating move, bugs B1 and B2

Verdict: B1 and B2 done; the UI move (recommendation c) did not land, but a different fix did.

- B1 (a track of another burst held the view): fixed in 4720708 (2026-10-05, "Follow fixes: track per burst, automatic track hidden in AF box mode, docs"). Code: `tkHere = fr => TK.dir === S.dir && TK.burst === fr.burst` (`viewer/index.html:7528`), used by `burstSubj` (7529).
- B2 (Auto Seed track drawn and followable in AF box mode): fixed in the same commit. Code: `tkOf` returns null for an automatic selection when `S.rmode !== 'sub'` (`viewer/index.html:9231-9235`).
- Move of Follow (`#lt-ft`) to the View group: not done. `#lt-ft` is still in the Subject group right next to `#lt-rate` (`viewer/index.html:4919` and `4935`); the View group starts later with `#lt-fit` (4974). Instead, e35d37b gave both the same two-icon segment and edd8847 (2026-10-06) added a visible Auto state for Follow, linked to Rating. That matches the note's option (b), not (c).
- So the user's belief "Follow works fine now" holds for the logic bugs. The layout complaint was answered with the visible Auto state. Close BACKLOG Dev item 11; reopen only if the user still finds the two confusing.

## 3. Gemini debt

Plain meaning: in 2026-10-07 to 10-09 Gemini sessions made about 20 commits (Edge Gated Cross, a unified tracker, an eye tracker, transactional culling, a buffer pool, a UI rewrite, math and speed changes). Jay and code-hammer reviewed them on 2026-10-10. Most of the risky code was reverted or fixed. "Debt" means the small leftovers: dead code, missing checks, wrong labels, hard-coded paths. Two lists exist: the first review at 792a6fa (D-1..D-17) and the post-rework review at c0670d2 (D-1..D-16, renumbered). The list below uses the current (second) numbering and checks each item against HEAD.

Status words: fixed, open, obsolete.

- D-1, hard-coded /home paths in tracked files (CLAUDE.md rule 3): partly fixed. 0ddcee1 removed them from `analysis-scripts/track/*`. Still open: `tools/visualize_raw_algos.py:699` default output dir an absolute home-directory path, and several notes and `notes/eagle/proto/*.py` (grep for the home folder finds 8 notes or scripts). Open, size S.
- D-2, the `RawGatedCross` struct (Edge Gated Cross) has no size check against the library, unlike every other struct: open. `field/rawfeat_cpp.py:115` checks only `RawFeat`. Switch is off by default, so harmless today.
- D-3, a size mismatch of the eye-tracker structs took the whole box backend (and the viewer) down at load: fixed in 0ddcee1 (`field/cppbox.py`: checked on first call; the load only catches OSError/AttributeError/ImgError per feature).
- D-4, `field/target.py` (parked Unified Target Tracker) lived in field/: fixed in 0ddcee1, file now `parked/target.py`.
- D-5, the AF panel rows "RAW Detail . Edge Gated" and "r2post" never fill because `raw_gated`, `raw_gamma`, `raw_mask_px` are not columns in `FRAME_COLS`: open. `grep raw_gated af_viewer.py` finds nothing; the page reads them at `viewer/index.html:7412-7415`. Only matters with the off-by-default switch `MAGPIE_RAW_GATED_CROSS=1`.
- D-6, the RAW Mask layer in Library View is offered on every CR3 although the gated feature is off: open. `field/libview.py:51-57` (`layers_for` returns raw_mask when the frame is CR3).
- D-7, leftover subband pruning plumbing (`PRUNE_HF`, `plane_mask`): obsolete. The RAW pruned view (viewpass, 2026-10-12) now uses it: `field/rawcrop.py:70,384-390,458`, `field/rawrender.py:126`. It is live code, not a leftover.
- D-8, sharplib changed the gated-cross fallback without bumping the `+gx` cache tag: open but minor. `field/rawgate.py:32` tag is now `g9+gx2` only when the switch is on; rows made with the switch on before and after 48c5777 differ. Switch is off by default.
- D-9, the FRAME_MEAS cache key missed two Frame Noise inputs (`raw_a_used`, `raw_step`), so subject measurements could go stale: fixed in 0ddcee1 (`field/track.py:1935-1936` in `ROW_KEYS`).
- D-10, marks keyed by folder and file name only, so a re-imported card or wrapped file counter could inherit old marks: fixed in 0ddcee1 (marks carry the capture-time id; `af_viewer.py:3212-3236`).
- D-11, `Ratings.history` has no caller ("for a later undo"): open. Only the definition at `af_viewer.py:673`. Harmless dead method.
- D-12, a mermaid diagram node `PD` in ALGORITHMS.md used before its definition: not re-checked line by line; `docs/viewer/ALGORITHMS.md` now has `PD` defined at 324 and used at 236 and 331, so the orphan-node problem may still exist. Treat as open, cosmetic.
- D-13, the Linked button kept a colour-emoji glyph (U+26D3): fixed in 0ddcee1 (SVG chain icon; no `26D3` left in index.html).
- D-14, USER-GUIDE lacked rows for Auto-advance and Dock, and the toast kept old text: docs part fixed (`docs/viewer/USER-GUIDE.md:839` describes Auto-advance and Dock). Toast text after fade: not re-checked.
- D-15, notes written in Gemini sessions say "Author: jay": open. `notes/2026-10-08-unified-tracker-architecture.md:4`, `notes/jay/2026-10-08-transactional-culling-architecture.md:4`, and the FastStone coherence note is signed jay (line 7). A reader may take them as validated. Fix: change the author line to "Gemini (unreviewed)".
- D-16, a code comment about what a cache reset leaves alone omits marks.json: not found or already rewritten; `af_viewer.py` comments near `caches_reset` (3438) no longer carry that list. Treat as fixed or obsolete.

Items from the first list that disappeared with code that was removed (all obsolete): first-list D-4 (fallback mixing in gated cross, only with the switch), D-8 `box_ellipse` stub, D-9 `step_count`, D-10 eye tracker dead code, D-12 and D-13 `/api/target*` and unused endpoints, D-14 `focus_engine.py`, D-15 relative-path endpoints, D-16 `bufpool.py` (all reverted by 612ede3 and the "ratings rewrite removed" f65983f; see post-rework note line 229).

The 3 BREAK and 8 MISMATCH findings of the second review were fixed in 975fc4e (B-1 Library View box-only 404, B-2 Esc closing two layers, B-3 Compare and Library View exclusive) and d55c4bf (mismatches, docs, keys).

Defects from `notes/2026-10-10-gemini-math-review.md` (code-hammer review):
- MotionScratch use-after-free in pdiff (sharplib c560b91): fixed in sharplib 48c5777 "pdiff UAF, scratch trim, rawcross ISA, gated-cross gamma" (merge e6b05c3).
- crxfast Golomb-Rice lookup table made decode 22 % slower: fixed, crxfast 90d4e08 removed the table, output bit-exact.
- Tracker keyframes fabricated a Subject Score from the finder mask: fixed by the revert 612ede3 and f8739dd (keyframe decimation removed).
- `rawcrop.py` passed `plane_mask` to the rawpy fallback (TypeError): fixed (B-14 of the first review; the fallback now accepts and ignores it, `field/rawcrop.py:458-459`).
- `a, im = v` overwriting the noise slope in `rawfeat_cpp.py:226`: fixed (now `_mosaic, im = v`, line 226).
- Also recorded: BACKLOG Dev item 18 (approval record for "(proposed)" algorithms): RAW Edge Width and Nearest Subject were approved and the tag dropped in 2f78fe2. Noise Anchor, Anchor Zone and Subject Fusion still read "(proposed)" in `docs/viewer/ALGORITHMS.md:63-65`, so the item stays open for those three.

Net open Gemini debt, short: D-1 (a few paths), D-2, D-5, D-6, D-8, D-11, D-12, D-15. All small, none affects ratings with default settings.

## 4. imgcore and Task 3.4

What imgcore is: a small header-only repository (`../imgcore`, main bec5728, LGPL-2.1-or-later) with the shared C image types (`ic_image`, `ic_box` half-open, `ic_status`), a C++ layer (error guard, typed views, one persistent thread pool, ISA detection) and CMake helpers. sharplib (ABI 3 to 4) and crxfast (ABI 1 to 2) pull it with FetchContent; magpie got one shared ctypes mirror (`field/imgapi.py`). The same programme renamed the focus "band" to "level" and made `launch.py` download what is missing. Design: `notes/2026-10-05-imgcore-design.md`.

Task 3.4 (plan lines 1208-1230): replace LibRaw's CR3 container parsing in crxfast with an own box walker (`cr3box.cpp`) and a copied `cam_xyz` colour table (`colordata.cpp`), then remove the LibRaw FetchContent block. Gate in the plan: microbenchmark `crxfast_open`; if LibRaw costs under 1 ms, drop the task.

Outcome: dropped by its gate, never implemented. Evidence:
- Handoff line 54: LibRaw's share of `crxfast_open` is about 0.14 ms of 3.8 ms per open; the other 3.1 ms is crxfast's own mdat header parse (`readImageHeaders`). Commit a85d51c "notes: crxfast ABI 2 done, Task 3.4 dropped, library merges held for Phase 5".
- Code: no `cr3box` or `colordata` in `../crxfast/src`; `../crxfast/CMakeLists.txt:5,54` still fetches LibRaw 0.22.1 (`LIBRAW_DIR`). `git log -S adobe_coeff` is empty.
- No imgcore or abi4 branches remain in crxfast, sharplib, imgcore or magpie (`git branch -a`, `git worktree list`): they were merged and removed.
- The 3.1 ms header parse is a possible later lead, not part of the programme. BACKLOG Infra item 2 should be closed as "dropped by gate".

Per-task status of the plan (handoff and git):
- Phase 0 (env, reference builds), Phase 1 (imgcore repo, 5 tasks): done.
- Phase 2 (parity tools, f100/f300 baseline, format-only commits): done.
- Phase 3 crxfast: 3.1, 3.2, 3.3 done (a5b7aa0, 274b46d, 5dbd2a3); 3.4 dropped by gate; 3.5 merged (d5d3d3a).
- Phase 4 sharplib: 4.1 to 4.5 done; 4.6 (ABI 4) was parked mid-way, then completed; 4.7 merged (sharplib 30deb74).
- Phase 5 magpie: 5.1 to 5.5 done and merged (813cb2c, branch abi4); 5.6 done.
- Phase 6: 6.1 Highway stopped after the spike (`notes/2026-10-05-highway-spike.md`); 6.2 FFT no swap; 6.3 jpeg decode merged (sharplib 3b3d436, magpie 9a8de2f); 6.4 mimalloc no swap (allocator below 1.2 %).
- Phase 7 UI polish: merged (magpie 5b2c09b).
- Left open from the programme: pool.hpp static destructor deadlock on Windows (parked, no Windows effort), detector fp16 `_box_pool` workers stay alive when idle, `model_tag` shows `+fast` without the INT8 model.

## 5. Other unclear items

a. Fitted per-burst D0 instead of `D_BASE = 0` (Pair Rating): done. `D_BASE` no longer exists. `field/pairs.py:92` `D0_GRID`, `field/pairs.py:472` `anchor_scale_d0` fits D0 per burst (chi-square weighted average over the grid); introduced in cf0cacc (pr5). The pr5 "burst gain" is a different thing (the exposure gain of the crop render, `EXPO_P`, `EXPO_MAX`, `pairs.py:101-103`). Close.

b. Presentation-limited judgements (b23, 0854): open. The rows are not excluded: `TRUSTED` includes pr3-png and pr4-png (`field/pairs.py:68-72`) and `_replay` keeps their picks (1226-1236). Only pr2-png is excluded. `notes/2026-10-13-pair-rating-check-2.md:135` says b34 and b23 are "presentation-limited, not re-rated", with no fit exclusion.

c. Blind folders still show AF settings: open. A folder named /blind/i sets `S.blind` (`viewer/index.html:5694`) which only hides scores and the two research pages (11439, 11771). `servoText` (5444-5448: TS, A/D, case) and the AF-area row (5350) are unconditional.

d. Subject Score with tile count and Focus Map: obsolete (superseded, never built). `SUBJECT_COEF` in `field/cppmodel.py:308` still has the 5 coefficients of 2026-09-30; no `tiles_q` feature in the fit. Subject Fusion (`docs/viewer/ALGORITHMS.md:63`) now supplies the Subject-mode headline. Close as superseded.

e. Library View follow-ups (UI item 1, Dev item 17): open. `GRAIN_K = dict(band=0.4, tex2=0.5, tex3=1.0)` unchanged at `field/libview.py:292`. The loading message is still inside the Library View pane (`lvMsg`, `viewer/index.html:9773-9775`). No commit since 2026-09-30 touches card colours or hover emphasis (libview commits: atlas 6f6493d, RAW-only f267d25). Keep as low-priority open.

f. Smaller ones:
- Two pose models and filter words (Dev item 8): obsolete. `yolo11s-pose.onnx` is gone; Part Stage is back and `field/parts.py:8-12` uses RTMPose and eye-pose models, so the filter `drop=('pose','rtmpose','ap10k')` at `field/engines.py:245` is needed to keep them out of the detector list. Keep it.
- Tracker detector missed three sharp birds (Dev item 9): obsolete for the headline rating. The no-bird cap lives in the old AF-box model (`field/focus_abs.py:68,454`, `field/cppmodel.py:349`); `field/merged.py` (merged11 Fusion, the shipped level) does not read `fa_s_conf`. Detector speed work 2026-10-10 changed the detector since.
- Zone-aware drift at frame 524 of burst 0489 (item 10): open but parked with Pan Diff (experimental, off by default: ALGORITHMS.md:105). No later note covers it.
- Part Stage and "wrong part" (item 12): partly settled. Automatic wrongpart is off (`field/cppmodel.py:96-98`, `MAGPIE_WRONGPART`, 2026-10-10 user decision). The "crisp outline, soft head" case is the thing the off check was for; with it off, nothing handles it. Keep open as research, low priority.
- Smear cap `omega_max t f / p` (Motion item 6): open. Code still uses flat `V_MAX = 30000` (`field/blurmeter.py:76,398`); the lens-aware cap was only evaluated in the note.
- File size of RAW renders (RAW item 9): done. `notes/2026-10-12-raw-view-denoise-sharpen.md:64-77` measured q92 sizes now to with pass: ISO 400 6.50 to 6.31 MB (-2.9 %), ISO 2000 -14 %, ISO 8000 20.41 to 15.72 MB (-23 %), ISO 12800 24.55 to 18.93 MB (-22.9 %); pruned mode -14 to -22 %. The pass cut chroma noise 6-20x. Close.
- Untested viewer cases (VIEWER-HANDOFF item 2: LAN access, portrait frames, Case Auto bursts, error rows, long-run memory): open, stale. No test or note since then claims any of them; code evidence cannot settle it. Needs a woodpecker run or a decision to drop.
- Pillow fallback in `frame.analyse` and Windows/NVIDIA ncnn: open, deferred. `field/frame.py:11` says TurboJPEG decode; INSTALL.md:12 says libjpeg-turbo is "effectively required". No Pillow path was added. Parked, no Windows effort.
- Project permissions proposals: cannot settle in the repo. `.agents/permissions.json` lives one level up (`../.agents/`), outside magpie. Recommend closing it as not a repo item.
- Park1 and field0925 cache migration, `refit.py` rerun with fa4 CSVs: obsolete. `refit.py` no longer exists in field/ or analysis-scripts/field/; fa4 is only a historical name (`field/cppmodel.py:22,342`); the shipped model is merged11.

g. `analysis-scripts/field/test_final_sharp.py` failure: open, confirmed. Run from a scratch dir (no viewer, no RAW access) with .venv/bin/python: `ImportError: attempted relative import with no known parent package` at `field/sharp.py:30` (`from . import native`), reached through the script's `sys.path.insert(0, f'{PATHS.REPO}/field')` and `import sharp`. A second blocker: the script needs `crops/*.npy` and `crops_meta.pkl` in the working directory, which do not exist. Fix would be to import `field.sharp` with the repo root on the path and point the script at stored crops; or delete the script as a dead research test.

## Summary of verdicts

- FastStone preview: done/superseded; delete `viewer/preview_faststone_ui.html`.
- Follow vs Rating: B1, B2 done (4720708); move (c) not done, replaced by Auto state (edd8847).
- Gemini debt: mostly fixed; open D-1, D-2, D-5, D-6, D-8, D-11, D-12, D-15.
- imgcore Task 3.4: dropped by gate (0.14 ms of 3.8 ms), never implemented; programme otherwise done.
- Others: done a (D0), RAW render size; obsolete d (Subject Score), pose models, missed birds, refit.py; open b, c, e, smear cap, 0489 drift, wrong part, untested cases, Pillow, test_final_sharp.
