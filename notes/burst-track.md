# Burst subject tracking (prototype)

Status: prototype, display only. Nothing it computes is stored in the caches or used by the bands; no
`CACHE_V` / `MODEL_V` change.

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

A single-object tracking network was considered and not built:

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

## Open points

- The test used one burst only. The next check is a set of bursts with a subject crossing others (flocks,
  people) and long occlusions.
- The classic constants are tuned on this burst. They need a broader set before anyone relies on the classic
  tracker with the Neural networks setting off.
- The region decode inside the detector call dominates the combined tracker's time.
