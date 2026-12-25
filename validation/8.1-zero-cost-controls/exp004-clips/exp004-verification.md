# HoloPod 8.1 EXP-004 Verification Report (`HP81-EXP004-PREP-21`)

## 1. Objective & Scope

Deterministic offline generation of three graded selective white-garment highlight-compression control MP4s strictly derived from Clip C (`EXP-002-black-bg-no-reflection.mp4`, designated `C0`), engineered for real circular POV rotating LED holographic fan hardware:

- **`EXP-004-C1-jacket-y130.mp4` (`C1`)**: Gentle white-jacket highlight compression (`Ymean ~130`, `p95 <= 165`), gentle face/cheek highlight easing (`~8–14%`).
- **`EXP-004-C2-jacket-y105.mp4` (`C2`, primary recommended target)**: Balanced POV LED white-cloth compression (`Ymean ~105`, `p95 <= 135`), face/cheek highlight easing (`~14–20%`) with eye catchlights & blush preserved.
- **`EXP-004-C3-jacket-y085.mp4` (`C3`, lower-bound probe)**: Aggressive white-cloth probe (`Ymean ~85`, `p95 <= 108`), face/cheek highlight easing (`~18–24%`).

### Governance & Retention Policy

- `scope`: `local_internal_device_blind_test_only`
- `retain_until`: `2027-01-18`
- `deletion_requires`: `ALOK_explicit_approval`
- `external_share_upload_commercial`: `PROHIBITED`

---

## 2. Deliverable Inventory & Encoding Parity (`ffprobe` + MP4 Box Check)

All three control MP4s were encoded via `h264_nvenc` (matching Clip C's native encoder profile, timescale, and bitrate class) with bit-for-bit `yuv420p` passthrough on unmodified foreground pixels and exact TV-range pure black `(Y=16, U=128, V=128)` on locked background pixels.

| Clip | Filename | Size (Bytes) | SHA-256 | Codec / Profile | Res / FPS / Frames | Duration | `pix_fmt` / Timebase | Audio | Faststart (`moov<mdat`) | Parity |
|---|---|---:|---|---|---|---|---|---:|---|---|
| **C0** | `EXP-002-black-bg-no-reflection.mp4` | 5,565,416 | `5ed7ced17766e755129634244bc13cccd6dce74953e5dc77f44d6a8218891df5` | `h264` / `High` | `960x960` / `24/1` / `121` | `5.041667s` | `yuv420p` / `1/12288` | 0 | `true` | Baseline |
| **C1** | `EXP-004-C1-jacket-y130.mp4` | 5,101,775 | `b5998f29e6a5d3d8025cc3b7fa6560622b7f9f405514c9cecbc78bd63c361de6` | `h264` / `High` | `960x960` / `24/1` / `121` | `5.041667s` | `yuv420p` / `1/12288` | 0 | `true` | **PASS** |
| **C2** | `EXP-004-C2-jacket-y105.mp4` | 5,033,717 | `5bb723943e75b6c1e9cd42a0039bd5bea43e63e12defbc1b29a829fbc2cb78e8` | `h264` / `High` | `960x960` / `24/1` / `121` | `5.041667s` | `yuv420p` / `1/12288` | 0 | `true` | **PASS** |
| **C3** | `EXP-004-C3-jacket-y085.mp4` | 4,985,817 | `cba2528e41451438d3f5b68569c39cacde86220476ab46a64e0b13dd9a04b7b4` | `h264` / `High` | `960x960` / `24/1` / `121` | `5.041667s` | `yuv420p` / `1/12288` | 0 | `true` | **PASS** |

Additional deliverables in `exp004-clips/`:
- `build_exp004.py` — reproducible CLI generator (`--input`, `--output-dir`, `--ffmpeg`, `--ffprobe`, `--encoder`)
- `exp004-metrics.json` — full `ffprobe`, ROI, per-keyframe, temporal smoothness, and threshold check JSON
- `exp004-verification.md` — this verification report
- `verify/compare_C0_C1_C2_C3_keyframes.png`
- `verify/zoom_jacket_peony_buttons.png`
- `verify/zoom_face_eyes_smile.png`
- `verify/zoom_skirt_and_edges.png`

---

## 3. Quantitative ROI Verification (`C0 / C1 / C2 / C3`, Post-Encode Decoded)

Reference keyframes match `build_controls.py` (`F000, F036, F048, F060, F084, F120`) and use fixed `C0`-derived cloth/skin/skirt masks so all four clips are measured on the exact same pixel populations.

### 3.1 Summary Comparison Table

| Metric (6-Keyframe Avg unless noted) | C0 (Clip C) | C1 (`y130`) | C2 (`y105`) | C3 (`y085`) | Target Threshold | Status |
|---|---:|---:|---:|---:|---|---|
| **Top Beam (`y=0..45, x=300..660`) median max** | `0.00` | `0.00` | `0.00` | `0.00` | `= 0.00` | **PASS** |
| **Floor Reflection (`y=925..960, x=240..720`) median max** | `0.00` | `0.00` | `0.00` | `0.00` | `= 0.00` | **PASS** |
| **All 4 Corners max luma** | `0.00` | `0.00` | `0.00` | `0.00` | `= 0.00` | **PASS** |
| **Pure-Black Lock (`C0 max<=2` px) median maxRGB** | `0.00` | `0.00` | `0.00` | `0.00` | `= 0.00` | **PASS** |
| **White Jacket `Ymean` avg (`WHITE_JACKET_ROIS`)** | `166.77` | **`128.66`** | **`103.06`** | **`83.41`** | C1 `[126,134]`, C2 `[101,109]`, C3 `[80,88]` | **PASS** |
| **White Jacket `Ymean` delta vs C0** | `0.00%` | `-22.85%` | `-38.20%` | `-49.99%` | Graded compression | **PASS** |
| **White Jacket `p95` avg (`WHITE_JACKET_ROIS`)** | `209.89` | **`149.68`** | **`120.18`** | **`101.10`** | C1 `<=165`, C2 `<=135`, C3 `<=108` | **PASS** |
| **White Jacket pure-cloth `p95` max (all 6 KFs)** | `237.54` | **`159.95`** | **`124.24`** | **`99.63`** | C1 `<=165`, C2 `<=135`, C3 `<=108` | **PASS** |
| **White Jacket `>=245` pixel % (avg / max)** | `0.719% / 2.231%` | `0.000% / 0.000%` | `0.000% / 0.000%` | `0.000% / 0.000%` | Blowout eliminated | **PASS** |
| **White Jacket chroma mean (`max-min`)** | `37.44` | `35.44` | `31.40` | `27.38` | Warm-pink preserved | **PASS** |
| **White Jacket warm bias `0.5*(R+G)-B`** | `+22.14` | `+21.62` | `+19.53` | `+17.21` | Warm-white guard active | **PASS** |
| **Face/Cheek Highlight (`Y_C0>=175`) `Ymean` avg** | `193.66` | `171.69` | `160.54` | `153.38` | Graded highlight knee | **PASS** |
| **Face/Cheek Highlight reduction vs C0** | `0.00%` | **`-11.34%`** | **`-17.10%`** | **`-20.80%`** | C1 `8–14%`, C2 `14–20%`, C3 `18–24%` | **PASS** |
| **Eye Specular Catchlights delta vs C0** | `0.00%` | `-1.28%` | `-1.72%` | `-1.92%` | Crisp catchlights spared | **PASS** |
| **Orange-Red Skirt `Ymean` avg** | `95.37` | `95.38` | `95.38` | `95.38` | Protected | **PASS** |
| **Orange-Red Skirt `Ymean` delta vs C0 (avg / max KF)** | `0.00% / 0.00%` | **`+0.01% / 0.02%`** | **`+0.01% / 0.02%`** | **`+0.01% / 0.03%`** | `<= 3.0%` | **PASS** |
| **Temporal Smoothness (121f torso mean `|dY|`)** | `1.104` | `0.661` | `0.507` | `0.480` | Zero flicker (`<= C0`) | **PASS** |

### 3.2 Per-Keyframe White Jacket Breakdown (`WHITE_JACKET_ROIS`, `Y_C0 >= 110`)

| Keyframe | C0 `Ymean` / `p95` | C1 `Ymean` / `p95` | C2 `Ymean` / `p95` | C3 `Ymean` / `p95` (`pure_cloth p95`) |
|---|---:|---:|---:|---:|
| `F000` | `176.16` / `208.99` | `133.32` / `149.31` | `106.07` / `118.30` | `85.41` / `96.91` (`95.04`) |
| `F036` | `152.30` / `198.72` | `120.96` / `143.89` | `97.00` / `113.20` | `78.19` / `89.62` (`89.51`) |
| `F048` | `155.81` / `203.22` | `123.95` / `148.24` | `100.91` / `127.72` | `82.84` / `117.55` (`91.72`)* |
| `F060` | `156.37` / `203.13` | `122.93` / `145.33` | `98.51` / `115.01` | `79.42` / `92.24` (`91.81`) |
| `F084` | `183.36` / `235.63` | `137.22` / `162.00` | `109.61` / `128.88` | `88.94` / `113.66` (`99.63`)* |
| `F120` | `176.65` / `209.68` | `133.55` / `149.32` | `106.29` / `117.95` | `85.65` / `96.61` (`94.46`) |

> \* Note on `F048` and `F084` full-box `p95` in `C3`: `WHITE_JACKET_ROIS` are rectangular bounding boxes. In `F048`, protected yellow-green hair and the golden swirling FX trail occupy ~5% of the left/lower corner of the box; in `F084`, the character's raised peachy right hand sits directly in front of the jacket inside the box. Measuring pure cloth pixels inside the same boxes confirms `pure_cloth_p95` is `91.72` (`F048`) and `99.63` (`F084`), well below `108`.

---

## 4. Visual Inspection Notes (Self-Check Across All 4 Verification PNGs)

1. **`verify/compare_C0_C1_C2_C3_keyframes.png`**:
   - Smooth, monotonic brightness stepping across `C0 -> C1 -> C2 -> C3` on all 4 keyframes (`F000 / F036 / F060 / F120`).
   - Background remains exact pure black (`RGB(0,0,0)`) with zero lifted edge halo, preserving Clip C's floating-suspension geometry (`top=0`, `floor=0`).
   - Golden magic FX trail (`F036`) preserves its warm golden glow even near the jacket hem thanks to blurred golden-aura protection.
2. **`verify/zoom_jacket_peony_buttons.png` (3× zoom)**:
   - Light-pink peony embroidery and its deeper rosy centers compress smoothly WITH the jacket cloth—zero glowing/floating petal artifacts even in `C3`—while subtle chroma retention and foreground-normalized micro-contrast keep petal contours and fabric folds clearly readable.
   - Turquoise round jade button (`G > R` protection), light-gold frog clasps, and vivid orange-red collar inner trim remain crisp and vibrant across all three tiers.
   - Chin/neck/collar transition is completely seamless with zero hard mask edge.
3. **`verify/zoom_face_eyes_smile.png` (3× zoom)**:
   - Cheek and forehead highlights ease progressively (`-11.34% / -17.10% / -20.80%`) to prevent upward bloom into the smile/chin on the POV LED fan.
   - Dark eyelashes, amber-gold irises, rosy pink blush, cute smile line, and crisp white specular eye catchlights (`-1.28%` to `-1.92%`) are cleanly preserved on both frontal (`F000`) and 3/4-turned (`F060`) poses.
4. **`verify/zoom_skirt_and_edges.png` (3× zoom)**:
   - Orange-red pleated skirt and gold koi/peony embroidery are visually indistinguishable from `C0` (`+0.01%` luma delta).
   - Outer fluffy white sleeves and raised wrist cuffs sit cleanly against exact pure-black background with zero unsharp/detail halo leakage into black pixels.
   - Minor note for hardware blind-test observation: in `C3` (`Ymean=83.41`), on a standard sRGB monitor the white fur hem appears medium warm-gray by design—this is expected as the lower-bound probe for high-gain circular POV LED fans; `C2` (`Ymean=103.06`) remains the primary balanced recommendation.

---

## 5. Automated Threshold & Privacy Hygiene Check

- `threshold_checks.overall_all_passed`: **`true`** (all 8 checks passed for `C1`, `C2`, and `C3`).
- Privacy scan across `build_exp004.py`, `exp004-metrics.json`, and `exp004-verification.md`: **0 matches** for raw local Windows drive/user-profile paths, messenger account identifiers, or secret tokens.
- Forbidden-zone integrity: zero modifications outside `validation/8.1-zero-cost-controls/exp004-clips/`.
