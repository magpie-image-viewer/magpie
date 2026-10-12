# Shared noise-band testsets

`noise_bands.json` lists the frames every benchmark of the RAW view and the noise work should use: one primary frame per
band (f100 ISO 400, 2000, 3200, 6400, 8000 and f300 ISO 12800), the frames of the RAW view performance work. The paths
are relative to the testsets root, the folder named by `MAGPIE_TESTSETS`, else `$MAGPIE_DATA/testsets`, else
`$MAGPIE_RAWS/testsets`. The CR3 files are read only. The manifest has no extra frames yet (`"extra": []`) because the
research ratings cover other folders, so nothing tells in-focus from slightly missed frames in these test sets.

Load the frames:

    sys.path.insert(0, '<repo>/analysis-scripts/fieldlib'); import testsets
    for band in testsets.noise_bands():          # primary_only=False adds the extra frames
        print(band['id'], band['iso'], band['paths'])

`noise_bands` raises `TestsetError` when the root or a listed file is missing.

Near-miss set: `noise_bands.json` also holds `near_miss`, the frames of `park30sep` bursts 23 (ISO 10000, 5 frames
R52_0907-0911), 34 (ISO 12800, 25 frames R52_0951-0975) and 45 (ISO 3200, 3 frames R52_1084-1086), named as candidates for
AF pulsing and near misses. Burst ids are the viewer's (`field/burst.py` `group`, 1-based over the folder by capture
time). Paths are relative to `MAGPIE_RAWS` (`shoots/<shoot>/...`); `testsets.near_miss()` raises `TestsetError` when it is unset. Each frame
carries the `af_field.py` verdict (`sharp` or `soft`) and `es_rel`. That is a model verdict, not a human rating or an
agent label: no research rating covers these frames. Load with `testsets.near_miss()`; the dicts add `burst`, `tags`
and `es_rel`.

The manifest also lists 13 more bursts (of `park1`, `park30sep` and `cam0929-card1`) marked `"needs_user_grade": true`: in each the model level flips between sharp and unsure or soft and back. They wait for the user's hand grades and are listed in `TO_RATE.md`. Their tags are the runtime level names, still model verdicts, and the frames carry `fa_p` besides `es_rel`.

Compare renderers side by side (crop of the AF box centre at 100 %, one labelled grid per band, plus `index.html`):

    python analysis-scripts/rawview/compare_crops.py --out <scratch>/crops jpeg raw rawp mymod:myfunc

`--set near_miss` runs the near-miss set (grids titled with the tag); `--crop X,Y,SIZE`, `--size`, `--bands` and `--all` are described in the script's docstring. A custom renderer is a
python callable `func(path) -> uint8 RGB array` of the frame's JPEG area. To add a frame, append its path (relative
to the testsets root) to a band's `extra` list.
