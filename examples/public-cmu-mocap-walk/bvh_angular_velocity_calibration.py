#!/usr/bin/env python3
"""Offline angular velocity for a BVH file, with prepended calibration frame handling.

Exploratory and educational use only. Not a clinical or diagnostic tool.

mocap_gui.py reads a BVH file only for its channel layout and frame time, and
takes the motion itself from a UDP stream, so the GUI does not read BVH motion
rows. The public example in examples/public-cmu-mocap-walk/ was computed offline
from the BVH rows with numpy.gradient over frame_time followed by
scipy.signal.medfilt(kernel_size=5). This script repeats that calculation and
adds handling of a prepended calibration / T-pose frame.

Bruce Hahne's CMU Mocap BVH conversion prepends a calibration pose as row 0.
In CMU 07_01 row 0 is not all zeros: seven rotation channels carry fixed offsets
(LeftUpLeg.Zrotation -21, RightUpLeg.Zrotation 21, Neck.Xrotation -16,
Neck1.Xrotation 21, Head.Xrotation 11, LeftArm.Zrotation -8, RightArm.Zrotation 8).
Differentiating across the step from that pose to the first motion row changes
the angular velocity of the first motion rows.

The script flags such a row 0, keeps the original source row index
(source_frame), and, with --skip-calibration-frame, drops a flagged row 0 and
starts time_s at 0.0 on the first motion row. It also writes a peak summary for
all rows and for motion rows.

Angular velocity here is the time derivative of raw Euler channels (deg/s).
It is not an anatomical joint angular velocity.
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

import numpy as np
from scipy.signal import medfilt

ZERO_TOL = 1e-6
CMU_POSE_TOL = 1e-3
CMU_CALIBRATION_POSE = {
    "LeftUpLeg.Zrotation": -21.0,
    "RightUpLeg.Zrotation": 21.0,
    "Neck.Xrotation": -16.0,
    "Neck1.Xrotation": 21.0,
    "Head.Xrotation": 11.0,
    "LeftArm.Zrotation": -8.0,
    "RightArm.Zrotation": 8.0,
}
EXAMPLE_JOINTS = ["LeftLeg", "RightLeg", "LeftUpLeg", "RightUpLeg"]
AXES = ["Xrotation", "Yrotation", "Zrotation"]


def parse_bvh(path):
    lines = [ln.strip() for ln in Path(path).read_text(encoding="utf-8-sig").splitlines()]
    channels, stack, i = [], [], 0
    if not lines or lines[0] != "HIERARCHY":
        raise ValueError(f"{path}: missing HIERARCHY")
    while i < len(lines) and lines[i] != "MOTION":
        parts = lines[i].split()
        if parts and parts[0] in ("ROOT", "JOINT"):
            stack.append(parts[1])
        elif parts and parts[0] == "End":
            stack.append(None)
        elif parts and parts[0] == "CHANNELS":
            n = int(parts[1])
            channels.extend(f"{stack[-1]}.{c}" for c in parts[2 : 2 + n])
        elif parts and parts[0] == "}":
            if stack:
                stack.pop()
        i += 1
    if i >= len(lines):
        raise ValueError(f"{path}: missing MOTION block")
    declared = int(lines[i + 1].split()[1])
    frame_time = float(lines[i + 2].split()[2])
    rows = np.array([[float(v) for v in ln.split()] for ln in lines[i + 3 :] if ln])
    if len(rows) != declared or rows.shape[1] != len(channels):
        raise ValueError(f"{path}: frame count or row width mismatch")
    return channels, frame_time, rows


def detect_calibration_frame(channels, rows) -> dict:
    info = {"row0_likely_prepended_calibration_frame": False, "detection": "none", "reason": ""}
    if len(rows) < 2:
        info["reason"] = "fewer than 2 motion rows"
        return info
    rot = [k for k, c in enumerate(channels) if c.lower().endswith("rotation")]
    pos = [k for k, c in enumerate(channels) if c.lower().endswith("position")]
    row0, row1 = rows[0], rows[1]
    row1_has_rot = any(abs(row1[k]) > ZERO_TOL for k in rot)
    if all(n in channels for n in CMU_CALIBRATION_POSE) and row1_has_rot:
        if all(abs(row0[k] - CMU_CALIBRATION_POSE.get(channels[k], 0.0)) <= CMU_POSE_TOL for k in rot):
            copied = all(abs(row0[k] - row1[k]) <= ZERO_TOL for k in pos)
            info.update(
                row0_likely_prepended_calibration_frame=True,
                detection="cmu_prepended_calibration_pose",
                reason="row 0 rotation channels equal the fixed CMU calibration pose "
                "(LeftUpLeg.Zrotation -21, RightUpLeg.Zrotation 21, Neck.Xrotation -16, "
                "Neck1.Xrotation 21, Head.Xrotation 11, LeftArm.Zrotation -8, RightArm.Zrotation 8, "
                "all other rotations 0)" + ("; root position equals row 1" if copied else ""),
            )
            return info
    if row1_has_rot and all(abs(row0[k]) <= ZERO_TOL for k in rot):
        info.update(
            row0_likely_prepended_calibration_frame=True,
            detection="zero_rotation_bind_pose",
            reason="all row 0 rotation channels are 0 while row 1 contains rotations",
        )
        return info
    info["reason"] = "row 0 does not match a known prepended calibration pose"
    return info


def angular_velocity(channels, dt, rows, names):
    """numpy.gradient / frame_time + medfilt(5), rounded to 3 decimals (as in the public example)."""
    out = {}
    for name in names:
        k = channels.index(name)
        out[name] = np.round(medfilt(np.gradient(rows[:, k], dt), kernel_size=5), 3)
    return out


def example_channel_names(channels):
    return [f"{j}.{a}" for j in EXAMPLE_JOINTS for a in AXES if f"{j}.{a}" in channels]


def compute(path, skip_calibration_frame=False):
    channels, frame_time, rows = parse_bvh(path)
    det = detect_calibration_frame(channels, rows)
    flagged = det["row0_likely_prepended_calibration_frame"]
    excluded = bool(skip_calibration_frame and flagged)
    names = example_channel_names(channels)
    # The published example derived dt from its exported time_s column, which is
    # rounded to 6 decimals (0.008333 s instead of the BVH Frame Time 0.0083333 s).
    dt = round(frame_time, 6)

    all_vel = angular_velocity(channels, dt, rows, names)
    start = 1 if flagged else 0
    motion_vel = angular_velocity(channels, dt, rows[start:], names)

    first = 1 if excluded else 0
    src = np.arange(first, len(rows))
    table = {"frame": src, "source_frame": src, "time_s": np.round((src - first) * frame_time, 6)}
    vel = motion_vel if excluded else all_vel
    for n in names:
        table[f"{n}_deg_s"] = vel[n][src - start] if excluded else vel[n][src]

    summary = []
    for n in names:
        a = np.abs(all_vel[n])
        m = np.abs(motion_vel[n])
        diff_src = [int(s + start) for s in np.where(np.abs(all_vel[n][start:] - motion_vel[n]) > 5e-4)[0]]
        summary.append(
            {
                "channel": n,
                "value_type": "raw_euler_channel_angular_velocity_deg_s",
                "all_rows_count": len(rows),
                "all_rows_peak_abs_deg_s": round(float(a.max()), 3),
                "all_rows_peak_source_frame": int(a.argmax()),
                "motion_rows_count": len(rows) - start,
                "motion_rows_peak_abs_deg_s": round(float(m.max()), 3),
                "motion_rows_peak_source_frame": int(m.argmax()) + start,
                "motion_source_frames_changed_by_row0": " ".join(map(str, diff_src)),
            }
        )
    meta = {
        "input_file": Path(path).name,
        "frame_time_s": frame_time,
        "dt_used_s": dt,
        "source_rows": int(len(rows)),
        "exported_rows": int(len(src)),
        "skip_calibration_frame_requested": bool(skip_calibration_frame),
        "calibration_frame_excluded": excluded,
        "first_exported_source_frame": int(first),
        "time_origin": (
            "time_s = 0.0 at source_frame 1 (first motion row)" if excluded else "time_s = 0.0 at source_frame 0"
        ),
        "method": "numpy.gradient over frame_time + scipy.signal.medfilt(kernel_size=5)",
        **det,
    }
    return table, summary, meta


def _write_table(path, table):
    keys = list(table.keys())
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(keys)
        for i in range(len(table[keys[0]])):
            w.writerow([table[k][i] if k in ("frame", "source_frame", "time_s") else f"{table[k][i]}" for k in keys])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("bvh", type=Path)
    ap.add_argument("--out-dir", type=Path, required=True)
    ap.add_argument("--prefix", default=None)
    ap.add_argument(
        "--skip-calibration-frame",
        action="store_true",
        help="exclude row 0 if flagged as a likely prepended calibration frame; time_s starts at 0.0 on source_frame 1",
    )
    args = ap.parse_args(argv)
    prefix = args.prefix or args.bvh.stem
    args.out_dir.mkdir(parents=True, exist_ok=True)
    table, summary, meta = compute(args.bvh, args.skip_calibration_frame)
    suffix = "motion_rows" if meta["calibration_frame_excluded"] else "all_rows"
    if meta["calibration_frame_excluded"]:
        _write_table(args.out_dir / f"{prefix}_angular_velocity_motion_rows.csv", table)
    with open(args.out_dir / f"{prefix}_angular_velocity_peaks_both_scopes.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(summary[0].keys()))
        w.writeheader()
        w.writerows(summary)
    (args.out_dir / f"{prefix}_calibration_frame_{suffix}.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(meta, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
