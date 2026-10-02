# Models for subject detection and burst tracking: review and UI proposal

Date: 2026-10-03. Base: main 7a124ba. Research note, no code change, no decisions. Names follow `docs/viewer/ALGORITHMS.md` (Subject Detector, Detector Tracker, Template Tracker, Crawl Tracker, Nano Tracker, Region Crawler, Detector Engine).

## 1. Method and caveats

- Current-state claims were checked against the code at 7a124ba; paths are repository-relative.
- Timings: Python `time.perf_counter` inside a throwaway bench script kept in scratch (not committed). One crow burst, 8192x5464 JPG frames, 12 frames from the seed, first call excluded, 7 repetitions, median.
- Machine: 16 cores, AMD Radeon 860M iGPU (ncnn Vulkan, RADV), onnxruntime 1.30.0 CPU provider only, machine load about 1.6 to 5. Numbers are indicative, not a benchmark suite.
- Accuracy numbers quoted below come from `notes/burst-track.md` (6 bursts, 203 frames, 169 with a reference box, hit = IoU >= 0.5). The reference is a detector chain, so it favours the Detector Tracker. It is detector agreement, not human ground truth, and the Nano threshold was tuned on the same bursts (optimistic).
- Vendor speed numbers from the web (T4 TensorRT, A100, iPhone) are GPU or mobile figures and cannot be compared with the CPU and iGPU numbers here.
- Licence facts were read from GitHub licence files and READMEs on 2026-10-03. This is not legal advice.

## 2. Models in use today

### 2.1 YOLO11m-seg (Subject Detector)

- Role: finds the subject and its mask. Pass 1 detects inside a search region; pass 2 (`segment_box`) refines on a tight crop with the mask. Letterbox 640 px. Classes `SUBJECT_CLASSES`: COCO person, vehicles 1-8, animals 14-23. `CONF_MIN` 0.20, `NMS_IOU` 0.5, `MODEL_V` s3 (`field/subject.py`).
- Used by: Subject Detector on every analysed frame when neural networks are on; Detector Tracker (association per frame); Nano Tracker (re-runs the detector when the score is below `NANO_OK` 0.95); seed placement.
- Backends (`field/det_backend.py`): `MAGPIE_DET_BACKEND` auto/ncnn/ort. ncnn (Vulkan) needs `<model>.ncnn.param` and `.ncnn.bin` next to the onnx; the ncnn export drops the anchor decode and `decode_raw` rebuilds output0 and output1 in numpy. `tools/det_export_ncnn.py` makes the ncnn files from the `.pt`. Otherwise onnxruntime with the providers list.
- Model choice (`field/subject.py`): `MAGPIE_SUBJECT_MODEL`, else first present of `yolo11m-seg.onnx`, `yolo11m_dyn640.onnx`, `yolo11m.onnx`. The last two are boxes-only (no mask). Models outside `UNTAGGED_MODELS` (`yolo11m-seg.onnx`, `yolo11m-seg_int8_mmx.onnx`) get a `+<stem>` tag in cache keys (`model_tag()`).
- Cost, ms per call at 640 px (detect = letterbox + inference + decode + mask):
  - ort fp32 yolo11m-seg: detect 209 (min 148), segment_box 192.
  - ort INT8 (`yolo11m-seg_int8_mmx`): detect 71 (min 65), segment_box 129.
  - ncnn fp32 iGPU: detect 75, segment_box 110.
  - ncnn fp16 iGPU: detect 42, segment_box 74.
  - Comparison only (COCO weights, not selected by the runtime by default): yolo11s-seg ort fp32 detect 51, yolo11l-seg 167.
  - Region decode adds about 54-86 ms (683x439 decode, median about 62); session open 0.14-0.39 s.
- Licence: Ultralytics code and weights AGPL-3.0 (or Ultralytics enterprise licence). Weights are not in the repository; the user fetches them (`launch.py` runs the export in a separate venv). Magpie's own code is GPL-3.0-or-later. See section 3.

### 2.2 Fast and exact modes, INT8 CPU model

- `af_field.py:162-185` `det_open(mode)`; `FAST_CPU_MODEL` = `yolo11m-seg_int8_mmx.onnx` (`af_field.py:159`).
- Fast: sets `MAGPIE_NCNN_FP16=1` unless set. If the first provider is not ncnn and `MAGPIE_SUBJECT_MODEL` is unset, it switches to the INT8 model when that file exists. Exact: fp32 everywhere.
- Consequence: on a machine without Vulkan, Fast means the INT8 ort model (about 71 ms per detect, versus 209 fp32); with ncnn it means fp16 (about 42 ms).
- No script in the repository produces the INT8 file (`docs/getting-started/DETECTOR.md` says so). The int8 files exist only on the author's model drive. A fresh install therefore gets Fast = fp32 on CPU-only machines unless the user supplies the file. This is a documentation and reproducibility gap.
- Licence: derived from the AGPL weights, same terms.

### 2.3 Boxes-only fallback models

- `yolo11m_dyn640.onnx`, `yolo11m.onnx`: detection without mask. The catalogue labels them "(boxes only)" (`field/engines.py` `_opts_det_model`). Used only when `yolo11m-seg.onnx` is missing. Same AGPL-3.0 licence. Not measured separately (no mask decode, so cheaper than the seg model).

### 2.4 Trackers (`field/track.py:77`, `TRACKERS = ('combined', 'classic', 'crawl', 'nano')`, `VERSION` t9)

- Detector Tracker (`combined`): detector association per frame plus Template Tracker fallback; Seed Merge (`_merge_ends`) for Auto Seed. Cost 185 ms per frame with ncnn fp16 (detector 145, decode 92), 177 with ort INT8, 281 with ort fp32. Reference-chain agreement: 139 hits of 169, mean IoU 0.814 (it is the reference's own family, so this is the favourable case).
- Template Tracker (`classic`): normalised cross-correlation on a 1/8 grey decode, sharplib `sharp_track_peaks`. 23 ms per frame (decode 61 ms runs in read-ahead threads, NCC 5 ms). 43 hits, mean IoU 0.252. Needs no network; the automatic choice when neural networks are off.
- Crawl Tracker (`crawl`): seeded Region Crawler, sharplib `sharp_crawl_at` (`sharp_crawl_at_dfx` when `MAGPIE_CRAWL_DFX=1`). 62 ms per frame (decode 79, crawl 38). 102 hits, mean 0.550; versus Detector Tracker -0.219 IoU (CI -0.355 to -0.061). Commit 7a124ba made it always return `mask` and `crawl_box` (the prior box, or an ellipse when no crawl holds). It is still hidden behind the experimental `xcrawl` switch in the page, although `af_viewer.py:1248` already passes `xcrawl=True` (the page hides it itself).
- Nano Tracker (`nano`, `field/nanotrack.py`): NanoTrackV3 Siamese, backbone + head onnx on onnxruntime CPU, `THREADS` = `MAGPIE_NANO_THREADS` or 2; `variants()` globs `nanotrack_backbone*.onnx`. Cost 61-63 ms per frame (decode 47, model 3 ms); all 11 tracked frames were by Nano. 149 hits, mean 0.732; versus Detector Tracker +0.059 IoU (CI -0.040 to +0.186). Weak case: a crow with score 0.99-1.0 at IoU 0.33-0.49, so the score does not flag drift. Threshold sweep for `NANO_OK` (hits): 0.0:117, 0.5:105, 0.8:128, 0.9:139, 0.95:149, 0.97:145, 0.99:147. NanoTrackV2 was downloaded but never evaluated.
- Availability: `trackers(nn)` filters; `af_viewer.track_pick` (`af_viewer.py:1891-1904`) falls back to the Detector Tracker (networks on) or Template Tracker (off), with a note.
- Licence: NanoTrack code Apache-2.0 (HonglinChu/SiamTrackers). Weights carry no licence text; their training sets (GOT-10k, LaSOT, YouTube-BB, VID, DET, COCO) are partly research or non-commercial, so `DETECTOR.md` marks them "not cleared for commercial use". `tools/nanotrack_models.py` downloads a pinned commit (248663f) with a SHA-256 check; nothing is shipped. Compatibility with GPL-3.0-or-later distribution is unproblematic for the code; the weights are the open question and are not redistributed.
- Template and Crawl trackers run in sharplib (GPL-3.0-or-later, same author), no weights.

### 2.5 sharplib CPU subject finder

- `field/subject_cpu.py` (`SM_V`): `finder()` calls sharplib `sharp_subject_rgb`, a non-neural subject finder seeded from a box. Only the Template Tracker uses it, as the mask that weights its template (`field/track.py` `finder_mask`); no Camera or Hybrid source exists any more. No weights. Licence GPL-3.0-or-later. Not timed separately (inside the Template Tracker's 23 ms).

### 2.6 Unused pose models

- `models/yolo11s-pose.onnx` (40 MB, Ultralytics, AGPL-3.0) and `models/rtmpose-m_ap10k.onnx` (54 MB, OpenMMLab mmpose, code Apache-2.0; the AP-10K training-data licence was not verified).
- No runtime code loads them. Only `field/engines.py` `_opts_det_model` filters names containing pose, rtmpose, nanotrack, ap10k out of the model list. They served the parts stage removed in commit 58f2fff (with the Camera and Hybrid sources); commit 810c762 had `launch.py` fetch them. Dead weight on disk. Suggestion for the owner: delete them, and drop the filter words once no such file is expected.

### 2.7 Engine catalogue (`field/engines.py`)

- SPECS: tracker (setting key `K`, kept in the browser), det_mode, det_backend, det_model, ort_provider, ort_threads, box_backend, nano_variant (group `exp`). Labels: 'Burst tracker', 'Detector mode', 'Detector backend', 'Detector model', 'onnxruntime provider', 'onnxruntime threads', 'Box backend', 'NanoTrack model'.
- Environment variables override settings and show as `forced`; `inert` marks a control that does nothing now; `DET_RESTART` lists settings that free the detector session.
- `_opts_tracker` skips crawl unless `ctx.xcrawl`, labels it 'Crawl Tracker (parked)', and labels Automatic as `Automatic (Detector Tracker)` or `Automatic (Template Tracker)`. `_opts_det_model` labels 'Automatic (yolo11m-seg)', '(boxes only)', '(INT8, CPU)'. det_mode options 'Fast (GPU fp16 / INT8)', 'Exact (fp32)'. Box backend options 'C++ (sharplib)', 'python (boxkern kernels)', 'numpy'.

### 2.8 Third-party runtimes

- onnxruntime: MIT. ncnn: BSD-3-Clause (plus bundled third-party parts). sharplib: GPL-3.0-or-later. All listed in `NOTICE`.

## 3. Licence compatibility note (AGPL weights, GPL-3.0-or-later program)

- Magpie loads Ultralytics weights at run time; it does not ship them. `NOTICE` and `DETECTOR.md` already say so.
- AGPL-3.0 and GPL-3.0 each allow linking or combining with the other (section 13 of each), but the combined work then carries both sets of terms. Practical effect: anyone distributing a bundle that includes the weights must offer the corresponding source under AGPL terms.
- The AGPL network clause matters if the viewer were offered to other users over a network with modified weights or code; the viewer is a local tool today.
- Commercial use of the Ultralytics weights needs the Ultralytics enterprise licence; this holds for YOLO11, YOLO12, YOLO26 and YOLOE alike. Apache-2.0 detectors (RF-DETR seg, RT-DETR, D-FINE) would remove that constraint.
- Not legal advice; the owner should confirm before any bundled release.

## 4. Newer candidates (licence and fit)

Fit is for birds and animals in burst tracking with a seeded box and a mask for focus measurement. Only the licence column is verified from sources; fit and speed are reading-based.

- Ultralytics YOLO26 (m-seg): AGPL-3.0. COCO mask mAP 44.1, box 52.5 (vendor); Ultralytics-reported CPU ONNX 328 ms (their hardware), 23.6 M params; DFL-free, NMS-free end-to-end option. Same licence as today, so a drop-in on the export path; the export script (pnnx layer names) would need rechecking because the head differs.
- YOLO12: AGPL-3.0. Ultralytics itself warns it can be unstable, memory hungry and slower on CPU and recommends YOLO11 or YOLO26. Low priority.
- YOLOE (open vocabulary: text prompt, visual prompt, prompt-free `-seg-pf`): AGPL-3.0. Fit: a visual or text prompt would find species outside COCO's animal classes (COCO has only bird, cat, dog, horse and others). Worth a test on non-COCO subjects.
- RF-DETR (seg N to 2XL): Apache-2.0 (detection XL and 2XL are PML 1.0, not Apache). DINOv2 backbone. README T4 TensorRT: Seg-M 5.9 ms, mask AP 45.3, versus YOLOv11-M-Seg 6.9 ms (38.5) and YOLO26-M-Seg 6.32 ms (44.0). Best licence and mask quality on paper; CPU and ncnn cost unknown (transformer; ONNX export and ncnn support to check).
- RT-DETR: Apache-2.0. Box-only unless a seg variant is used; lower value than RF-DETR.
- D-FINE: Apache-2.0. Boxes only.
- DEIMv2: custom non-commercial licence (field-of-use restriction), not compatible with GPL. EdgeCrafter (same lab): no assertion. Exclude.
- SAM2 / SAM2.1-tiny: Apache-2.0 code and checkpoints. `sam2.1_hiera_tiny` 38.9 M params, 91.2 FPS on an A100 (vendor). Mask propagation from a seed box could replace the Detector Tracker's re-detection; CPU cost likely too high without an optimised export.
- EdgeTAM: Apache-2.0; 16 FPS on an iPhone 15 Pro Max, "22x faster than SAM 2" (vendor). EfficientTAM: Apache-2.0. SAMURAI: Apache-2.0 (SAM2-based, last push 2025-03). These are the mask-propagation candidates sized for edge devices.
- SAM3: custom SAM Licence with trade-control and no-reverse-engineering clauses; not clearly GPL-compatible. Exclude until reviewed.
- VitTrack: Apache-2.0 (opencv_zoo, with onnx and int8bq files); needs OpenCV > 4.8; vendor says 20% faster than NanoTrack on ARM single thread. Magpie has no OpenCV dependency; onnxruntime could run the onnx. Natural drop-in next to Nano Tracker.
- MixFormerV2: MIT (last push 2024-04). OSTrack: MIT (2023-08). LightTrack: MIT (2021-12). Heavier or older than NanoTrack; OSTrack and MixFormerV2 are the accuracy-leaning options.
- LightGlue: Apache-2.0, but SuperPoint weights are restrictive; DISK is fine. 20 FPS at 512 keypoints on a desktop CPU (vendor). XFeat: Apache-2.0, real time on CPU at VGA. Keypoint matching tracks rigid texture well and birds poorly (feathers, pose change); low expectation.
- mmdetection RTMDet-Ins: Apache-2.0 code (last push 2024-08); weights and training-data terms not verified.

### What to evaluate next (suggestions, no decisions)

1. RF-DETR seg-S/M on the same 6 bursts: mask quality for focus measurement, ms per frame on CPU through onnxruntime and (if exportable) ncnn. Clears the AGPL constraint if it matches YOLO11m-seg.
2. YOLO26m-seg as a like-for-like swap (same licence): recall on animals, speed, and whether `tools/det_export_ncnn.py` still works.
3. VitTrack through onnxruntime beside Nano Tracker, with the same Detector Tracker re-seeding rule. NanoTrackV2 also still needs its evaluation. A drift check that does not rely on the Siamese score is the real gap (crow case).
4. EdgeTAM or SAM2.1-tiny as a mask-propagating tracker on a short burst, to see whether masks stay good enough to drop the per-frame detector.
5. A reference that is independent of the Detector Tracker (human-made boxes on a subset), since every number above favours the reference's own family.

## 5. UI proposal

Current settings page (`viewer/index.html`): one closed Analysis section holds seven mixed rows, and the same tracker choice is reachable three ways (dropdown, K key, Experimental switch), with the parked Crawl Tracker hidden behind a separate switch.

### 5.1 Three cards

Card 1: Subject detector
- On/off switch (replaces 'Neural networks').
- Model select. Shows 'Automatic' with the resolved model and why, for example `Automatic: yolo11m-seg INT8 (no GPU backend, Fast mode)`.
- Mode: Fast or Exact, with one-line costs from section 2.1: Fast about 42 ms per detect on a GPU (ncnn fp16) or about 71 ms on CPU (INT8); Exact about 209 ms on CPU (fp32), indicative.
- When the INT8 file is missing, the Fast line says so and gives the fp32 cost instead of silently falling back.

Card 2: Burst tracker
- One control (a list) replaces the dropdown, the K cycle and the Experimental Crawl switch. Entries with cost lines: Automatic (resolved name and reason), Detector Tracker (about 185 ms per frame, most accurate against the reference), Template Tracker (about 23 ms, no network), Nano Tracker (about 63 ms), Crawl Tracker (about 62 ms, experimental).
- K cycles the same list, in the same order, including Crawl Tracker only when it is shown in the list.
- The NanoTrack model select appears inside this card when Nano Tracker is chosen (moved out of Experimental).
- A disabled entry shows its reason inline (for example "needs the detector, which is off"), not only in a tooltip.

Card 3: Performance (collapsed)
- Detector backend, onnxruntime provider, onnxruntime threads, Box backend. Each shows `Automatic: <resolved> because <reason>` and its `forced` or `inert` reason inline.

### 5.2 Current labels and locations that change

- `viewer/index.html:7881-7885`: `<h4>Analysis</h4>`, the 'Neural networks' switch (`data-nn`, tip `nt`) and `engRows([...,'tracker'])`. Becomes Card 1 (switch, model, mode); tracker row leaves.
- `viewer/index.html:7887-7897`: `<h4>Experimental</h4>`, the 'Show experimental options' switch (`data-xshow`), the 'Crawl Tracker · K cycle' `parked` row (`data-xcrawl`, tip `ct`, line 7896) and `engRows(['nano_variant'], true)` (line 7897). The Crawl row and `nano_variant` move into Card 2; the occluder and denoiser rows stay.
- `viewer/index.html:7907-7911` `setSecOpen`: the 'set:Analysis' section default-closed rule; Card 3 becomes the closed one.
- `viewer/index.html:7921-7945` `engRows`: the crawl filter (`!S.xcrawl`), `forced` and `inert` tags, 'Unavailable here' tooltip and the `K` hint on the tracker row. These become inline text and the K hint moves to the card.
- `viewer/index.html:7946-7961` `engChange`: toasts per id; update ids if rows are merged.
- `viewer/index.html:6229-6239`: `TK.kind` crawl reset, `TK_NAME`, `tkKinds()` (depends on `S.xcrawl`) and `tkKind()` (K cycle, toast). The cycle list comes from the single control.
- `viewer/index.html:3375`: key-table text 'Detector Tracker -> Template Tracker -> Nano Tracker (-> Crawl Tracker, parked: only with the Crawl Tracker option under Experimental in the settings)'.
- `viewer/index.html:3536`: `xshow` and `xcrawl` fields of the state `S`; `viewer/index.html:8045-8047`: the `d.xcrawl` handler.
- `TK_NAME` display strings reused at `viewer/index.html:4751, 6345, 6562, 6574, 6586`; names stay, only the source of the list changes.
- `field/engines.py`: 'Burst tracker' label and the `xcrawl` skip and '(parked)' label in `_opts_tracker`; 'Automatic (...)' labels in `_opts_tracker` and `_opts_det_model` gain the reason text; `nano_variant` group `exp` becomes `models`.
- `af_viewer.py:1248` (`xcrawl=True` in the ctx), `af_viewer.py:1236` area (`tracker_why` strings), `af_viewer.py:1891-1904` (`track_pick` fallback note) and `af_viewer.py:3104` (track API docstring): carry the resolved name and reason to the page.
- Docs: `docs/viewer/KEYS.md` and `docs/viewer/USER-GUIDE.md` (K key and settings text); `docs/viewer/ALGORITHMS.md` only if Crawl Tracker's *(proposed)* status changes.
- Rules for the change: every button tip names its hotkey; progress text stays in the top-bar activity area; blind mode keeps hiding scores.

## 6. Open points

- Whether the Crawl Tracker stays experimental after 7a124ba (it loses to the Detector Tracker on the detector-chain reference; that reference is not independent).
- Whether to ship an INT8 export script so the Fast CPU path reproduces on a fresh install.
- Whether to remove the two pose models and their filter words.
