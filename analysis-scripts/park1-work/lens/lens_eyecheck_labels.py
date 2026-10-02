"""Analyst's by-eye labels of lens/eyecheck/sheet_1..13.jpg (lens_eyecheck.py), made BEFORE opening eyecheck_key.csv.
Columns: E, sharper (A / B / same / cant: which frame shows the bird sharper at 1:1 - the head, or the body where no head
is visible in either 1:1 crop, noted), other (in the frame where the bird is blurrier: FG = something in front of the
bird is sharp, BG = something behind it is sharp, none = nothing in the 1200 px context is sharper, cant), move (y = the
bird visibly moved / changed posture / left between A and B), note. 'slight' = a small difference, low confidence.
Usage: python3 lens_eyecheck_labels.py  -> lens/eyecheck_labels.csv"""

import pandas as pd
from lens_load import OUT

L = """E1|cant|cant|n|no bird in either crop, no subject box
E2|same|none|y|head turned; both sharp
E3|A|BG|n|B: bird and near grass soft, grass at the top of the context (behind) sharper
E4|cant|cant|y|crow flapping / taking off; head not in either 1:1 crop
E5|B|none|y|A: no bird in the crop, everything soft
E6|A|cant|y|B: bird gone, box on a twig / bud, which is sharp
E7|same|none|y|posture change; both sharp
E8|B|FG|n|A: robin soft, leaf in front sharper
E9|B|none|y|A: bird moved behind a leaf, box on the leaf, all soft
E10|A|FG|y|B: crow soft, lower (nearer) grass sharper; A wings open
E11|same|FG|n|box on foreground grass in both; crows behind soft in both
E12|A|none|y|crow turned; B soft
E13|B|BG|n|A: head soft, gravel behind sharper
E14|same|none|y|both sharp, head turned
E15|A|cant|y|B: tit moved below the twig, soft; leaves at the top of B context crisp
E16|A|none|n|B: everything within the 1200 px context soft
E17|cant|cant|y|B: box on a dead leaf (sharp), bird moved right; head in neither 1:1 crop
E18|same|none|n|woodpecker, near-identical
E19|B|cant|n|A: head soft
E20|B|none|n|A: head soft
E21|B|cant|n|A: head soft behind a grass blade
E22|B|BG|n|A: gravel behind crisp, head soft
E23|cant|cant|y|box switched to a flapping crow in front
E24|B|BG|n|A: grass behind (top) crisp, bird soft
E25|B|FG|n|A: jay soft, grass in front sharp
E26|cant|cant|n|no bird, no subject box (same scene as E1)
E27|cant|cant|y|tit taking off; A box on stems
E28|cant|FG|y|A: foreground grass sharp, crow behind soft; B: all soft, no bird
E29|B|cant|n|slight
E30|A|BG|n|B: bird very soft; grass at the top of the context sharper
E31|A|cant|n|B: head soft
E32|cant|none|y|A: head soft, all soft; B: box on the tail (bird moved)
E33|B|none|y|A: no bird, all soft
E34|B|BG|n|slight; gravel behind crisp in A
E35|B|none|n|A: everything within the 1200 px context soft
E36|B|FG|n|A: twigs / leaves in front sharp
E37|B|cant|y|A: head turned away
E38|A|BG|n|B: gravel behind crisp, head very soft
E39|B|BG|n|slight; both soft; A grass behind sharper
E40|A|FG|n|B: bird very soft; a grass blade in front sharper
E41|A|BG|n|slight; B gravel behind crisper
E42|A|BG|n|slight; B gravel behind crisp
E43|cant|cant|y|tit taking off
E44|B|none|n|body only (no head in either 1:1); A foliage soft
E45|B|none|n|slight; A everything soft; B gravel behind sharp
E46|A|FG|n|B: a big grass blade in front sharper
E47|A|cant|n|B: head softer
E48|B|FG|n|A: box on foreground grass, grass sharp, bird soft
E49|B|BG|y|A: grass behind sharp, bird soft; bird moved
E50|B|none|n|backlit pigeon; A eye soft
E51|same|none|n|both sharp
E52|B|BG|y|A: head moving down, grass behind sharper"""
rows = [dict(zip(['E', 'sharper', 'other', 'move', 'note'], l.split('|'))) for l in L.splitlines()]
pd.DataFrame(rows).to_csv(OUT + 'eyecheck_labels.csv', index=False)
print(len(rows), 'labels written')
