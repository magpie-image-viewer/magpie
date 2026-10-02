"""read_cr3 JPEG == exiftool -b -JpgFromRaw, and header-only exif == full-file exif, for given files"""

import sys, os, json, subprocess

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import af_bird_fast as F

fs = sys.argv[1:]
full = {
    os.path.basename(d['SourceFile']): d
    for d in json.loads(
        subprocess.run(['exiftool'] + F.exif_args() + fs, capture_output=True, text=True, check=True).stdout
    )
}
et = F.ExifTool()
bad = 0
for p in fs:
    head, jpg = F.read_cr3(p)
    ref = subprocess.run(['exiftool', '-b', '-JpgFromRaw', p], capture_output=True).stdout
    e = et.meta(os.path.basename(p), head)
    a = dict(full[os.path.basename(p)])
    a.pop('SourceFile')
    e.pop('SourceFile')
    if jpg != ref or a != e:
        bad += 1
        print('MISMATCH', p, jpg == ref, a == e)
print(f'{len(fs)} files, {bad} mismatches')
et.close()
