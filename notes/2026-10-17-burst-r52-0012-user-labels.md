# Burst R52_0012..R52_0024: the user's own sharpness labels (human ground truth)

Source: the user, 2026-10-17, judging the subject (camera card 101EOSR5, burst R52_0012..R52_0024).
Verbatim: "12 - missed the subject and focus, soft. 13 - soft. 14 - soft. 15 - close to sharp, 16 - sharp,
17 - slightly les sharp, 18 - 22 - roughly equal sharpness on the subject, lower than 16, but leaves start
obstructing it. 23 - AF almost missed the subject, but same level of sharpness as 18-22, 24 - AF return, same
sharpness."
Earlier: "R52_0016 is fairly sharp in the subject box. 0022 less sharp but that's because it's a sharp subject
partially occluded by leaves." and "if going by the AF box... 22 - quite sharp, 16 also quite sharp."

Ordinal reading: 12, 13, 14 soft < 15 close to sharp; 16 sharpest; 17 slightly below 16; 18-24 roughly equal,
below 16 (leaves in front from 18; 23's AF box almost misses the subject).

Main (c005e74, camera AF box, single frame) for comparison: 12 unsure 0.002, 13 0.408, 14 0.162, 15 0.016,
16 0.141, 17 0.086, 18 0.034-0.241, 19 0.128, 20 0.043, 21 0.024, 22 sharp 0.857, 23 likely 0.811,
24 0.025. Sharp frames 15-21 and 24 read Not sure: an under-rating. The pull-down terms are lum_r2post and
fa_tile75 (spike-contentmap round 2, analysis-scripts/contentmap/).
