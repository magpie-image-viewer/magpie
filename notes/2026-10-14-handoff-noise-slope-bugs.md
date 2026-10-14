# Handoff: two Frame Noise slope bugs (2026-10-14)

Source: eagle's review of Gemini's round-2 answers (`notes/eagle/2026-10-14-gemini-high-iso-review-2.md`, sections 3.2
and 3.4; `notes/eagle/KNOWLEDGE.md` 5p and 5w). Magpie confirmed the code sites below by reading the code; nobody has
run a fix. The owner fixes these separately.

## Bug 1: layers use the frame's own noise slope without the `own_ok` check (display only)

The noise slope `a` (DN^2 of variance per DN of signal, per green plane) has a fallback chain, `framenoise.resolve`
(frame, folder pool, folder slope, none). A frame's own estimate is trusted only when `framenoise.own_ok` passes. The
resolved value is in the row as `raw_a_used` and `raw_step`; `rawgate.noise_of(row)` returns `(a, step)`: the resolved
value, else the own value when `own_ok`, else `(NaN, STEP_NONE)`.

Several display layers skip that and read `rd['est']['a']`, the raw own estimate of `rawgate._noise_read`, even when it
failed `own_ok`.

Evidence (KNOWLEDGE 5p, one ISO 640 frame): own a 0.608 (relative SE 0.46, rejected by `own_ok`) marked 71 % of the
Alias Map tiles and 95 % of an out-of-focus bench. With the folder pool value 1.48: 18 % / 12 %. With the flat-tile
truth 1.70: 14 % / 0 %.

Sites (line numbers as of `201b35e`; re-check before editing):
- `field/libview.py:486` `_alias_tiles`: `aliasmap.tiles(..., rd['est']['a'], ...)`. Confirmed bug.
- `field/libview.py:563` RAW edge mask layer: `detect_edge_mask(..., est['a'], ...)`. Same pattern. Confirmed.
- `field/libheat.py:151-153` `_a_of`: takes `noise_of(row)` first (correct), but falls back to the raw own
  `est['a']` when the chain gives NaN. A frame with no resolved `a` should have no layer, not a bad one.
- `field/libheat.py:191` `_edgewidth`: uses only the raw own `est['a']`. Likely the same bug. Check.
- `field/rawgate.py:434` RAW Edge Width: uses the own `est['a']` when finite and positive, no `own_ok`. This one is a
  stored reading (it changes row values), so judge it separately; do not change it inside the display fix.
- `field/rawgate.py:397` Edge Gated Cross (proposed, off by default `GATED_CROSS`): same pattern, ignore unless the
  switch is turned on.

Fix: in the display sites take `a, _ = rawgate.noise_of(row)` (the row there is `r_row`) and skip the layer when `a`
is not finite and positive. No fallback to the own estimate.

Version bumps: display-only sites (`libview.py`, `libheat.py`) need none. `rawgate.py:434` changes a stored reading:
`CACHE_V` in `af_field.py` and `GATE_V` in `field/rawgate.py` (see `docs/viewer/DEVELOPMENT.md`, the RAW readings row),
named in the commit message.

Checks:
- Re-run the 5p frame (ISO 640, own a 0.608) in a scratch viewer: Alias Map share should fall from about 71 % to about
  18 % (the pool value) or the layer be absent; never 71 %.
- A frame with `raw_step` = `STEP_NONE`: the layers show nothing and raise nothing.
- `python -m py_compile` on changed files; `python tools/check_imports.py`; scratch viewer on a spare port (8101-8109),
  scratch `--state-dir` and `--ratings`.

## Bug 2: Frame Noise folder pool has no f-number key (changes stored values)

`framenoise._key(r)` is `(model, iso, shutter, nbits)`. `rawgate.py` builds the records at about line 698 from the
row columns `Model`, `ShutterMode`, `raw_nbits` and `iso`. The f-number is not in the key.

Evidence (eagle 5w, ladder cards; physical metadata, one body, 50 mm lens; a = DN^2 per DN, b = read-noise variance):
- ISO 12800 electronic shutter: f/2 a 35.3, b 8857; f/4 a 32.8, b 7820; f/5.6 a 32.5, b 7812. The same lens at f/2 and
  at f/4 and slower differs by about +13 % in a and b.
- Same pattern at ISO 6400 and ISO 25600 (25600: f/2 a 68.3, b 34579; f/4 a 63.1, b 30951).
- Ruled out: temperature (42-56 C in both groups), C-RAW, shutter mode, single power cycles.
- Not separable from clock time yet: every f/2 frame was shot before 23:49, every slower frame after. The cause (an
  aperture-dependent raw gain at f/2) is an inference, to be settled by the capture protocol below.
- Electronic first curtain (EFC) adds +9-10 % to b over full electronic at the same f/2. The shutter mode is already
  in the key.

Consequence: in a folder with mixed apertures, a frame that fails `own_ok` takes the pool median of the other
apertures' frames, off by up to about 13 %. Frames that pass `own_ok` are unaffected. Eagle's model: a 1 % noise error
costs 0.02-0.06 of fine-band pair accuracy.

Fix options (decide after the check):
- (a) Add an f-number bucket to the key: `fnum` (row column, as used by `field/diffraction.py`), buckets
  "f/2.8 and wider" vs "slower". The bucket edge is a guess from one lens: check it on at least two more lenses and
  bodies before fixing it.
- (b) Pool per burst instead of per folder. Fewer frames per pool, so more frames fall to step 3.
- (c) Both, with (a) for the pool and the slope fallback in step 3 left as is.
- The step-3 slope (`a / iso`) is keyed on `(model, nbits)` only and inherits the same 13 % error. Decide whether it
  gets the bucket too.

Check first (short): on a mixed-aperture folder, compute per-frame `a` for step-1 frames grouped by f-number at the
same ISO, and see whether the gap is present on other lenses and bodies than the ladder card's. If it is, apply (a).
No bucket without that.

Version bumps: `raw_a_used` changes, so RAW Detail changes: `CACHE_V` in `af_field.py` and `GATE_V` in
`field/rawgate.py`; also bump `framenoise` documentation (module docstring chain step 2 key) and the Frame Noise row
in `docs/viewer/ALGORITHMS.md`. Name the bump in the commit message.

Acceptance: on the mixed-aperture check folder, pooled `a` of f/2 frames and f/4 frames each within 3 % of their step-1
median; frames at one aperture unchanged bit for bit.

## Capture protocol to separate aperture from clock time (needs the camera owner)

One session, one lens at a time, same body, same temperature class:
1. Lens cap on (dark) and a flat uniform field (grey card or defocused wall, no texture, even light), ISO 12800
   (repeat at 6400 and 25600 if time allows), full electronic shutter, lossless RAW (C-RAW off).
2. Alternate f/2, f/4, f/2, f/4, ... with at least 10 frames per aperture, no power cycle in between, no gap
   between pairs. Shutter speed changes with the aperture on the flat field: pick a speed that leaves the flat field at
   30-60 % of white level at f/4 and use the same exposure value (change the light, not the ISO).
3. Repeat with EFC at f/2 and f/4 (b differs by 9-10 % between shutter modes).
4. Repeat on a second lens and, if possible, a second body.
Decision: a at f/2 vs f/4 in the interleaved sequence. A 13 % gap that stays means an aperture effect; a gap that
follows the time order means drift.

## Do not touch

`field/_viewer/` and `ratings_user.csv` in the main checkout. Raw folders read only. Scratch viewers on 8101-8109.

## Update from Gemini round 3 (eagle, 2026-10-14; `notes/eagle/2026-10-14-gemini-high-iso-review-3.md`)

Bug 1 (display layers use the raw own slope): no change to the fix. Gemini proposed a per-tile Alias Map noise
correction from the C-RAW quantiser step. That is a separate enhancement, not part of this fix.
- Plain rounding would raise the noise, so the measured compression needs an encoder dead zone.
- At low ISO the step varies inside a frame (about 5-36 DN), so it needs the decoded QP map (crxfast has it).
- Keep the fix as written: `rawgate.noise_of(row)`, no fallback.

Bug 2 (pool key has no f-number): the evidence is refined, and the fix options stand.
- At ISO 6400-25600, on the same 50 mm lens with electronic shutter, f/2 vs f/4 gives a x 1.075-1.082 and
  b x 1.12-1.13. The earlier "both +13 %" was loose.
- At ISO 100-800, b differs by only x 1.04-1.08.
- This fits an analog gain of about 1.08 at f/2 ahead of 70-80 % of the read noise (Gemini's mixed-gain model,
  checked against the ISO pattern). It is still an inference until the capture protocol runs.
- Gemini's ABAB order (f/2, f/4, f/2, f/4, then (F1 + F3)/2 - (F2 + F4)/2) cancels linear drift. Use it in step 2
  of the capture protocol.
- Consequences for the fix:
  - Per-burst pooling (option b) handles it without a bucket edge.
  - With option (a), only a needs the bucket: b is measured per frame from the Dark Strip.
  - The step-3 slope a / ISO also carries the factor of about 1.08 at f/2.
  - The bucket edge (f/2.8 or wider?) is still unmeasured.

## Update from the aperture A/B capture (eagle, 2026-10-15; `notes/eagle/2026-10-15-aperture-ab.md`, KNOWLEDGE 5y)

Bug 2 evidence is now measured, and it changes the fix. Cap-on dark frames, alternating apertures, two lenses (EF 50 f/1.8 STM at ISO 6400, RF 50 f/1.4L VCM at ISO 12800-51200). Only b (read-noise variance) can be measured from dark frames; a is derived.
- There is no step at f/2. b rises smoothly as the aperture opens: flat at f/4 and slower, +2-3 % at f/2.8-f/3.5, f/2 x1.105, f/1.4 x1.188 (ISO 12800, ratio to f/4).
- It follows the recorded f-number, not the lens: both lenses agree within 0.5 % at common f-numbers. It is uniform over the frame, the same in the Dark Strip and the image, instant after an aperture change, and free of drift.
- At ISO 51200 (lossless) it is a digital gain (code-histogram comb fits g = sqrt(b ratio) to 0.15 %). At 6400-25600 C-RAW hides the comb, so digital there is inferred.
- The earlier ladder's f/2 b ratio (1.117-1.133) is 1.5-3 % above this session's; the cause is open.

Fix, revised:
- Key the pool on the exact recorded f-number (not a two-bucket edge: a bucket leaves up to +-3.5 % error in a). Only a needs the key; b is measured per frame from the Dark Strip.
- Fallback with no same-f pool: take step-1 frames at other f-numbers and scale a by sqrt(b_strip(frame) / b_strip(source)).
- Per-burst pooling is not needed for this effect.
- Still unverified: a itself (needs lossless flat-field frames), and Peripheral Illumination Correction was on in every frame.

## Update from sessions 2 and 3 (eagle, 2026-10-15; `notes/eagle/2026-10-15-aperture-ab.md`, KNOWLEDGE 5y)

Bug 2 recommendation, final shape:
- Key the pool on the exact recorded f-number (no bucket). The gain follows the recorded (effective) f-number: same on two lenses, on the 70-200 at 183 mm, and with a 2x teleconverter (no CI on that last one).
- Keep the shutter mode in the key: full electronic has 1.66-1.68x the read variance of EFC and mechanical (EFC = mechanical within 0.6 %, single-shot drive).
- Add the drive mode to the key (Continuous vs Single). Inferred: the ladder's EFC frames were Continuous Low and read 1.9x higher than single-shot EFC. No controlled capture yet.
- Add compression (`Quality`: lossless vs C-RAW) to the key or at least check it: lossless b runs 1.6-2.3 % above C-RAW. This also explains the ladder's high f/2 b ratio (mixed compression).
- Only `a` needs the f-number key; b comes per frame from the Dark Strip.
- Fallback with no same-f pool: scale a from another f-number's pool by sqrt(Dark Strip b ratio). Measured on lit flat frames at ISO 6400 (pair estimator): f/2 a ratio 1.044-1.049 (prediction 1.051), f/2.8 1.014 (1.014), f/1.4 1.075 vs 1.090 (flat field poor there; consistent within method spread).
- The gain is digital (comb at ISO 12800 lossless and 51200 lossless; g = sqrt(b ratio) within 0.4 %). It is the same from ISO 100 to 12800, weaker at 51200.
- Within one f-number `a` rises about 2 % per doubling of signal (cause open); this does not affect the matched-signal method.

## Update from sessions 3 and 4 (eagle, 2026-10-15; KNOWLEDGE 5y)

Supersedes the drive-mode advice above.
- Drive mode is not a factor: EFC continuous low vs EFC single image b ratio 0.9991 [0.9989, 1.0006] (n 15 / 5).
- The ladder's high EFC b is Dual Pixel RAW: every ladder EFC frame in the f/2-f/2.8 comparisons has `DualPixelRaw` On, all 3401 ladder electronic frames Off. DPRAW EFC reads about 1.88x non-DPRAW EFC in b (mechanism inferred: two sub-pixel reads). Whether DPRAW changes `a` is unknown.
- Bug 2 key: rounded third stop (`ExifIFD:FNumber` or `Canon:TargetAperture`), shutter mode, compression (lossless vs C-RAW), `DualPixelRaw`. No drive mode, no finer aperture tag (ring position moves b by about 0.6 % and a by about 0.3 % inside one stop; finer keys only split pools).
- Unverified: DPRAW controlled capture (cap-on plus a lit flat pair, ISO 12800, f/4, EFC, DPRAW On/Off, 5 each).

## Update from session 5 (eagle, 2026-10-15; KNOWLEDGE 5y)

Lit flats at ISO 6400, matched signal level, a ratio to f/4: f/1.4 1.079-1.083, f/2 1.037, f/2.8 1.009 (sqrt(b ratio) predicts 1.090 / 1.051 / 1.014). So a runs 0-1.4 % below sqrt(b ratio); transferring a across f-numbers by the Dark Strip b ratio errs by up to about 1.5 % at f/1.4. The exact f-number key has no such error: the recommendation stands.
