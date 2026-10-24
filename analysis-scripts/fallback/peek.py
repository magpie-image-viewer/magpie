"""throwaway: peek at a frames.csv"""

import csv
import sys

r = list(csv.DictReader(open(sys.argv[1])))
print(len(r))
print(list(r[0].keys()))
for x in r[:4]:
    print(
        {
            k: x[k]
            for k in ('file', 'mg_level', 'mg_p', 'mg_cap', 'mg_why', 'raw_ew_state', 'raw_ew_s', 'fa_p', 'fa_tiles')
            if k in x
        }
    )
