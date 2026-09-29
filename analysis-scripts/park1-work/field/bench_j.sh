#!/bin/bash
MAGPIE_REPO="${MAGPIE_REPO:-$(cd "$(dirname "$0")/../../.." && pwd)}"
: "${MAGPIE_DATA:?set MAGPIE_DATA (see analysis-scripts/_paths.py)}"
MAGPIE_SCRATCH="${MAGPIE_SCRATCH:-${TMPDIR:-/tmp}}"
cd "${MAGPIE_REPO}"
SSD=${MAGPIE_DATA}
OUT=${MAGPIE_SCRATCH}/field/benchj
mkdir -p $OUT
run() { # label, j, files...
  local lab=$1 j=$2; shift 2
  rm -rf $OUT/$lab
  local l0=$(cut -d' ' -f1 /proc/loadavg)
  local t0=$(date +%s.%N)
  python3 af_field.py "$@" --out $OUT/$lab -j $j --no-sheets --no-plots > /dev/null 2> $OUT/$lab.err
  local t1=$(date +%s.%N)
  echo "$lab j=$j files=$# wall=$(echo "$t1-$t0" | bc -l | cut -c1-6)s files/s=$(echo "$#/($t1-$t0)" | bc -l | cut -c1-5) load_before=$l0 load_after=$(cut -d' ' -f1 /proc/loadavg)  $(grep decoded $OUT/$lab.err)"
}
A=($(ls $SSD/batch3/*.CR3 | sed -n '1,500p'))
B=($(ls $SSD/batch3/*.CR3 | sed -n '501,1000p'))
C=($(ls $SSD/batch3/*.CR3 | sed -n '1001,1500p'))
D=($(ls $SSD/batch3/*.CR3 | sed -n '1501,2000p'))
run cold_j16 16 "${A[@]}"
run warm_j16 16 "${A[@]}"
run cold_j8 8 "${B[@]}"
run warm_j8 8 "${B[@]}"
run cold_j12 12 "${C[@]}"
run warm_j4 4 "${A[@]}"
run cold_j24 24 "${D[@]}"
run warm_j12 12 "${C[@]}"
run warm_j24 24 "${D[@]}"
run warm_j16b 16 "${A[@]}"
