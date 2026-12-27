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
