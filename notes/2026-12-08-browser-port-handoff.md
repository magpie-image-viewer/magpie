# Browser port: handoff (2026-12-08)

Where the browser port stands for the next session. Plan: notes/2026-12-07-browser-port-spike.md section 13; inventory:
notes/2026-12-08-browser-port-inventory.md; layout and checks: web/README.md.

Done and merged on main: slices 1, 2 (engine, page), 4a (open-folder ways, welcome card, drops, marks in IndexedDB),
4b (Magpie folder, remembered folders, reconnect sheet), 4c (Copy picks, Shift+P). QA by woodpecker: 4a 31/31 pass,
4b 59/59 pass, 4c 31/31 pass (4c had no second check before its merge; the owner checked copying by hand: "I just
checked the copying and it seems to work"). Owner: subject detection in the browser skipped (section 13); the real
Magpie folder restart works. To look at: woodpecker saw Shift+H set a hero in Stacks but not in Grid once (compare
with the native viewer first).

Next: section 13 step 1 (SIMD128 and a wasm build of sharplib), starting with the precedents and a measurement.

Build and checks (bulk output under magpie-data/browser-port, never in the repository):

    source <emsdk>/emsdk_env.sh                 # emsdk under magpie-data/browser-port/emsdk
    web/build.sh OUT                            # from a worktree: set CRXFAST_SRC, SHARP_SRC, IMGCORE_SRC
    node web/tests/api_check.mjs OUT/web/engine FIXTURES DIR REF.jsonl
    node web/tests/page_check.mjs OUT SHOTS TMPDIR DIR/*.CR3 --name NAME
    node web/tests/mf_check.mjs OUT TMPDIR A.CR3 B.CR3 C.CR3 D.CR3
    node web/tests/copy_check.mjs OUT TMPDIR A.CR3 B.CR3 C.CR3
    node web/tests/zip_check.mjs TMPDIR A.CR3 B.CR3 C.CR3

Test frames: the f300 set on the owner's test drive (read only) and the reference rows and fixtures under
magpie-data/browser-port/real (ref-*.jsonl, fx-*). A scratch site server for the owner runs on 8106
(web/tests/serve.mjs 8106 /magpie/ <magpie-data>/browser-port/site); stop it by PID when done.

Owner wording to keep: the ? help text of the welcome card is a placeholder ("The help text is still quite contrived
... will fix it later"); XMP sidecars give a pick 1 star and a picked hero 2 (a convention to confirm).
