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

The script flags such a row 0 and keeps the original source row index
(source_frame). It also detects a block of leading calibration / T-pose rows
(0, 1 or several) automatically; by default that block is dropped and time_s
starts at 0.0 on the first motion row. --keep-calibration-frames keeps every
row (the earlier default). --skip-calibration-frame keeps the earlier manual
behaviour: it drops row 0 only, and only when row 0 was flagged. It also writes a peak summary for
all rows and for motion rows.

Angular velocity here is the time derivative of raw Euler channels (deg/s).
It is not an anatomical joint angular velocity.
"""
from __future__ import annotations

import argparse
import csv
import statistics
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


def _is_rotation(channel: str) -> bool:
    return channel.lower().endswith("rotation")


# ---------------------------------------------------------------------------
# Automatic detection of leading calibration / T-pose frames (0, 1 or several).
# ---------------------------------------------------------------------------
#
# Rule (rotation channels only; angles compared modulo 360 degrees so that
# Euler wrap-around such as 179 -> -179 is not treated as a jump):
#
# 1. Rest-pose frame: at least REST_POSE_MIN_FRACTION (80%) of the rotation
#    channels are within REST_POSE_TOL_DEG (2 deg) of 0. BVH rotations are
#    relative to the skeleton rest pose, which for human skeletons is normally
#    a T-pose (arms out to the sides) or another fixed reference pose. The
#    fixed CMU calibration pose (seven offsets, the largest 21 deg) still has
#    about 92% of channels near 0.
# 2. Leading block: count the leading rows that are rest-pose frames and, from
#    the second row on, are near-identical to row 0 (at least
#    BLOCK_SAME_MIN_FRACTION = 95% of rotation channels within
#    BLOCK_SAME_TOL_DEG = 1 deg of row 0). Stop at the first row that fails.
# 3. Discontinuity: the block is accepted as prepended calibration only if the
#    step from its last row to the next row changes more than
#    JUMP_CHANNEL_DEG (2 deg) in at least JUMP_MIN_FRACTION (25%) of the
#    rotation channels, and that fraction is at least JUMP_RATIO (3x) the
#    typical (median) fraction over the next MOTION_WINDOW (30) steps of the
#    motion. Otherwise nothing is detected.
#
# The block must be followed by at least one motion row; a file that is a
# rest pose throughout is not trimmed.

REST_POSE_TOL_DEG = 2.0
REST_POSE_MIN_FRACTION = 0.80
BLOCK_SAME_TOL_DEG = 1.0
BLOCK_SAME_MIN_FRACTION = 0.95
JUMP_CHANNEL_DEG = 2.0
JUMP_MIN_FRACTION = 0.25
JUMP_RATIO = 3.0
MOTION_WINDOW = 30

AUTO_DETECT_RULE = (
    "leading rows in which >= 80% of rotation channels are within 2 deg of 0 (skeleton rest / T-pose) "
    "and, after row 0, >= 95% of rotation channels are within 1 deg of row 0; accepted only if the step "
    "to the next row changes > 2 deg in >= 25% of rotation channels and that fraction is >= 3x the median "
    "fraction of the next 30 motion steps (angles compared modulo 360 deg)"
)


def _angle_diff(a: float, b: float) -> float:
    d = abs(a - b) % 360.0
    return min(d, 360.0 - d)


def detect_leading_calibration_frames(motion) -> dict:
    """Detect a block of leading calibration / T-pose rows (0, 1 or several)."""
    channels, rows = motion
    rows = [list(map(float, r)) for r in rows]
    n = len(rows)
    rot_idx = [k for k, c in enumerate(channels) if _is_rotation(c)]
    info = {
        "auto_detected_leading_calibration_frames": 0,
        "auto_detection": "none",
        "auto_detection_reason": "",
        "auto_detection_rule": AUTO_DETECT_RULE,
    }
    if n < 2 or not rot_idx:
        info["auto_detection_reason"] = "fewer than 2 motion rows or no rotation channels"
        return info
    nr = len(rot_idx)

    def rest_fraction(row):
        return sum(1 for k in rot_idx if _angle_diff(row[k], 0.0) <= REST_POSE_TOL_DEG) / nr

    def same_fraction(a, b, tol):
        return sum(1 for k in rot_idx if _angle_diff(a[k], b[k]) <= tol) / nr

    def changed_fraction(a, b):
        return sum(1 for k in rot_idx if _angle_diff(a[k], b[k]) > JUMP_CHANNEL_DEG) / nr

    block = 0
    rest_fractions = []
    while block < n:
        rf = rest_fraction(rows[block])
        if rf < REST_POSE_MIN_FRACTION:
            break
        if block > 0 and same_fraction(rows[block], rows[0], BLOCK_SAME_TOL_DEG) < BLOCK_SAME_MIN_FRACTION:
            break
        rest_fractions.append(round(rf, 4))
        block += 1
    info["leading_rest_pose_rows"] = block
    if block == 0:
        info["auto_detection_reason"] = "row 0 is not a rest / T-pose frame"
        return info
    if block >= n:
        info["auto_detection_reason"] = "every row is a rest / T-pose frame; nothing trimmed"
        return info
    jump = changed_fraction(rows[block], rows[block - 1])
    steps = [changed_fraction(rows[i + 1], rows[i]) for i in range(block, min(n - 1, block + MOTION_WINDOW))]
    typical = statistics.median(steps) if steps else 0.0
    info["jump_changed_channel_fraction"] = round(jump, 4)
    info["typical_motion_changed_channel_fraction"] = round(typical, 4)
    if jump >= JUMP_MIN_FRACTION and jump >= JUMP_RATIO * typical:
        info.update(
            auto_detected_leading_calibration_frames=block,
            auto_detection="leading_rest_pose_block_followed_by_channel_jump",
            auto_detection_reason=(
                f"source rows 0-{block - 1} are rest / T-pose frames"
                + (" near-identical to row 0" if block > 1 else "")
                + f"; {jump:.1%} of rotation channels change by > {JUMP_CHANNEL_DEG:g} deg from source row "
                f"{block - 1} to {block} (typical motion step: {typical:.1%})"
            ),
        )
        return info
    info["auto_detection_reason"] = (
        f"{block} leading rest / T-pose row(s) found, but the step to source row {block} is not a "
        f"discontinuity ({jump:.1%} of rotation channels changed; typical motion step {typical:.1%})"
    )
    return info


def resolve_calibration_scope(
    motion,
    skip_calibration_frame: bool = False,
    keep_calibration_frames: bool = False,
) -> dict:
    """Decide which leading rows are excluded.

    Default (auto): exclude the automatically detected leading calibration block.
    keep_calibration_frames=True: analyse all rows.
    skip_calibration_frame=True: legacy manual option, exclude row 0 only if the
    row-0 detector flags it.
    """
    if skip_calibration_frame and keep_calibration_frames:
        raise ValueError("--skip-calibration-frame and --keep-calibration-frames cannot be combined")
    row0 = detect_calibration_frame(*motion)
    auto = detect_leading_calibration_frames(motion)
    detected = auto["auto_detected_leading_calibration_frames"]
    if keep_calibration_frames:
        mode, first = "keep_all_rows", 0
    elif skip_calibration_frame:
        mode = "manual_skip_row0"
        first = 1 if row0["row0_likely_prepended_calibration_frame"] else 0
    else:
        mode, first = "auto", detected
    out = {
        "calibration_mode": mode,
        "first": first,
        "excluded_count": first,
        **row0,
        **auto,
    }
    if skip_calibration_frame and first == 0:
        out["note"] = "--skip-calibration-frame requested but row 0 was not flagged; no row removed"
    return out


def angular_velocity(channels, dt, rows, names):
    """numpy.gradient / frame_time + medfilt(5), rounded to 3 decimals (as in the public example)."""
    out = {}
    for name in names:
        k = channels.index(name)
        out[name] = np.round(medfilt(np.gradient(rows[:, k], dt), kernel_size=5), 3)
    return out


def example_channel_names(channels):
    return [f"{j}.{a}" for j in EXAMPLE_JOINTS for a in AXES if f"{j}.{a}" in channels]


def compute(path, skip_calibration_frame=False, keep_calibration_frames=False):
    """Default: automatic detection excludes the detected leading calibration rows.

    keep_calibration_frames=True keeps every row (the default before automatic detection).
    skip_calibration_frame=True is the legacy manual option: exclude row 0 only if flagged.
    """
    channels, frame_time, rows = parse_bvh(path)
    scope = resolve_calibration_scope((channels, rows), skip_calibration_frame, keep_calibration_frames)
    det = {k: v for k, v in scope.items() if k not in ("first", "excluded_count", "calibration_mode", "note")}
    flagged = det["row0_likely_prepended_calibration_frame"]
    first = scope["first"]
    excluded = first > 0
    names = example_channel_names(channels)
    # The published example derived dt from its exported time_s column, which is
    # rounded to 6 decimals (0.008333 s instead of the BVH Frame Time 0.0083333 s).
    dt = round(frame_time, 6)

    all_vel = angular_velocity(channels, dt, rows, names)
    start = det["auto_detected_leading_calibration_frames"]
    motion_vel = angular_velocity(channels, dt, rows[start:], names)

    src = np.arange(first, len(rows))
    table = {"frame": src, "source_frame": src, "time_s": np.round((src - first) * frame_time, 6)}
    if not excluded:
        vel = all_vel
        offset = 0
    elif first == start:
        vel = motion_vel
        offset = start
    else:
        # Legacy manual exclusion of row 0 only, when it differs from the detected block.
        vel = angular_velocity(channels, dt, rows[first:], names)
        offset = first
    for n in names:
        table[f"{n}_deg_s"] = vel[n][src - offset]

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
        "keep_calibration_frames_requested": bool(keep_calibration_frames),
        "calibration_mode": scope["calibration_mode"],
        "calibration_frame_excluded": excluded,
        "excluded_leading_rows": int(first),
        "first_exported_source_frame": int(first),
        "time_origin": (
            f"time_s = 0.0 at source_frame {first} (first motion row)" if excluded else "time_s = 0.0 at source_frame 0"
        ),
        "method": "numpy.gradient over frame_time + scipy.signal.medfilt(kernel_size=5)",
        **det,
    }
    if "note" in scope:
        meta["note"] = scope["note"]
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
        help="legacy manual option: exclude row 0 if flagged as a likely prepended calibration frame; "
        "time_s starts at 0.0 on source_frame 1",
    )
    ap.add_argument(
        "--keep-calibration-frames",
        action="store_true",
        help="disable automatic detection and keep every row (the default before automatic detection)",
    )
    args = ap.parse_args(argv)
    if args.skip_calibration_frame and args.keep_calibration_frames:
        ap.error("--skip-calibration-frame and --keep-calibration-frames cannot be combined")
    prefix = args.prefix or args.bvh.stem
    args.out_dir.mkdir(parents=True, exist_ok=True)
    table, summary, meta = compute(args.bvh, args.skip_calibration_frame, args.keep_calibration_frames)
    mode = meta["calibration_mode"]
    if mode == "keep_all_rows":
        suffix = "all_rows"
    elif mode == "manual_skip_row0":
        suffix = "motion_rows" if meta["calibration_frame_excluded"] else "all_rows"
    else:
        suffix = "auto"
    if meta["calibration_frame_excluded"] and mode != "auto":
        _write_table(args.out_dir / f"{prefix}_angular_velocity_motion_rows.csv", table)
    if mode == "auto":
        _write_table(args.out_dir / f"{prefix}_angular_velocity_auto.csv", table)
    with open(args.out_dir / f"{prefix}_angular_velocity_peaks_both_scopes.csv", "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(summary[0].keys()))
        w.writeheader()
        w.writerows(summary)
    (args.out_dir / f"{prefix}_calibration_frame_{suffix}.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
    print(
        f"Automatic detection: {meta['auto_detected_leading_calibration_frames']} leading calibration "
        f"frame(s) ({meta['auto_detection']}). Mode: {meta['calibration_mode']}; "
        f"excluded leading rows: {meta['excluded_leading_rows']}; analysed rows: {meta['exported_rows']} "
        f"of {meta['source_rows']}; first analysed source_frame: {meta['first_exported_source_frame']}.",
        file=sys.stderr,
    )
    print(json.dumps(meta, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
