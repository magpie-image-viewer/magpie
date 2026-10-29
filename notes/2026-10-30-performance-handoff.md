# Performance work: saved context

## Merged outcome

All reported worker-control and slow-drive-warning bugs are fixed and merged locally. Nothing was pushed. Restart the server and reload the page to use the changes.

- `038bb21`: sensor-readout detection.
- `fd5be08`: integrated grid windowing, zoom-intent full-image prefetch and grid bitmap reuse.
- `3bb5811`: sustained, throttle-aware worker benchmark.
- `aa7fb14`: Settings worker slider, Measure and experimental Auto, including mid-pass growth and keyboard debounce.
- `f1f940e`: slow-drive warning, including idle-state fixes (`fa2c782`).

No scoring constants or model versions changed for this performance/display work.

## Runtime behavior to preserve

- `field/workload.py`: `ElasticPool` grows during a running pass by adding fixed-size executor shards with a shared Tracker. Submission routes to the shard with the most idle slots. Merely giving one executor a large maximum is not equivalent: result delivery can precede its idle-worker bookkeeping and cause more processes to start than the intended cap.
- Shrinking immediately limits new work; existing work finishes. Spare processes retain roughly 280 MB each until the pool reaches an idle point and can be rebuilt.
- Settings persist in scratch/user state as `workers.json`; explicit `-j` overrides them. Slider keyboard changes debounce for 400 ms. Measure pauses new first-pass submissions, measures the open folder and offers Use N rather than silently applying its recommendation.
- `tools/bench_workers.py` and Measure recommend the smallest worker count within 5% of the best sustained throughput. Laptop thermal/power throttling makes the optimum run-dependent; Auto remains experimental.
- `field/drivespeed.py`: the slow verdict uses read throughput while busy, not bytes per wall second. The 10 s window needs at least 32 MB read and 50% read utilization; warn below 35 MB/s and clear above 40 MB/s. MB means 10^6 bytes. Device counters are shared with other programs, not attributable solely to this viewer. Linux only.
- Folder API responses request an active drive sample only during first pass, reboxing, running registration or pending Blur Meter fill. An inactive folder returns zero demand, no busy rate/utilization and no slow verdict, while retaining the device name.
- Slow warnings appear in the activity bar and task popup, with one session-log entry and one stderr line per folder. `MAGPIE_DRIVE_FAKE=slow` is a screenshot/test hook, not a real drive measurement.

## Regression checks and evidence

- `tools/check_workers.py`: mid-pass growth/shrink, process limits, persistence, forced `-j`, Measure pause/stop/apply and 116-frame row equality against `-j 4` passed.
- `tools/check_drive.py`: 23 tests passed, including inactive folders after recent slow reads and suppression of the fake verdict while inactive.
- Merged-tree checks: imports, status version consistency, HTML formatter and scratch smoke start passed; bif reached 116/116 without errors or tracebacks.
- Woodpecker checked real screenshots in all four themes before the final fixes, plus worker Settings coexistence and one-log-entry behavior.
- Final focused Woodpecker pass: 14 forced-slow and 10 no-fake checks passed. Verified visible amber/note while running, immediate clear on completion, running-to-finished folder switch, reload and reopen remaining clear for 16 s. No page JavaScript exceptions; no remaining viewer/browser processes.
- Evidence is scratch, not permanent validation input: `magpie-data/_scratch/wpw/`, `wpd/` and `drive-clear-qa/` in the workspace.

The real NVMe measured about 3.1 GB/s while busy with read-only O_DIRECT testing and did not warn. No physical slow card reader was tested: slow-drive UI acceptance used the fake verdict. The last no-fake UI run was cached and observed idle behavior only.

## Testing pitfalls

- This page has no global `.hidden` CSS rule. Hide the drive note explicitly with `style.display`; a class-only assertion missed the original visible-note bug. Inspect screenshots/computed visibility.
- A finished folder does not keep polling. Clear stale state in the API response itself; do not rely on a later poll to fix an opening response.
- In the Chrome harness, a hash-only navigation is not a reliable folder switch; exercise `openDir`.
- `bench_browse_page.Chrome` has no `stop()` method; use the harness's `stop_tree(chrome.proc)` and verify child cleanup.
- Forkserver sockets and Chrome need a short scratch TMPDIR. Keep all scratch within the workspace.
- Worktree pre-commit can warn that htmlfmt is missing; the shared main checkout's formatter can check the worktree page without installing dependencies.

## Remaining work

No known blockers remain for these merged features. A physical slow-drive test is still useful. Decoder optimization remains the main performance avenue; sharpness-model research is separate and was not resolved by these changes.
