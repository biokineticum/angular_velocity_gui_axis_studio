"""Tests for automatic detection of leading calibration / T-pose frames.

Uses the real BVH files committed in this repository. Derived fixtures (copies
of those real files with row 0 removed, or with row 0 repeated) are written to a
temporary directory at test time and are labelled as derived; they are not
synthetic motion data.

Run from the repository root:  python -m unittest discover -s tests -v
"""
import contextlib
import csv
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples" / "public-cmu-mocap-walk"
sys.path.insert(0, str(EX))

import bvh_angular_velocity_calibration as b  # noqa: E402

WALK = EX / "cmu_07_01_walk.bvh"
TAKE = ROOT / "take003_chr01.bvh"


def derive(src: Path, dst: Path, remove_row0: bool = False, repeat_row0: int = 0) -> Path:
    """Write a derived copy of a real BVH file (row 0 removed or repeated)."""
    lines = src.read_text(encoding="utf-8").splitlines()
    i = next(j for j, ln in enumerate(lines) if ln.strip() == "MOTION")
    n = int(lines[i + 1].split()[1])
    if remove_row0:
        del lines[i + 3]
        n -= 1
    if repeat_row0:
        lines[i + 3 : i + 3] = [lines[i + 3]] * repeat_row0
        n += repeat_row0
    lines[i + 1] = f"Frames: {n}"
    dst.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return dst


def detected(path) -> int:
    ch, _, rows = b.parse_bvh(path)
    return b.detect_leading_calibration_frames((ch, rows))["auto_detected_leading_calibration_frames"]


class TestLeadingCalibrationDetection(unittest.TestCase):
    def test_cmu_walk_has_one_leading_calibration_frame(self):
        ch, _, rows = b.parse_bvh(WALK)
        d = b.detect_leading_calibration_frames((ch, rows))
        self.assertEqual(d["auto_detected_leading_calibration_frames"], 1)
        self.assertEqual(d["auto_detection"], "leading_rest_pose_block_followed_by_channel_jump")

    def test_take003_bind_pose_detected(self):
        self.assertEqual(detected(TAKE), 1)

    def test_default_is_auto_and_matches_motion_rows_file(self):
        table, _, meta = b.compute(WALK)
        self.assertEqual(meta["calibration_mode"], "auto")
        self.assertEqual(meta["auto_detected_leading_calibration_frames"], 1)
        self.assertEqual(meta["exported_rows"], 316)
        self.assertEqual(int(table["source_frame"][0]), 1)
        self.assertEqual(float(table["time_s"][0]), 0.0)
        with open(EX / "cmu_07_01_walk_angular_velocity_motion_rows.csv") as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual(len(rows), 316)
        for i, row in enumerate(rows):
            self.assertEqual(float(row["RightLeg.Xrotation_deg_s"]), float(table["RightLeg.Xrotation_deg_s"][i]))

    def test_row0_removed_copies_have_no_leading_calibration_frame(self):
        with tempfile.TemporaryDirectory() as d:
            for p in (WALK, TAKE):
                q = derive(p, Path(d) / f"derived_row0_removed_{p.name}", remove_row0=True)
                self.assertEqual(detected(q), 0, p.name)
                table, _, meta = b.compute(q)
                self.assertFalse(meta["calibration_frame_excluded"])
                self.assertEqual(meta["exported_rows"], meta["source_rows"])

    def test_several_leading_calibration_frames(self):
        with tempfile.TemporaryDirectory() as d:
            q = derive(WALK, Path(d) / "derived_row0_repeated_cmu_07_01_walk.bvh", repeat_row0=2)
            self.assertEqual(detected(q), 3)
            table, _, meta = b.compute(q)
            self.assertEqual(meta["exported_rows"], 316)
            self.assertEqual(int(table["source_frame"][0]), 3)
            self.assertEqual(float(table["time_s"][0]), 0.0)
            self.assertEqual(int(table["source_frame"][-1]), 318)
            # values equal the auto result on the original file (same motion rows)
            ref, _, _ = b.compute(WALK)
            for n in b.example_channel_names(b.parse_bvh(WALK)[0]):
                self.assertEqual(list(table[f"{n}_deg_s"]), list(ref[f"{n}_deg_s"]))
            table, _, meta = b.compute(q, skip_calibration_frame=True)
            self.assertEqual(meta["calibration_mode"], "manual_skip_row0")
            self.assertEqual(int(table["source_frame"][0]), 1)
            table, _, meta = b.compute(q, keep_calibration_frames=True)
            self.assertEqual(meta["exported_rows"], 319)

    def test_modes_conflict(self):
        with self.assertRaises(ValueError):
            b.compute(WALK, skip_calibration_frame=True, keep_calibration_frames=True)

    def test_cli_auto_writes_auto_files(self):
        with tempfile.TemporaryDirectory() as d:
            with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(b.main([str(WALK), "--out-dir", d]), 0)
            meta = json.loads((Path(d) / "cmu_07_01_walk_calibration_frame_auto.json").read_text())
            self.assertEqual(meta["calibration_mode"], "auto")
            self.assertEqual(meta["excluded_leading_rows"], 1)
            self.assertTrue((Path(d) / "cmu_07_01_walk_angular_velocity_auto.csv").exists())


if __name__ == "__main__":
    unittest.main()
