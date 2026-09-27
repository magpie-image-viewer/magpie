# In-camera blur/out-of-focus detection (R5 II): parked

Status (2026-09-25): **parked, revisit later.** The camera's result is written to EXIF, but only in the
JPEG. On the user's test shoot the detection did not work in any useful way: the camera itself showed
little, and the user judged it not working. Nothing from it is used by the viewer or the sharpness library.

## The feature

Playback menu, "Blur/Out-of-Focus image detection": Icon display, Show detect. frame, Detection level
(Low / Standard / High). From Canon's manual:

- It judges blur "based mainly on faces in JPEG/HEIF images of people".
- It is not performed on RAW images, without the electronic shutter, with manual focus, or with
  Subject to detect = None. The same applies to focus bracketing, multiple exposures, expanded ISO (H),
  VR lenses and dual shooting.
- With RAW+JPEG/HEIF, playback shows the RAW, so no icon appears unless the JPEGs go to a separate card.
- Canon says results may be inaccurate at high ISO, for non-frontal, small, edge or covered faces, and for
  photos of prints or screens. It may fire on non-human subjects.
- DPP can sort and filter by the result.

## What the files carry

Test shoot: card `EOS_DIGITAL`, `DCIM/100EOSR5`, R52_7657 to R52_7775. That is 119 RAW+JPEG pairs,
ISO 1000 to 12800, Subject to detect = People, a person indoors and a photo print. The card may since
have been reformatted.

- **CR3: nothing.** The CR3 maker note has neither tag. A 2026-09-25 sweep of 1353 numeric tags over the
  rated CR3s also found no sharpness indicator (scripts in `cr3_tag_sweep/`, below).
- **JPEG: two tags that exist only there,** in the Canon maker note. ExifTool 13.55 does not name them.
  - `0x405f`, 13 x int16: settings. Value [1] switched 0 to 1 when Icon display was enabled (from
    frame 7682). Value [2] switched 0 to 1 when Show detect. frame was enabled (from 7738). Value [3]
    was 1 throughout (probably the detection level). Value [0] was 26.
  - `0x405e`, 15 x int32: the per-frame result. Value [0] is 60, its byte length. [11] and [12] are the
    detection frame's top-left x and y on the 8192x5464 image, and [13] and [14] its size (464 x 464).
    Drawn on the frames, the box sits on the eye. [1] took the values 1, 2 and 4, [10] took 1, 2 and 3,
    and [2], [8] and [9] look like scores. On 73 of 119 frames all values are 0 (no detection).
- **Unresolved:** which field is the blur grade. [10] does not follow visible blur. R52_7750 and 7753 are
  badly motion-blurred and R52_7738 is sharp, but all three have [10] = 3. Decoding it needs the camera's
  own icon per frame, or DPP.

## Files in this folder

This folder is parked: nothing in the viewer, `field/`, `core/` or `analysis-scripts/` imports it. There
are no tests for it.

- `canon_mn.py`: reads the top-level Canon maker note of a JPEG or CR3. `--blur *.JPG` prints both tags.
- `cr3_tag_sweep/`: the CR3 tag sweep, a scratch record rather than a finished tool. Each script takes the
  work folder as its first argument. The data they read and write (the dump, pickles, tables, and the
  rating table) are not in the repository: EXIF dumps carry camera and lens serial numbers.
  1. Dump every tag of the rated CR3s into `WORKDIR/dump_n.txt` with exiftool 13.55. The exact command
     was not kept; the dump's format matches `exiftool -a -u -U -G1:3 -D -n -s -@ cr3_list.txt`.
     Extract the binary maker-note tags 0x4033, 0x4035 and 0x4037 of each file into
     `WORKDIR/bin/<file's folder>/<name>.Canon_0x40xx.dat` (for example with `exiftool -b -w`).
  2. `parse.py WORKDIR` parses the dump into `parsed.pkl`; `vary.py WORKDIR` lists the tags that vary.
  3. `features.py WORKDIR FRAMES.csv` builds `features.pkl`. `FRAMES.csv` lists the rated frames with the
     columns path, rating, burst, iso, dir and file.
  4. `auc.py WORKDIR` ranks the features by how well they separate sharp from soft, motion and wrong-part
     frames, pooled and within bursts (`auc_all.csv`). `perm.py WORKDIR` checks the within-burst ranking
     with a burst-label permutation test.
  They need numpy and pandas.

## If revisited

- The result needs RAW+JPEG or RAW+HEIF, which costs card space and buffer depth.
- For animals, test with Subject to detect = Animals, RAW+JPEG Large, electronic shutter. Record the
  camera's icon for a few frames so the fields in `0x405e` can be tied to the grade.
- Compare the grade with the viewer's `p_sharp` and the user's ratings before trusting it.
