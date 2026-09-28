# Defocus Cue wiring (2026-09-28)

Status: the Defocus Cue runs in the Camera source (Region Crawler) behind a switch, default on (`CAMERA_V` `c2`; off or without the library `c1`). Follows notes/defocus-map-spike.md.

All accuracy numbers below use a proxy label: the YOLO mask (confidence at least 0.5) as the subject. It is not ground truth, and no human rating is involved.

## What changed against the spike

The spike's prototype (`src/subject_defocus.cpp`) is folded into `src/subject.cpp` of r52-sharplib (`sharp_subject_dfx_rgb`, `sharp_crawl_at_dfx`, struct `sharp_defocus_cue`, `sharp_defocus_version()` 2). Three rules address the spike's regressions:

- **Sky (flat gate, `flat` 0.5).** When most of the ring around the AF box has no defocus evidence (flat sky), the cue weight drops towards zero, so the finder runs on colour as before.
- **Co-planar ground (`margin` 0.4).** When the cue result is weak (confidence below 1 - margin), colour alone runs as well, and its result replaces the cue's when its confidence is higher by more than the margin.
- **False subjects in empty boxes (`found` 0.7).** A new failure class seen during tuning: with the cue, the finder reported a subject in boxes where YOLO finds none. When the cue result is unsure (confidence below `found`) and colour alone finds no subject, no subject is reported.

Defaults: w 5, a 1, pw 0.3, lo 0.7, hi 25, flat 0.5, margin 0.4, found 0.7.

The map runs on the grey of the region decode (BT.601, fixed point), and sigma is scaled by the decode's DCT scale to full-resolution px. The cue runs only on decodes of scale 1 or 2; coarser decodes run on colour alone.

## Evaluation

Data: 719 frames of 72 bursts (park1, field0925 and others) with a YOLO detection of confidence at least 0.5. The measure is the IoU of the Camera mask against the YOLO mask; a missing subject counts as 0. Differences are paired burst-bootstrap 95 % CIs (B = 1000). Leave-one-burst-out parameter selection picked the defaults in 72 of 72 folds.

| Variant | Mean IoU | Median IoU | Frames below 0.3 |
|---|---|---|---|
| colour only (`c1`) | 0.5922 | 0.711 | 27.1 % |
| Defocus Cue (`c2`) | 0.6389 | 0.781 | 22.1 % |

Difference: +0.0468 [+0.0209, +0.0829].

By ISO band:

- < 1600 (n 138): +0.0439 [+0.0168, +0.0830];
- 1600-5000 (n 336): +0.0383 [+0.0123, +0.0734];
- >= 6400 (n 245): +0.0601 [+0.0030, +0.1337].

False finds: on the 117 frames where YOLO finds no subject, the Camera source reports a subject in 78 frames with and without the cue (no new false finds).

Runtime check: the viewer's Camera results on 240 frames are bit-identical to the evaluation script.

## Regressions

Fixed:

- bird on sky with a rail (field0925 5631, 5634): back to the colour result;
- a sharp ground band in the subject's plane (park1 7048-7053): colour fallback;
- false subjects in empty boxes: the `found` rule.

Not fixed:

- plain, textureless plumage reads as blurred (park1 6749, field0925 3976). A texture-against-blur confidence through the map's gradient SNR (`rr_gsnr` 4 and 6) and a higher minimum range (`rr_amin` 16) were tried; both lowered the mean IoU overall and were dropped.
- other losses larger than 0.2: 7011, 7014, 7299, 7300, 7314, 7315, 7672. Some may be real misfocus that the YOLO proxy cannot tell apart.
- The `found` rule costs the gain on 7636 (+0.52 before the rule).

## Default on

The switch defaults on because all three conditions hold on the same evaluation: the mean beats colour only, the burst-bootstrap CI lies above zero (pooled and in every ISO band), and no new failure class remains (the empty-box finds are removed; the remaining losses are the known plumage and proxy classes).

## Timing

One core, 240 frames, the whole Camera finder: colour only median 31.0 ms (p90 53.5 ms), with the cue median 47.6 ms (p90 90.5 ms). The map itself takes about 16 ms median; the cue adds about 1.3 ms to the finder.

## Switches

- setting *Defocus Cue · Camera finder* (Experimental; `defocus_cue` in `config.json`, `POST /api/defocus_cue {on}`);
- `R52_DEFOCUS_CUE=0` sets the default off;
- workers of `af_field.py` take the flag from the job (`dfx_cue`).
