# Magpie in the browser (work in progress)

The browser version of the viewer: the same page (`viewer/index.html`), with the `/api` routes answered inside the
browser instead of by `af_viewer.py`, and the C++ libraries compiled to WebAssembly. Plan and decisions:
`notes/2026-12-07-browser-port-spike.md`.

Status: slice 1 of the first milestone, the engine. Nothing here is used by the native viewer.

## Layout

| Path | What |
|---|---|
| `build.sh` | Builds everything into an output folder (nothing generated is committed). Needs Emscripten (`emcc`) and the sibling checkouts `../crxfast` and `../imgcore` (or `CRXFAST_SRC`, `IMGCORE_SRC`). |
| `engine/mw.cpp` | The C shim over crxfast that becomes `crxweb.wasm` (LGPL-2.1-only, as crxfast). |
| `engine/engine.js` | The calls of the module: metadata (`crxfast_read_meta`, partial mode plus the second tier) and the RAW view (`crxfast_render`). |
| `engine/params.js` | The RAW view parameters ported from `field/rawrender.py` and `field/rawcrop.py`: tone LUTs, camera matrix, white balance, levels. |
| `engine/cr3.js` | The CR3 container: header, PRVW preview, full-size JPEG (`field/cr3.py`). |
| `engine/worker.js` | One engine worker: meta, render, thumb, prvw and full jobs on a `File`. |
| `tests/` | Checks against the native code (below), a static server and a small DevTools client. Not part of the site. |

## Checks

```sh
source <emsdk>/emsdk_env.sh
web/build.sh OUT
python web/tests/ref_engine.py FILE.CR3 ... > REF.jsonl          # the native reference (the repository's venv)
node web/tests/engine_check.mjs OUT/engine REF.jsonl             # the engine in Node
node web/tests/browser_engine_check.mjs OUT REF.jsonl TMPDIR     # the engine worker in headless Chrome
```

Both must report 0 mismatches: the metadata JSON equal to native, the RAW view pixels byte-identical to native
`crxfast_render` with the same parameters, the PRVW and full-size JPEG bytes equal.

## Known differences from the native viewer

- RAW view black level: the camera's tag (`ChannelBlackLevel`). The native viewer measures the dark strip
  (`rawfeat.measure_frame`), so deep shadows can differ by a level or two. The measurement moves into sharplib with
  the score chain.
- Bodies crxfast does not decode (the two-tile CRX of the EOS RP and the M6 Mark II): the native viewer renders them
  with rawpy; the browser shows the camera JPEG and says why.
- Metadata uses the partial reader (there is no ExifTool in a browser): a value missing from crxfast's tables is
  ExifTool's `Unknown (N)` text instead of ExifTool's answer.
