# Burst subject tracking (prototype)

Status: prototype. Nothing it computes is stored in the rows or caches; no `CACHE_V` / `MODEL_V` change. Since
t4 a track can be applied to its burst as an overlay (Tracked Bands, see below), which changes what the page
shows for that burst until it is undone.

## Goal

The user marks the subject on one frame of a burst: they drag a box or click a numbered candidate. The tool
follows that subject through the rest of the burst, forward and backward, and measures focus inside the
tracked box on every frame. The AF-box analysis stays as it is. The tracked-box result is shown next to it, so
frames where the camera's AF box slipped off the subject can be told apart from frames that are really soft.

## Design

`field/track.py` has two trackers behind one entry point, `track(read, n, seed_i, seed_box, nn=...)`:

- **Classic** (`nn=False`, and the only tracker when the Neural networks setting is off).
  - Weighted normalised cross-correlation of a grey template.
  - The template is taken from the frame decoded at 1/8 scale and weighted by the subject mask: background
    inside the box counts 5 %.
  - Search: coarse to fine over three scales (0.94, 1.0 and 1.06), in r52-sharplib `sharp_track_peaks`.
  - Each peak is scored as its NCC minus three priors:
    - its distance from the constant-velocity prediction;
    - a scale change;
    - moving with the background. The background motion comes from a numpy phase correlation of consecutive
      frames, and this prior applies only once the subject has moved against the background.
  - The template is updated each frame: 50 % new patch, 10 % seed patch, 40 % previous template.
  - A weak match (under 0.30) coasts on the prediction. After 5 coasted frames in a row the track is lost.
  - The subject has left the frame when the constant-velocity prediction lies less than half inside the frame
    and nothing inside the frame holds the subject (no matching detection, no NCC match of at least 0.8).
    The track then ends there ('out'). The frames after it have no box, so they are not measured.
- **Combined** (`nn=True`).
  - The primary tracker associates YOLO detections (`field/subject._run_region`) in a region around the
    prediction and the NCC match.
  - A detection is gated on IoU with, or distance to, those references and on its size against the current box.
    It is scored by confidence + IoU − distance, with a bonus for the seed's class.
  - The classic NCC match is the fallback. It is taken only when it is strong (at least 0.45) and does not move
    with the background.
  - Otherwise the tracker coasts. Each coasted frame widens the next detector search and the gating distance.
  - After the track goes out or lost, each later frame runs the detector on a region around the last box that
    grows with every frame. A detection of the seed's class with confidence at least 0.65 and about the last
    box's size takes the subject up again ('reacquired', with a new template). The classic tracker does not
    re-acquire: its template scores 0.8-0.86 on the background of any frame, as high as on a returning
    subject, so it stays out or lost.
- The seed mask comes from the YOLO detection that matches the seed box (IoU at least 0.5), else from the CPU
  subject finder (`subject_cpu.camera`).

`measure(path, jpg, row, box, floor)` runs the AF analysis on the tracked box instead of the AF box, as the cpp
box backend does it:

- `fastsharp.measures` for the box-es features;
- `boxbackend.cpp_box_measure` for the library features and `cppmodel.lib_band` for the library p;
- `rawgate.add_to_row` for the RAW features;
- `merged.explain` / `merged.band` for the merged P(sharp).

On the AF box itself it reproduces the stored merged p to about 0.002.

## In the viewer

- `t` starts seed selection on the current frame. `GET /api/trackcands?p=FILE` returns numbered candidates:
  the stored Camera subject box always, the YOLO and Hybrid subject boxes and a whole-frame detector pass
  (quarter-scale decode, boxes deduplicated at IoU above 0.7) only with neural networks on. The page draws them
  as numbered yellow boxes.
- Drag a box, or click inside a candidate (the smallest one under the point). Esc cancels.
- `POST /api/track {p, box}` tracks through the frame's burst, forward and backward, and measures every
  tracked box. The reply holds, per frame: the box, how it was found (seed, yolo, ncc, coast, out, lost,
  reacquired), the merged p and band, the library p, the stored AF-box band and merged p, and the share of the
  AF box that lies inside the tracked box. The server keeps the last 8 results in memory, keyed by the frames'
  signatures, the seed box, the NN setting and the tracker version. Nothing is written to a row, a cache or the ratings.
- The page draws the tracked box in magenta on every frame of the burst (dashed where the tracker coasted).
  The HUD and a "Burst track" block in the AF panel show its result next to the AF-box band. With scores
  hidden, only the box and how it was found are shown.
- `T` clears the track; `t` again re-seeds.
- The NN setting is read defensively (`STORE.nn_hide`, default on when the attribute is missing): off means
  the classic tracker only and no detector candidates.

Headless check (port 8078, scratch state and ratings, the 61-frame park1 folder, headless Chrome at
1600x900):

- NN on: the frame R52_3242 offered one candidate (the Camera box; the YOLO and detector boxes were duplicates
  of it). A click on it tracked all 39 frames with the combined tracker in 9.5 s (tracking 6.2 s, measuring
  3.3 s). The HUD on R52_3270 read "track (combined, ncc): unsure 0.43 · AF box unsure 0.43, 62 % on the
  subject".
- NN off: the same frame offered only the Camera box. A dragged box ran the classic tracker. On R52_3270 it
  had drifted off the crow (0 % of the AF box on the tracked box), as in the offline comparison.
- `T` cleared the track in both runs.

## Test burst and results

Test burst: park1 R52_3242..R52_3280, 39 frames in 1.35 s. A crow drops out of a tree and the camera pans after
it. The burst has foliage, tree trunks, bins and a person in the background. Seed: R52_3242, box (3882, 2121,
4453, 3274) in full-resolution pixels, the detector's picked subject on that frame.

Results. Checked visually on contact sheets; there is no human ground truth for tracking:

| Tracker | Holds the crow | Tracking only, ms/frame | With 1/8 decode, ms/frame |
|---|---|---|---|
| Classic | 3242-3268 (27 frames); lost from 3269 | 6 (NCC 2.3 + background shift 3.7) | 52 |
| Combined, ncnn Vulkan detector | all 39 frames (4 coast/NCC frames 3269-3272, still on the crow) | 201 (detector 187) | 254 |
| Combined, onnxruntime CPU detector | all 39 frames, same boxes | 259 (detector 245) | 315 |

Measuring the tracked box costs about 70-80 ms per frame on top: decode 30 ms, measures 21-30 ms, RAW
features 20 ms.

How the classic tracker fails:

- From 3269 on, the crow flies low over the grass past tree trunks and bins, and the camera pans after it.
- The template (updated frame by frame) has drifted onto a static structure. It then rides the background at
  NCC 0.95-0.99, moving right about 160 px per frame, which is the pan.
- The box also shrinks from 571 to 196 px wide. It follows the most stable part of the bird, not the whole bird.
- The classic tracker is sensitive to its constants. On this one burst, the template-update and prior weights
  gave between 11 and 28 of 39 frames held. The constants were picked on this burst, so the figure is
  optimistic.
- With the defaults before tuning (window 0.6, distance prior 0.15), it lost the crow on the second frame.

How the combined tracker behaves:

- YOLO misses the crow at 3269 and at 3271-3272, where it is small, blurred and in front of a trunk.
- The tracker coasts, or takes a strong NCC match (3270). The wider search picks the crow up again at 3273.
- Before the fallback rule was tightened, a weak NCC fallback locked onto the background at 3270 and stayed
  there to 3280.

Cost:

- A 7000-frame shoot with tracking on every burst, including the 1/8 decode: about 6 min with the classic
  tracker, or 30 min with the combined tracker (ncnn GPU), plus about 9 min to measure every box. Tracking
  alone, without the decode, is about 0.7 min classic. Tracking is on demand in the viewer, so this is not a
  batch cost.
- One 39-frame burst on demand: about 2 s classic, 10-12 s combined, plus about 3 s to measure the boxes.

The detector time is mostly the full-resolution region decode in `_run_region`, not the network. Decoding the
region at a reduced scale is the obvious speed-up.

## Why not a tracking network (option 3)

A single-object tracking network was considered and first not built (the Nano Tracker below is the later
experiment):

- The combined tracker already holds this burst, using the detector the viewer ships.
- A tracking network would add a second model, a second export path (ncnn and onnxruntime) and its own
  failure modes, to replace a part that works.
- It would also not remove the need for the classic fallback: every neural-network path must have a
  CPU-only, network-free fallback when the Neural networks setting is off.

Candidates, if the combined tracker proves too weak on harder bursts. Licences were checked through the GitHub
API on 2026-09-28:

| Tracker | Repository | Licence | Notes |
|---|---|---|---|
| NanoTrack | HonglinChu/SiamTrackers (also OpenCV `TrackerNano`) | Apache-2.0 | Siamese, about 2 MB, runs on CPU in a few ms per frame |
| LightTrack | researchmm/LightTrack | MIT | NAS-found Siamese tracker, mobile-class |
| VitTrack | opencv/opencv_zoo, models/object_tracking_vittrack | Apache-2.0 | ONNX model in the OpenCV zoo, int8 variant |
| OSTrack | botaoye/OSTrack | MIT | one-stream ViT, accurate, heavier (GPU class) |
| MixFormerV2 | MCG-NJU/MixFormerV2 | MIT | distilled ViT tracker, has a CPU-real-time small variant |

The model weights may carry their own terms, separate from the code licence. Check them before shipping.

## Subject leaving the frame (tracker version t3)

The user's burst field0925 R52_4151..R52_4173 (23 frames): a perched bird dives and leaves the frame at the
bottom edge at R52_4167. Before t3 both trackers kept an NCC box on the soft background at the bottom edge for
the last seven frames (NCC 0.54-0.97, because the template updates had drifted towards the background), and
those boxes were measured. The prediction for R52_4167 lies wholly outside the frame (0 % inside) in both
modes, so t3 ends the track there: R52_4167..R52_4173 are 'out', with no box and no band. All other frames are
unchanged. The crow burst park1 R52_3242..R52_3280 is unchanged in both modes, including the brief detector
misses at R52_3269..R52_3272 (the prediction is fully inside the frame there, so the coast and NCC path still
carries the crow).

A synthetic check replaced seven crow frames with bird-free frames of the other burst. The combined tracker
coasted five frames, went lost, and took the crow up again at R52_3271, on the crow. A whole-frame detector pass
for re-acquisition was tried first and rejected: at the 640 px input it missed the small, blurred crow and
reported bins and grass as birds at confidence up to 0.6.

## Crawl Tracker (tracker version t4, proposed, parked)

Parked (settings-tidy): the code stays in `field/track.py`, but the viewer's K cycle offers the Crawl Tracker only while the experimental *Crawl Tracker* option (Settings, Experimental, off by default, kept in the browser) is on. The server still accepts `tracker: crawl`.

Goal: a tracker without a neural network that follows the subject as well as the Detector Tracker, by reusing
the Region Crawler. It is tracker `crawl` in `field/track.py`, on top of a new library call `sharp_crawl_at`
(r52-sharplib `src/crawl.cpp`, test `tests/crawl_test.cpp`). `src/subject.cpp` is not changed.

`sharp_crawl_at(rgb, prior mask, box)` runs the seeded Region Crawler (`sharp_subject_rgb_seeded`) on the
candidate box grown by half its long side, box-averaged to at most 320 px. The seed is the previous frame's
subject mask (kept at 64 x 64 over its box), stretched over the candidate box and dilated by 0.15 of its long
side. The result is the largest connected part of the finder's mask that meets the prior: its bounding box,
the finder's confidence, the area, IoU and cover against the placed prior, the mean colour on the mask and in
a ring around it, and the mask over its bounding box.

Per frame, on a 1/4-scale colour decode:

1. Candidates, in this order: the Template Tracker's NCC match (1/8 grey, masked template), the peak of a
   colour back-projection of the subject's and background's colour histograms around the prediction, and the
   prediction itself.
2. Each candidate is crawled. A crawl holds the subject when its area lies within 0.6-1.3 of the median of the
   last 5 good areas (0.33-3.0 when the finder separates it clearly, conf at least 0.3), its long side steps by
   0.7-1.25 (0.55-1.8), it covers at least 0.4 of the placed prior, its mean Lab colour lies within 25 of the
   colour model, and the mean colour likelihood hf/(hf+hb) over the mask is at least 0.3.
3. The first candidate that holds wins (the quality score is conf + IoU - colour distance - aspect change).
   Its mask re-centres and re-sizes the box; the grey template is updated from the masked pixels only; the
   colour histograms, the Lab colour and the prior mask are updated from the mask.
4. No crawl holds: a strong NCC match (at least 0.45, not moving with the background) keeps the box, else the
   frame is coasted. After two coasted frames only crawls that pass the re-acquisition limits count (cover
   0.6, IoU 0.5, colour 15, conf 0.3, likelihood 0.5). `out` and `lost` as in the other trackers (5 coasted
   frames, prediction less than half inside the frame).
5. After `out` or `lost`: NCC peaks of the last good template and the colour peak in a region that grows with
   every frame gone are crawled and held to the re-acquisition limits (`reacquired`).

### Test set and protocol

Six bursts, 203 frames: crow (park1 R52_3242..3280), dive (field0925 R52_4151..4173), bldg (R52_6731..6770, a
crow flying across a building), pigeon (R52_4311..4341), flyer (R52_5525..5556), sparrow (R52_7519..7556).
There is no human ground truth for tracking. The reference is a chain of YOLO11m-seg detections from the seed
box through the burst (nearest detection of the same class, confidence at least 0.3); it holds a box on 169
frames. It uses the same detector as the Detector Tracker, so it favours that tracker: treat the numbers as
agreement with the detector, not accuracy. A hit is IoU at least 0.5 with the reference box.

| Burst | Ref frames | Crawl hit | Crawl mean IoU | Detector Tracker hit | mean IoU | Template Tracker hit | mean IoU |
|---|---|---|---|---|---|---|---|
| crow | 39 | 17 | 0.41 | 35 | 0.89 | 4 | 0.20 |
| dive | 6 | 6 | 0.85 | 6 | 0.92 | 6 | 0.83 |
| bldg (R52_6731) | 39 | 28 | 0.63 | 32 | 0.82 | 4 | 0.12 |
| pigeon | 19 | 8 | 0.39 | 11 | 0.55 | 11 | 0.48 |
| flyer | 28 | 17 | 0.63 | 17 | 0.62 | 17 | 0.51 |
| sparrow | 38 | 26 | 0.58 | 38 | 0.99 | 1 | 0.04 |
| all | 169 | 102 | 0.550 | 139 | 0.814 | 43 | 0.252 |

Crawl minus Detector Tracker hit rate: -0.219, paired burst-bootstrap 95 % CI -0.355 to -0.061 (6 bursts,
20000 resamples). The Crawl Tracker far outperforms the Template Tracker but does not match the Detector
Tracker, so it is not the default. It stays opt-in (K).

Where they differ:

- bldg R52_6742..6750: the Crawl Tracker follows the crow across the building (IoU 0.65-0.96 with the
  reference). The Detector Tracker coasts, its NCC fallback drops to 0.00, it goes `out` and re-acquires only
  at R52_6751. The Template Tracker goes out from R52_6745. From R52_6761 the crawled mask drifts onto the
  building and the crow is lost at R52_6766..6770 (IoU 0.11 to 0); those frames get boxes with no measurable
  band (nodata).
- crow from about R52_3264: the crow flies low past bins and trunks with a similar dark colour. The crawled
  mask leaks or shrinks, the tracker coasts, goes lost and does not re-acquire. The Detector Tracker holds.
- sparrow R52_7520..7524: the crawled mask includes pavement of a colour close to the bird's. The colour
  likelihood does not separate them (about 0.7 for both), so the likelihood test does not help here.
- dive: identical `out` handling from R52_4168 (Crawl keeps one extra partial crawl at the bottom edge at
  R52_4167). v8 of the prototype had a false re-acquisition at R52_4169 (likelihood 0.35, conf 0.18); the
  re-acquisition limits on conf and likelihood removed it.
- pigeon: the Crawl Tracker goes out from R52_4324; the Detector Tracker keeps soft or nodata boxes to the end.
- flyer R52_5537..5540: the Crawl Tracker keeps the bird where the Detector Tracker is out.

Synthetic check (crow burst, R52_3264..3270 replaced by bird-free frames of the dive burst): Detector Tracker
coasts 3264-3268, lost 3269-3271, re-acquires at 3272. Template Tracker keeps an NCC box on the background
throughout (false positive). Crawl Tracker coasts 3264-3268, then lost 3269-3280: the out/lost decision is
right, but it does not take the crow up again. Before the strict-after-two-coasts rule it reported false
crawls on the empty frames at 3268-3271.

Timing through `POST /api/track` on the scratch viewer after its detector pass had finished (warm decoder,
another agent's jobs running on the same machine), tracking only, ms per frame:

| Burst | Crawl | Detector Tracker | Template Tracker |
|---|---|---|---|
| crow | 91 | 113 | 20 |
| dive | 110 | 110 | 18 |
| bldg | 130 | 178 | 37 |
| pigeon | 605 | 130 | 20 |
| flyer | 52 | 131 | 17 |
| sparrow | 150 | 201 | 21 |

The pigeon outlier is the re-acquisition search on 18 `out` frames: every frame gone crawls up to 6 NCC peaks, then the colour peak,
in a growing region. Capping the peaks crawled per frame is the obvious fix. Measuring the tracked boxes adds
up to about 50 ms per frame (nothing when the measurements are cached).

## Nano Tracker (tracker `nano`, proposed)

Goal: follow the marked subject with a small tracking network on the CPU, so the detector runs only when the
network is unsure. It is tracker `nano` in `field/track.py` on top of `field/nanotrack.py` (NanoTrackV3 from
HonglinChu/SiamTrackers, two ONNX files of 1.8 MB together, onnxruntime CPU, 2 threads). The tracker version stays
`t5`: the refactor that shares the detection association (`_pick_det`) and the seed mask (`_seed_mask`) with it
leaves the Detector Tracker's and the Template Tracker's boxes unchanged (checked on all six bursts: 0 of 203
frames differ from the earlier results).

Models and licence. `tools/nanotrack_models.py` downloads `nanotrackv3/nanotrack_backbone.onnx` and
`nanotrack_head.onnx` at commit 248663f of SiamTrackers and checks their SHA-256. The code is Apache-2.0
(`NanoTrack/LICENSE`, and the GitHub API). The weights have no licence text of their own. The repository's
training configuration (`NanoTrack/models/config`) lists GOT-10k, LaSOT, YouTube-BB, ImageNet VID and DET, and
COCO; the repository does not say which of these the published weights used, and several are for research or
non-commercial use only. So the weights are recorded as not cleared for commercial use (NOTICE,
DETECTOR.md). The published backbone has its input fixed at 255 x 255 and would reject the 127 x 127 template
crop; the script rewrites the two spatial input dims to symbolic ones in the protobuf and drops the stored
intermediate shapes (no `onnx` package needed). The weights and the graph are untouched.

Per frame:

1. The search crop is centred on the last box centre plus half the last motion. Its side is
   2.0 x sqrt((w + 0.5 (w + h)) (h + 0.5 (w + h))), as in NanoTrack. It is decoded straight from the JPEG at the
   largest DCT scale that still gives at least 0.8 x 255 px (`tjdec.decode` on the region), padded with the
   template's mean colour outside the frame, resized to 255 x 255.
2. The backbone gives 96 x 16 x 16 features, the head gives a 15 x 15 grid of object scores and of box sides.
   Post-processing follows the reference tracker: scale and aspect penalty, Hann window, box smoothing.
3. Score at least `NANO_OK` (0.95): the box is the tracked box. Below it: the Subject Detector runs in a region
   around the prediction and the network's box (association as in the Detector Tracker); a match gives the box
   and a fresh template. Else the Template Tracker's match with the seed's template (NCC at least `NCC_OK`).
   Else the frame is coasted. `out`, `lost` and `reacquired` as in the Detector Tracker. With the Neural
   networks setting off, `nano` is not offered and no NanoTrack model is loaded.

Test set and protocol as for the Crawl Tracker above (six bursts, 169 frames with a reference box, hit is IoU
of at least 0.5 with the YOLO reference chain; the reference favours the Detector Tracker). The reference chain
and the Detector Tracker and Template Tracker numbers are the same as above (reproduced: 139 and 43 hits).

| Burst | Ref frames | Nano hit | Nano mean IoU | Detector Tracker hit | mean IoU |
|---|---|---|---|---|---|
| crow | 39 | 32 | 0.67 | 35 | 0.89 |
| dive | 6 | 6 | 0.85 | 6 | 0.92 |
| bldg | 39 | 36 | 0.74 | 32 | 0.82 |
| pigeon | 19 | 11 | 0.53 | 11 | 0.55 |
| flyer | 28 | 26 | 0.72 | 17 | 0.62 |
| sparrow | 38 | 38 | 0.89 | 38 | 0.99 |
| all | 169 | 149 | 0.732 | 139 | 0.814 |

Nano minus Detector Tracker hit rate: +0.059, paired burst-bootstrap 95 % CI -0.040 to +0.186 (6 bursts, 20000
resamples). That is not a difference: 10 more hits, but the interval contains zero, and the mean IoU is lower
(0.73 against 0.81; the reference is the detector's own box, so a tighter agreement is expected of the Detector
Tracker). Nano minus Template Tracker: +0.627 (CI +0.296 to +0.834).

`NANO_OK` was chosen on these same bursts, so 149 is optimistic. Sweep of the threshold (hits of 169): 0.0 (the
network alone, never re-detects) 117; 0.5 105; 0.8 128; 0.9 139; 0.95 149; 0.97 145; 0.99 147. It is a plateau
from 0.95 up; below 0.9 a wrong cell wins with a score that is still high. The default 0.5 or the network alone
lose to the Detector Tracker (117 hits: -0.130, CI -0.28 to -0.025).

Where they differ:

- flyer R52_5532..5542: the Detector Tracker coasts and is lost from R52_5537 (its NCC fallback finds nothing);
  the network keeps the bird (IoU 0.55 to 0.90). This is most of the gain (+9). With the network alone flyer
  drops to 4 hits, so the detector re-detection is what stops it drifting later in the burst.
- bldg R52_6742..6750: the crow crosses the building; the Detector Tracker coasts and goes out, the network
  holds it (IoU 0.53 to 0.83). Same place where the Crawl Tracker gained. At R52_6766 the network is at IoU 0.45
  where the detector holds (0.98).
- crow R52_3248, 3261..3266: the network reports a score of 0.99 to 1.0 while its box covers only part of the bird
  (IoU 0.33 to 0.49); the detector holds these frames (0.63 to 0.97). The score does not tell a drifting box
  from a good one, so a fixed threshold cannot catch it. This is where the Detector Tracker is better.
- sparrow: all 38 hits; the box is on the bird but looser than the detector's (mean IoU 0.89 against 0.99).

Synthetic check (crow burst, R52_3264..3270 replaced by bird-free frames of the dive burst, as above): Nano coasts
3264-3268, lost 3269-3270, re-acquires at 3271 by detection (the Detector Tracker at 3272). No false box on the
empty frames.

Cost, per frame of the tracker, in ms. Tool: `time.perf_counter` inside the tracker (the `ms` field of every
frame of `track.track`), and a 30-frame micro benchmark on one crow frame for the split. The machine was
loaded by other jobs (load 7 to 40) during the runs, so the burst-wide medians are inflated by about three; the
micro benchmark ran at load 7 to 12 and the minimum is the most reliable number.

| Stage | Nano (min / median, one crow frame) | Detector Tracker, burst-wide (p10 / median, loaded) |
|---|---|---|
| decode | 51 / 60 (crop, DCT-scaled) | 116 / 210 (1/8 grey, full frame; done in the read-ahead threads) |
| model | 2.6 / 3.2 (backbone + head) | 302 / 431 (detector, 1 call per frame) |
| measure | shared, 0-50 | shared, 0-50 |
| post | 0.1 / 0.2 | - |

Across the six bursts (203 frames, load 25 to 40): 197 of 203 frames run the network alone; the detector runs on
about 21 frames, those that fall under `NANO_OK` (about one in ten), where the Detector Tracker calls it on every
frame. Wall time per frame through `track.track` in the same runs: 241 to 531 ms for nano (depending on
`NANO_OK`, four runs in parallel) against 698 ms for the Detector Tracker, so the network path is cheaper, but do
not read those wall numbers as speeds: load was 27 to 40. Through `POST /api/track` on 19 crow frames, tracking
only: 1.76 s for nano against 3.16 s for the Detector Tracker.

The decode is the cost of the network path, not the model. The JPEG entropy decoding of the whole frame runs
before the crop is cut out (about 50 ms for an 8192 px frame), and the crop position depends on the previous
frame's result, so it cannot be read ahead the way the 1/8 grey decode is.

Open points for the Nano Tracker:

- A drift signal that works: the network's score is not one (crow). Candidates: the network's box against the
  Template Tracker's NCC box, or a size-ratio check against the last good box.
- Run the crop decode of the two directions in parallel, and read the next frame's entropy data ahead.
- The bursts and the reference are the same as for the other trackers; `NANO_OK` needs a held-out burst.
- NanoTrackV2 (`nanotrackv2`) was downloaded and not evaluated. LightTrack and the ViT trackers above are the
  larger options if the crow frames matter.

## Tracked Bands (proposed)

The user's goal is to mark the subject, track it through the burst and re-run the AF analysis on it. `U` in
the page (`POST /api/track/apply {p, box, tracker}`) applies the shown track to its burst:

- Each frame's band, P(sharp) and rank come from the tracked box measured like the AF box (the merged p of
  `measure`). Frames without a tracked box (`out`, `lost`) get *no subject*. Burst Ranking reruns on those
  values (p minus a penalty for wrongpart, highest first), and the burst's best frame and band counts follow.
- The overlay is stored per folder and burst in `tracked.json` in the state folder. The rows, the caches and
  the ratings are not touched. `GET /api/tracked?d=` lists the overlays; Shift+U (`POST /api/track/undo {d,
  burst}`) removes one.
- The page applies the overlay after its normal band projection, in every rating mode and source. Thumbnails
  show a magenta T next to the band; the AF panel says "tracked · <tracker>"; the HUD and the burst header
  say the bands come from the applied track.

Headless check (scratch viewer on 127.0.0.1, scratch state, symlinked frames, headless Chrome): applying the
Crawl Tracker on bldg marked all 40 frames tracked (36 with a band badge; 4 nodata), R52_6731 showed "soft ·
tracked · Crawl Tracker" at p 0.16 instead of the AF box's unsure 0.60; Shift+U restored the AF-box bands
with no page errors.

Frames whose band changes against the AF-box band (camera's AF box, merged p, detector pass complete), per
tracker. "Moved" means both have a focus band and they differ:

| Burst | Frames | Crawl: moved / no box / tracked no band | Detector Tracker | Template Tracker |
|---|---|---|---|---|
| crow | 39 | 15 / 0 / 0 | 11 / 0 / 0 | 17 / 0 / 0 |
| dive | 23 | 12 / 6 / 0 | 7 / 7 / 1 | 9 / 7 / 0 |
| bldg (R52_6731) | 40 | 16 / 0 / 4 | 13 / 3 / 4 | 8 / 26 / 1 |
| pigeon | 31 | 5 / 18 / 0 | 7 / 0 / 9 | 8 / 0 / 10 |
| flyer | 32 | 21 / 0 / 1 | 16 / 4 / 7 | 20 / 0 / 3 |
| sparrow | 38 | 19 / 0 / 0 | 18 / 0 / 0 | 3 / 32 / 0 |

bldg with the Crawl Tracker, frame: AF band (p, share of the AF box on the subject) to tracked band (p):

- R52_6731 unsure (0.60, 47 % on the crow) to soft (0.16); R52_6742 unsure (0.58) to soft (0.27); R52_6736,
  6740, 6745 likely to unsure; R52_6753 sharp to likely; R52_6759 likely to unsure.
- R52_6737, 6756, 6758, 6761, 6763 unsure to likely; R52_6764 likely to sharp. At R52_6758, 6763, 6764 the AF
  box lies 0-5 % on the crow: the camera measured the building.
- R52_6766 sharp to unsure and R52_6767..6770 likely/sharp to nodata: the Crawl Tracker has lost the crow
  there (drift onto the building), so these changes are tracker errors, not focus findings.

Many "moved" frames elsewhere have the AF box fully on the subject (share 1.0) with an IoU of 0.02-0.3 between
the AF box and the tracked box: the tracked box is the whole bird, the AF box a small part of it, so the band
of the whole subject differs from the band of the focus point. The Detector and Crawl Trackers agree on the
tracked band on 123 of 203 frames; most disagreements are frames where one of them is out, lost or drifted.

### What carries over to the per-frame Camera source

The Camera source runs the Region Crawler from the camera's AF box on each frame independently. From this work:

- Seeding from the previous frame's subject: when the AF box drifts off the subject (bldg R52_6758, 6763, 6764: AF
  box 0-5 % on the crow), the previous frame's subject mask, placed at the constant-velocity prediction and
  dilated, is a better seed than the AF box. `sharp_crawl_at` with a prior does this; the Camera pass could
  keep the previous frame of the burst's mask and crawl both from the AF box and from the prediction, and keep
  the crawl that passes the tests below.
- Masks that stay off the background: take only the connected part of the finder's mask that meets the seed,
  and reject a crawl whose area jumps against the burst's running median (0.6-1.3), whose long side steps by
  more than 0.7-1.25, or whose mean Lab colour moves more than 25 from the subject's colour. On bldg these
  limits held the crow across a textured building for 9 frames where the detector lost it. They do not stop a
  leak onto background of the subject's own colour (sparrow on pavement, crow near bins).
- A no-NN "no subject here" test: a crawl counts as the subject only when the finder separates it (conf at
  least 0.3), its mask covers at least 0.6 of the placed prior with IoU at least 0.5, and the mean colour
  likelihood of the subject's colour histograms against the background's over the mask is at least 0.5. On the
  synthetic check this rejected all 7 bird-free frames. It needs a colour model from an earlier frame of the
  burst, so it applies from the second frame of a burst on.

## Open points

- Crawl Tracker: re-acquisition after a long loss (crow synthetic, crow 3264 on), leaks onto background of the
  subject's colour (sparrow pavement), end-of-burst drift (bldg 6761 on), the re-acquisition cost on long `out`
  runs (pigeon). A Defocus Map cue (a separate spike) could help tell a sharp subject from a soft background.
- The reference chain uses the Detector Tracker's detector. A hand-drawn box set on a few bursts would give an
  unbiased comparison.

- The test used one burst only. The next check is a set of bursts with a subject crossing others (flocks,
  people) and long occlusions.
- The classic constants are tuned on this burst. They need a broader set before anyone relies on the classic
  tracker with the Neural networks setting off.
- The region decode inside the detector call dominates the combined tracker's time.
