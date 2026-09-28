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

## Crawl Tracker

The Defocus Cue can also join the Crawl Tracker's crawls (`sharp_crawl_at_dfx`; the map is measured on a 1/2-scale grey decode of the region around the candidate box, at most two maps per frame). It is off by default; `R52_CRAWL_DFX=1` turns it on.

Evaluation as in notes/burst-track.md: the six bursts (crow, dive, bldg, pigeon, flyer, sparrow; pigeon is R52_6731 on), 169 frames with a reference box. The reference is the YOLO chain (a proxy, not ground truth). A hit is a box IoU of at least 0.5 against the reference; a missing box counts as IoU 0. Differences are paired burst-bootstrap 95 % CIs over the six bursts (B = 2000). With six bursts, most from one ISO band each, a split by ISO band is not meaningful.

| Variant | Hits | Mean box IoU against cue off |
|---|---|---|
| tracker t4 (before this change) | 102 | +0.0000 (identical boxes on every frame) |
| cue off, capped re-acquisition (t5, the default) | 102 | |
| cue in every crawl | 93 | -0.0457 [-0.1129, +0.0147] |
| cue in the seed crawl only | 100 | -0.0048 [-0.0186, +0.0000] |
| cue weight 2 in every crawl | 102 | -0.0137 [-0.0816, +0.0371] |
| Detector Tracker (`combined`) | 139 | +0.2637 [+0.0834, +0.3952] |

Per burst, the cue in every crawl: crow -0.136, dive -0.035, bldg 0, pigeon -0.057, flyer -0.108, sparrow +0.050. The mask IoU rose on crow and sparrow and fell on pigeon, flyer and dive.

On the synthetic check (seven crow frames replaced by bird-free frames), the cue-off tracker rejects all seven bird-free frames, as t4 did. With the cue on, the tracker "holds" a subject on six of the seven bird-free frames: a new failure class. The cue makes crawls sure of themselves (finder confidence 0.9 and more) on whatever region lies in the focus plane. A tracker has to follow the subject whether it is sharp or not, so the cue works against it. The cue therefore stays off in the tracker, and `combined` stays the default tracker.

Neither variant re-acquires the crow after the synthetic gap; that remains an open point of the Crawl Tracker.

### Re-acquisition cost

The pigeon burst leaves the frame and stays `out` for most of the burst, and each `out` frame ran the re-acquisition search. The NCC search over three scales on a large template cost 500-900 ms per frame, over a region that grew with every frame gone. Three caps (tracker version t5):

- the search region stops growing after two frames gone (`RQ_GONE_MAX`);
- templates longer than 24 px at the tracking scale are searched on a box-averaged, reduced frame (`RQ_TPL`), and the peaks are scaled back;
- at most the three strongest NCC peaks are crawled per frame gone (`RQ_CRAWLS`).

On the six bursts every box is unchanged against t4. Sequential wall time per frame, one process, t4 against t5: crow 96.2 / 97.6 ms, dive 118.5 / 86.2, bldg 128.3 / 128.4, pigeon 621.2 / 116.6, flyer 45.2 / 45.1, sparrow 144.1 / 144.3.
