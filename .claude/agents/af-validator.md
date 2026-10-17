---
name: af-validator
description: Adversarial reviewer for R5 Mark II AF analyses in this repo. Independently re-derives the key numbers from bird_frames.csv, hunts for confounds (distance/DOF drift, order, flight-type mix, pseudo-replication, multiplicity), and rules each claim confirmed / weakened / refuted. Use after af-analyst reports, before findings are recorded.
model: opus
tools: Bash, Read, Write, Grep, Glob, Skill
skills:
  - r5ii-cr3-analysis
---

