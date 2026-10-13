# Deep Research problem statement: Canon Dual Pixel RAW on the EOS R5 Mark II

Written for Gemini Deep Research (2026-10-15). This is a factual question: we need verifiable facts with sources, not
method surveys. For every fact give the source (Canon manual page, firmware notes, ExifTool / LibRaw / rawspeed source
file and line, a forum post by a named developer). Say "not found" rather than estimate. Do not quote accuracy or
speed figures that have no source.

## Answered by the user (2026-10-15)

- Dual Pixel RAW came to the R5 Mark II with firmware 1.3.0.
- As far as the user recalls, DPRAW allows no continuous shooting (single frames only). So DPRAW frames can serve as a
  static calibration reference (focus ladders), not as burst data. Later the same day the user noted that firmware 1.3.2
  may add burst shooting with DPRAW (unconfirmed). Question 1 should confirm the burst limits per firmware.

## Context

We analyse focus in Canon CR3 bursts (EOS R5 Mark II, also R5) by reading the RAW Bayer data directly. Our
decoders are our own CRX decoder (crxfast) and rawpy / LibRaw as the fallback. A recent firmware is reported to add
Dual Pixel RAW (DPRAW) to the R5 Mark II. We want to use DPRAW frames as a physical reference: the disparity between
the two photodiode images measures defocus (sign and size), and motion blur shows no disparity.

## Questions

1. Availability on the R5 Mark II: which firmware version added Dual Pixel RAW, with the release-notes link. Any
   restrictions: drive modes and maximum burst rate with DPRAW, electronic vs mechanical shutter, C-RAW vs full RAW,
   ISO limits, crop modes, pre-capture, file size.
2. File format: how a DPRAW CR3 stores the two images. Is it the full sum plus one half (A+B and A), or two halves?
   Which CR3 track / box / CRX plane holds the second image, its bit depth, its compression (same CRX coding?), and
   any black level or scaling difference between the images.
3. Decoder support: does LibRaw (and rawpy) expose the second image of a CR3 DPRAW file (API, version, example)?
   Does rawspeed, darktable, RawTherapee, dcraw or any open tool decode it? Any public documentation of the CR3 DPRAW
   layout (for example lightcraft, the CR3 format notes by Laurent Clévy, ExifTool tags).
4. Geometry: on Canon dual-pixel sensors, in which direction are the photodiodes split (left/right for every pixel?)
   and is the split the same for all colour channels? Published relations between the A/B disparity in pixels and
   the defocus (circle of confusion diameter) as a function of f-number and focal length; any Canon or academic
   calibration of that relation (for example Google's dual-pixel depth papers: Garg et al. 2019, Punnappurath and
   Brown 2020, Abuolaim and Brown 2020 "defocus deblurring using dual-pixel data"), and what they report about the
   disparity's dependence on aperture, the lens's exit pupil and the image height.
5. Known pitfalls: vignetting and shading differences between the A and B images across the frame, the effect of
   lens corrections, the effect of extenders, and the sign convention (front vs back focus).

## Constraints

- Our runtime is CPU only (numpy and C++). We will decode the second image ourselves if it uses CRX coding.
- No per-lens tables in the runtime; a research calibration per lens is fine.

## What we want back

- A short fact list per question with sources.
- The exact storage layout of the second image if documented anywhere, or the closest open-source code that reads it.
