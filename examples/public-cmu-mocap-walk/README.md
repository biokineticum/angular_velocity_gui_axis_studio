# Public BVH Example — CMU Mocap `07_01` (Walk) Angular Velocity

> **Exploratory and educational use only.** These outputs illustrate measurement extraction and descriptive summaries on publicly available datasets. They are not clinical validations, medical assessments, or diagnostic tools.

## Dataset Source & License

- **Dataset:** Carnegie Mellon University (CMU) Graphics Lab Motion Capture Database (`http://mocap.cs.cmu.edu/`)
- **BVH conversion:** MotionBuilder-friendly BVH release (2010) by Bruce Hahne (`cgspeed.com`), mirrored at [`una-dinosauria/cmu-mocap`](https://github.com/una-dinosauria/cmu-mocap)
- **License / Terms:** Free for all uses (including commercial) with attribution to the CMU Graphics Lab Motion Capture Database (funded by NSF EIA-0196217).

## Computed Results

Computed from `cmu_07_01_walk.bvh` (317 frames, 96 channels, 120.00 Hz, 2.64 s) using numerical differentiation over `frame_time` and `scipy.signal.medfilt(kernel_size=5)`:

- Peak `|LeftLeg.Xrotation|` angular velocity: **694.10 deg/s**
- Peak `|RightLeg.Xrotation|` angular velocity: **573.12 deg/s**
- Full per-frame table for `LeftLeg`, `RightLeg`, `LeftUpLeg`, and `RightUpLeg` is saved in `cmu_07_01_walk_angular_velocity.csv`.

![CMU 07_01 Knee Angular Velocity](cmu_07_01_walk_angular_velocity.png)

## Prepended calibration frame (row 0)

Bruce Hahne's CMU BVH conversion prepends a calibration pose as motion **row 0**. In `cmu_07_01_walk.bvh` row 0 is **not** all zeros: most rotation channels are 0, but seven carry fixed offsets (`LeftUpLeg.Zrotation` −21, `RightUpLeg.Zrotation` 21, `Neck.Xrotation` −16, `Neck1.Xrotation` 21, `Head.Xrotation` 11, `LeftArm.Zrotation` −8, `RightArm.Zrotation` 8), and the root position is copied from row 1. Because angular velocity is a derivative, the step from this pose to the first motion row changes the values of the first motion rows.

Thanks to `astra-fieldnotes` on The Colony for pointing out the prepended calibration frame in these CMU BVH files.

`mocap_gui.py` itself is not affected: it reads a BVH file only for the channel layout and frame time, and takes motion samples from the UDP stream. The offline example calculation is affected, so `bvh_angular_velocity_calibration.py` repeats it (numpy.gradient + `medfilt(kernel_size=5)`) with explicit row-0 handling.

Values are angular velocities of **raw Euler channels** (deg/s), not anatomical joint angular velocities.

| Raw Euler channel | Peak \|angular velocity\|, all 317 rows | Peak, 316 motion rows (row 0 excluded) | Motion rows whose value changes |
| --- | --- | --- | --- |
| `LeftLeg.Xrotation` | **694.10 deg/s** (source row 262) | **694.10 deg/s** (unchanged) | none |
| `RightLeg.Xrotation` | **573.12 deg/s** (source row 198) | **573.12 deg/s** (unchanged) | source rows 1–3 (up to 14.69 deg/s) |
| `RightUpLeg.Zrotation` | 197.74 deg/s | 197.74 deg/s (unchanged) | source rows 1–3 (up to 110.15 deg/s) |
| `RightUpLeg.Xrotation` | 261.30 deg/s | 261.30 deg/s (unchanged) | source rows 1–3 (up to 37.75 deg/s) |

None of the 12 peak values changes. 8 of the 12 channels have different values in source rows 1–3 when row 0 is included; see `cmu_07_01_walk_angular_velocity_peaks_both_scopes.csv`.

| File | What it is |
| --- | --- |
| `bvh_angular_velocity_calibration.py` | Offline calculation with row-0 detection. |
| `cmu_07_01_walk_angular_velocity_motion_rows.csv` | Angular velocity without row 0. `frame` and `source_frame` keep the original 0-based BVH row index (first row is 1); `time_s` starts at 0.0 on source row 1. |
| `cmu_07_01_walk_angular_velocity_peaks_both_scopes.csv` | Peak \|angular velocity\| and peak source row for all rows and for motion rows, plus the motion rows changed by row 0. |
| `cmu_07_01_walk_calibration_frame_all_rows.json`, `cmu_07_01_walk_calibration_frame_motion_rows.json` | Detection result and export metadata. |

The earlier `cmu_07_01_walk_angular_velocity.csv` is unchanged and uses all 317 rows. The script reproduces it exactly when row 0 is kept.

```bash
cd examples/public-cmu-mocap-walk
python bvh_angular_velocity_calibration.py cmu_07_01_walk.bvh --out-dir /tmp/cmu-av
python bvh_angular_velocity_calibration.py cmu_07_01_walk.bvh --out-dir /tmp/cmu-av --skip-calibration-frame
```

Regression tests (repository root): `python -m unittest discover -s tests -v`
