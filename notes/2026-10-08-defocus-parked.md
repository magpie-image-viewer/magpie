# Defocus & Depth-of-Field Subsystem: Parked & Compatibility Interface (2026-10-08)

> **Historical, not a current interface or plan (2026-11-03).** The Defocus Map view was removed after this note;
> the endpoint and compatibility claims below describe the old design. The owner is not pursuing the parked effort.
> See [current status](../docs/STATUS.md).

**Status**: Parked by user directive (2026-10-08).  
**Prior Reference**: `magpie/notes/2026-10-07-defocus-map-parked.md`.  
**Scope**: `field/defocus.py`, `field/defocusview.py`, `sharp_defocus_map_u8`.

---

## 1. Why Subsystem 2 is Parked

1. **Uncalibrated Optical Distances**:
   - Thin-lens mapping $\Delta z = \frac{s_0 \cdot \sigma \cdot p}{f \frac{s_0 - f}{s_0} - \sigma p}$ scales with the square of subject distance $s_0^2$.
   - At $500\,\text{mm}$ $f/7.1$ and $20\,\text{m}$, subpixel noise of $0.5\,\text{px}$ in blur sigma causes metre-scale distance scatter across a single animal's body.
2. **Fundamental Front/Back Ambiguity**:
   - Defocus blur sigma $\sigma$ is symmetric across the focal plane: a blur diameter does not reveal whether the point is in front of or behind the depth-of-field corridor without calibrated through-focus bursts or dual-pixel phase RAW data.
3. **JPEG NR & Sharpening Variations**:
   - Camera in-JPEG noise reduction and edge enhancement distort blur kernel shapes non-linearly across ISO.
4. **Conclusion**:
   - Depth-of-field and distance displacement $\Delta z_{\text{mm}}$ are completely uncoupled from the focus rating engine.
   - Defocus blur sigma is NOT used to gate, weight, or alter sharpness levels.

---

## 2. Minimal Compatibility Interface

To maintain compatibility with the new consolidated architecture:
- `field/defocus.py` remains in place as an optional, passive module.
- `field/defocusview.py` remains available under `/api/defocusview` for manual visual inspection only.
- In all consolidated endpoints (`/api/focus`, `/api/target`, `/api/diagnostics`), depth fields are returned as `None` or omitted:
  ```json
  {
    "p_sharp": 0.92,
    "level": "sharp",
    "target_source": "landmark",
    "defocus_mm": null,
    "dof_status": null
  }
  ```
- If a future calibrated through-focus or Dual Pixel RAW pipeline is developed, it can plug into this schema without breaking client contracts.
