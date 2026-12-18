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

1. The five-folder api_check and frame_check against native fixtures: they need the test drive mounted (it was not
   on 2026-12-18). Run them before publishing.
2. Burst Registration (regdetail): advisories only (Green Detail, Burst Octaves; no weight in S). Needs the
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
4. Focus map (g), Blur scale (r), Follow: Registered (G), Debug package: each its own route; greyed today.
5. The J5 JPEG box of a frame with no RAW Box (no test frame of the five folders needs it natively).

## Owner decisions still open

- EOS R frames (a CRX layout crxfast does not decode; native reads them with rawpy): add the layout to crxfast or
  port the J5 path for them.
- BEST on ties at S = 100.
- The Info panel's unrated-reason text.
- The parked sharpness work (Box Edges range correction, frame_noise2, line refit).
- Publishing: the GitHub Pages workflow is the owner's step.
