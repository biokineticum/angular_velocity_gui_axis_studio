# Automatic calibration / T-pose frame detection — user guide

> **Exploratory and educational use only.** Not a clinical, medical or diagnostic tool.

This guide describes the automatic detection of leading calibration / T-pose frames in the offline script `examples/public-cmu-mocap-walk/bvh_angular_velocity_calibration.py`. Results for the public CMU walk are in [examples/public-cmu-mocap-walk/README.md](examples/public-cmu-mocap-walk/README.md).

`mocap_gui.py` is not affected: it reads a BVH file only for the channel layout and frame time, and takes motion samples from the UDP stream. The detection applies to the offline calculation from BVH rows.

## What it does

Some BVH converters put a calibration pose (often a T-pose or a fixed reference pose) in front of the recorded motion. In Bruce Hahne's CMU Mocap BVH conversion this is motion row 0; other files can have several such rows. Because angular velocity is a derivative, the step from a calibration pose to the first motion row changes the values of the first motion rows.

The script looks for a **block of leading calibration / T-pose rows** (0, 1 or several rows) at the start of the file. **Automatic detection is on by default:** the detected leading rows are left out, so the angular velocity is computed only from the motion rows and starts at the first motion row.

## Usage

Run from `examples/public-cmu-mocap-walk/` (needs `numpy` and `scipy`):

```bash
cd examples/public-cmu-mocap-walk

# Default: automatic detection, detected leading calibration rows are excluded
python bvh_angular_velocity_calibration.py cmu_07_01_walk.bvh --out-dir /tmp/cmu-av

# Keep every row (automatic detection disabled; the default before this change)
python bvh_angular_velocity_calibration.py cmu_07_01_walk.bvh --out-dir /tmp/cmu-av --keep-calibration-frames

# Earlier manual option: exclude row 0 only, and only if row 0 was flagged
python bvh_angular_velocity_calibration.py cmu_07_01_walk.bvh --out-dir /tmp/cmu-av --skip-calibration-frame
```

`--keep-calibration-frames` and `--skip-calibration-frame` cannot be used together. `--prefix` changes the output file prefix (default: the BVH file name).

| Mode | Option | Rows analysed | Output files |
| --- | --- | --- | --- |
| Automatic (default) | none | all rows after the detected leading block | `<prefix>_angular_velocity_auto.csv`, `<prefix>_calibration_frame_auto.json` |
| Keep all rows | `--keep-calibration-frames` | every row (reproduces the published all-rows CSV) | `<prefix>_calibration_frame_all_rows.json` (no angular-velocity CSV is written in this mode) |
| Manual row 0 | `--skip-calibration-frame` | all rows except row 0, if row 0 was flagged | `<prefix>_angular_velocity_motion_rows.csv` (only if row 0 was excluded), `<prefix>_calibration_frame_motion_rows.json` or `..._all_rows.json` |

Every run also writes `<prefix>_angular_velocity_peaks_both_scopes.csv` (peaks for all rows and for rows after the detected leading block).

Angular velocity here is the time derivative of **raw Euler channels** (deg/s), not an anatomical joint angular velocity.

### Where the detected count appears

- **Console:** one summary line on standard error, for example
  `Automatic detection: 1 leading calibration frame(s) (leading_rest_pose_block_followed_by_channel_jump). Mode: auto; excluded leading rows: 1; analysed rows: 316 of 317; first analysed source_frame: 1.`
  The full metadata JSON is printed on standard output.
- **Metadata JSON** (`<prefix>_calibration_frame_auto.json` and the other `*_calibration_frame_*.json` files):
  - `auto_detected_leading_calibration_frames` — number of leading calibration rows detected;
  - `auto_detection` and `auto_detection_reason` — detection label and explanation;
  - `calibration_mode` — `auto`, `keep_all_rows` or `manual_skip_row0`;
  - `excluded_leading_rows` — how many leading rows were actually left out;
  - `first_exported_source_frame` — first analysed source row;
  - `exported_rows` and `source_rows` — analysed rows and rows in the file;
  - `row0_likely_prepended_calibration_frame` and `detection` — the earlier row-0 flag.

### Row numbers and time

- `frame` and `source_frame` always keep the **original 0-based row index** in the BVH `MOTION` block. If 1 leading row is skipped, the first exported row has `source_frame` 1; if 3 are skipped, it has `source_frame` 3.
- `time_s` starts at **0.0 on the first analysed row**.

### How to verify what was skipped

1. Read the console line or `auto_detected_leading_calibration_frames` in the metadata JSON.
2. Open the exported CSV and check that its first `source_frame` equals the number of excluded leading rows, and that `time_s` of that row is 0.0.
3. Inspect the first rows of the BVH file itself (the rows after the `Frame Time:` line). A prepended calibration row usually has most rotation channels at 0, sometimes with a few fixed offsets, and is followed by an abrupt change.

### Recommended check workflow

1. Run the default (automatic) command and note the detected count.
2. Run the same command with `--keep-calibration-frames` into another output folder.
3. Compare the two results: row counts, peak values and the first motion rows in `*_angular_velocity_peaks_both_scopes.csv`.
4. Look at the first frames (for example in a BVH viewer) to decide whether the skipped rows are a calibration pose or real motion.
5. If the skipped rows are real motion, or you need results comparable with earlier all-rows outputs, use `--keep-calibration-frames` and report that choice.
6. Record the setting, the detected count and the first analysed source row together with the results.


## Detection rule

The detector looks only at the **rotation channels** of the BVH file. Angles are compared modulo 360°, so Euler wrap-around (for example 179° → −179°) is not treated as a jump. It does not use the fixed CMU offset values.

1. **Rest / T-pose frame.** A row counts as a rest / T-pose frame when **at least 80%** of its rotation channels are **within 2° of 0**. BVH rotations are stored relative to the skeleton rest pose, which for human skeletons is normally a T-pose (arms out to the sides). The fixed CMU calibration pose (seven offsets, the largest 21°) still has about 92% of its rotation channels near 0, and an all-zero bind pose has 100%.
2. **Leading block.** The detector counts the leading rows that are rest / T-pose frames. From the second row on, a row must also be near-identical to row 0 (**at least 95%** of rotation channels **within 1°** of row 0). Counting stops at the first row that fails. The block can be 0, 1 or several rows.
3. **Discontinuity.** The block is accepted as prepended calibration only if the step from its last row to the next row changes **more than 2°** in **at least 25%** of the rotation channels, **and** that fraction is **at least 3×** the typical (median) fraction over the next **30** steps of the motion. At least one motion row must follow the block; a file that is a rest pose throughout is not trimmed.

If any condition fails, the detected count is 0 and no row is skipped.

## Risks and limitations

Exploratory and educational use only. These tools are not clinical, medical or diagnostic tools, and the checks below are descriptive quality checks, not validation.

### Changed default (backward compatibility)

- Before automatic detection, the default kept every row and only flagged row 0. **Now the default excludes the detected leading calibration rows.** Scripts, notebooks or comparisons that assumed the old default will get fewer rows and a time axis that starts on the first motion row.
- To reproduce the old default, use `--keep-calibration-frames`.
- The earlier manual option `--skip-calibration-frame` is unchanged (row 0 only, only if flagged), but it removes at most one row. If a file has several leading calibration rows, the manual option leaves the others in.

### False positives (real motion frames skipped)

- **Held T-pose or neutral pose at the start.** If a recording really begins with the subject holding a T-pose or another pose close to the skeleton rest pose, and then many joints move suddenly, those real frames can be detected and skipped.
- **Very still subjects near zero rotations.** A subject standing almost exactly in the rest pose at the start, followed by an abrupt movement, can look like a calibration block.
- **Short files.** The "typical motion step" is estimated from at most the next 30 steps, so very short clips give a less reliable comparison.

### Misses (calibration frames kept)

- **Prepended pose far from the rest pose.** If fewer than 80% of rotation channels are within 2° of 0, the pose is not recognised.
- **Non-T bind poses, for example an A-pose**, or **rigs whose rest pose is not a T-pose**, or **files with non-zero rest offsets**: the leading rows may not meet the 80% / 2° condition.
- **Calibration block with jitter.** If repeated calibration rows differ from row 0 in more than 5% of channels by more than 1°, the block can be cut short, or not detected if the discontinuity test then fails.
- **Gradual transition.** If the change from the calibration pose to the motion is gradual rather than abrupt, the discontinuity test can fail and nothing is skipped.
- The earlier row-0 flag (`row0_likely_prepended_calibration_frame`) is still reported and can disagree with the automatic count; check both.

### Limited testing

The thresholds were checked only on these files:

- CMU `07_01` walk (`examples/public-cmu-mocap-walk/cmu_07_01_walk.bvh`, Bruce Hahne's CMU conversion);
- `take003_chr01.bvh` (Axis Studio, all-zero bind pose in row 0);
- copies of these files with row 0 removed, and copies with row 0 repeated (derived test fixtures, not separate recordings);
- in `biokineticum/biomechanics-lab-skills`: CMU `13_39` jump, `examples/squat-bvh-proof/squat.bvh` (Noitom Perception Neuron, Axis Studio-style BVH, all-zero bind pose in row 0) and `examples/squat-bvh-proof/squat_one_rep.bvh` (clip without the bind pose).

Other converters, skeletons, frame rates or calibration procedures have not been tested.

### Effect on results

Skipping leading rows changes the set of rows used for analysis:

- **Ranges / ROM:** a calibration pose can lie outside the movement, so min/max ranges of some channels can be wider when it is included. Example: in CMU 07_01, the raw Euler `LeftArm.Zrotation` range is 81.51° with all rows and 8.28° without row 0; 27 of 93 rotation channels change.
- **Baseline:** a baseline taken from the first rows of the analysed scope can change. Example: CMU 13_39 jump, standing hip baseline 0.9523 m with all rows and 0.9480 m without row 0.
- **Event timing:** event frame numbers stay as source rows, but event times in seconds shift because time starts on the first analysed row. Example: CMU 13_39 jump start 1.3000 s with all rows, 1.2917 s without row 0; peak rise 51.476 cm vs 51.905 cm.
- **Derivatives:** angular velocity or velocity near the start can be affected by the step from a calibration pose to the first motion row.
- **Peaks:** in the CMU 07_01 example none of the 12 peak values changes when row 0 is excluded, but 8 of the 12 channels have different values in source rows 1–3.

Keep the calibration frames (`--keep-calibration-frames`) when you need results comparable with earlier all-rows outputs, when the leading rows are real recorded motion, or when the detector result looks wrong.

### Reproducibility and QA

- Report which setting was used: automatic detection (default), `--keep-calibration-frames`, or `--skip-calibration-frame`.
- Also report the detected count (`auto_detected_leading_calibration_frames`), the number of excluded leading rows and the first analysed source row.
- Keep the metadata JSON with the results so the choice can be checked later.
