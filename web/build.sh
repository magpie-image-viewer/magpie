#!/usr/bin/env bash
# web/build.sh - build the browser version of Magpie into OUT (nothing generated is committed).
#   web/build.sh OUT
# Needs Emscripten on PATH (emcc; source emsdk_env.sh first) and the sibling checkouts of crxfast, imgcore, sharplib and
# libjpeg-turbo (CRXFAST_SRC, IMGCORE_SRC, SHARP_SRC, TURBOJPEG_SRC; default ../crxfast, ../imgcore, ../sharplib and
# ../libjpeg-turbo beside this repository; libjpeg-turbo at the tag the native build links, 3.2.1). Steps:
#   0. libjpeg-turbo for wasm32 (its C code, no SIMD: the same pixels), for sharplib's sharp_jpeg_decode (the RGB
#      crops of the Blur scale swatches)
#   1. crxfast for wasm32 (scalar C++ with SIMD128 auto-vectorisation, no threads, no libjpeg)
#   2. sharplib for wasm32 and field/native's C kernels; web/engine/mw.cpp (crxfast) and frame.cpp (the JPEG half of the
#      first pass) linked with them into OUT/web/engine/crxweb.js + crxweb.wasm (an ES module factory)
#   3. the engine's JavaScript next to it, the Fusion Score (web/engine/score.cpp) as OUT/web/app/scorewasm.js, the app
#      (web/app), the Service Worker at the site root
#   4. the page (web/assemble.mjs: viewer/index.html with its main script started by web/app/boot.js) and its icons
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
repo=$(cd "$here/.." && pwd)
OUT=$(mkdir -p "${1:?usage: web/build.sh OUT}" && cd "$1" && pwd)
CRXFAST_SRC=${CRXFAST_SRC:-$repo/../crxfast}
SHARP_SRC=${SHARP_SRC:-$repo/../sharplib}
IMGCORE_SRC=${IMGCORE_SRC:-$repo/../imgcore}
TURBOJPEG_SRC=${TURBOJPEG_SRC:-$repo/../libjpeg-turbo}
BUILD=${WEB_BUILD_DIR:-$OUT.build} # intermediate files, outside OUT (OUT is what gets published)
JOBS=${JOBS:-$(nproc 2>/dev/null || echo 4)}
command -v emcc >/dev/null || { echo "emcc not found: source emsdk_env.sh first" >&2; exit 2; }
mkdir -p "$BUILD"

FLAGS="-O3 -msimd128 -fwasm-exceptions -ffp-contract=off"
# libjpeg-turbo's C code (WITH_SIMD=0): its SIMD extensions give the same pixels as the C code for the accurate integer
# IDCT, the fancy upsampling and the colour conversion, so the decode equals the native one; position-independent,
# because the wasm sharplib CMake target is a shared library that links it (the engine links only its objects)
[ -f "$TURBOJPEG_SRC/src/turbojpeg.h" ] || { echo "libjpeg-turbo not found at $TURBOJPEG_SRC (set TURBOJPEG_SRC)" >&2; exit 2; }
emcmake cmake -S "$TURBOJPEG_SRC" -B "$BUILD/turbojpeg" -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$BUILD/turbojpeg/install" \
  -DWITH_SIMD=0 -DENABLE_SHARED=0 -DENABLE_STATIC=1 -DWITH_TURBOJPEG=1 -DWITH_TOOLS=0 -DWITH_TESTS=0 \
  -DCMAKE_POSITION_INDEPENDENT_CODE=ON \
  -DCMAKE_C_FLAGS="$FLAGS" >"$BUILD/turbojpeg-cfg.log" 2>&1 || { tail -30 "$BUILD/turbojpeg-cfg.log"; exit 1; }
cmake --build "$BUILD/turbojpeg" -j "$JOBS" >"$BUILD/turbojpeg-build.log" 2>&1 || { tail -40 "$BUILD/turbojpeg-build.log"; exit 1; }
cmake --install "$BUILD/turbojpeg" >"$BUILD/turbojpeg-install.log" 2>&1 || { tail -20 "$BUILD/turbojpeg-install.log"; exit 1; }
TJ_INC="$BUILD/turbojpeg/install/include" TJ_LIB="$BUILD/turbojpeg/install/lib/libturbojpeg.a"
emcmake cmake -S "$CRXFAST_SRC" -B "$BUILD/crxfast" -DCMAKE_BUILD_TYPE=Release \
  -DFETCHCONTENT_SOURCE_DIR_IMGCORE="$IMGCORE_SRC" -DFETCHCONTENT_FULLY_DISCONNECTED=ON \
  -DCRXFAST_JPEG=OFF -DCRXFAST_TOOLS=OFF -DCRXFAST_BUILD_TESTS=OFF -DCRXFAST_MARCH= \
  -DCMAKE_C_FLAGS="$FLAGS" -DCMAKE_CXX_FLAGS="$FLAGS" >"$BUILD/crxfast-cfg.log" 2>&1 \
  || { tail -30 "$BUILD/crxfast-cfg.log"; exit 1; }
cmake --build "$BUILD/crxfast" -j "$JOBS" >"$BUILD/crxfast-build.log" 2>&1 || { tail -40 "$BUILD/crxfast-build.log"; exit 1; }

# sharplib for wasm32 (its Emscripten branch has no AVX units; the measurement kernels use SIMD128 unless
# SHARP_WASM_SIMD=OFF, the scalar build the parity checks compare with native SHARP_ISA=scalar rows bit for bit; no
# threads: imgcore's pool runs every task on the caller when no thread can start, and the page runs one engine worker
# per core instead)
emcmake cmake -S "$SHARP_SRC" -B "$BUILD/sharplib" -DCMAKE_BUILD_TYPE=Release \
  -DFETCHCONTENT_SOURCE_DIR_IMGCORE="$IMGCORE_SRC" -DFETCHCONTENT_FULLY_DISCONNECTED=ON \
  -DSHARP_WITH_TURBOJPEG=ON -DTURBOJPEG_INCLUDE_DIR="$TJ_INC" -DTURBOJPEG_LIBRARY="$TJ_LIB" -DSHARP_BUILD_CLI=OFF -DSHARP_BUILD_TESTS=OFF -DSHARP_WASM_SIMD="${SHARP_WASM_SIMD:-ON}" \
  -DCMAKE_C_FLAGS="$FLAGS -DPOCKETFFT_NO_MULTITHREADING" -DCMAKE_CXX_FLAGS="$FLAGS -DPOCKETFFT_NO_MULTITHREADING" >"$BUILD/sharplib-cfg.log" 2>&1 \
  || { tail -30 "$BUILD/sharplib-cfg.log"; exit 1; }
cmake --build "$BUILD/sharplib" -j "$JOBS" >"$BUILD/sharplib-build.log" 2>&1 || { grep -n "error" "$BUILD/sharplib-build.log" | head -30; exit 1; }

# field/native's C kernels as they are (boxkern.c: the box statistics; focuskern.c: the preview descriptors and the
# local range and Gaussian of the Blur scale's noise model), with the
# flags of their own CMake build (-O3 -ffp-contract=off)
mkdir -p "$BUILD/native"
for k in boxkern focuskern; do emcc -c $FLAGS "$repo/field/native/$k.c" -o "$BUILD/native/$k.o"; done

ENG="$OUT/web/engine"
mkdir -p "$ENG" "$OUT/web/app"
OBJS=$(find "$BUILD/crxfast/CMakeFiles/crxfast.dir" "$BUILD/sharplib/CMakeFiles/sharp.dir" "$BUILD/native" -name '*.o' | sort)
em++ -std=c++17 $FLAGS -I"$CRXFAST_SRC/include" -I"$SHARP_SRC/include" -I"$SHARP_SRC/src/third_party" -I"$IMGCORE_SRC/include" "$here/engine/mw.cpp" "$here/engine/frame.cpp" "$here/engine/rawframe.cpp" $OBJS "$TJ_LIB" \
  -o "$ENG/crxweb.js" \
  -sMODULARIZE=1 -sEXPORT_ES6=1 -sENVIRONMENT=web,worker,node -sALLOW_MEMORY_GROWTH=1 -sMAXIMUM_MEMORY=4GB \
  -sSTACK_SIZE=8MB -sFORCE_FILESYSTEM=1 -lworkerfs.js -lnodefs.js \
  -sEXPORTED_FUNCTIONS=_mw_open,_mw_close,_mw_last_error,_mw_info_json,_mw_meta_json,_mw_meta_path_json,_mw_render_rgba,_mw_abi,_mw_frame_jpeg,_mw_focusmap,_mw_frame_raw,_mw_frame_debug,_mw_jpeg_rgb,_fk_local_range_f32,_fk_gblur_f32,_sharp_abi_version,_sharp_measure_tiles_nf,_sharp_raw_empty_target2,_sharp_struct_size,_mw_libview,_mw_libview_free,_mw_heat,_mw_target_crop,_mw_jpeg_box,_malloc,_free \
  -sEXPORTED_RUNTIME_METHODS=cwrap,UTF8ToString,getValue,FS,WORKERFS,NODEFS,HEAPU8,HEAPF32,HEAPF64
cp "$here/engine/"{engine.js,params.js,cr3.js,worker.js} "$ENG/"
# the Fusion Score (web/engine/score.cpp, plain C++17): its own small module, called on the page's thread by the backend
em++ -std=c++17 $FLAGS "$here/engine/score.cpp" -o "$OUT/web/app/scorewasm.js" \
  -sMODULARIZE=1 -sEXPORT_ES6=1 -sENVIRONMENT=web,worker,node -sALLOW_MEMORY_GROWTH=1 \
  -sEXPORTED_FUNCTIONS=_mw_score,_mw_score_fields,_mw_score_nfields,_mw_level_of,_mw_breakdown,_mw_score_consts,_mw_score_grid,_mw_free,_malloc,_free \
  -sEXPORTED_RUNTIME_METHODS=UTF8ToString,HEAPF64
# crxfast is LGPL-2.1-only: its licence and notice travel with the module built from it
cp "$CRXFAST_SRC/LICENSE" "$ENG/LICENSE-crxfast.txt"
cp "$CRXFAST_SRC/NOTICE.md" "$ENG/NOTICE-crxfast.md"
cp "$IMGCORE_SRC/LICENSE" "$ENG/LICENSE-imgcore.txt" # imgcore (LGPL-2.1) is compiled into crxweb.wasm with crxfast
# libjpeg-turbo (IJG licence and BSD-style licences): its licence and the IJG notice travel with the module
cp "$TURBOJPEG_SRC/LICENSE.md" "$ENG/LICENSE-libjpeg-turbo.md"
cp "$TURBOJPEG_SRC/README.ijg" "$ENG/README-ijg.txt"
echo "engine: $ENG ($(du -h "$ENG/crxweb.wasm" | cut -f1) wasm)"

# the app and the page
# every module of app/ but the Service Worker (served from the site root, below): a new module cannot be left out
for f in "$here/app/"*.js; do [ "$(basename "$f")" = sw.js ] || cp "$f" "$OUT/web/app/"; done
# the build id of the analysed rows (rowcache.js): a hash of the files that make a row, so rows an older engine made
# are never read
node -e '
const fs = require("fs"), c = require("crypto").createHash("sha256");
for (const f of process.argv.slice(2)) c.update(f.replace(/^.*\//, "") + "\0").update(fs.readFileSync(f));
fs.writeFileSync(process.argv[1], "// generated by web/build.sh: the hash of the engine module and the JavaScript that make a row\nexport const BUILD = \x27" + c.digest("hex").slice(0, 16) + "\x27;\n");
' "$OUT/web/app/buildid.js" "$ENG/crxweb.wasm" "$ENG/"{engine.js,params.js,cr3.js,worker.js} "$here/app/"{rows.js,precap.js,backend.js}
# the code the Debug package's manifest names (versions, commits, instruction set)
# (the constants a module computes come from Python: MAGPIE_PYTHON, else the repository's .venv, else python3)
PYTHON=${MAGPIE_PYTHON:-$( [ -x "$repo/.venv/bin/python" ] && echo "$repo/.venv/bin/python" || echo python3 )}
IMGCORE_SRC="$IMGCORE_SRC" node "$here/buildinfo.mjs" "$repo" "$SHARP_SRC" "$CRXFAST_SRC" "${SHARP_WASM_SIMD:-ON}" "$OUT/web/app/buildinfo.js" "$PYTHON"
cp "$here/app/sw.js" "$OUT/sw.js"
node "$here/assemble.mjs" "$repo/viewer/index.html" "$repo/af_viewer.py" "$OUT/index.html"
node "$here/assemble_log.mjs" "$repo/viewer/log.html" "$OUT/log.html"
rm -rf "$OUT/icons" && cp -r "$repo/viewer/icons" "$OUT/icons"
cp "$repo/LICENSE" "$OUT/LICENSE.txt"
touch "$OUT/.nojekyll"  # GitHub Pages: serve the files as they are
