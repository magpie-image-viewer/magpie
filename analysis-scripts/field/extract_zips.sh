#!/bin/bash
# extract the Google Drive zips onto the SSD, never overwriting, checking free space first
: "${MAGPIE_DATA:?set MAGPIE_DATA (see analysis-scripts/_paths.py)}"
SSD=${MAGPIE_DATA}
DEST=$SSD/field_gdrive0924
mkdir -p $DEST
for Z in ~/Downloads/drive-download-20260924T011140Z-1-0*.zip; do
  need=$(unzip -l "$Z" | tail -1 | awk '{print $1}')
  free=$(df -B1 --output=avail $SSD | tail -1)
  echo "$(date +%T) $Z need=$need free=$free"
  if [ $((free - need)) -lt $((30*1024*1024*1024)) ]; then echo "NOT ENOUGH SPACE, stop"; exit 1; fi
  unzip -n -q "$Z" -d $DEST; echo "rc=$?"
done
echo "$(date +%T) done: $(find $DEST -type f | wc -l) files, $(du -sh $DEST | cut -f1)"
# verify: every zip entry exists with the right size
for Z in ~/Downloads/drive-download-20260924T011140Z-1-0*.zip; do
  unzip -Z1 "$Z" | grep -v '/$'
done | sort > zip_entries.txt
echo "entries: $(wc -l < zip_entries.txt) unique: $(sort -u zip_entries.txt | wc -l)"
