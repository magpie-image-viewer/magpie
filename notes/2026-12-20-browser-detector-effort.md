# Browser port: the subject detector, effort review (2026-12-20)

Owner, 2026-12-19: "Subject detector - review the effort first, I need to review some shots first so I think we can
skip it for now." Read only: nothing was built or changed. Facts from main 4d9f72b (an Explore agent's sweep, checked
where a point below rests on them). No durations, by the owner's rule: the pieces, what each touches, and the risks.

## What the native subject stage is

- Detector: YOLO11 segmentation, `field/subject.py` (784 lines). Default model `yolo11m-seg.onnx` (90.5 MB, opset 18,
  dynamic input, outputs [1,116,anchors] = box + 80 COCO classes + 32 mask coefficients, and [1,32,h,w] mask protos).
  Classes kept: person, vehicles, animals. Pass 1 at 640 px long side, a refine pass on the pick grown 15 %, class-aware
  NMS (IoU 0.5, conf 0.20), masks = sigmoid(coef . proto) > 0.5, the pick rule (conf, distance, overlap bonus).
- Runtimes: onnxruntime (CPU) or ncnn/Vulkan (`field/det_backend.py`, 445 lines). The viewer's default mode is fast
  (ncnn fp16 on a GPU, else an INT8 onnx model on the CPU); exact is fp32. The INT8 model is not on this machine (only a
  symlink to an unmounted drive).
- Measurement on the mask: `field/subject_cpu.py` (510), `field/submeasure.py` (248), `focus_abs.measure_subject`,
  `field/roi.py` (214): all sharplib kernels.
- Tracking and selection: `field/track.py` (2264 lines, NCC tracker, crawler, patch tracker, the combined tracker
  that runs the detector per frame), `field/trackjob.py`, `/api/track`, `/api/trackcands`, AutoSubject
  (`/api/autoseed`, Seed Merge), undo; stored in tracked.json and the frame-measurement cache.
- Readers: `/api/subject`, the Subject target rows (`field/subject_target.py`), the Subject Fusion zone
  (`track.measure_zone`), the Inspector's subject and afsub modes, librows' subject basis, the page's T, K, L (Follow:
  Subject), S, AutoSubject.
- Versions in keys: subject MODEL_V s4, SM_V m8, track VERSION t37.

## What the browser has today

- The sharplib code of the subject stage (mask features, Subject Measure kernels, tracker, crawler, patch tracker) is
  already compiled into crxweb.wasm; none of it is exported (web/build.sh EXPORTED_FUNCTIONS).
- No neural-network runtime. The page greys T, AutoSubject, K, Clear subject, the detector settings; hides Follow:
  Subject and S. burstcols.js fills the subject columns as native with the detector off.

## The pieces of work

1. Runtime spike (decides everything after it). Load yolo11m-seg in onnxruntime-web (WASM SIMD with threads; WebGPU as
   an option, vendor-neutral) in an engine worker, run it on a sample covering the bodies and noise bands, compare
   boxes, classes, confidences and masks against native exact. Kill criterion to set before it runs: for example the
   picked subject's box IoU and mask IoU against native over the sample, and the speed per frame on a 7000-frame shoot.
2. Pre- and post-processing in JS or C++: the region decode at a DCT scale (turbojpeg's scaled decode; the engine has
   only full-scale decodes today), the letterbox, NMS, masks, the pick rule, the refine pass, segment_box.
3. Subject measurement: export the subject_cpu and submeasure kernels, port `mask_features`, `measure_subject`,
   `roi.py`; check against native as the RAW Box was checked (identical given the same mask).
4. Manual selection (T, Shift+T): `/api/subject`, the selection store in IndexedDB, the Subject target rows, librows and
   Inspector subject modes, Follow: Subject, S. This is the first piece the owner could use.
5. The burst tracker (K) and the combined tracker: the largest piece (track.py), many exports, the per-frame detector
   runs, the undo. Seed Merge and AutoSubject sit on top of it.
6. Subject Fusion zone and its Green Detail cache: Green Detail needs Burst Registration, which stays native only (owner,
   2026-12-19), so the zone would be ported without it, as the AF box rows are.

## Risks

- Equality: the browser's network output will not be bit-identical to native's (another runtime, other kernels, fp16 or
  INT8 in fast mode). Every port so far was checked to identity or to a SIMD tolerance; here the check has to be on the
  outcome (same subject picked, mask IoU), and a mask that moves by a pixel moves every subject reading after it.
  Native fast and exact modes already differ from each other in the same way.
- Size and memory: the model is 90.5 MB fp32 (an fp16 copy about half, INT8 about a quarter, to be rebuilt: the INT8 file
  is missing here). Each engine worker that runs it holds its own copy unless one worker owns the detector.
- Speed: unmeasured. A 640 px YOLO11m on WASM threads is far heavier than anything the engine runs now; WebGPU is faster
  where present but not everywhere.
- Licence: YOLO11 weights are AGPL-3.0 (Ultralytics); serving them from a public site needs the owner's decision.
  onnxruntime-web is MIT. web/ would ship a third-party runtime (today it ships crxfast and libjpeg-turbo builds only).
- Scope drift: the owner is reviewing shots that may change the detector itself; porting before that review risks
  porting a moving target.
- Hosting: GitHub Pages serves the model file to every visitor (size, caching).

## Decisions for the owner before any work

- Whether to port at all after the shot review, and which part first (manual T only, or the tracker and AutoSubject too).
- Runtime and precision: onnxruntime-web WASM or WebGPU, fp32 / fp16 / INT8.
- The acceptance rule: outcome-level agreement with native (subject picked, mask IoU) instead of identity.
- The licence and the hosting of the model.
