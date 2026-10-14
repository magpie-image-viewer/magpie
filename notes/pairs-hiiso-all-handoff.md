# Pair Rating high-ISO all series: handoff (sparrow, 2026-10-14)

The RAW SSD (6AF8-F29F) was not mounted when the job started (`/run/media/yaro` empty), so the data steps could not run.

Done and committed: window override and force in the exporter, `analysis-scripts/pairs_scene_scan.py`, `prepare(window=, force=)`,
page note, docs. Smoke-tested on three park30sep frames (scan, window export, forced export, viewer open, pick, restart replay,
strace without .CR3 opens).

Remaining, with the SSD mounted (src = /run/media/yaro/6AF8-F29F/2026-October-14-highiso):
1. Verify the one-framing-per-scene assumption (downscaled mid frames of the series of a scene).
2. Scan: `python analysis-scripts/pairs_scene_scan.py <src> --out <scratch>/pairs-hiiso-scan --scene A:0,1,2:0 --scene B:3,4,5,6:3 --scene C:7,8,9,10:7 --scene D:11,12,13,14:11 --scene E:15,16,17,18:15 --scene F:19,20,21,22:19` (detail series are the 6400 ones; S00 is 12800). Look at scene_*.png.
3. Export: `python analysis-scripts/pairs_export_local.py <src> --out <scratch>/pairs-hiiso-local2 --state-dir <scratch>/state --jobs 4 --windows <scan>/windows.json --force`.
4. Checks as in the brief (23 sets, two formerly refused series open, strace, replay).
