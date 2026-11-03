# Overview: what the AF research is and how it works

## The question

How does the Canon EOS R5 Mark II's Servo AF behave on a small bird that takes off or flies erratically? In particular, do its Servo settings change anything:
- tracking sensitivity (TS, −2 to +2);
- acceleration/deceleration tracking (A/D, −2 to +2);
- Case Auto.

The practical goal is setting advice for bird photography, backed by measurements instead of impressions.

## Three strands

1. **Screen tests (the core).**
   - A bird is drawn on a 27" monitor by a test page (`test-pages/bird-sim.html`, `test-pages/bird-sim2.html`).
   - The camera shoots it in 30 fps electronic-shutter bursts.
   - Every monitor refresh also shows a barcode with the true bird position and the time since takeoff. It also shows a random-dot focus strip that reveals where the lens focused.
   - The monitor is turned 25–38° to the camera, so the bird also moves in depth against a depth of field of about 22–37 mm.
   - `core/af_bird.py` decodes every still. Settings are then compared per takeoff with the tools in `core/`.
2. **Field tests.**
   - Real bursts from a park session (`$MAGPIE_RAWS/groundtruth/shoots-RN/park1`), analysed with `af_field.py` and blind sharpness ratings.
   - **All blind raters in the park work were Claude agents, not people.** Their ratings are agent ratings, not human ground truth.
   - The only genuine human ratings are the user's own anchor set (`../../notes/SHARPNESS-V2.md`, anchor2).
3. **EVF measurements.** Phone slow-motion clips of the viewfinder looking at `test-pages/evf-clock.html`, analysed with `core/evf_analyze.py`. Results are in `../../notes/FINDINGS.md`.

## Pipeline of a screen test

```
test page on the monitor (bird-sim / bird-sim2, URL parameters)
        │  camera: RF 50 mm f/1.4, ~0.8–1.0 m, e-shutter H+ 30 fps, pre-capture
        ▼
raws in <data>/batchN/*.CR3  (or *.JPG from batch 15 on)
        │  core/af_bird.py  (exiftool + embedded JPEG; barcode, homography, strip)
        ▼
cr3/batchN/bird_frames.csv  (one row per still; see DATA.md)
        │
        ├── core/af_compare.py   bird-sim takeoffs: loss, lag, freezing, focus, twigs
        ├── core/af_sim2.py      bird-sim2 erratic / hold pages, per series
        ├── core/af_depth.py     per-takeoff depth metrics, stratified settings contrasts
        ├── core/af_stall.py     depth-stall rate test (A/D darts)
        ├── core/af_twig.py      twig-crossing hold test (TS)
        └── core/af_reversal.py  focus lag after near-side depth reversals (A/D)
                  ▲
                  └── core/lens_fd.py  lens focus distance per still (tag 0x4058)
```

Every analysis tool reads only `bird_frames.csv` (plus the lens CSV). A re-analysis therefore needs neither the raws nor exiftool.

## How conclusions are reached

- **Unit = takeoff.** Stills within a takeoff are not independent, so bootstraps and permutations resample whole takeoffs.
- **Compare in mm, stratify by flight type.** Takeoff type dominates every in-focus measure, and a change of camera distance changes the depth of field. Both produced false effects early on.
- **Interleave settings.** Settings are switched every flight or two (custom modes C1/C2), never in long blocks. Session drift and time order faked a TS effect in batch 7.
- **Pre-declare one primary test** (metric, test, α, N) before shooting. Everything else is secondary.
- **Analyst plus adversarial validator.** Every report (`AF-BATCH*-ANALYSIS.md`, `FIELD-PARK1-*.md`) has an independent validation (`*-VALIDATION.md`). The validator re-derives the numbers with its own code and rules each claim confirmed, weakened or refuted. Both roles are Claude agents.

## State of knowledge (2026-09-25)

In short (details and numbers are in [RESULTS.md](RESULTS.md)):
- The limit is subject tracking, not the Servo settings. The AF box trails the bird by 24–50 ms and often freezes, and the lens focuses on the box.
- No setting contrast is established:
  - TS −2 vs +2 at a same-plane twig: equal (batch 15, p 0.60).
  - A/D −2 vs +2 on erratic flight: equivalent within ±5 points / ±5 mm (batch 13).
  - The one open lead: A/D −2 lets the lens hang back longer after sharp near-side depth reversals (F24).
- The field TS test was an underpowered null (+2.6 points [−24.9, +27.8]).
- Open work: TS against an obstacle at a *different* distance, and A/D on sharp reversals. [RUNBOOK-TS-AD.md](RUNBOOK-TS-AD.md) describes how to run both.
