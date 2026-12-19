# Browser port: state on 2026-12-18 and what is left

Owner, 2026-12-18: "Continue the porting efforts, get them over the finish line." Scope set by the owner: not ported
are the Motion overlay and the Blur Meter (not shown either), Pan Diff, Pair and Anchor Rating and the subject
detector. Plan of record: `notes/2026-12-07-browser-port-spike.md`; how to build and check: `web/README.md`.

## Done in this round (branch web-evidence-5, on top of web-cache-4)

- The first-pass rows are kept in IndexedDB per build (web-cache-4): a folder opened again is not analysed again;
  Settings, Caches lists and resets them.
- The Info panel's evidence (GET /api/libview/rows): `web/app/librows.js` is field/librows.py build for the AF box,
  as native serves it with the detector off and before the Library View has opened the frame. score.cpp gives the
  readings (rawgate.merged_inputs, noise_of) and levelv3.breakdown; `pyfmt.js` formats numbers as Python.
  Checks: score_check (bd 446/446 and 20000/20000, fx incl. fx_a), score_js_check 761/761, librows_check 2283/2283
  replies key by key against live field/librows.py (three switch settings, mutated copies), regions 20000/20000,
  negative controls fail, page_check on 20 local CR3 files with the geometry equal to native rawcrop.info.
- imgcore's licence text ships beside crxweb.wasm; the Burst tracker switches are greyed.

## Left, in the order I would take them

1. Done 2026-12-19 on main 7d224a9: api_check on the five folders (f300, bif, card2, diag, calibration/bodies; 840
   frames, eight bodies) passes with the same checks as on 2026-12-08, plus the new one (every frame without a RAW
   reading is one native reads with rawpy: 0, 0, 0, 0, 7). The native fixtures date from 2026-12-08 08:00; no `field/`
   commit came after them. frame_check against native rows made again on main (SHARP_ISA=scalar): f300 300/300, mixed
   80/80, edge 1/1 identical on the scalar build (bit for bit) and on the SIMD128 build (--isa-tol 2e-4).
2. (Native only since 2026-12-19, owner.) Burst Registration (regdetail): advisories only (Green Detail, Burst Octaves; no weight in S). Needs the
   registration kernels in the wasm build and a pass over the burst after the first pass. The evidence rows already
   carry the advisory rows and say it is missing.
3. The Inspector (Library View, V): /api/libview and its map images (tiles, edges, points, grain, band, tex, alias)
   and the Box Edges heat of the evidence cards. The largest piece left; the evidence rows' map numbers then come
   from the view's result, as native.
   Before the Inspector is enabled, fix in web/app/librows.js (eagle's review of web-evidence-5, point 3): the map rows'
   "open the layer to compute" (no layers in the browser); the Tile Map and Blur Points numbers are always the
   stored fa_tile75 / fa_ob under the es_c50 / ob_med scales (the browser rows have no lib_es_c50); the status motion
   texts name the Blur Meter, which the browser hides (give the smear detector only).
   Native, outside the port (eagle): the "Edge crispness" card reads the merged-era MAIN z of fa_p / fa_tile75, not
   what level v3 reads (a frame at S 100 can read "average crispness"); an unrated frame's blur.u_lim is
   merged.u_limit, not levelv3.limit.
4. Focus map (g): done 2026-12-19 (main 467e7f3), with its Stack Map; focusmap_check 104/104, --gen 3000/3000, QA
   by woodpecker-8. Blur scale (r), Follow: Registered (G), Debug package: each its own route; greyed today.
   Feature by feature: `web/FEATURES.md`.
5. The J5 JPEG box of a frame with no RAW Box (no test frame of the five folders needs it natively).

The feature table, native vs browser, is `web/FEATURES.md` (owner, 2026-12-19); it is kept current with every change.

## Owner decisions

- Closed 2026-12-19: the older two-tile CRX frames (EOS R, EOS RP, M6 Mark II) are not ported for now (owner: "Older
  style dual pane frames like EOS R - do not port for now"). No crxfast layout, no J5 path for them. Q7 of 2026-12-07
  ("only the new, single pane files supported") already said so.

Decided 2026-12-19 (owner):
- Rating tools: port them; the ratings live in a CSV in the Magpie folder beside the picks, in the layout of the
  native ratings file.
- Copy to folder (C) and Copy picks: port them; a folder the user grants (Chromium), a zip download elsewhere.
- Session log: port it; kept in browser storage with an export button.
- Worker count: one plain slider over the engine pool (1 to the CPU count; default today min(8, cores - 1)); no Auto,
  no Measure.
- Camera AF ring: stays greyed while it is experimental natively.
- BEST on ties at S = 100: closed 2026-12-19, ties kept (owner: "Nah, keep them") after eagle's test stopped at 16 tied
  owner pairs (notes/eagle/2026-12-19-sublimit-spread.md). Earlier question: "can we tighten up the scoring for these? So the frames get a lower rating while
  keeping their levels?" A model change (S below the limit): design with eagle, pre-registered test on the owner's pairs
  that tie at 100 today, Order Stability table and level checks before any merge.
- Info panel texts that disagree with level v3 (the Edge crispness card, an unrated frame's limit): fix in both,
  display only.
- The parked sharpness work stays parked while the browser port runs.
- Publishing: keep the site unpublished for now.
- Burst Registration (Green Detail, Burst Octaves) and Follow: Registered: native only (owner: "I think we can keep
  it native only, I don't think I've ever used it"). Hide them in the browser.
