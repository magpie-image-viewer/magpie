# imgcore Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or
> superpowers:executing-plans to implement this plan task by task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Give sharplib and crxfast one shared C image API (`imgcore`), split their large source files into focused
modules behind new ABIs (sharplib 4, crxfast 2), migrate magpie onto them with the band-to-level rename, then swap in
faster libraries where measurements justify it and polish the viewer UI.

**Architecture:** `imgcore` is a new, header-only repository (C header, C++ layer, CMake helpers, canonical
`.clang-format`, pre-commit hook). sharplib and crxfast pull it with CMake `FetchContent` at a pinned commit and put
every public boundary on its types (`ic_image`, `ic_box`, `ic_status`). The libraries' algorithms move file by file
into modules without changes; parity tools prove every refactor commit bit-identical against reference outputs
recorded before the first change. Magpie's ctypes bindings move onto one shared mirror module (`field/imgapi.py`).

**Tech Stack:** C11 / C++17, CMake 3.24+ (`FetchContent`, `FETCHCONTENT_SOURCE_DIR_<NAME>`), ctest, clang-format,
ruff, Python 3 with ctypes and numpy, libjpeg-turbo 3 (turbojpeg), candidates Google Highway, DUCC0, PFFFT, mimalloc.

**Spec:** `notes/2026-10-05-imgcore-design.md`. Read it before any task. The handoff note
`notes/2026-10-05-imgcore-handoff.md` lists the state of every repository, the test data and the open questions.

## Global Constraints

- **ABI:** sharplib ABI 4 (`sharp_abi_version() == 4`), crxfast ABI 2 (`crxfast_abi_version() == 2`). No
  compatibility shim for the old ABIs.
- **No git submodules anywhere.** imgcore and all third-party code come through CMake `FetchContent`: a pinned commit
  (`GIT_TAG <40-hex sha>`) or a URL with `URL_HASH SHA256=...`. `FETCHCONTENT_SOURCE_DIR_IMGCORE=<path>` points a
  build at a local checkout.
- **Numerics:** refactor commits (moves, splits, renames, API changes, format) are bit-identical: every parity check
  passes byte for byte. A math-library swap may change values slightly; it lands on its own branch with the measured
  difference (max abs / max rel per output, level flips on f100 and f300) in its commit message.
- **Cache:** `CACHE_V` stays `'c1'` (`af_field.py:62`) through the whole programme. Caches are cleared by hand. No
  migration scripts.
- **Band becomes level:** the focus rating concept "band" is renamed "level" everywhere (columns, API, page, docs,
  library). Same categories, same thresholds. Frequency bands (`band_energy`, "band-pass", `hf` band) keep their
  names: they are a different concept.
- **Threads argument:** 0 = automatic (all cores, capped where the call caps today), 1 = caller thread only, n = up
  to n. One persistent pool per library per process, created on first use.
- **Errors:** every export returns `ic_status` (`IC_OK = 0`, errors negative); counts and values go to out-parameters.
  `<lib>_last_error()` returns the calling thread's last message.
- **Ownership:** caller-allocated outputs where the size is known in advance; data-dependent outputs in a result
  handle freed by one `<lib>_free_*` function. No bare `malloc` pointer crosses the ABI.
- **Boxes:** `ic_box` is half-open `[x0, x1) x [y0, y1)` everywhere.
- **Formatting:** the canonical `.clang-format` lives in imgcore; sharplib and crxfast carry an identical copy.
  `DisableFormat: true` in `third_party/` folders. Run formatters on changed files before every commit.
- **Windows:** out of scope. Keep code portable (`imgcore_strict_fp` keeps its MSVC branch); build and verify on Linux
  only.
- **Strict FP:** GCC and Clang `-ffp-contract=off`, MSVC `/fp:precise`, on every target that computes values.
- **Licences:** new dependencies must be compatible with GPL-3.0-or-later (magpie, sharplib) and, for anything
  compiled into crxfast, with LGPL-2.1-only. imgcore's licence must fit both; it is **LGPL-2.1-or-later** (user choice, 2026-10-05).
- **Data and paths:** raws and `$MAGPIE_DATA/testsets/*` are read only. Reference outputs and bulk output go to
  `$MAGPIE_DATA/parity/` or the scratch folder, never into a repository. No absolute paths, serial numbers, owner
  names or GPS positions in tracked files.
- **Magpie rules:** CLAUDE.md hard rules 1 to 11 apply. Test viewers use `--host 127.0.0.1`, ports 8102 to 8119, a
  scratch `--state-dir` and `--ratings`, `--owner agent:<name>`, and are stopped by PID. Never `pkill -f`.
- **Git:** one branch per task group, cut from the current main of that repository. `git add` explicit paths only.
  Never push, never change git config. Check `git merge-base` before a merge. Commit trailer:
  `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>` (agents keep the trailer of the model they run as).
- **Benchmarks:** microbenchmarks first; any sweep stays under about 15 minutes.
- **Existing build folders:** never touch `../sharplib/build` or `../crxfast/build`, which the user's running viewer
  loads. Every agent build goes to its own folder under the scratch directory or `$MAGPIE_DATA/build/`.

---

## Shared definitions used by many tasks

These names are fixed here so every task uses the same ones.

- Repositories, side by side: `<root>/magpie`, `<root>/sharplib`, `<root>/crxfast`, `<root>/imgcore` (new).
  Remotes: `git@github.com:magpie-image-viewer/{magpie,sharplib,crxfast,imgcore}.git`.
- `$MAGPIE_DATA` = `~/magpie-data` on the development machine (set it in the shell; `field/paths.py` reads it).
- Test sets: `$MAGPIE_DATA/testsets/f300` (300 CR3s), `$MAGPIE_DATA/testsets/f100` (relative links to the first 100).
- Reference builds (built once, Task 0.2): `$MAGPIE_DATA/build/ref/sharplib` (sharplib main `e59bfbe`) and
  `$MAGPIE_DATA/build/ref/crxfast` (crxfast main `509a3d3`, after the `r5m2-burst-shot-number` merge).
- Parity store: `$MAGPIE_DATA/parity/<lib>/<case>.npz` plus `$MAGPIE_DATA/parity/<lib>/manifest.json`.
- Library builds made by agents: `$MAGPIE_DATA/build/<branch>/<lib>`.
- imgcore version: CMake cache variable `IMGCORE_GIT_TAG` in each library's `CMakeLists.txt`, pinned to an imgcore commit (currently `bec5728`; user decision 2026-10-05).

---

## Phase 0: preconditions (main thread, no branch)

### Task 0.1: environment and open decisions

**Files:** none tracked.

- [ ] **Step 1:** Set `export MAGPIE_DATA=~/magpie-data` in the shell that runs the agents and confirm
  `python -c "from field import paths; print(paths.data())"` prints that folder.
- [ ] **Step 2:** Confirm the test sets: `ls $MAGPIE_DATA/testsets/f300 | wc -l` prints `300`,
  `ls $MAGPIE_DATA/testsets/f100 | wc -l` prints `100`.
- [ ] **Step 3:** Settle the open questions in the handoff note (imgcore licence, crxfast branch
  `r5m2-burst-shot-number`, the band-to-level scope, the GitHub repository for imgcore). Questions 2 and 3 are answered; record the licence answer in the
  handoff note's "Open questions" section before Phase 1 starts. Phase 1 can start with the recommended defaults if
  the user does not answer; Task 3.x waits for the crxfast branch answer.

### Task 0.2: reference builds

**Files:** none tracked. Output: `$MAGPIE_DATA/build/ref/{sharplib,crxfast}`.

- [ ] **Step 1: build sharplib main at e59bfbe in a worktree outside the user's build folder.**

```bash
cd <root>/sharplib
git worktree add $MAGPIE_DATA/build/ref/sharplib-src e59bfbe
cmake -S $MAGPIE_DATA/build/ref/sharplib-src -B $MAGPIE_DATA/build/ref/sharplib -DCMAKE_BUILD_TYPE=Release
cmake --build $MAGPIE_DATA/build/ref/sharplib -j
ctest --test-dir $MAGPIE_DATA/build/ref/sharplib --output-on-failure
```

Expected: every test passes (`100% tests passed`).

- [ ] **Step 2: build crxfast main at 509a3d3 the same way.**

```bash
cd <root>/crxfast
git worktree add $MAGPIE_DATA/build/ref/crxfast-src 509a3d3
cmake -S $MAGPIE_DATA/build/ref/crxfast-src -B $MAGPIE_DATA/build/ref/crxfast -DCMAKE_BUILD_TYPE=Release
cmake --build $MAGPIE_DATA/build/ref/crxfast -j
```

Expected: `libcrxfast.so`, `crxbench`, `crxmeta` in the build folder.

- [ ] **Step 3:** Keep both worktrees until Phase 5 ends; they are the reference the parity tools compare against.

---

## Phase 1: imgcore (new repository `<root>/imgcore`, branch `main`)

Layout after Phase 1:

```
imgcore/
  CMakeLists.txt                 INTERFACE target imgcore::imgcore, helper functions, tests
  cmake/imgcore_helpers.cmake    imgcore_strict_fp(), imgcore_library_defaults()
  include/imgcore/imgcore.h      C types: ic_image, ic_box, ic_status, enums
  include/imgcore/imgcore.hpp    C++ layer umbrella: error.hpp, view.hpp, pool.hpp, isa.hpp
  include/imgcore/error.hpp      ic::error, last_error slot, api_guard
  include/imgcore/view.hpp       ic::Box, ic::ImageView<T>
  include/imgcore/pool.hpp       ic::Pool, ic::parallel_for, ic::resolve_threads
  include/imgcore/isa.hpp        ic::Isa, cpu detection (moved from sharplib sharp.cpp)
  tests/c_header_test.c          the C header compiles as C11
  tests/imgcore_test.cpp         unit tests of the C++ layer
  .clang-format                  canonical copy (today's sharplib file)
  .editorconfig
  tools/hooks/pre-commit         Python hook (from sharplib)
  tools/install_hooks.py         (from sharplib)
  requirements-dev.txt           pinned clang-format and ruff
  README.md, CONTRIBUTING.md, LICENSE (LGPL-2.1-or-later)
```

### Task 1.1: repository skeleton, C header, CMake target

**Files:**
- Create: `imgcore/CMakeLists.txt`, `imgcore/cmake/imgcore_helpers.cmake`, `imgcore/include/imgcore/imgcore.h`,
  `imgcore/tests/c_header_test.c`, `imgcore/LICENSE`, `imgcore/README.md`, `imgcore/.gitignore`

**Interfaces:**
- Produces: C types `ic_image`, `ic_box`, `ic_status`, `ic_pixel`, `ic_layout`; CMake target `imgcore::imgcore`;
  CMake functions `imgcore_strict_fp(<target>)` and `imgcore_library_defaults(<target>)`.

- [ ] **Step 1: create the repository.**

```bash
mkdir <root>/imgcore && cd <root>/imgcore && git init -b main
```

- [ ] **Step 2: write `include/imgcore/imgcore.h`.**

```c
/* SPDX-License-Identifier: LGPL-2.1-or-later */
/* imgcore: the image types shared by sharplib and crxfast at their C ABI.
 * An ic_image is a view: it never owns its pixels. Strides are in elements (not bytes) and may be negative for
 * bottom-up images. Boxes are half-open: [x0, x1) x [y0, y1). Every export of a library built on imgcore returns an
 * ic_status (0 on success, a negative code on failure) and keeps a per-thread message for <lib>_last_error(). */
#ifndef IMGCORE_H
#define IMGCORE_H
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define IC_HEADER_VERSION 1

typedef int32_t ic_status;
enum {
    IC_OK = 0,
    IC_E_ARG = -1,      /* an argument is invalid (null pointer, bad size, box outside the image, wrong pixel type) */
    IC_E_NOMEM = -2,    /* an allocation failed */
    IC_E_SMALL = -3,    /* the input is too small for the measurement */
    IC_E_IO = -4,       /* a file could not be opened or read */
    IC_E_FORMAT = -5,   /* the input is not in the expected format (container, header) */
    IC_E_DECODE = -6,   /* the coded data could not be decoded (JPEG, HEVC, CRX) */
    IC_E_INTERNAL = -7  /* a bug or an unexpected exception */
};

typedef enum ic_pixel { IC_U8 = 1, IC_U16 = 2, IC_F32 = 3 } ic_pixel;

typedef enum ic_layout {
    IC_GREY = 1,     /* one channel */
    IC_RGB8 = 2,     /* three interleaved channels, pixel must be IC_U8; width counts pixels, stride counts bytes */
    IC_CFA_RGGB = 3  /* one Bayer mosaic channel; the phase is described by the producing library */
} ic_layout;

typedef struct ic_image {
    void *data;
    int32_t width, height;
    ptrdiff_t stride; /* elements between the starts of two rows */
    ic_pixel pixel;
    ic_layout layout;
} ic_image;

typedef struct ic_box {
    int32_t x0, y0, x1, y1; /* half-open */
} ic_box;

/* Size in bytes of one element of the pixel type, 0 for an unknown type. */
static inline size_t ic_pixel_size(ic_pixel p)
{
    return p == IC_U8 ? 1u : p == IC_U16 ? 2u : p == IC_F32 ? 4u : 0u;
}

#ifdef __cplusplus
}
#endif
#endif
```

- [ ] **Step 3: write `cmake/imgcore_helpers.cmake`.**

```cmake
# SPDX-License-Identifier: LGPL-2.1-or-later
# imgcore_strict_fp(<target>): every product is rounded (no FMA contraction), so the scalar and vector paths and
# the numpy references agree bit for bit.
function(imgcore_strict_fp target)
  if(MSVC)
    target_compile_options(${target} PRIVATE /fp:precise)
    if(CMAKE_CXX_COMPILER_ID STREQUAL "Clang")  # clang-cl maps /fp:precise to -ffp-contract=on
      target_compile_options(${target} PRIVATE /clang:-ffp-contract=off)
    endif()
  else()
    target_compile_options(${target} PRIVATE -ffp-contract=off)
  endif()
endfunction()

# imgcore_library_defaults(<target>): C++17, hidden symbols (each library gets its own copy of imgcore's inline
# state: last-error slot and thread pool), position-independent code.
function(imgcore_library_defaults target)
  set_target_properties(${target} PROPERTIES
    CXX_STANDARD 17 CXX_STANDARD_REQUIRED ON CXX_EXTENSIONS OFF
    CXX_VISIBILITY_PRESET hidden VISIBILITY_INLINES_HIDDEN ON
    POSITION_INDEPENDENT_CODE ON)
  target_link_libraries(${target} PRIVATE imgcore::imgcore)
endfunction()
```

- [ ] **Step 4: write `CMakeLists.txt`.**

```cmake
# SPDX-License-Identifier: LGPL-2.1-or-later
cmake_minimum_required(VERSION 3.24)
project(imgcore VERSION 1.0.0 LANGUAGES C CXX)

add_library(imgcore INTERFACE)
add_library(imgcore::imgcore ALIAS imgcore)
target_include_directories(imgcore INTERFACE "${CMAKE_CURRENT_SOURCE_DIR}/include")
target_compile_features(imgcore INTERFACE cxx_std_17)
find_package(Threads REQUIRED)
target_link_libraries(imgcore INTERFACE Threads::Threads)

include("${CMAKE_CURRENT_SOURCE_DIR}/cmake/imgcore_helpers.cmake")

option(IMGCORE_BUILD_TESTS "build the imgcore tests" ${PROJECT_IS_TOP_LEVEL})
if(IMGCORE_BUILD_TESTS)
  enable_testing()
  add_library(imgcore_c_header_test OBJECT tests/c_header_test.c)
  set_target_properties(imgcore_c_header_test PROPERTIES C_STANDARD 11 C_STANDARD_REQUIRED ON)
  target_link_libraries(imgcore_c_header_test PRIVATE imgcore::imgcore)
  add_executable(imgcore_test tests/imgcore_test.cpp)
  imgcore_library_defaults(imgcore_test)
  imgcore_strict_fp(imgcore_test)
  add_test(NAME imgcore_test COMMAND imgcore_test)
endif()
```

- [ ] **Step 5: write `tests/c_header_test.c` (compile-only check that the header is valid C11).**

```c
/* SPDX-License-Identifier: LGPL-2.1-or-later */
#include "imgcore/imgcore.h"

_Static_assert(sizeof(ic_box) == 16, "ic_box is four int32");
_Static_assert(IC_OK == 0 && IC_E_INTERNAL < 0, "status codes");

size_t ic_c_header_test(void)
{
    ic_image im = {0, 1, 1, 1, IC_U8, IC_GREY};
    return ic_pixel_size(im.pixel);
}
```

- [ ] **Step 6:** Create an empty `tests/imgcore_test.cpp` with `int main() { return 0; }` so the target builds; Task 1.2
  fills it.
- [ ] **Step 7: build.**

```bash
cmake -S <root>/imgcore -B $MAGPIE_DATA/build/imgcore -DCMAKE_BUILD_TYPE=Release
cmake --build $MAGPIE_DATA/build/imgcore -j && ctest --test-dir $MAGPIE_DATA/build/imgcore --output-on-failure
```

Expected: builds; `imgcore_test` passes.

- [ ] **Step 8: LICENSE** is the full GNU LGPL v2.1 text; each source file carries `Copyright (c) 2026 the magpie-image-viewer authors` and the SPDX line. README states the
  purpose (one paragraph), the consumer snippet from Task 3.1 Step 2 and the formatting rule.
- [ ] **Step 9: commit.**

```bash
git add CMakeLists.txt cmake/imgcore_helpers.cmake include/imgcore/imgcore.h tests/c_header_test.c \
        tests/imgcore_test.cpp LICENSE README.md .gitignore
git commit -m "imgcore: C image types, INTERFACE target and FP helpers"
```

### Task 1.2: C++ layer (errors, api_guard, Box, ImageView)

**Files:**
- Create: `include/imgcore/error.hpp`, `include/imgcore/view.hpp`, `include/imgcore/imgcore.hpp`
- Modify: `tests/imgcore_test.cpp`

**Interfaces:**
- Consumes: `imgcore.h` (Task 1.1).
- Produces: `ic::error(ic_status, std::string)`, `ic::last_error()`, `ic::set_error(const char*)`,
  `ic::clear_error()`, `template <class F> ic_status ic::api_guard(F&&) noexcept`, `ic::Box`,
  `ic::ImageView<T>` with `from(const ic_image*, ic_layout)`, `row(y)`, `at(x, y)`, `crop(Box)`.

- [ ] **Step 1: write the failing tests in `tests/imgcore_test.cpp`.**

```cpp
// SPDX-License-Identifier: LGPL-2.1-or-later
#include "imgcore/imgcore.hpp"
#include <cstdio>
#include <cstring>
#include <new>
#include <stdexcept>
#include <thread>
#include <vector>

static int failures = 0;
#define CHECK(c)                                                                                                       \
    do {                                                                                                               \
        if (!(c)) {                                                                                                    \
            std::printf("FAIL %s:%d %s\n", __FILE__, __LINE__, #c);                                                    \
            failures++;                                                                                                \
        }                                                                                                              \
    } while (0)

static void test_guard()
{
    CHECK(ic::api_guard([] { return IC_OK; }) == IC_OK);
    CHECK(std::strcmp(ic::last_error(), "") == 0);
    CHECK(ic::api_guard([]() -> ic_status { throw ic::error(IC_E_ARG, "box is empty"); }) == IC_E_ARG);
    CHECK(std::strcmp(ic::last_error(), "box is empty") == 0);
    CHECK(ic::api_guard([]() -> ic_status { throw std::bad_alloc(); }) == IC_E_NOMEM);
    CHECK(ic::api_guard([]() -> ic_status { throw std::runtime_error("x"); }) == IC_E_INTERNAL);
    CHECK(ic::api_guard([]() -> ic_status { throw 3; }) == IC_E_INTERNAL);
    // the message is per thread
    ic::set_error("main");
    std::thread([] { CHECK(std::strcmp(ic::last_error(), "") == 0); }).join();
    CHECK(std::strcmp(ic::last_error(), "main") == 0);
}

static void test_box()
{
    ic::Box b{2, 3, 10, 7};
    CHECK(b.width() == 8 && b.height() == 4 && !b.empty());
    CHECK(b.clip(5, 5).x1 == 5 && b.clip(5, 5).y1 == 5);
    CHECK((ic::Box{4, 4, 4, 9}).empty());
    CHECK(b.intersect(ic::Box{0, 0, 3, 4}).width() == 1);
    ic_box c = b;
    CHECK(c.x0 == 2 && c.y1 == 7);
}

static void test_view()
{
    std::vector<float> px(6 * 4);
    for (size_t i = 0; i < px.size(); i++) px[i] = (float)i;
    ic_image im{px.data(), 5, 4, 6, IC_F32, IC_GREY}; // stride 6 > width 5
    auto v = ic::ImageView<const float>::from(&im, IC_GREY);
    CHECK(v.at(1, 2) == 13.f);
    auto c = v.crop(ic::Box{1, 1, 3, 3});
    CHECK(c.width == 2 && c.height == 2 && c.at(0, 0) == 7.f);
    ic_image bad = im;
    bad.pixel = IC_U8;
    bool threw = false;
    try {
        ic::ImageView<const float>::from(&bad, IC_GREY);
    } catch (const ic::error &e) {
        threw = e.status() == IC_E_ARG;
    }
    CHECK(threw);
    // negative stride: a bottom-up view of the same rows
    ic_image up{px.data() + 3 * 6, 5, 4, -6, IC_F32, IC_GREY};
    CHECK(ic::ImageView<const float>::from(&up, IC_GREY).at(0, 0) == 18.f);
}

int main()
{
    test_guard();
    test_box();
    test_view();
    std::printf(failures ? "imgcore_test: %d failures\n" : "imgcore_test: ok\n", failures);
    return failures ? 1 : 0;
}
```

- [ ] **Step 2:** Build. Expected: compile errors (`imgcore/imgcore.hpp` not found).
- [ ] **Step 3: write `include/imgcore/error.hpp`.**

```cpp
// SPDX-License-Identifier: LGPL-2.1-or-later
// Errors at the C boundary. A library throws ic::error (or lets std::bad_alloc escape) inside api_guard; the guard
// turns it into an ic_status and keeps the message for <lib>_last_error(). The slot is an inline function's
// thread_local: with hidden visibility (imgcore_library_defaults) each shared library has its own.
#pragma once
#include "imgcore/imgcore.h"
#include <exception>
#include <new>
#include <stdexcept>
#include <string>

namespace ic {

class error : public std::runtime_error {
  public:
    error(ic_status s, const std::string &msg) : std::runtime_error(msg), s_(s) {}
    ic_status status() const { return s_; }

  private:
    ic_status s_;
};

namespace detail {
inline std::string &error_slot()
{
    thread_local std::string s;
    return s;
}
} // namespace detail

inline const char *last_error() { return detail::error_slot().c_str(); }
inline void set_error(const char *msg) { detail::error_slot() = msg ? msg : ""; }
inline void clear_error() { detail::error_slot().clear(); }

// Throws ic::error(IC_E_ARG, msg) when cond is false.
inline void require(bool cond, const char *msg)
{
    if (!cond) throw error(IC_E_ARG, msg);
}

template <class F> ic_status api_guard(F &&f) noexcept
{
    try {
        const ic_status s = f();
        if (s == IC_OK) clear_error();
        return s;
    } catch (const error &e) {
        set_error(e.what());
        return e.status();
    } catch (const std::bad_alloc &) {
        set_error("out of memory");
        return IC_E_NOMEM;
    } catch (const std::exception &e) {
        set_error(e.what());
        return IC_E_INTERNAL;
    } catch (...) {
        set_error("unknown exception");
        return IC_E_INTERNAL;
    }
}

} // namespace ic
```

- [ ] **Step 4: write `include/imgcore/view.hpp`.**

```cpp
// SPDX-License-Identifier: LGPL-2.1-or-later
// Box and ImageView: typed, non-owning views over ic_image. Bounds are checked by assert in debug builds only.
#pragma once
#include "imgcore/error.hpp"
#include "imgcore/imgcore.h"
#include <algorithm>
#include <cassert>
#include <cstdint>
#include <type_traits>

namespace ic {

struct Box {
    int32_t x0 = 0, y0 = 0, x1 = 0, y1 = 0;
    Box() = default;
    Box(int32_t a, int32_t b, int32_t c, int32_t d) : x0(a), y0(b), x1(c), y1(d) {}
    Box(const ic_box &b) : x0(b.x0), y0(b.y0), x1(b.x1), y1(b.y1) {}
    operator ic_box() const { return ic_box{x0, y0, x1, y1}; }
    int32_t width() const { return x1 > x0 ? x1 - x0 : 0; }
    int32_t height() const { return y1 > y0 ? y1 - y0 : 0; }
    bool empty() const { return width() == 0 || height() == 0; }
    Box clip(int32_t w, int32_t h) const { return intersect(Box{0, 0, w, h}); }
    Box intersect(const Box &o) const
    {
        return Box{std::max(x0, o.x0), std::max(y0, o.y0), std::min(x1, o.x1), std::min(y1, o.y1)};
    }
};

template <class T> struct pixel_of;
template <> struct pixel_of<uint8_t> {
    static constexpr ic_pixel value = IC_U8;
};
template <> struct pixel_of<uint16_t> {
    static constexpr ic_pixel value = IC_U16;
};
template <> struct pixel_of<float> {
    static constexpr ic_pixel value = IC_F32;
};

template <class T> struct ImageView {
    using elem = std::remove_const_t<T>;
    T *data = nullptr;
    int32_t width = 0, height = 0;
    ptrdiff_t stride = 0; // elements

    // Checks pointer, size, pixel type and layout; throws ic::error(IC_E_ARG) on a mismatch.
    static ImageView from(const ic_image *im, ic_layout layout)
    {
        require(im && im->data, "image is null");
        require(im->width > 0 && im->height > 0, "image size must be positive");
        require(im->pixel == pixel_of<elem>::value, "image has the wrong pixel type");
        require(im->layout == layout, "image has the wrong layout");
        const ptrdiff_t row = (ptrdiff_t)im->width * (layout == IC_RGB8 ? 3 : 1);
        require(im->stride >= row || im->stride <= -row, "image stride is smaller than a row");
        return ImageView{static_cast<T *>(im->data), im->width, im->height, im->stride};
    }
    T *row(int32_t y) const
    {
        assert(y >= 0 && y < height);
        return data + (ptrdiff_t)y * stride;
    }
    T &at(int32_t x, int32_t y) const
    {
        assert(x >= 0 && x < width);
        return row(y)[x];
    }
    ImageView crop(const Box &b) const
    {
        assert(b.x0 >= 0 && b.y0 >= 0 && b.x1 <= width && b.y1 <= height && !b.empty());
        return ImageView{row(b.y0) + b.x0, b.width(), b.height(), stride};
    }
};

} // namespace ic
```

- [ ] **Step 5: write `include/imgcore/imgcore.hpp`** (umbrella; `pool.hpp` and `isa.hpp` join it in Tasks 1.3, 1.4).

```cpp
// SPDX-License-Identifier: LGPL-2.1-or-later
#pragma once
#include "imgcore/error.hpp"
#include "imgcore/imgcore.h"
#include "imgcore/view.hpp"
```

- [ ] **Step 6:** Build and run `ctest`. Expected: `imgcore_test: ok`, also with `-DCMAKE_BUILD_TYPE=Debug` and
  `-DCMAKE_CXX_FLAGS=-fsanitize=address,undefined` in a second build folder.
- [ ] **Step 7: commit** `git add include/imgcore/error.hpp include/imgcore/view.hpp include/imgcore/imgcore.hpp
  tests/imgcore_test.cpp` with message "imgcore: error slot, api_guard, Box and ImageView".

### Task 1.3: persistent thread pool

**Files:**
- Create: `include/imgcore/pool.hpp`
- Modify: `include/imgcore/imgcore.hpp` (add the include), `tests/imgcore_test.cpp`

**Interfaces:**
- Consumes: nothing beyond the standard library.
- Produces: `class ic::Pool` (same contract as sharplib `src/par.h`: `run(ntasks, fn)` calls `fn(task, worker)`,
  worker 0 is the caller), plus `run(ntasks, fn, max_workers)`; `int ic::resolve_threads(int threads, int cap)`;
  `void ic::parallel_for(int threads, int ntasks, const std::function<void(int, int)> &fn)`.

Design (copy into the header comment):
- `resolve_threads(threads, cap)`: `threads <= 0` gives `min(hardware_concurrency, cap)`; otherwise
  `min(threads, cap)`; never below 1. `cap <= 0` means no cap beyond 64.
- `parallel_for(threads, ntasks, fn)`: workers used = `resolve_threads(threads, 0)`. If that is 1, or `ntasks <= 1`,
  or the call comes from a pool worker (nested), it runs every task on the caller. Otherwise it tries to take the
  shared pool (`try_lock` on a run mutex). If the shared pool is busy with another caller's job, it falls back to a
  temporary `Pool` of the same size, which is what the libraries do today, so two concurrent magpie threads never
  wait for each other and never deadlock.
- The shared pool has `min(hardware_concurrency, 64)` threads, created on first use, kept for the life of the
  process. A run with `max_workers = n` lets only workers `0 .. n - 1` take tasks, so per-worker scratch sized `n`
  stays valid and results do not depend on the machine's core count.

- [ ] **Step 1: add the failing tests** (append to `tests/imgcore_test.cpp` and call `test_pool()` from `main`).

```cpp
static void test_pool()
{
    CHECK(ic::resolve_threads(1, 0) == 1);
    CHECK(ic::resolve_threads(3, 2) == 2);
    CHECK(ic::resolve_threads(0, 4) >= 1 && ic::resolve_threads(0, 4) <= 4);
    for (int threads : {0, 1, 2, 3, 8}) {
        std::vector<int> out(1000, -1), worker_ok(1000, 0);
        const int n = ic::resolve_threads(threads, 0);
        ic::parallel_for(threads, 1000, [&](int t, int w) {
            out[t] = t * 2;
            worker_ok[t] = w >= 0 && w < n;
        });
        for (int t = 0; t < 1000; t++) CHECK(out[t] == t * 2 && worker_ok[t]);
    }
    // nested calls run serially instead of deadlocking
    std::vector<int> sum(8, 0);
    ic::parallel_for(4, 8, [&](int t, int) { ic::parallel_for(4, 10, [&](int, int) { sum[t]++; }); });
    for (int s : sum) CHECK(s == 10);
    // two callers at once both finish
    std::vector<int> a(500, 0), b(500, 0);
    std::thread th([&] { ic::parallel_for(4, 500, [&](int t, int) { a[t] = 1; }); });
    ic::parallel_for(4, 500, [&](int t, int) { b[t] = 1; });
    th.join();
    for (int t = 0; t < 500; t++) CHECK(a[t] == 1 && b[t] == 1);
    // an exception from a task reaches the caller after all tasks stop
    bool caught = false;
    try {
        ic::parallel_for(4, 100, [&](int t, int) {
            if (t == 37) throw ic::error(IC_E_ARG, "task 37");
        });
    } catch (const ic::error &e) {
        caught = e.status() == IC_E_ARG;
    }
    CHECK(caught);
}
```

- [ ] **Step 2:** Build. Expected: compile errors (`ic::parallel_for` undeclared).
- [ ] **Step 3: write `include/imgcore/pool.hpp`.** Start from a verbatim copy of `sharplib/src/par.h` (112 lines,
  namespace `sharp_par` becomes `ic`, licence line becomes LGPL-2.1-or-later, which the author of both files may do), then make
  these changes:

```cpp
// in class Pool, public:
    void run(int ntasks, const std::function<void(int, int)> &fn) { run(ntasks, fn, n_); }
    void run(int ntasks, const std::function<void(int, int)> &fn, int max_workers)
    {
        if (ntasks <= 0) return;
        const int lim = max_workers < 1 ? 1 : (max_workers > n_ ? n_ : max_workers);
        if (lim == 1 || ntasks == 1) {
            for (int i = 0; i < ntasks; i++) fn(i, 0);
            return;
        }
        {
            std::lock_guard<std::mutex> lk(m_);
            fn_ = &fn;
            total_ = ntasks;
            limit_ = lim;
            next_.store(0);
            active_ = n_ - 1;
            err_ = nullptr;
            gen_++;
        }
        cv_.notify_all();
        work(0);
        std::unique_lock<std::mutex> lk(m_);
        done_.wait(lk, [&] { return active_ == 0; });
        fn_ = nullptr;
        if (err_) std::rethrow_exception(err_);
    }
// in work(int worker), first line:
        if (worker >= limit_) return; // this run uses fewer workers
// in loop(int worker), before calling work(worker):
        detail::in_worker() = true;
// new member:
    int limit_ = 1;
```

  Below the class, add:

```cpp
namespace detail {
inline bool &in_worker()
{
    thread_local bool w = false;
    return w;
}
inline int hardware_threads()
{
    const unsigned h = std::thread::hardware_concurrency();
    return h == 0 ? 1 : (h > 64 ? 64 : (int)h);
}
struct Shared {
    std::mutex busy;
    Pool pool{hardware_threads()};
};
inline Shared &shared()
{
    static Shared s; // created on first use, joined at process exit
    return s;
}
} // namespace detail

inline int resolve_threads(int threads, int cap)
{
    int n = threads <= 0 ? detail::hardware_threads() : threads;
    if (cap > 0 && n > cap) n = cap;
    if (n > 64) n = 64;
    return n < 1 ? 1 : n;
}

// Runs fn(task, worker) for task 0 .. ntasks - 1 with up to resolve_threads(threads, 0) workers (worker < that
// count). Nested calls and threads == 1 run on the caller. A second concurrent caller gets a temporary pool.
inline void parallel_for(int threads, int ntasks, const std::function<void(int, int)> &fn)
{
    const int n = resolve_threads(threads, 0);
    if (n == 1 || ntasks <= 1 || detail::in_worker()) {
        for (int i = 0; i < ntasks; i++) fn(i, 0);
        return;
    }
    detail::Shared &s = detail::shared();
    std::unique_lock<std::mutex> lk(s.busy, std::try_to_lock);
    if (lk.owns_lock()) {
        s.pool.run(ntasks, fn, n);
        return;
    }
    Pool tmp(n);
    tmp.run(ntasks, fn);
}
```

  Note on the nested rule: `in_worker()` is true on pool worker threads only. A task that runs on the caller thread
  (worker 0) and calls `parallel_for` again finds the shared pool locked by its own outer call and gets a temporary
  pool, which is correct, only slower; document that nested parallelism is not a goal.
- [ ] **Step 4:** Add `#include "imgcore/pool.hpp"` to `imgcore.hpp`. Build, run `ctest`; run once more under
  `-fsanitize=thread` in a separate build folder. Expected: `imgcore_test: ok`, no TSan report.
- [ ] **Step 5: commit** "imgcore: persistent thread pool and parallel_for (from sharplib par.h)".

### Task 1.4: ISA detection

**Files:**
- Create: `include/imgcore/isa.hpp`
- Modify: `include/imgcore/imgcore.hpp`, `tests/imgcore_test.cpp`

**Interfaces:**
- Produces: `enum class ic::Isa { scalar = 0, avx2 = 1, avx512 = 2, neon = 3 }`, `bool ic::isa_available(Isa)`,
  `Isa ic::best_isa()`, `const char *ic::isa_name(Isa)`.

- [ ] **Step 1: read `sharplib/src/sharp.cpp` lines 55 to 162** (section "CPU detection"). Move its cpuid / xgetbv
  helpers and the availability logic verbatim into `isa.hpp` as inline functions in namespace `ic`. Keep the
  numeric values of sharplib's `SHARP_ISA_*` constants for the enum so `sharp_set_isa()` keeps its meaning. Keep
  the `SHARP_ISA` environment override in sharplib (it is sharplib policy), not in imgcore.
- [ ] **Step 2: test.**

```cpp
static void test_isa()
{
    CHECK(ic::isa_available(ic::Isa::scalar));
    CHECK(ic::isa_available(ic::best_isa()));
    CHECK(std::strcmp(ic::isa_name(ic::Isa::scalar), "scalar") == 0);
}
```

- [ ] **Step 3:** Build, run. Expected: ok. Compare `ic::isa_name(ic::best_isa())` with
  `python -c "import ctypes; l=ctypes.CDLL('$MAGPIE_DATA/build/ref/sharplib/libsharp.so'); l.sharp_isa_name.restype=ctypes.c_char_p; print(l.sharp_isa_name(l.sharp_get_isa()))"`;
  both must name the same path.
- [ ] **Step 4: commit** "imgcore: ISA detection (moved from sharplib)".

### Task 1.5: formatting files and the hook

**Files:**
- Create: `.clang-format` (copy of `sharplib/.clang-format`, 33 lines), `.editorconfig`, `requirements-dev.txt`,
  `tools/hooks/pre-commit`, `tools/install_hooks.py`, `CONTRIBUTING.md`

- [ ] **Step 1:** Copy `sharplib/.clang-format` verbatim, `sharplib/tools/install_hooks.py` verbatim and
  `sharplib/tools/hooks/pre-commit` (176 lines). Copy `requirements-dev.txt` from sharplib (it pins clang-format and
  ruff).
- [ ] **Step 2: add the canonical-copy check to the hook** (in every repository's copy, so the hook file itself is
  identical in imgcore, sharplib and crxfast). Add after `check_c(...)` in `main()`:

```python
def check_format_copy(root, problems, warnings):
    """sharplib and crxfast carry a copy of imgcore's .clang-format; it must not drift"""
    if os.path.basename(root) == 'imgcore' or not os.path.exists(os.path.join(root, '.clang-format')):
        return
    canon = os.environ.get('IMGCORE_DIR') or os.path.join(os.path.dirname(root), 'imgcore')
    ref = os.path.join(canon, '.clang-format')
    if not os.path.exists(ref):
        warnings.append(f'{ref} not found, so .clang-format was not compared with the canonical copy '
                        '(set IMGCORE_DIR to the imgcore checkout).')
        return
    with open(ref, 'rb') as a, open(os.path.join(root, '.clang-format'), 'rb') as b:
        if a.read() != b.read():
            problems.append(('.clang-format', ['.clang-format'], f'cp {ref} .clang-format'))
```

  Match the `problems` tuple shape the hook already uses for its other checks (label, files, fix command); read the
  existing `check_c` before writing this, and adapt the names if they differ.
- [ ] **Step 3:** `CONTRIBUTING.md`: "Code style" section naming clang-format (pinned version from
  `requirements-dev.txt`), the hook, `python tools/install_hooks.py`, and the rule that `.clang-format` is canonical
  here and copied to sharplib and crxfast.
- [ ] **Step 4:** Run `clang-format --dry-run -Werror include/imgcore/*.h* tests/*` and fix any finding with
  `clang-format -i`.
- [ ] **Step 5: commit** "imgcore: canonical .clang-format and pre-commit hook". Do not run `install_hooks.py`; the user
  does.
- [ ] **Step 6 (user, outside the agents):** create `github.com/magpie-image-viewer/imgcore` and push `main`. Until
  then every consumer build uses `-DFETCHCONTENT_SOURCE_DIR_IMGCORE=<root>/imgcore`. Record the commit to pin in the
  handoff note.

---

## Phase 2: reference outputs and format-only commits

### Task 2.1: sharplib parity tool and reference outputs

**Files (sharplib, branch `parity`):**
- Create: `tools/parity.py`, `tools/parity_cases.py`
- Read for reuse: `tools/pdiff_parity.py`, `tools/_paths.py`

**Interfaces:**
- Produces: `python tools/parity.py record --lib <path to libsharp.so> [--isa scalar|avx2|avx512|all]` and
  `python tools/parity.py check --lib <path> [--isa ...]`. Exit 0 when every case matches; prints one line per case
  `OK <case> <isa>` or `DIFF <case> <isa> <field> max_abs=<x> max_rel=<y> n=<count>`.
- The adapter layer: `ADAPTERS[abi] = module` with one function per case, so the same cases run against ABI 3 now and
  ABI 4 later (Task 4.6 adds the ABI 4 adapter).

- [ ] **Step 1: the case list** (`tools/parity_cases.py`). Inputs come from `$MAGPIE_DATA/testsets/f100` (first 12
  files by name) and their embedded JPEGs; boxes are the AF boxes magpie writes for those frames (read them once from
  a magpie `af_field.py` run into `$MAGPIE_DATA/parity/inputs.json`; Task 2.3 makes that run). Cases:
  - `measure_u8`, `measure_f32`: preview luma of each frame, its AF box, its ISO. Output: every field of
    `sharp_features`.
  - `measure_jpeg`, `jpeg_size`, `jpeg_luma_u8`: the embedded JPEG bytes. Output: features, size, luma crop bytes.
  - `measure_cr3`, `cr3_jpeg`, `measure_cr3_batch` (threads 1 and 4): paths. Output: features, JPEG bytes hash.
  - `measure_debug_u8`, `measure_debug_f32`: debug maps (every array).
  - `subject_rgb`, `subject_rgb_seeded`, `subject_rgb_hybrid`, `subject_dfx_rgb`: preview RGB. Output: mask, box.
  - `measure_mask_u8`, `mask_debug_u8`, `mask_ex_u8`: luma plus the subject mask from the case above.
  - `raw_noise_table`, `raw_noise_a`, `raw_ob_variance`, `raw_lum_features`, `raw_denoise_grey`: the CFA plane of a
    1024 x 1024 window decoded with the reference crxfast (`decode_window`).
  - `track_match`, `track_peaks`, `motion_mh`: consecutive previews of the pan burst R52_0142 onwards in
    `<burst-copies>/101EOSR5` (first 6 frames).
  - `klt_*`, `pdiff_*`: the same 6 frames through open, push, finish, get, map, residual, close. Reuse the frame
    preparation of `tools/pdiff_parity.py`.
  - `crawl_at`, `crawl_at_dfx`, `defocus_map_u8`, `defocus_cue_default`: one frame each with its AF box.
  - `model_get`, `classify`, `band_name` (every level), `*_params_default`: the constants.
- [ ] **Step 2: the tool** (`tools/parity.py`). Write it as below; each case function lives in
  `tools/parity_cases.py` and returns a dict `{field_name: numpy array or bytes or number}`.

```python
#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Parity check of sharplib builds: records every export's outputs on a fixed input set, then compares a new build
byte for byte. Reference files go to $MAGPIE_DATA/parity/sharplib/, never into the repository.

    python tools/parity.py record --lib <ref build>/libsharp.so --isa all
    python tools/parity.py check  --lib <new build>/libsharp.so --isa all
"""

import argparse
import ctypes as C
import hashlib
import json
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import parity_cases  # noqa: E402

ISAS = {'scalar': 0, 'avx2': 1, 'avx512': 2}


def store():
    root = os.environ.get('MAGPIE_DATA')
    if not root:
        sys.exit('set MAGPIE_DATA (the reference outputs live in $MAGPIE_DATA/parity/sharplib)')
    d = os.path.join(root, 'parity', 'sharplib')
    os.makedirs(d, exist_ok=True)
    return d


def load(path):
    lib = C.CDLL(path)
    abi = lib.sharp_abi_version() if hasattr(lib, 'sharp_abi_version') else lib.sharp_version()
    return lib, abi


def set_isa(lib, abi, isa):
    if not lib.sharp_isa_available(ISAS[isa]):
        return False
    r = lib.sharp_set_isa(ISAS[isa])
    if (abi >= 4 and r != 0) or (abi < 4 and r != ISAS[isa]):
        sys.exit(f'sharp_set_isa({isa}) failed: {r}')
    return True


def flat(out):
    """case output dict -> {name: np.ndarray} (bytes become uint8 arrays, numbers 0-d arrays)"""
    res = {}
    for k, v in out.items():
        if isinstance(v, (bytes, bytearray)):
            v = np.frombuffer(bytes(v), np.uint8)
        res[k] = np.asarray(v)
    return res


def compare(ref, new):
    """-> list of (field, max_abs, max_rel, n_diff) for fields that differ"""
    bad = []
    for k in sorted(set(ref) | set(new)):
        if k not in ref or k not in new:
            bad.append((k, float('nan'), float('nan'), -1))
            continue
        a, b = ref[k], new[k]
        if a.shape != b.shape or a.dtype != b.dtype:
            bad.append((k, float('nan'), float('nan'), -1))
        elif a.tobytes() != b.tobytes():
            d = np.abs(a.astype(np.float64) - b.astype(np.float64))
            den = np.maximum(np.abs(a.astype(np.float64)), 1e-12)
            bad.append((k, float(np.nanmax(d)), float(np.nanmax(d / den)), int(np.count_nonzero(d))))
    return bad


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('mode', choices=['record', 'check'])
    ap.add_argument('--lib', required=True)
    ap.add_argument('--isa', default='all', choices=['all', *ISAS])
    ap.add_argument('--case', default='', help='run only cases whose name starts with this')
    a = ap.parse_args()
    lib, abi = load(a.lib)
    adapter = parity_cases.adapter(abi)
    d = store()
    manifest_path = os.path.join(d, 'manifest.json')
    manifest = json.load(open(manifest_path)) if os.path.exists(manifest_path) else {}
    isas = list(ISAS) if a.isa == 'all' else [a.isa]
    failed = 0
    for isa in isas:
        if not set_isa(lib, abi, isa):
            print(f'SKIP {isa} (not available on this CPU)')
            continue
        for name, fn in parity_cases.CASES:
            if not name.startswith(a.case):
                continue
            out = flat(fn(adapter, lib))
            f = os.path.join(d, f'{name}.{isa}.npz')
            if a.mode == 'record':
                np.savez_compressed(f, **out)
                manifest[f'{name}.{isa}'] = hashlib.sha256(b''.join(v.tobytes() for v in out.values())).hexdigest()
                print(f'REC {name} {isa}')
                continue
            ref = dict(np.load(f))
            bad = compare(ref, out)
            for k, mx, rel, n in bad:
                print(f'DIFF {name} {isa} {k} max_abs={mx:.6g} max_rel={rel:.6g} n={n}')
            failed += bool(bad)
            if not bad:
                print(f'OK {name} {isa}')
    if a.mode == 'record':
        json.dump(manifest, open(manifest_path, 'w'), indent=1, sort_keys=True)
    sys.exit(1 if failed else 0)


if __name__ == '__main__':
    main()
```

  `parity_cases.py` holds `CASES = [(name, fn), ...]` and `adapter(abi)` returning an object whose methods wrap the
  exports of that ABI with numpy in and numpy out (for ABI 3: `measure(img_u8_or_f32, box, iso) -> dict`,
  `jpeg_luma(jpeg, box) -> ndarray`, and so on, one per export in the Step 1 list). The case functions call only the
  adapter, never `lib` directly, so Task 4.6 adds an ABI 4 adapter with the same method names and the cases do not
  change. Inputs are loaded once and cached in `$MAGPIE_DATA/parity/inputs/`.
- [ ] **Step 3:** Record with the reference build:
  `python tools/parity.py record --lib $MAGPIE_DATA/build/ref/sharplib/libsharp.so --isa all`.
  Expected: one `REC` line per case and ISA.
- [ ] **Step 4:** Check the same build against itself: `python tools/parity.py check --lib ... --isa all`.
  Expected: only `OK` lines, exit 0. Run it twice to prove the outputs are deterministic (threaded cases included);
  a case that differs between two runs of the same build is a determinism bug: stop and report it.
- [ ] **Step 5: commit** on sharplib branch `parity`: `tools/parity.py`, `tools/parity_cases.py`, message
  "tools: parity check of every export against recorded reference outputs".

### Task 2.2: crxfast parity tool and reference outputs

**Files (crxfast, branch `parity`, cut from crxfast `main`):**
- Create: `tools/parity.py`
- Read for reuse: `tools/compare_crops.py`, `tools/window_all.py`, `python/crxfast.py`

- [ ] **Step 1:** Same structure as Task 2.1, with `$MAGPIE_DATA/parity/crxfast/` as the store. Cases, on the first
  12 files of f100 plus 2 frames of the pan burst:
  - `info`: every field of `crxfast_info` (as a dict of arrays).
  - `window`: four windows per file (centre 512 x 512, top-left corner 256 x 256, bottom edge 1024 x 64, the AF box
    rounded to even), `plane_mask` 15 and 1, `threads` 1 and 4, `guard` 0; plus `last_rows` after each.
  - `full`: `decode_full` with plane_mask 15, threads 4, on 3 files.
  - `errors`: open of a missing path and of a non-CR3 file (a JPEG): the status code only.
- [ ] **Step 2:** ISA levels for crxfast are build-time (`CRXFAST_MARCH`). Build the reference twice
  (`-DCRXFAST_MARCH=x86-64-v3` and default) and record with `--tag v3` and `--tag default` instead of `--isa`.
- [ ] **Step 3:** Record and self-check as in Task 2.1 Steps 3 and 4.
- [ ] **Step 4: commit** "tools: parity check of the decoder against recorded reference outputs".

### Task 2.3: magpie end-to-end baseline

**Files:** none tracked. Output in `$MAGPIE_DATA/parity/magpie/`.

- [ ] **Step 1:** With the current magpie main and the current libraries (the user's builds are fine for reading; do
  not rebuild them):

```bash
python af_field.py $MAGPIE_DATA/testsets/f100 --out $MAGPIE_DATA/parity/magpie/f100-base
python af_field.py $MAGPIE_DATA/testsets/f300 --out $MAGPIE_DATA/parity/magpie/f300-base
```

- [ ] **Step 2:** Write the helper `$MAGPIE_DATA/parity/magpie/frames_diff.py` (scratch, not tracked) that compares
  two `frames.csv` files with the timing columns dropped and a column-rename map applied:

```python
# standard library only (magpie rule 7: no pandas dependency needed for this)
import csv
import sys

TIMING = {'raw_ms', 'lib_ms'}  # check the header of frames.csv for every timing column and add it here
RENAME = {'fa_band': 'fa_level'}  # extend with every renamed column from Task 5.3


def norm(p):
    with open(p, newline='') as f:
        rows = [{RENAME.get(k, k): v for k, v in r.items() if k not in TIMING} for r in csv.DictReader(f)]
    return {r['file']: r for r in rows}


a, b = norm(sys.argv[1]), norm(sys.argv[2])
if set(a) != set(b):
    sys.exit(f'file lists differ: {sorted(set(a) ^ set(b))[:10]}')
cols, bad_rows = set(), 0
for k in a:
    if set(a[k]) != set(b[k]):
        sys.exit(f'columns differ: {set(a[k]) ^ set(b[k])}')
    d = [c for c in a[k] if a[k][c] != b[k][c]]
    cols.update(d)
    bad_rows += bool(d)
print('identical' if not cols else f'differs in: {sorted(cols)} rows {bad_rows}')
sys.exit(1 if cols else 0)
```

- [ ] **Step 3:** Record the AF boxes, ISOs and file list for Tasks 2.1 and 2.2 into
  `$MAGPIE_DATA/parity/inputs.json` from `f100-base/frames.csv` (first 12 rows by file name).

### Task 2.4: format-only commits

**Files:** sharplib (branch `fmt-check`), crxfast (branch `fmt`).

- [ ] **Step 1 (sharplib):** sharplib is already formatted with this `.clang-format`. Copy imgcore's hook into
  `tools/hooks/pre-commit` (the copy check from Task 1.5 is new), run
  `clang-format --dry-run -Werror $(git ls-files '*.cpp' '*.h' '*.inl' '*.c' | grep -v third_party)` and fix
  anything it reports. Add `src/third_party/.clang-format` with `DisableFormat: true` and `SortIncludes: Never` if it
  is missing. Commit "Format: hook checks the canonical .clang-format".
- [ ] **Step 2 (crxfast):** Copy `.clang-format`, `.editorconfig`, `requirements-dev.txt`, `tools/hooks/pre-commit`,
  `tools/install_hooks.py` from imgcore. Decide the wavelet section (lines 1291 to 1752, "verbatim from LibRaw"):
  wrap it in `// clang-format off` / `// clang-format on` so it stays comparable with LibRaw. Commit
  "Format: add .clang-format, hook and install script".
- [ ] **Step 3 (crxfast):** Run `clang-format -i src/crxfast.cpp include/crxfast.h tools/*.cpp`. Build in
  `$MAGPIE_DATA/build/fmt/crxfast`, run `python tools/parity.py check --lib .../libcrxfast.so`. Expected: all OK.
  Commit "Format: apply clang-format to all files" with the body "No logic change; parity check passes".
- [ ] **Step 4 (both):** Python files: `ruff format --check tools python` and fix. Include in the format commit.
- [ ] **Step 5:** Merge `parity`, `fmt-check` and `fmt` into the respective `main` (check `git merge-base` first).

---

## Phase 3: crxfast on imgcore (crxfast branch `imgcore`)

Precondition: `r5m2-burst-shot-number` is merged into crxfast main (decided 2026-10-05; do it before Task 2.2 so the
parity reference includes its exports). The line numbers below are those of crxfast `main` before that merge (2867
lines); re-read the section banners (`grep -n "^// ===" src/crxfast.cpp` or the file's own banner style) after the
merge and shift the ranges. Its CTMD CameraInfo section becomes an extra module `src/ctmd.cpp` with header
`include/crxfast/ctmd.h`, and its exports follow the same ABI rules.

### Task 3.1: build on imgcore

**Files:** Modify `CMakeLists.txt` (142 lines).

- [ ] **Step 1:** Add near the top, after `project(...)`:

```cmake
include(FetchContent)
set(IMGCORE_GIT_TAG "bec5728bcc1299c776de3eadaacd711f862ecc71" CACHE STRING "imgcore commit to build against")
FetchContent_Declare(imgcore
  GIT_REPOSITORY https://github.com/magpie-image-viewer/imgcore.git
  GIT_TAG ${IMGCORE_GIT_TAG})
FetchContent_MakeAvailable(imgcore)
```

- [ ] **Step 2:** On the `crxfast` target: `imgcore_library_defaults(crxfast)` and `imgcore_strict_fp(crxfast)`. Keep
  `CRXFAST_MARCH` handling as it is.
- [ ] **Step 3:** Configure with `-DFETCHCONTENT_SOURCE_DIR_IMGCORE=<root>/imgcore`, build, run parity. Expected: all
  OK. Commit "Build: pull imgcore with FetchContent".

### Task 3.2: split `src/crxfast.cpp` into modules

**Files:** Create under `src/`: `internal.h`, `io.cpp`, `bitstream.cpp`, `linedec.cpp`, `wavelet.cpp`, `qstep.cpp`,
`header.cpp`, `plane.cpp`, `api.cpp`. Delete `src/crxfast.cpp`. Modify `CMakeLists.txt` source list.

Section map of `src/crxfast.cpp` on main and its destination:

- lines 1 to 70 (licence, includes, macros) go to `internal.h` (the shared includes, macros) and to the top of each
  `.cpp` (licence header, kept per file).
- 71 to 113 "portable bit helpers": `internal.h` (inline functions).
- 114 to 176 "file access": `io.cpp`, declarations in `internal.h`.
- 177 to 346 "bitstream": `bitstream.cpp` (hot inline readers stay inline in `internal.h` if they are called from other
  modules; check with the compiler: an undefined reference at link time means it must be inline).
- 347 to 362 "tables" and 363 to 472 "structures": `internal.h`.
- 473 to 1290 "line decoders": `linedec.cpp`.
- 1291 to 1752 "inverse 5/3 wavelet": `wavelet.cpp`, keeping its LibRaw derivation notice and the clang-format off
  markers.
- 1753 to 1910 "QP data": `qstep.cpp`.
- 1911 to 2213 "image description": `header.cpp`.
- 2214 to 2312 "handle": `internal.h` (struct) and `api.cpp` (open, close).
- 2313 to 2602 "per-decode plane state": `plane.cpp`.
- 2603 to end "public API": `api.cpp`.

Rules: move code, do not edit it. Functions that were `static` and are now called across modules lose `static` and
get a declaration in `internal.h` inside `namespace crx`. Hot paths that relied on inlining across what is now a
module boundary: compare `crxbench` timings before and after (Step 3); if a module boundary costs more than 2 %, move
that function into `internal.h` as `inline`.

- [ ] **Step 1:** Do the moves in one commit-sized change; build; `nm -D --defined-only libcrxfast.so | grep crxfast_`
  lists the same exports as before.
- [ ] **Step 2:** Parity check: all OK.
- [ ] **Step 3:** Speed: `crxbench` on 5 files of f100, 5 runs each, median, before (reference build) and after.
  Expected: within 2 %.
- [ ] **Step 4: commit** "Split crxfast.cpp into modules (no logic change)" with the parity and timing result in the
  body.

### Task 3.3: ABI 2

**Files:** Create `include/crxfast/crxfast.h` (the new public header; `include/crxfast.h` becomes a one-line include of
it for build scripts that use the old path), modify `src/api.cpp`, `src/plane.cpp` (threads), `tools/crxbench.cpp`,
`tools/crxmeta.cpp`, `python/crxfast.py`, `tools/parity.py` (add the ABI 2 adapter).

New public API (complete):

```c
/* SPDX-License-Identifier: LGPL-2.1-only */
#ifndef CRXFAST_CRXFAST_H
#define CRXFAST_CRXFAST_H
#include "imgcore/imgcore.h"
#include <stdint.h>

#define CRXFAST_ABI_VERSION 2
/* CRXFAST_API as before */

#ifdef __cplusplus
extern "C" {
#endif

typedef struct crxfast_handle crxfast_handle;
typedef struct crxfast_info { /* unchanged field list from ABI 1 */ } crxfast_info;

enum crxfast_struct { CRXFAST_STRUCT_INFO = 1 };

CRXFAST_API int32_t crxfast_abi_version(void);                /* 2 */
CRXFAST_API size_t crxfast_struct_size(int32_t id);           /* 0 for an unknown id */
CRXFAST_API const char *crxfast_last_error(void);
CRXFAST_API const char *crxfast_version(void);
CRXFAST_API const char *crxfast_isa(void);

CRXFAST_API ic_status crxfast_open(const char *path, crxfast_handle **out);
CRXFAST_API void crxfast_close(crxfast_handle *h);
CRXFAST_API ic_status crxfast_get_info(const crxfast_handle *h, crxfast_info *info);
/* Decodes the Bayer window *win (half-open, sensor coordinates, all even) into out: an IC_U16 IC_CFA_RGGB image of
 * at least win width x height; the window's pixel (x0, y0) lands at out (0, 0). plane_mask, threads (0 = all cores,
 * 1 = caller only, n = up to n), guard: as in ABI 1. */
CRXFAST_API ic_status crxfast_decode_window(crxfast_handle *h, const ic_box *win, int32_t plane_mask, int32_t threads,
                                           int32_t guard, ic_image *out);
CRXFAST_API ic_status crxfast_decode_full(crxfast_handle *h, int32_t plane_mask, int32_t threads, ic_image *out);
CRXFAST_API ic_status crxfast_last_rows(const crxfast_handle *h, int32_t *rs, int32_t *re);

#ifdef __cplusplus
}
#endif
#endif
```

Changes from ABI 1, all mechanical:
- `crxfast_open` returns a status and the handle through `out` (was: NULL on failure).
- `x0, y0, x1, y1` become `const ic_box *win`; `uint16_t *out, int out_stride` become `ic_image *out` (checked with
  `ic::ImageView<uint16_t>::from(out, IC_CFA_RGGB)`, plus a size check against the window).
- `threads`: ABI 1 treats 0 and 1 as single-threaded. ABI 2: 0 = automatic. The per-call `std::vector<std::thread>`
  at the three spawn sites (main-line 3133, 3181, 3198 on the branch; find them with `grep -n std::thread src/*.cpp`)
  become `ic::parallel_for(threads, ntasks, fn)`. The task split must stay the same (one task per subband stream,
  one per plane), so outputs stay identical.
- `crxfast_info_size()` becomes `crxfast_struct_size(CRXFAST_STRUCT_INFO)`.
- Every export body is `return ic::api_guard([&] { ...; return IC_OK; });`; internal error returns throw
  `ic::error(IC_E_IO | IC_E_FORMAT | IC_E_DECODE, msg)` with the same messages as today.

- [ ] **Step 1:** Write the ABI 2 adapter in `tools/parity.py` (same method names as the ABI 1 adapter). Run it
  against the current build: it must fail to load (no ABI 2 yet), proving the adapter is selected by ABI.
- [ ] **Step 2:** Implement the header and `api.cpp`; port `crxbench`, `crxmeta`.
- [ ] **Step 3:** Parity check through the ABI 2 adapter, threads 1 and 4: all OK. Error cases: missing file gives
  `IC_E_IO`, JPEG input gives `IC_E_FORMAT`, `crxfast_last_error()` non-empty.
- [ ] **Step 4:** `python/crxfast.py`: move onto the new signatures (its `ic_image` and `ic_box` mirrors are a copy of
  magpie's `field/imgapi.py` from Task 5.1, kept identical; note that in a comment at the top).
- [ ] **Step 5: commit** "ABI 2: imgcore types, status returns, shared thread pool" (body: parity result, export list
  diff).

### Task 3.4: replace LibRaw's container parsing (separate commit, may be dropped)

**Files:** Modify `src/header.cpp`, `src/api.cpp`, `CMakeLists.txt`; create `src/cr3box.cpp`, `src/colordata.cpp`.

- [ ] **Step 1: audit the fields.** List where each `crxfast_info` field comes from in LibRaw (`open_file`), and which
  consumers read it: magpie `field/rawcrop.py` reads `cleft, ctop, cwidth, cheight, left_margin, cfa_layout,
  canon_black, canon_white, cam_mul, cam_xyz, nplanes, tiles_x, tiles_y` and more (lines 88 to 113, 267 to 289).
  `cam_xyz` comes from LibRaw's per-model `adobe_coeff` table, not from the file.
- [ ] **Step 2: microbenchmark first.** Time `crxfast_open` alone (100 opens over f100, warm cache): LibRaw path
  today. Expected about 3 ms each. If below 1 ms, stop: report that LibRaw's cost is not worth the change and drop
  this task.
- [ ] **Step 3:** Implement `cr3box.cpp`: ISO-BMFF walk (`ftyp`, `moov`, `uuid` Canon boxes `CMT1` to `CMT4`, `CRAW`,
  `CMP1`, `trak`/`stsz`/`co64` of the raw track), TIFF IFD reader for CMT1 (EXIF) and CMT3 (makernotes:
  `ChannelBlackLevel`, `NormalWhiteLevel`, `WB_RGGBLevelsAsShot` for `cam_mul`, `SensorInfo` for the crops). Read
  `sharplib/src/sharp.cpp` lines 680 to 852 (its CR3 box walker) and reuse its structure.
- [ ] **Step 4:** `colordata.cpp`: the `cam_xyz` rows (LibRaw `adobe_coeff`, divided by 10000) for the Canon models in
  the test data plus the current EOS R line, with LibRaw's notice; `rgb_cam` and `pre_mul` derived exactly as LibRaw's
  `cam_xyz_coeff()` does. An unknown model: `IC_E_FORMAT` with "camera model <name> has no colour data".
- [ ] **Step 5:** Parity: `info` case identical for every file, pixel cases identical. Also run on 5 CR3s from another
  body if any are in `<root>/../rawsamples` (read only).
- [ ] **Step 6:** Remove the LibRaw `FetchContent` block, `crxfast_libraw` target and `LIBRAW_*` cache variables. Update
  `NOTICE.md` and the header comment. Build time before and after; open time before and after.
- [ ] **Step 7: commit** "Parse the CR3 container without LibRaw" (body: open time, build time, parity).

### Task 3.5: merge

- [ ] `git merge-base main imgcore` equals current crxfast main; merge with `--no-ff`; keep the branch until Phase 5
  is merged.

---

## Phase 4: sharplib on imgcore (sharplib branch `imgcore`; can run in parallel with Phase 3)

### Task 4.1: build on imgcore, pool and ISA from imgcore

**Files:** Modify `CMakeLists.txt` (299 lines), `src/par.h` (deleted), `src/motion_pc.h`, `src/motion.cpp`,
`src/pdiff.cpp`, `src/denoise.cpp`, `src/rawfeat.cpp`, `src/sharp.cpp` (thread spawn at line 1713 to 1760 and CPU
detection at 55 to 162).

- [ ] **Step 1:** FetchContent block as in Task 3.1 Step 1; `imgcore_library_defaults(sharp)`. Replace the explicit
  `-ffp-contract=off` / `/fp:precise` block (lines 82 to 99) with `imgcore_strict_fp(sharp)` while keeping the per-ISA
  unit options (lines 95, 96, 105 to 108) unchanged, including their trailing `-ffp-contract=off`.
- [ ] **Step 2:** `sharp_par::Pool` users (`pdiff.cpp:67, 137, 222, 294, 363, 407, 436, 668`; `motion_pc.h:37, 43`;
  `motion.cpp:55, 95`) switch to `ic::Pool`. Pan Diff keeps its own long-lived `ic::Pool` per handle (line 668,
  `std::min(n, 64)`), because a handle's pool lives as long as the tracker; that is allowed by the spec (one pool
  implementation). Per-call pools and raw `std::thread` spawns (`sharp.cpp:1713` batch, `denoise.cpp:104`,
  `rawfeat.cpp:202`, `pdiff.cpp:667`) become `ic::parallel_for(ic::resolve_threads(threads, cap), ...)` with the cap
  each call has today: denoise 64, rawfeat 4, pdiff 8, batch none. Keep the task split identical.
- [ ] **Step 3:** CPU detection in `sharp.cpp` uses `ic::isa_available` / `ic::best_isa` (Task 1.4); the `SHARP_ISA`
  environment override and `sharp_set_isa` stay in sharplib.
- [ ] **Step 4:** Delete `src/par.h`. Build; `ctest` (all pass, including `isa_symbols`); parity `check --isa all`
  (all OK). Commit "Build on imgcore: shared pool, FP helper, ISA detection".

### Task 4.2: split `src/sharp.cpp` (1748 lines)

**Files:** Create `src/measure.cpp`, `src/model.cpp`, `src/cr3.cpp`, `src/api_measure.cpp`; modify `src/internal.h`,
`CMakeLists.txt`; delete `src/sharp.cpp`.

Section map:
- 55 to 162 CPU detection: removed in Task 4.1 (what remains, the `SHARP_ISA` policy, goes to `api_measure.cpp`).
- 163 to 252 model: `model.cpp`.
- 253 to 386 texture measure and 387 to 488 region: `measure.cpp`.
- 489 to 679 debug: `measure.cpp` (debug variants of the same measure; split into `measure_debug.cpp` if
  `measure.cpp` passes 900 lines).
- 680 to 852 CR3 (ISO-BMFF): `cr3.cpp`.
- 853 to 947 JPEG (turbojpeg 3): `jpeg.cpp`.
- 948 to 1361 mask-aware features: `measure_mask.cpp`.
- 1362 to end public API: `api_measure.cpp` (exports only).

- [ ] **Step 1:** Move; same rules as Task 3.2 (no edits, `static` to `internal.h` declarations, inline where a
  boundary costs speed).
- [ ] **Step 2:** `ctest`, parity `--isa all`, `tools/bench.sh` before and after (median of 5). Expected: all OK,
  within 2 %.
- [ ] **Step 3: commit** "Split sharp.cpp into measure, model, cr3, jpeg and API modules (no logic change)".

### Task 4.3: split `src/subject.cpp` (1981 lines)

**Files:** Create `src/subject_finder.cpp` (GMM from line 198, `segment` at 513, everything up to `hybrid_mask`),
`src/subject_hybrid.cpp` (`hybrid_mask` at 995 to `subject_run`), `src/subject_run.cpp` (`subject_run` at 1089 to
1851, the shared driver), `src/subject_dfx.cpp` (the defocus-cue path), `src/api_subject.cpp` (exports from 1852:
`subject_rgb`, `_seeded`, `_hybrid`, `defocus_cue_default`, `subject_dfx_rgb`, `subject_rgb_feat`), plus
`src/subject_internal.h`.

The spec names four modules (finder, seeded, hybrid, dfx). Read the file first: if the seeded path is a parameter of
`subject_run` rather than separate code, it stays in `subject_run.cpp` and the note in the commit says so.

- [ ] **Step 1:** Move; build with `-DSHARP_SUBJ_TUNE=ON` as well as OFF (the tuning hooks live in this file).
- [ ] **Step 2:** `ctest` (`subject_mode_test`, `defocus_cue_test`), parity (subject cases) `--isa all`.
- [ ] **Step 3: commit** "Split subject.cpp into finder, hybrid, run, dfx and API modules (no logic change)".

### Task 4.4: split `pdiff.cpp`, `klt.cpp`, `jpeg_luma.cpp`

**Files:**
- `pdiff.cpp` (1130): `pdiff_core.cpp` (blur and warp from 55, blobs from 269, up to 892) and `api_pdiff.cpp`
  (from 893).
- `klt.cpp` (1077): `klt_core.cpp` (pyramid 61, LK 161, background fit 261, tracker 326, up to 922) and
  `api_klt.cpp` (C ABI from 923).
- `jpeg_luma.cpp` (1043): `jpeg_luma_core.cpp` (up to 792) and `api_jpeg_luma.cpp` (`jpeg_luma_size` at 793,
  `jpeg_luma_crop` at 1033).

- [ ] **Step 1:** Move; `ctest` (`pdiff_test`, `klt_test`, `jpeg_test_*`), parity, `tools/pdiff_parity.py`.
- [ ] **Step 2: commit** "Split pdiff, klt and jpeg_luma into core and API modules (no logic change)".

### Task 4.5: public headers per domain

**Files:** Create `include/sharp/{core,model,measure,jpeg,cr3,debug,subject,mask,rawfeat,denoise,track,motion,klt,
pdiff,crawl,defocus}.h`; `include/sharp.h` becomes the umbrella that includes them.

Map of today's `include/sharp.h` (line numbers of the declarations): core and ISA (`sharp_version` 155,
`profile_ms`, `isa_*`), model (`model_*`, `classify`, `band_name` 176), measure (181 to 230), JPEG and CR3 front
ends, debug (322 onwards), subject (344 onwards), mask (402 to 535), rawfeat (536 onwards), denoise, track (631),
motion, KLT, Pan Diff, crawl (1005), defocus.

- [ ] **Step 1:** Move declarations with their comments and structs; no signature changes in this task.
- [ ] **Step 2:** Build every test and `cli/`; `ctest`; parity.
- [ ] **Step 3: commit** "Public headers per domain; sharp.h includes them".

### Task 4.6: ABI 4

**Files:** all `include/sharp/*.h`, all `src/api_*.cpp`, `tests/*.cpp`, `cli/*`, `python/*`, `tools/parity_cases.py`
(ABI 4 adapter), `README.md`, `docs/`.

Conversion rules (apply to every export; each rule is mechanical):

1. `(const T *img, int width, int height, ptrdiff_t stride)` becomes `const ic_image *img`. Strides are already in
   elements (u8: bytes; f32: floats). RGB inputs (`subject_rgb*`) take `IC_RGB8` with stride in bytes.
2. `_u8` / `_f32` pairs merge into one export that dispatches on `img->pixel`:
   `sharp_measure_u8` + `sharp_measure_f32` become `sharp_measure`; `sharp_measure_debug_u8` + `_f32` become
   `sharp_measure_debug`. `_u8`-only exports drop the suffix (`sharp_measure_mask`, `sharp_mask_debug`,
   `sharp_mask_ex`, `sharp_jpeg_luma`, `sharp_defocus_map`).
3. `const int box[4]` becomes `const ic_box *box`; `int box[4]` in structs becomes `ic_box box`. All boxes are already
   half-open in the public header (the comment at `sharp.h:333` says "exclusive end"); audit each `box` field and
   comment while converting, and convert any that is inclusive (`track.cpp:184` uses inclusive grid bounds
   internally, which is not an ABI box and stays). Float boxes (`float x0, y0, x1, y1` in KLT and Pan Diff results,
   `sharp.h:757, 907, 927`) stay float, since they are sub-pixel positions, and keep half-open meaning.
4. Every export returns `ic_status`; values and counts go to out-parameters (`int32_t *n_out`). Handle constructors
   become `ic_status sharp_klt_open(const sharp_klt_params *p, sharp_klt **out)` and likewise for Pan Diff.
5. Data-dependent outputs: `sharp_cr3_jpeg(path, offset, size, void **buf)` + `sharp_free` become
   `ic_status sharp_cr3_jpeg(const char *path, sharp_blob **out)` with
   `typedef struct sharp_blob { const uint8_t *data; size_t size; int64_t offset; } sharp_blob;` and
   `void sharp_free_blob(sharp_blob *)`. Debug results become `sharp_debug *` freed by `sharp_free_debug` (today
   `sharp_debug_free`, renamed for the `<lib>_free_*` rule). Search `sharp.h` for every `**` out-parameter and every
   `_free` and apply the same pattern.
6. The eight per-module version functions go (`sharp_debug_version`, `rawfeat_version`, `denoise_version`,
   `motion_version`, `klt_version`, `pdiff_version`, `defocus_version`, and `sharp_version` itself). New:
   `int32_t sharp_abi_version(void)` returns 4; `size_t sharp_struct_size(int32_t id)` with
   `enum sharp_struct { SHARP_STRUCT_FEATURES = 1, SHARP_STRUCT_DEBUG, SHARP_STRUCT_MASK_EX, SHARP_STRUCT_DN_PARAMS,
   SHARP_STRUCT_MH_PARAMS, SHARP_STRUCT_KLT_PARAMS, SHARP_STRUCT_KLT_RESULT, SHARP_STRUCT_PDIFF_PARAMS,
   SHARP_STRUCT_PDIFF_RESULT, SHARP_STRUCT_DEFOCUS_PARAMS, SHARP_STRUCT_CRAWL, SHARP_STRUCT_MODEL };` (one id per
   public struct; add any struct the header has that this list misses).
7. `*_params_default(p)` returns `ic_status` and fills `*p`.
8. `threads` arguments follow the global rule; where ABI 3 treated 0 as "one thread", the wrapper maps nothing: the
   magpie bindings pass explicit values (Task 5.2).
9. Error codes: `SHARP_E_*` constants go; `SHARP_E_JPEG` and `SHARP_E_HEVC` become `IC_E_DECODE`; the rest map by
   name to `IC_E_*`. `sharp_last_error()` is new.
10. Band to level, library side: `SHARP_BAND_*` becomes `SHARP_LEVEL_*`, `sharp_features.band` becomes `.level`,
    `sharp_band_name` becomes `sharp_level_name`, comments "band of the final decision" become "level". Do not rename
    `band_energy`, `hf_snr`, "band-pass" or any frequency-band term (`sharp.h:85 to 121`).

Every export body: `return ic::api_guard([&] { ...core call...; return IC_OK; });`, with input checks through
`ic::ImageView<...>::from` and `ic::require`.

Example, complete:

```c
/* include/sharp/measure.h */
/* Measure a box of a grey image (IC_U8 or IC_F32, IC_GREY; f32 in grey levels 0-255). The box is clipped to the
 * image and capped to its central 1200 px per side; the analysed crop is the box plus a 32 px margin. iso: the
 * frame's ISO for the decision (<= 0 = none). */
SHARP_API ic_status sharp_measure(const ic_image *img, const ic_box *box, float iso, sharp_features *out);
```

```cpp
// src/api_measure.cpp
SHARP_API ic_status sharp_measure(const ic_image *img, const ic_box *box, float iso, sharp_features *out)
{
    return ic::api_guard([&] {
        ic::require(img && box && out, "null argument");
        if (img->pixel == IC_U8) {
            auto v = ic::ImageView<const uint8_t>::from(img, IC_GREY);
            return to_status(measure_u8_core(v.data, v.width, v.height, v.stride, *box, iso, out));
        }
        auto v = ic::ImageView<const float>::from(img, IC_GREY);
        return to_status(measure_f32_core(v.data, v.width, v.height, v.stride, *box, iso, out));
    });
}
```

`to_status(int legacy)` maps the core's old `SHARP_E_*` returns to `ic_status` in one place (`src/api_util.h`), so the
cores do not change in this task.

- [ ] **Step 1:** Write the ABI 4 adapter in `tools/parity_cases.py` (same method names as ABI 3).
- [ ] **Step 2:** Convert headers and API modules domain by domain (measure, jpeg, cr3, debug, subject, mask,
  rawfeat, denoise, track, motion, klt, pdiff, crawl, defocus). After each domain: build, run its tests, run its
  parity cases (`--case <prefix>`), and commit ("ABI 4: <domain>"). The library reports ABI 4 only in the last
  commit; until then `sharp_abi_version` is absent and `sharp_version` returns 3, which the adapter uses to pick
  per-export wrappers (mixed state is internal to the branch).
- [ ] **Step 3:** Port `tests/*.cpp` and `cli/` to the new API. `ctest` all pass. `tests/check_isa_symbols.py` still
  passes.
- [ ] **Step 4:** Last commit: `sharp_abi_version`, `sharp_struct_size`, removal of the old version functions and
  `SHARP_E_*`. Full parity `--isa all`: all OK. `nm -D` export list attached to the commit body.
- [ ] **Step 5:** `python/` bindings in sharplib (if any) and `tools/*.py` that load the library move to ABI 4.

### Task 4.7: merge

- [ ] Merge-base check, merge `--no-ff`, keep the branch until Phase 5 is merged.

---

## Phase 5: magpie migration (magpie branch `abi4`)

Precondition: Phases 3 and 4 merged in their repositories. Magpie keeps working against the old builds until this
branch merges; the user's `../sharplib/build` is not touched by agents. The branch builds its libraries into
`$MAGPIE_DATA/build/abi4/{sharplib,crxfast}` and points `MAGPIE_SHARPLIB` and the crxfast lookup there.

### Task 5.1: `field/imgapi.py`

**Files:** Create `field/imgapi.py`. Modify `tools/check_imports.py` only if it needs the new module listed.

**Interfaces:**
- Produces: `IcImage`, `IcBox` (ctypes Structures), `IC_OK`, `IC_E_*`, `IC_U8`, `IC_U16`, `IC_F32`, `IC_GREY`,
  `IC_RGB8`, `IC_CFA_RGGB`, `view(arr, layout=None) -> (IcImage, keepalive)`, `box(x0, y0, x1, y1) -> IcBox`,
  `box_of(seq) -> IcBox`, `check(lib, prefix, status, what) -> None` (raises `ImgError`), `class ImgError(RuntimeError)`
  with `.status`, `check_struct(lib, prefix, struct_id, cls)`.

```python
# SPDX-License-Identifier: GPL-3.0-or-later
"""ctypes mirrors of imgcore's C types (imgcore/imgcore.h), shared by the sharplib and crxfast bindings.

An IcImage is a view of a numpy array: keep the array alive while the library uses the view (view() returns it as the
second value for that reason). Strides are in elements. Boxes are half-open.
"""

import ctypes as C

import numpy as np

IC_OK = 0
IC_E_ARG, IC_E_NOMEM, IC_E_SMALL, IC_E_IO, IC_E_FORMAT, IC_E_DECODE, IC_E_INTERNAL = -1, -2, -3, -4, -5, -6, -7
STATUS_NAMES = {0: 'ok', -1: 'bad argument', -2: 'out of memory', -3: 'input too small', -4: 'I/O error',
                -5: 'bad format', -6: 'decode error', -7: 'internal error'}

IC_U8, IC_U16, IC_F32 = 1, 2, 3
IC_GREY, IC_RGB8, IC_CFA_RGGB = 1, 2, 3
_PIXEL = {np.dtype(np.uint8): IC_U8, np.dtype(np.uint16): IC_U16, np.dtype(np.float32): IC_F32}


class IcImage(C.Structure):
    _fields_ = [('data', C.c_void_p), ('width', C.c_int32), ('height', C.c_int32), ('stride', C.c_ssize_t),
                ('pixel', C.c_int), ('layout', C.c_int)]


class IcBox(C.Structure):
    _fields_ = [('x0', C.c_int32), ('y0', C.c_int32), ('x1', C.c_int32), ('y1', C.c_int32)]


class ImgError(RuntimeError):
    def __init__(self, status, msg):
        super().__init__(msg)
        self.status = status


def view(arr, layout=None):
    """numpy array (2-D grey or CFA, or H x W x 3 uint8 RGB) -> (IcImage, arr). The rows may be strided; the pixels
    within a row must be contiguous."""
    a = np.asarray(arr)
    pixel = _PIXEL.get(a.dtype)
    if pixel is None:
        raise TypeError(f'imgapi.view: unsupported dtype {a.dtype}')
    if a.ndim == 3:
        if a.shape[2] != 3 or a.dtype != np.uint8 or a.strides[1] != 3 or a.strides[2] != 1:
            raise ValueError('imgapi.view: RGB needs H x W x 3 uint8 with contiguous pixels')
        lay, stride = IC_RGB8, a.strides[0]
    elif a.ndim == 2:
        if a.strides[1] != a.itemsize:
            raise ValueError('imgapi.view: pixels within a row must be contiguous')
        lay, stride = (layout or IC_GREY), a.strides[0] // a.itemsize
    else:
        raise ValueError(f'imgapi.view: expected 2 or 3 dimensions, got {a.ndim}')
    im = IcImage(a.ctypes.data, a.shape[1], a.shape[0], stride, pixel, lay)
    return im, a


def box(x0, y0, x1, y1):
    return IcBox(int(x0), int(y0), int(x1), int(y1))


def box_of(seq):
    return box(*seq[:4])


def last_error(lib, prefix):
    f = getattr(lib, f'{prefix}_last_error')
    f.restype = C.c_char_p
    return (f() or b'').decode('utf-8', 'replace')


def check(lib, prefix, status, what):
    """raise ImgError when a call returned a non-zero status"""
    if status != IC_OK:
        msg = last_error(lib, prefix) or STATUS_NAMES.get(status, f'status {status}')
        raise ImgError(status, f'{what}: {msg}')


def check_struct(lib, prefix, struct_id, cls):
    """the library's size of a public struct must match the ctypes mirror"""
    f = getattr(lib, f'{prefix}_struct_size')
    f.restype = C.c_size_t
    f.argtypes = [C.c_int32]
    have, want = f(struct_id), C.sizeof(cls)
    if have != want:
        raise ImgError(IC_E_ARG, f'{prefix} struct {cls.__name__}: library size {have}, binding size {want}')
```

- [ ] **Step 1:** Test script in scratch (not tracked): build `view()` of uint8, uint16, float32, a strided slice
  (`a[::2]` must raise for column stride, `a[10:20, 5:50]` must work with `stride == a.shape[1]` of the parent), RGB,
  and check `C.sizeof(IcImage) == 32` and `C.sizeof(IcBox) == 16` on x86-64.
- [ ] **Step 2:** `python -m py_compile field/imgapi.py`, `python tools/check_imports.py` prints `OK`. Commit
  "field/imgapi.py: ctypes mirrors of the imgcore types".

### Task 5.2: bindings onto ABI 4 and ABI 2

**Files:** Modify `field/boxbackend.py`, `field/cppbox.py` (435), `field/fastbox.py` (438), `field/denoise.py` (265),
`field/defocus.py` (200), `field/rawfeat_cpp.py` (237), `field/rawcrop.py` (542), `field/motion.py` (1018),
`field/subject_cpu.py` (604), `field/track.py` (1773), `af_viewer.py` and `af_field.py` (startup checks), and
`crxfast/python/crxfast.py` in the crxfast repository (Task 3.3 Step 4 already did that one).

- [ ] **Step 1:** Per binding: argtypes onto `IcImage` / `IcBox` pointers, every call through
  `imgapi.check(lib, 'sharp', status, '<what>')`, hand-copied struct mirrors stay but are checked with
  `imgapi.check_struct` at load, `_u8` / `_f32` names become the merged names (Task 4.6 rule 2), freed results go
  through `sharp_free_*`. Optional exports are still probed with `hasattr`.
- [ ] **Step 2:** Startup check: `sharp_abi_version() == 4` and `crxfast_abi_version() == 2`. The error message names
  the expected and found version and prints the build commands (from `launch.py`, Task 5.4). Replace every
  `sharp_version() == 3` check (`git grep -n "sharp_version"`).
- [ ] **Step 3:** Run `python -m py_compile` on every changed file; `tools/check_imports.py` OK.
- [ ] **Step 4:** End to end: `af_field.py` on f100 into `$MAGPIE_DATA/parity/magpie/f100-abi4`; `frames_diff.py
  f100-base/frames.csv f100-abi4/frames.csv` prints `identical`. Same for f300.
- [ ] **Step 5:** Viewer check (CLAUDE.md "Testing" step 3) on a folder of links to 20 f100 files plus 6 frames of the
  pan burst: `/api/tree`, a frame's rows, subject, track, motion and Pan Diff endpoints answer without errors; the log
  shows `box backend: cpp` and sharplib ABI 4.
- [ ] **Step 6: commit** "Move the bindings to sharplib ABI 4 and crxfast ABI 2".

### Task 5.3: band becomes level

**Files:** runtime only: `af_viewer.py` (64 references), `af_field.py` (5), `field/` (158), `viewer/` (124), `docs/`
(265), `CLAUDE.md`. `analysis-scripts/` is a research record and is not renamed (it reads old CSVs).

Rename map (extend it while working; every entry is a whole-word rename in runtime code):
- columns and keys: `fa_band` to `fa_level`, `band` (row/API key of the focus decision) to `level`, `band_name` to
  `level_name`, `bands` (list of focus categories, e.g. `BANDS` in `field/cppbox.py:74`) to `levels` / `LEVELS`,
  `detector_changed` stays;
- functions: `cppmodel.lib_band` to `lib_level`, `classify` keeps its name;
- page: every user-visible "band" to "level", CSS classes and JS identifiers that name the focus band;
- API JSON: `band` to `level` in every endpoint response (`/api/...`; list them from `git grep -n "'band'" af_viewer.py
  field/libview.py`).

Not renamed: frequency-band terms (`band_energy`, `hf` band, band-pass, `fa4` FFT band), "Blur Meter" level names
(already levels), and any `band` that means a stripe of an image (check each hit's meaning; when unsure, read the
surrounding code).

- [ ] **Step 1:** Produce the hit list: `git grep -nw -e band -e bands -e fa_band -e band_name -e BANDS -- af_viewer.py
  af_field.py field viewer docs CLAUDE.md > $SCRATCH/band_hits.txt`. Classify each hit as focus level, frequency band
  or other, in the same file (third column). Commit nothing yet.
- [ ] **Step 2:** Apply the focus-level renames. Settings and saved state that hold the old key (`localStorage`
  entries, the viewer settings file): read both names, write the new one, so a user's settings survive. The ratings
  file is not touched (it holds ratings, not bands; verify with `git grep -n band field/ratings*`).
- [ ] **Step 3:** `frames_diff.py` with `RENAME = {'fa_band': 'fa_level', ...}`: identical. Headless Chrome screenshot
  of the viewer: the level badge shows the same categories as before.
- [ ] **Step 4:** `docs/viewer/ALGORITHMS.md`: names and switches only (rule 11). Commit "Rename the focus band to
  level throughout the runtime" (body: the map, and "CACHE_V stays c1; clear caches by hand").

### Task 5.4: `launch.py` downloads everything

**Files:** Modify `launch.py` (2164 lines; functions `sharplib_checkout` 1383, `crxfast_checkout` 1405,
`build_crxfast` 1419, `build_all` 1437, `build_sharplib` 1466, `cmake_build` 1336).

- [ ] **Step 1: clone when missing.** Add, near `sharplib_checkout`:

```python
REMOTES = {
    'sharplib': os.environ.get('MAGPIE_SHARPLIB_GIT', 'https://github.com/magpie-image-viewer/sharplib.git'),
    'crxfast': os.environ.get('MAGPIE_CRXFAST_GIT', 'https://github.com/magpie-image-viewer/crxfast.git'),
}


def clone_sibling(name):
    """clone <name> next to magpie when it is missing; -> (folder or None, why)"""
    dest = os.path.join(os.path.dirname(HERE), name)
    if os.path.isdir(os.path.join(dest, '.git')) or os.path.exists(os.path.join(dest, 'CMakeLists.txt')):
        return dest, 'present'
    git = shutil.which('git')
    if not git:
        return None, f'git is not installed; {install_hint("git")}'
    url = REMOTES[name]
    step(f'Downloading {name} from {url}')
    if run([git, 'clone', '--depth', '1', url, dest]) != 0:
        return None, (f'git clone {url} failed. Check the network and retry, or set MAGPIE_{name.upper()}_GIT '
                      'to another remote.')
    return dest, 'cloned'
```

  Read `run()` (line 163) and `HERE` before using them; adapt the names if the file uses others. `sharplib_checkout()`
  and `crxfast_checkout()` call `clone_sibling` when the folder is missing and `MAGPIE_SHARPLIB` does not name a
  library file.
- [ ] **Step 2: offline after the first fetch.** In `cmake_build`, when `<build>/_deps/imgcore-src` exists, pass
  `-DFETCHCONTENT_UPDATES_DISCONNECTED=ON`. When `MAGPIE_IMGCORE` is set to a folder, pass
  `-DFETCHCONTENT_SOURCE_DIR_IMGCORE=<that folder>`; when `<root>/imgcore` exists next to magpie, use it the same
  way (development layout).
- [ ] **Step 3: report failures.** A FetchContent download error in CMake's output (`Failed to clone`, `HASH
  mismatch`, `Could not resolve host`) gets a launch.py message naming the dependency and the retry command.
- [ ] **Step 4: test in scratch, offline-safe.** Copy (not link) magpie to `$SCRATCH/launch-test/magpie` with no
  siblings; run `python launch.py --help` and the build step with `MAGPIE_SHARPLIB_GIT=<root>/sharplib` and
  `MAGPIE_CRXFAST_GIT=<root>/crxfast` (local clones, no network needed), `MAGPIE_IMGCORE=<root>/imgcore`. Expected:
  both cloned, both built, the viewer's startup check passes. Run again: no clone, no fetch (offline flag in the
  CMake command line, shown with `--verbose`). Delete the scratch folder after.
- [ ] **Step 5: commit** "launch.py: clone sharplib and crxfast when missing; offline builds after the first fetch".

### Task 5.5: docs

**Files:** `CLAUDE.md` ("Relation to sharplib": ABI 4, `sharp_abi_version()`, imgcore, crxfast ABI 2; the probes
section), `docs/getting-started/INSTALL.md` (clone and build steps, imgcore, offline builds),
`docs/getting-started/CONFIGURATION.md` (`MAGPIE_SHARPLIB_GIT`, `MAGPIE_CRXFAST_GIT`, `MAGPIE_IMGCORE`),
`docs/viewer/ALGORITHMS.md` (names and switches), `docs/viewer/DEVELOPMENT.md` (parity tools, cache clearing by hand
while `CACHE_V` stays `c1`).

- [ ] **Step 1:** Edit; check every command in the docs runs as written (copy and paste into a scratch shell).
- [ ] **Step 2: commit** "Docs: imgcore, ABI 4 and 2, level, launch downloads".

### Task 5.6: merge

- [ ] Full checks: py_compile on changed files, `tools/check_imports.py` OK, `node --check` on the extracted page
  script, the pre-commit hook on the merge, f100 and f300 `identical`, viewer check. Merge-base check, merge
  `--no-ff`. Tell the user to clear the viewer caches by hand (`field/_viewer/` caches only, never the ratings file;
  the user does it, not the agent) and to rebuild with `python launch.py`.

---

## Phase 6: library candidates (one branch each, in the library repository; after Phase 5)

Each task: microbenchmark first (minutes), then parity. Bit-identical results merge like refactors. Value-changing
results merge with the measured difference in the commit body: per output max abs and max rel difference, and
`frames_diff.py`-style level flips on f100 and f300 (count of rows whose `fa_level` changes, listed by file).

### Task 6.1: Google Highway (sharplib branch `highway`)

**Files:** `CMakeLists.txt` (FetchContent `highway` at a pinned release tag, `HWY_ENABLE_TESTS OFF`,
`HWY_ENABLE_EXAMPLES OFF`, `HWY_ENABLE_CONTRIB OFF`), `src/simd.h`, `src/kernels_*.cpp`, `src/denoise_*.cpp`,
`src/rawfeat_*.cpp`, `src/vecops_*.cpp` and their `*_impl.inl`, `tests/check_isa_symbols.py`.

- [ ] **Step 1: spike one kernel.** Port `vecops` (the smallest family) to Highway's `foreach_target.h` dynamic
  dispatch, keep the scalar code path as Highway's `HWY_SCALAR` / `HWY_EMU128` target. Microbenchmark the vecops
  functions at scalar, AVX2 and AVX-512 against today's build; parity of the cases that use them.
- [ ] **Step 2: decide.** Continue when the spike is bit-identical or within the accepted tolerance and not slower
  by more than 3 %. Otherwise write the numbers into `notes/<date>-highway-spike.md` in magpie, stop, and report.
- [ ] **Step 3:** Port `kernels`, `denoise`, `rawfeat` one family per commit; each with `ctest`, parity
  `--isa all`, `tools/bench.sh`. Remove the per-ISA source lists from `CMakeLists.txt` and the hand-written
  dispatch; `sharp_set_isa` maps to `hwy::SetSupportedTargetsForTest` style target masks (check Highway's current API
  for forcing a target at runtime, and keep the scalar / AVX2 / AVX-512 choices).
- [ ] **Step 4:** `imgcore_strict_fp` still applies; Highway's FMA ops (`MulAdd`) must not be used where today's code
  multiplies and adds separately.
- [ ] **Step 5:** Commit per family; final commit body has speed per stage before and after and the parity result.

### Task 6.2: FFT (sharplib branch `fft`)

**Files:** `src/third_party/pocketfft` (removed if replaced), `src/rawfeat_impl.inl`, `src/motion.cpp`,
`src/defocus.cpp`, `CMakeLists.txt`.

- [ ] **Step 1:** Microbenchmark the transform sizes these modules use (read them from the code: 2-D real forward and
  inverse) with pocketfft (today), DUCC0 (GPL-2.0-or-later, FetchContent by tag) and PFFFT (BSD, FetchContent by
  commit). 1 thread and the module's thread count; median of 20.
- [ ] **Step 2:** If one is faster by 15 % or more on the sizes used, swap it in behind a small wrapper
  (`src/fft.h`: `fft2_r2c`, `fft2_c2r`), so the choice is one file. Otherwise record the numbers and stop.
- [ ] **Step 3:** Parity: report differences (expected in the last bits); f100 / f300 level flips.

### Task 6.3: tjdec into sharplib (sharplib branch `jpeg-decode`, magpie branch `tjdec-lib`)

- [ ] **Step 1:** Read `field/tjdec.py` in magpie: what it decodes (full preview RGB, scale factors) and who calls it.
- [ ] **Step 2:** sharplib export `ic_status sharp_jpeg_decode(const void *jpeg, size_t size, int32_t scale_denom,
  int32_t layout, sharp_image_buf **out)` with `sharp_free_image_buf`, using the turbojpeg handle sharplib already
  has; `layout` is `IC_GREY` or `IC_RGB8`.
- [ ] **Step 3:** Magpie: `field/tjdec.py` uses the export when present (`hasattr`), keeps its own path otherwise.
  Measure decode time per preview before and after (50 previews); pixel output identical (same libjpeg-turbo).
- [ ] **Step 4:** The shared decode ("decoded once per frame and shared") is a magpie change: identify the duplicate
  decodes with a profile of one first pass on f100 before changing call sites.

### Task 6.4: mimalloc (only on evidence)

- [ ] **Step 1:** Profile KLT, Pan Diff and the subject finder on the pan burst with `perf record -g`; sum the time in
  `malloc`, `free`, `operator new`, `operator delete`. Below 5 % of the module's time: stop and record the numbers.
- [ ] **Step 2:** Otherwise link mimalloc (MIT, FetchContent by tag) statically into sharplib only, with
  `MI_OVERRIDE OFF` and explicit `mi_malloc` in the hot allocators, measure, and report.

---

## Phase 7: viewer UI polish (magpie, after Phase 5)

### Task 7.1: design pass (no code)

- [ ] **Step 1:** Inventory the page (`viewer/index.html`, about 9100 lines): every control, readout, badge, overlay
  and key, with what it is for and how often rating needs it. Output a list in
  `notes/<date>-ui-polish-inventory.md`.
- [ ] **Step 2:** Mockups (headless Chrome screenshots of a prototype page in scratch, or an artifact page for the
  user) for: the default view (image, level, rating controls only), the details panel, icons for the text badges,
  the box and outline style (AF, subject, tracker, mask; stroke, colour per kind, fit versus zoomed), full-screen
  mode (Fullscreen API, key `F11`-free choice such as `Shift+F`, and a button).
- [ ] **Step 3:** Present to the user; record the decisions in `notes/<date>-ui-polish-design.md`. Implementation
  tasks are written from that note, not from this plan.

### Task 7.2: implementation

- [ ] Written after Task 7.1 is approved, as its own plan section or file, one branch (`ui-polish`) with one commit
  per area (clutter, icons, boxes, full screen), each with before and after screenshots and the headless checks of
  `docs/viewer/DEVELOPMENT.md`. The flicker fix (branch `no-flicker`) is already separate and lands before this.

---

## Self-review (done when writing this plan)

- Spec coverage: section 1 types and pool (Tasks 1.1 to 1.4); versioning and ownership (3.3, 4.6); C++ layer and
  CMake (1.2, 1.1); section 2 module layout (3.2, 4.2 to 4.5); section 3 formatting (1.5, 2.4); section 4 libraries
  (3.4 LibRaw, 6.1 Highway, 6.2 FFT, 6.3 JPEG, 6.4 mimalloc; `par.h` and `maxflow.h` kept: 1.3 reuses par.h,
  maxflow untouched); section 5 parity (2.1 to 2.3, used by every refactor task); section 6 migration (5.1 to 5.5);
  band to level (4.6 rule 10, 5.3); test data local (0.1); section 7 UI (7.1, 7.2; flicker on its own branch);
  section 8 rollout order (phases 1 to 7; 3 and 4 in parallel; magpie on old builds until Phase 5).
- Deliberate deviations: imgcore is LGPL-2.1-or-later (user choice 2026-10-05; fits crxfast LGPL-2.1-only and sharplib GPL-3.0-or-later);
  `subject.cpp` gets five modules if the seeded path is not separate code (Task 4.3); Pan Diff keeps a per-handle
  pool (Task 4.1).
- Names used across tasks: `ic::parallel_for`, `ic::resolve_threads`, `ic::api_guard`, `ic::ImageView<T>::from`,
  `ic::Box`, `imgcore_library_defaults`, `imgcore_strict_fp`, `sharp_abi_version`, `sharp_struct_size`,
  `crxfast_struct_size`, `imgapi.view`, `imgapi.check`, `imgapi.check_struct`, `frames_diff.py`, `tools/parity.py`.
