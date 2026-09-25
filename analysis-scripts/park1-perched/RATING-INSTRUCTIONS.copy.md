# Rating instructions: perched bird, head sharpness at 1:1 (blind)

You rate how sharp a wild bird's head is in single frames from photo bursts, shot with a telephoto lens at 30 frames per second. In every burst here the bird stays where it is: it sits, walks, feeds, turns or preens, but it does not take off. Your ratings will be compared between groups of bursts. You are not told what the groups are, and you must not try to find out.

## Rules

- **Use only this folder** (`park_blind2/`): this file, `ASSIGNMENT.csv` and the burst folders on your list.
  - Do not open anything outside this folder. In particular, do not open `park_blind/` or any other rating folder, sheet, key or instruction file.
  - Do not read image metadata (for example with exiftool).
  - Do not look for the original photos.
- **Your list:** the rows of `ASSIGNMENT.csv` with your rater code (`Q1`, `Q2`, `Q3` or `Q4`), in the `order` given.
  - Some bursts (`calibration = 1`) are rated by every rater, to measure agreement. Rate them exactly like the rest, and do not compare notes.
- **Work alone.** Rate each burst from what you see. Don't guess anything about the camera, its settings or the order in which the bursts were taken.
- **Write the results as you go** (append rows), so the work can be resumed. If you must stop, stop after a complete burst and report the last `order` you finished.

## What the images are

Each burst folder `<ID>/` holds six images:

- **`<ID>_wide.jpg`: the wide view. It is not rated.**
  - **Top:** a reduced view of the scene. **The cyan ring marks the target bird.** Rate only this bird.
  - **Below:** one small panel per rated image (`image 1` … `image 5`). The **yellow square** is the part of the photo that the rated image shows. The grey lines divide the panel into a 3 × 3 grid of cells of the same size as the yellow square; the yellow square is the centre cell `C`. The last cell of the sheet is a legend of the cell names.
- **`<ID>_i1.jpg` … `<ID>_i5.jpg`: the five rated images.**
  - Each is at **true 1:1 pixels** (one photo pixel = one screen pixel): a 1024 × 1024 px piece of a 45 MP photo, with the burst ID and image number printed at the top.
  - No AF box or other mark is drawn on them.
  - The five images come from different moments of the same burst, **in random order** (image 1 is not the first moment).
  - Usually the target's head is near the middle, but it can be anywhere in the image, and in some images the target is not there at all (a different bird, or only background). Search the whole image.

## Steps for each burst

1. **Open the wide view.** Find the target bird (cyan ring). Look at the small panels to see where each image was cut and whether the target is inside the yellow square.
2. **Look through all five images once at 1:1.** They show the same bird at nearly the same place, so together they show what this bird's head looks like in this light, at this distance and noise level.
3. **Rate each image on its own**, one row per image (5 rows per burst).

## What to rate

**`rating`**, about the target bird's head (eye, eye rim, face, crown):
- **`sharp`:** the eye rim and the fine feather structure around the eye or on the crown are crisp at 1:1. It must be clearly crisp **in absolute terms**, not just the best of the five.
  - If none of the five images is crisp, none is `sharp`.
  - Do not call an image `sharp` because the background, a twig, a leaf or grass is crisp.
- **`soft`:** the head is visibly blurred. Give the blur type in `blur`:
  - `defocus`: even blur in all directions; often something else at another distance is crisp;
  - `motion`: smeared along one direction, with edges crisp across the smear;
  - `unclear`: can't tell.
- **`cant_judge`:** you can't see the target's head well enough to decide. Give the reason in `reason`:
  - `not_in_crop`: the target's head isn't in this image (background only, or another part of the scene);
  - `other_bird`: the image shows a different bird than the ringed target, and the target's head is not in it;
  - `which_bird`: there are several birds and you can't tell which one is the target;
  - `cut_off`: the target's head is cut by the image edge;
  - `hidden`: the head is behind leaves, twigs, grass or another bird (for example head down in the grass);
  - `from_behind`: seen from behind with no eye and no crown detail;
  - `too_small`: the head is too small at 1:1 to judge;
  - `other`: explain in `notes`.

**`clutter_sharp`:** is something at a **different distance** from the bird (a twig, leaf, grass, the ground, the background, another bird) visibly **crisper than the target's head** in this image?
- Required for `soft`: `yes` or `no`.
- Optional for `cant_judge` (for example a crisp twig in front of a hidden head): `yes`, `no` or empty.
- Leave it empty for `sharp`.

**`target_zone`:** only for `cant_judge` with reason `not_in_crop`, `other_bird`, `which_bird` or `cut_off`.
- Look at this image's small panel on the wide view. In which cell around the yellow square is the **target's head**? One of `TL` `T` `TR` `L` `R` `BL` `B` `BR` (see the legend).
- For `cut_off`, give the neighbouring cell that holds most of the head.
- `out` if the target's head is not in the panel at all, or you can't find it. Leave it empty for every other rating.

**How to decide:**
- Judge detail, not contrast or brightness. Dark heads (crows, pigeons) can be sharp even with low contrast: look for the eye highlight, the eye rim and the feather edges at the crown or nape.
- Noise at high ISO is not blur. Grain can sit on top of a sharp head.
- If you're torn between `sharp` and `soft`, pick the one it's closer to. Use `cant_judge` only for the reasons above.

## Output

Write **one file per rater** in this folder: `perched_ratings_Q1.csv` (or Q2, Q3, Q4). Plain CSV, no spaces after the commas, empty fields left empty. The first line is the header:

```
rater,order,id,image,rating,blur,clutter_sharp,reason,target_zone,notes
Q1,1,ZZZZZ,1,sharp,,,,,
Q1,1,ZZZZZ,2,soft,defocus,yes,,,grass in front crisp
Q1,1,ZZZZZ,3,soft,motion,no,,,head turning
Q1,1,ZZZZZ,4,cant_judge,,,other_bird,R,shows the second crow
Q1,1,ZZZZZ,5,cant_judge,,,hidden,,head down in grass
```

- `order` is the burst's order in your list; `image` is the number printed on the image (1–5).
- Every one of the five images of each of your bursts gets exactly one row. The wide view gets no row.

## Workload

| Rater | Bursts | Images to open (5 rated + 1 wide view per burst) |
|---|---|---|
| Q1 | 35 | 210 |
| Q2 | 36 | 216 |
| Q3 | 36 | 216 |
| Q4 | 35 | 210 |

- Each list includes the same 6 calibration bursts (36 images).

## Pass B (only if the analyst asks for it later)

- The analyst may add a folder `passB/` with more 1:1 images, labelled `<ID>  image b<m>`, and a file `passB/ASSIGNMENT_B.csv`.
- Rate them exactly as above, using the target ring on that burst's `<ID>_wide.jpg`. Leave `target_zone` empty.
- Write `passB_ratings_Q<k>.csv` in this folder, same columns, with `image` = `b<m>`.
