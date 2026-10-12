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

Compare renderers side by side (crop of the AF box centre at 100 %, one labelled grid per band, plus `index.html`):

    python analysis-scripts/rawview/compare_crops.py --out <scratch>/crops jpeg raw rawp mymod:myfunc

`--crop X,Y,SIZE`, `--size`, `--bands` and `--all` are described in the script's docstring. A custom renderer is a
python callable `func(path) -> uint8 RGB array` of the frame's JPEG area. To add a frame, append its path (relative
to the testsets root) to a band's `extra` list.
