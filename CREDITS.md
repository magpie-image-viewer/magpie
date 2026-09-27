# Credits

r52 builds on the work of many people. This file lists the software, data and publications it relies on, with their licenses. None of the software below is included in this repository; see [NOTICE](NOTICE) for the license terms that apply to r52 itself and to the parts derived from other work.

## Software used at run time

| Project | Used for | License |
|---|---|---|
| [ExifTool](https://exiftool.org/) by Phil Harvey | Reading CR3 metadata (run as a separate program). Its Canon tag tables are the source of the value-to-text lookups in `field/fastmeta_tables.py`. | Same terms as Perl: Artistic License 1.0 or GPL-1.0-or-later |
| [libjpeg-turbo](https://libjpeg-turbo.org/) | Decoding the JPEG previews embedded in CR3 files (loaded with ctypes as `libturbojpeg`). | IJG License, BSD-3-Clause, zlib License |
| [NumPy](https://numpy.org/) | All numeric work. | BSD-3-Clause |
| [Pillow](https://python-pillow.org/) | Image decoding and resizing. | MIT-CMU (HPND) |
| [pandas](https://pandas.pydata.org/) | Tables in the analysis and field tools. | BSD-3-Clause |
| [Matplotlib](https://matplotlib.org/) | Plots in the field report and the research tools. | Matplotlib License (PSF-based) |
| [simplejpeg](https://gitlab.com/jfolz/simplejpeg) | Optional fast JPEG decoding in the research toolchain (`core/af_bird.py`). | MIT |
| [ONNX Runtime](https://onnxruntime.ai/) | Optional: runs the subject detector. | MIT |
| [ncnn](https://github.com/Tencent/ncnn) | Optional: runs the subject detector on a Vulkan GPU. | BSD-3-Clause |
| [FFmpeg](https://ffmpeg.org/) | Optional: decodes the HEVC preview of HDR (HEIF) CR3 files, run as a separate program. | LGPL-2.1-or-later or GPL-2.0-or-later, depending on the build |
| r52-sharplib | Optional C++ sharpness library and CPU subject finder, by the same author (separate repository). | GPL-3.0-or-later |

## Software used only for setup

| Project | Used for | License |
|---|---|---|
| [Ultralytics](https://github.com/ultralytics/ultralytics) | Exporting the YOLO11 segmentation model to ONNX and ncnn (`tools/det_export_ncnn.py`, see [docs/getting-started/DETECTOR.md](docs/getting-started/DETECTOR.md)). | AGPL-3.0, or an Ultralytics enterprise license |
| [Ultralytics](https://github.com/ultralytics/ultralytics) | Exporting the YOLO11s-pose model to ONNX for the subject-parts stage (`tools/parts_models.py`). | AGPL-3.0, or an Ultralytics enterprise license |
| [PyTorch](https://pytorch.org/) | Required by the exports. | BSD-3-Clause |
| [PNNX](https://github.com/pnnx/pnnx) (part of ncnn) | Converting the model to ncnn files during the export. | BSD-3-Clause |

## Models and data

- **Ultralytics YOLO11** segmentation models. The weights are not included; you download them from Ultralytics under AGPL-3.0 or an Ultralytics enterprise license.
- **Ultralytics YOLO11s-pose** (people, COCO keypoints), for the subject-parts stage. The weights are not included; you download them from Ultralytics under AGPL-3.0 or an Ultralytics enterprise license.
- **RTMPose-m trained on AP-10K** (animal keypoints), for the subject-parts stage, from OpenMMLab's [MMPose](https://github.com/open-mmlab/mmpose) (Apache-2.0). T. Jiang et al., "RTMPose: Real-Time Multi-Person Pose Estimation based on MMPose", arXiv:2303.07399, 2023. H. Yu et al., "AP-10K: A Benchmark for Animal Pose Estimation in the Wild", NeurIPS 2021 Datasets and Benchmarks. The AP-10K annotations are listed as CC BY 4.0 by their authors and as non-commercial in the MMPose documentation; the weights are not included.
- **COCO dataset** class names (`field/subject.py`). T.-Y. Lin et al., "Microsoft COCO: Common Objects in Context", ECCV 2014. The annotations are licensed under CC BY 4.0 by the COCO Consortium.

## Documentation and methods

- **Laurent Clévy**, [Describing the Canon Raw v3 (CR3) file format](https://github.com/lclevy/canon_cr3). The general reference for the CR3 container layout.
- **Phil Harvey**, the ExifTool Canon tag documentation, for the meaning of the AF-related maker-note fields.
- **GrabCut**: C. Rother, V. Kolmogorov and A. Blake, "GrabCut: Interactive Foreground Extraction using Iterated Graph Cuts", ACM SIGGRAPH 2004. The CPU subject finder in r52-sharplib follows this approach.
- **Max-flow / min-cut**: Y. Boykov and V. Kolmogorov, "An Experimental Comparison of Min-Cut/Max-Flow Algorithms for Energy Minimization in Vision", IEEE TPAMI 2004. The graph-cut step of the subject finder uses this algorithm.
- **Structure tensor**: the standard gradient structure tensor, used for edge-orientation measures in the focus kernel (`field/native/r52fb.c`).

## Trademarks

Canon and EOS are trademarks of Canon Inc. r52 is an independent project and is not affiliated with or endorsed by Canon.
