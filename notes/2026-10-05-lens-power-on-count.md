# LensInitializationCount of 4608 is a real value

(renamed from LensPowerOnCount on 2026-10-05)

Agent note, taken from the unmerged branch `r5m2-crxfast` (`notes/crxfast-r5m2-meta.md`), which
was not merged because the viewer keeps the Python reader for the R5 Mark II CTMD tags.

- LensInitializationCount, LensFocusDriveCount and LensDriveCount2 are CMT3 LensInfo values (3-byte
  big-endian at bytes 6, 9 and 12 of tag 0x4019), not CTMD values.
- 16 of about 41k frames show 4608 (0x1200), all from one session (one card, frames 1944 to 1959,
  RF100-500). The exiftool fork `canon-r5m2-makernotes` reads 4608 for the same files.
- The counter grows with the focus drive count across sessions (4539, then 4608, then 4630 and
  later 4635, 4636), so 4608 is a real count that happens to equal 0x1200, not a two-byte misread.
- No code change, no CACHE_V bump.

The same branch also checked the Python CTMD reader of `field/r5m2tags.py` against a C reader on
2297 frames (2231 R5 Mark II, 66 R8) from eight folders: 0 mismatches in every CTMD tag, and the R8
files give `{}` as expected.
