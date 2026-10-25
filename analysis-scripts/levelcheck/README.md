# levelcheck

One command scores a candidate sharpness level against all the owner's level evidence, with the pre-registered pass rules.
All labels are the owner's (human). Research tool: the runtime never imports it.

## Use

```sh
source agent-env.sh                      # MAGPIE_RAWS, MAGPIE_PY, MAGPIE_SHARPLIB, MAGPIE_MODELS
export MAGPIE_DATA=<bulk data folder>    # holds the owner's grading folders
taskset -c 0-7 $MAGPIE_PY analysis-scripts/levelcheck/levelcheck.py --name merged27 \
    --measure cand_merged27:measure --out $MAGPIE_DATA/sparrow-levelcheck/merged27.md \
    --alt-root <raws>=<offload copy of the same root>
```

- `--measure module:function` (or `file.py:function`): `f(path, box, meta) -> dict` runs on every frame of the manifest. The records go to
  `<out>.scores.json`, so the same candidate can be re-judged with `--scores`.
- `--scores cand.json`: a table `{abs CR3 path: {"S": percent|null, "level": "sharp|likely|soft|vsoft|null", "u": log2 px|null, "state":
  "measured|noise-limited|unrated"}}`. A level missing from a measured record is read from S on the fixed bands (74, 45, 28). An optional
  `"rank"` is used for the order part of a diagnostic pair when both frames have one.
- `--manifest-only`: write `<out>.manifest.json` (path, box in JPEG px, set, id) and stop. This is what a candidate must score.
- `--sets eye,card,diag,n` picks sets; `--procs` the worker count; `--alt-root FROM=TO` (repeatable) reads a listed file that is missing
  from the copy under `TO` (same bytes).
- Outputs beside `--out`: `.md` (the table), `.detail.json` (per-frame levels, per-case verdicts), `.manifest.json`, `.scores.json`.
  Per-frame owner grades are read at run time from where they live; they are not tracked.
- Adapters: `cand_merged27.py` (the checkout's shipped level, recomputed from the RAWs), `cand_v3.py` (eagle's level v3 prototype,
  constants from `$MAGPIE_DATA/eagle-level-v3/constants.json` or `LEVELCHECK_V3_CONSTANTS`). `readings.py` is the shared runtime reading.

## Sets and rules

| set | frames and boxes | rule |
|---|---|---|
| eye | `$MAGPIE_RAWS/testsets/card-eyebox-2026-10-25`, grades `eyebox-grading/ratings.csv` (tag nosubject dropped), camera AF box | PASS at >= 80 % within one level and no owner-sharp frame Very soft; KILL when >= 1/3 of owner-sharp frames read Soft or Very soft (2026-10-25). AUC sharp vs slight is info. |
| card | `cardpeak-grading/key.csv` + `ratings.csv`, the stack box of key.csv; the owner trusts the binary split only | no in-focus peak reads Very soft; every control reads Soft or Very soft; in-focus vs soft AUC is info |
| diag | `$MAGPIE_RAWS/testsets/diag-2026-10`, cases 2 to 9 of `CASES.txt`, camera AF box | the verdicts of `tools/check_diagnostic_cases.py` (`judge_case`, `case9_verdict`), per case, level and order. Case 8 is judged on the frames present (0031, 0032). Order reads S unless both frames carry a rank. |
| n | `_scratch/nn-design/tables/N.csv`, burst `park1-b206` excluded (`--n-exclude`), the table's boxes | info only: within one level, AUC sharp vs rest, within-burst graded pairs |
| pairs | not scored here | run `analysis-scripts/pairval/validate.py` (the command is printed at the end of every report) |

Rules for missing data: a missing frame file is a FAIL of its set, never a skip. An unrated candidate frame (state not measured) counts as
a miss for within-one, ranks lowest in an AUC, and is listed with its count.
Statistics: numpy only; 2000 bootstrap draws, seed 11, resampling whole bursts (eye, N) or stacks (card).

## Add a set

1. In `build_sets` add a block that reads the labels and calls `add(setname, dict(id=..., listed=<path>, owner=<0..3>, unit=<burst>,
   box=<JPEG px box> or af=True))`. A box comes from where the set defines it.
2. Write `eval_<set>(s, scores) -> (rows, detail)`; start with `common_problems` and `level_of` / `score_of`. A row is (set, n, metric, value,
   CI, rule, verdict).
3. Register it in `EVAL` and `ORDER`, and add its folders to the table above.
