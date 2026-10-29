# Viewer performance and independent readout QA — 2026-10-29

Woodpecker, report only. Tested readout commit **a8746e5**. **Readout: PASS; no merge blocker found.** Priorities below are follow-up performance work, not changes made by this review.

## Evidence and reproduction

`<workspace>` is the active workspace; `<worktree>` is its `magpie/.claude/worktrees/readout-flag`; `<scratch>` is its `magpie-data/_scratch/viewer-perf-2026-10-29`. Evidence is untracked scratch data, not owner viewer state.

- Real workload: the existing, read-only `$MAGPIE_RAWS/testsets/bif-bursts-2026-10-24`, **116 frames**. Fresh scratch state initially analysed all 116 successfully. Browsing measurements subsequently use the settled analysis cache.
- Ryzen 9 7945HX, powersave governor; initial load averages 1.62/2.39/4.24. Chrome **156.0.8078.73**, headless, GPU disabled, 1366×768, no CPU/network throttling. Viewer: two analysis workers, detector off, shared native libraries, localhost.
- Existing `tools/bench_browse_page.py`: eight ArrowRight events per traversal, first traversal plus one warm repeat, 500 ms or 80 ms cadence; grid, fitted viewer, and 1:1 viewer. Fresh viewer/browser per mode/cadence. “First” does **not** mean cold filesystem/HTTP cache: page setup already fetches visible images and neighbours.
- CDP Resource Timing, network events, sampled CPU profiles, >50 ms long-task observer, DOM counts, synchronous operation timings, and cropped screenshots. Paint timings use the harness's post-draw rAF proxy, not physical screen presentation.
- The scratch wrapper caps settling at **four seconds**. Traversals report `settled=false`; latency tables describe the instrumented key events, **not completion of every background task**. Network totals include that observation tail. First-launch socket-length failure was resolved using a short workspace-local TMPDIR.

Reproduce from `<workspace>`; use free test/debug ports and the same source revision:

```sh
source magpie-data/agent-env.sh
export PYTHONDONTWRITEBYTECODE=1 TMPDIR="$PWD/.qa-tmp"
mkdir -p "$TMPDIR"
"$MAGPIE_PY" <scratch>/run_bench.py \
  "$MAGPIE_RAWS/testsets/bif-bursts-2026-10-24" \
  --scratch <scratch>/repro --port 8113 --cdp-port 9396 \
  --n 8 --warm 1 --modes grid,view,viewz \
  --cadences slow,held --slow-ms 500 --pass1-timeout 180
"$MAGPIE_PY" <scratch>/extra_qa.py
```

The wrapper sets owner `agent:woodpecker-perf`; extra QA uses 8114/9397. Raw evidence: `bench/page-report.json`, `bench/raw/`, `extra-results.json`; scripts: `run_bench.py`, `extra_qa.py`, `compact.py`. Scratch scripts are retained for reproduction. Both final test viewers and browsers stopped by recorded PID; cleanup reported zero surviving children; all four listening ports were closed.

## Real-folder measurements

Each latency cell is **median / p90 milliseconds**, eight events unless stated.

| Surface | First, 500 ms | Warm, 500 ms | First, 80 ms | Warm, 80 ms |
|---|---:|---:|---:|---:|
| Grid preview | 18.9 / 26.9 | 13.0 / 14.6 | 28.0 / 35.1 | 12.4 / 21.6 |
| Fitted viewer preview | 13.6 / 21.6 | 12.1 / 15.0 | 12.8 / 17.5 | 11.6 / 13.5 |
| 1:1 full image | 10.0 / 14.6 | 8.6 / 14.3 | 55.8 / 88.5 | 65.6 / 86.4 |

At 80 ms, 1:1 recorded seven full-image paints and seven preview paints for eight events: intermediate selections can be superseded. At 500 ms, all eight commit directly at full resolution, so the harness's eight “preview never” entries are **not missing-image failures**. No late previews in the recorded traversal windows; zero page errors, runtime exceptions, or >50 ms long tasks in all twelve traversals.

Additional real-folder measurements:

- Fresh page/list harness wall time: **857 ms**, including the harness's explicit 300 ms blank-page delay and readiness polling; not a precise first-contentful-paint metric.
- Reopening the settled folder: **29.9, 61.8, 64.3 ms** for awaited `openDir`; five full grid rebuilds: **10.1–14.9 ms**.
- Best/all filtering: **7.7/14.0/9.9/14.9 ms**, alternating 56/116 shown frames. `buildView` includes selection/preview scheduling, not awaited image decode.
- Ten alternating top/bottom scrolls: **26.4–33.4 ms** through two rAF callbacks; this is a two-frame observation window, not a 33 ms synchronous scroll handler.
- Settled page: **2,307 DOM elements**, 116 grid cells, approximately **4.7 MB JS heap**. Five-second idle window: one status request, **1,089 transfer bytes**, zero long tasks. No evidence here of a polling storm.
- Viewer RSS at the separate extra-QA snapshot: **188,596 kB**; Chrome main-process RSS **240,252 kB**. These exclude analysis children/browser renderers and do not establish total memory or absence of leaks.

## Prioritized findings and smallest follow-ups

### P1 — Large-folder grid rebuilds synchronously retain every cell

**Measured scaling fixture**, not a 5,800-frame RAW benchmark: clone real frame rows in browser memory, use synthetic names/burst groups, block thumbnail/preview URLs, and call `patchGrid(null)` three times. No synthetic RAW files or owner state.

| Fixture rows | Rebuild times, ms | DOM elements | Grid cells |
|---:|---|---:|---:|
| 116 | 11.2, 9.7, 9.4 | 2,347 | 116 |
| 1,160 | 75.2, 67.9, 87.1 | 15,009 | 1,160 |
| 5,800 | 301.6, 396.8, 338.7 | 71,313 | 5,800 |

The grouped fixture sequence produced long tasks up to **1,174 ms**; that is not one real-user rebuild. Individual 1,160/5,800-row calls already exceed 50 ms without image I/O. JS heap rose to roughly 18.7 MB, excluding native DOM/image allocations.

**Source:** `viewer/index.html:8101–8107` rebuilds on filters; `8308–8369` walks the full view, creates all cells/groups and replaces grid children. Changed-row reuse avoids recreating some cells but still rebuilds grouping. Conversely, `10895–10910` caches filmstrip layout and `11081–11113` bounds filmstrip DOM to the visible window plus overscan.

**Smallest first fix:** coalesce redundant rebuilds and preserve unchanged groups for deltas. For large-folder filtering/opening, use the filmstrip's existing window/overscan pattern for grid rows, preserving burst headers, selection and scroll anchors. The fixture establishes the blocking cost; it does not quantify any proposed fix's speedup. Verify against real large folders before shipping.

### P2 — Fitted browsing eagerly transfers full JPEGs never painted in that traversal

**Measured:** eight fitted-view steps at 500 ms issued eight `/api/full` requests, **30,477,350 wire bytes**, versus **581,248 bytes** of previews; no full-image paint occurred. At 80 ms, the existing token check reduced this to one full request, **3,979,561 bytes**. Warm traversals transferred no image bytes.

**Source:** `viewer/index.html:10409–10414` starts current-frame full-blob prefetch after 180 ms even while fit; `8863–8875` retains compressed responses by count.

**Smallest follow-up:** make fitted full-image prefetch contingent on a longer stable dwell or explicit zoom intent, retaining the current token guard. This trades first-zoom latency against bandwidth/cache churn; no latency improvement is claimed. Test slow connections and immediate zoom before selecting a policy. This is an existing prefetch trade-off, **not readout overhead**.

### P3 — Grid revisits decode cached previews again

**Measured:** warm grid traversal transferred zero image bytes but recorded aggregate `createImageBitmap` promise durations **49.5 ms** (500 ms cadence) and **47.8 ms** (80 ms cadence). These asynchronous durations are **not main-thread CPU time**. Warm preview medians remained 12.4–13.0 ms, so this is lower priority than P1.

**Source:** `viewer/index.html:8956–8960` decodes the cached blob and closes the previous bitmap on each grid selection; viewer mode already has bounded decoded-bitmap reuse at `8879–8919`.

**Smallest follow-up:** reuse that bounded preview bitmap path in browse mode, with an explicit ownership change so `prevBmp.close()` cannot close a shared bitmap. Re-run switching and memory tests; do not simply remove closing or increase cache limits.

### Memory and redraw: retain the existing limits; measure before tuning

**Observed source, not a measured leak:** preview/full bitmap limits are 7/3 (`viewer/index.html:8880–8881`), with protected current/in-flight entries during trim (`8908–8919`); blob buckets are count-limited (`8863–8875`). Three 45 MP RGBA bitmaps alone imply roughly 537 MB of pixel storage, not including other caches. Server previews/full JPEGs are count-limited at 300/6; RAW RGBA responses at 2 (`af_viewer.py:3508–3522`).

Do not raise these counts to improve the warm 1:1 traversal without a byte budget. That traversal still spent aggregate asynchronous decode time of 844–1,053 ms, although prefetch hid much of it. Next diagnostic should measure renderer/native image memory over a long walk and return, not just JS heap. No RAW-render-mode, mobile, multi-hour, or memory-leak verdict is made here.

`fitOver`/panel fitting appear in profiles, but the measured small-folder traversals had no long tasks; no broad panel rewrite is justified. Idle polling stops when settled (`viewer/index.html:7698–7720`), and the filmstrip already virtualizes. Preserve those behaviours.

## Independent sensor-readout QA

Fresh `tools/check_readout.py`: **12/12 PASS**, including unsupported/invalid evidence and conservative resolution. No scientific recalibration or repeated RAW survey.

Fresh scratch HTTP checks against existing real samples:

| Case | Result | First request, ms | 32 concurrent warm replies |
|---|---|---:|---|
| Electronic, edge evidence | 12-bit, derived | 10.86 | identical |
| EFCS, absent marker | 14-bit, derived | 9.94 | identical |
| EFCS, contradictory marker | unknown, conflict | 121.99 | identical |

These are single warmed-filesystem observations, not backend performance distributions. Concurrent batches took **1.02–1.04 s** total with sixteen client threads; that includes separate HTTP connections/queueing and must not be interpreted as per-frame detector latency. Default `/api/exif` omitted `SensorReadout` in all three cases. Outside-root access returned **403**.

- Exact extracted production `LRU`/`LRUOnce` definitions, isolated scratch fixture: 32 concurrent gets invoked the producer **once**, 31 hits/1 miss, identical result object. Source: `af_viewer.py:1992–2026`; production readout uses this cache at `3522`, endpoint at `5530–5538`.
- Browser production `roFetch`: two same-frame calls made **one fetch**; a directory switch discarded its late reply. Failed response stayed retryable; retry cached the result; a reply for a frame no longer displayed caused **zero stale panel paints**. Source: `viewer/index.html:7004–7020`.
- All **116 scored frame dictionaries**, burst summaries and `/api/engines` responses were identical before/after real readout requests. No score/model change was evaluated; this is display-isolation evidence, not a new ground-truth ranking validation.
- Readout is requested for the open panel, not all grid thumbnails (`viewer/index.html:9880–9888`). The cold fitted traversals made eight small EXIF responses, **13,055 bytes total**; warm repeats made none. Unknown-drive provenance can launch bounded ExifTool work; edge cameras can decode edge windows (`field/readout.py:112–148`). The optional native edge export is absent in this build, so the fallback path is relevant.

### Browser screenshot evidence

Actual Chrome Camera-row screenshots, cropped to exclude frame paths, camera identifiers and other metadata:

- `<scratch>/readout-12.png`: **12-bit (derived)**
- `<scratch>/readout-14.png`: **14-bit (derived)**
- `<scratch>/readout-conflict.png`: **Unknown — conflicting evidence**
- `<scratch>/readout-unknown-fixture.png`: **Unknown**

The first three bind fresh real API payloads to a controlled browser frame fixture and invoke the unchanged production `afPanel`/Camera renderer; they are not screenshots of navigating those three sample folders. Unknown is explicitly a synthetic unsupported-camera UI fixture. All four cropped images were inspected. Renderer/source: `viewer/index.html:9563–9569`, `9589`, `9750–9754`, `9929`.

**Disposition:** approve the display-only readout integration. Schedule P1 first, then evaluate P2's bandwidth/zoom trade-off; P3 is optional polish. No runtime/UI source was changed.
