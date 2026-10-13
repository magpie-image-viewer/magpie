# Bursts to grade by hand

These bursts are in the manifest (`noise_bands.json`, `near_miss.bursts`, `"needs_user_grade": true`). In each one Magpie's own focus level flips between sharp and unsure or soft and back (AF pulsing or near misses). Grade them in the viewer; the model level is not a rating.

Burst numbers are the viewer's (`field/burst.py` `group`, 1-based over the folder by capture time). Open the top folder (`park1`, `park30sep` or `cam0929-card1`) as the viewer root; the burst numbers count over the whole root, and `park1` holds the subfolders `100EOSR5` and `101EOSR5`. Level letters: S sharp, L likely, U unsure, F soft, X lost, N noedge, W wrongpart. Frames run in capture order. Bursts are ranked by ambiguity: the smaller the gap in `es_rel` and `fa_p` between the sharp and the unsure or soft frames, the earlier the rank. None of these frames is rated in the research ratings copy.

1. `park1/101EOSR5` burst 206, ISO 5000, 500 mm, R52_0568 to R52_0588 (21 frames)
   `S S S S S S U L U L S S L S S S L U F L S`

2. `cam0929-card1` burst 9, ISO 12800, 1000 mm, R52_9572 to R52_9591 (20 frames)
   `S S S S S S S S S S S S S L U L L S S L`

3. `cam0929-card1` burst 31, ISO 250, 1000 mm, R52_9712 to R52_9722 (11 frames)
   `U L S L L U L L S S S`

4. `park1/101EOSR5` burst 287, ISO 4000, 500 mm, R52_1910 to R52_1929 (20 frames)
   `S S S S S S S S S S S L U L S L L U L L`

5. `park1/101EOSR5` burst 195, ISO 8000, 500 mm, R52_0329 to R52_0349 (21 frames)
   `S S S S S S S U S S S S S S S L L S U S S`

6. `park1/100EOSR5` burst 98, ISO 12800, 700 mm, R52_8417 to R52_8439 (23 frames)
   `L U F S L L L S S S S S U L L L L S L L L L L`

7. `park1/100EOSR5` burst 57, ISO 2000, 500 mm, R52_7456 to R52_7474 (19 frames)
   `L F S S U S S S S L S L U U L L S S L`

8. `park1/101EOSR5` burst 251, ISO 400, 500 mm, R52_1325 to R52_1329 (5 frames)
   `S S S U S`

9. `park1/101EOSR5` burst 226, ISO 12800, 500 mm, R52_1026 to R52_1046 (21 frames)
   `S S S S S S S S S S S S S U U U U U F S S`

10. `park30sep` burst 35, ISO 12800, 700 mm, R52_0976 to R52_0995 (20 frames)
   `S S S U S S S U S U U L F L S S S F F F`

11. `park1/101EOSR5` burst 348, ISO 1600, 500 mm, R52_3464 to R52_3479 (16 frames)
   `S S S S U S S S S L S L L L U L`

12. `park30sep` burst 67, ISO 10000, 700 mm, R52_1214 to R52_1231 (18 frames)
   `S S S U S S S S S S S S S S S S S S`

13. `park1/101EOSR5` burst 246, ISO 400, 500 mm, R52_1288 to R52_1294 (7 frames)
   `S S L S S U S`
