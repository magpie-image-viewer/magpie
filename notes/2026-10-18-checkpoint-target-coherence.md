# Checkpoint 2026-10-18: target coherence (jay, static audit at c43ddaa)

4 breaks, 10 mismatches, 7 drifts, 4 debt. Root cause: the Subject reading is not a pipeline of its own; it is steered
by the camera AF box, and several page and server paths fall back to the AF box or the frame centre in Subject mode.

## Findings
1. Subject mode still draws AF geometry: AF points (index.html:7630-7637, no rmode check), grey dotted AF box
   (7737-7744). Library View layers fall back subject -> AF box -> frame centre (af_viewer.py:6280-6289) — break.
   Row outlines and evidence crops default to the AF box when libview_basis has no box (af_viewer.py:4161-4165,
   field/librows.py:405-409) — break. Library layers use the whole mask with no anchor (field/libview.py:815) while the
   score uses the anchored zone. Zoom/loupe centre on the AF box with no subject (index.html:8747-8776).
2. Subject scoring: a 3x3 block of 160 px tiles scored as one box (field/track.py:2004-2054,
   field/subject_target.py:83-112). The block is picked by anchor_of (af_viewer.py:4198: the single AF box when its
   centre is inside the tracked box) and anchor_zone (field/subject_cpu.py:404: sharpest block overlapping it), for
   manual T and AutoSubject alike; segment_box also gets the AF box as anchor. AutoSubject picks the candidate nearest
   the AF box (af_viewer.py ~5799-5806).
3. Green Detail / Burst Octaves: fixed 480 px crop centred on the reference frame's target centre
   (field/regdetail.py:157, 471-486). Inputs unclipped and ungated: xrel = ln(max(gd_z,0)+0.1) w 2.90, bl = bl_rel/5
   w 3.94+0.42 Ln (field/merged.py:451-452); Burst Octaves tile gate only drops black tiles (field/bandladder.py:46,
   213-221); a blank tile reads the noise floor. A crop on sky moves C by ~-8.8 -> ~+2.4 log2 px blur -> Very soft —
   break (size on real frames not measured).
4. "TARGET MASK" (index.html:6406, 8616; USER-GUIDE, ALGORITHMS, STATUS; target_mask.png in the debug package) is the
   Subject Fusion zone rectangle, not a mask.
5. "23 % · Probably sharp" is P(Sharp level) by design (merged.py:536; index.html:6094-6105). Other producers: tracker
   score (10667), detector confidence (10612), tracked.json lib_p/af_p (10716-10717), library-p fallback with old cuts
   LV_P_MERGED (11312, 11321, 11573), seed preview p (10523). Rewrites after first paint: pass-1 streaming, Burst
   Registration finishing, fuIdle (6849-6859), taPoll (6738-6768), zone_merged, seed preview -> track, re-measure
   paused in box mode and resumed on M (af_viewer.py:3471, 3486), Empty Target, fusion weights, source change.
6. Heat gates term-row pictures (lhRow 12418-12421; dashed outline only with Heat off 12390-12393; lvChipSync 11586;
   lhFlip 12448-12463).
7. Strip bar goes grey for blind mode, not analysed, no target, Empty Target, Subject with no selection, re-scoring,
   lost/out (sbBars 9555-9562).
8. rmode touch points: store0 (6195), setRating/auSwitch (6537-6558), M (13835), Rating button (13721, 6524),
   Settings (13289, 13516), server RATE_MODE is server-wide (af_viewer.py:3455, 7717-7733), AutoSubject off forces box
   (13656), tkRun auto-switch (10377, 10419), projectFrame/projectBurst (6498-6518), rating `mode` (7188).
9. Logging: stderr only (viewer.sh appends to $STATE/viewer.log), access log off (af_viewer.py:4693), no client log.

Other: post_autoseed returns 409 before reading the user's box (af_viewer.py:5754). Docs drift: STATUS.md Empty
Target "proposed", USER-GUIDE.md:202/:711, KEYS.md:117, merged.py:6, heat docstring af_viewer.py:6612.

## Owner decisions (2026-10-19)
See the plan: Box/Subject/Auto modes; Subject ROI eye -> head -> mask with no AF box input; AutoSubject by highest
confidence; GD/BO on the same ROI or advisory; absolute 0-100 score with fixed level bands; Heat removed; strip circle
with Tools-bar glyph; two-state loader by Help; per-session log with a Log page and in the Debug package.
