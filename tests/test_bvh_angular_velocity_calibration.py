"""Regression tests for prepended calibration frame handling in the public CMU angular-velocity example.

Uses the real CMU 07_01 walk BVH committed in examples/public-cmu-mocap-walk/.
Run from the repository root:  python -m unittest discover -s tests -v
"""
import csv
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples" / "public-cmu-mocap-walk"
sys.path.insert(0, str(EX))

import bvh_angular_velocity_calibration as b  # noqa: E402

WALK = EX / "cmu_07_01_walk.bvh"


class TestAngularVelocityCalibrationFrame(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.channels, cls.frame_time, cls.rows = b.parse_bvh(WALK)

    def test_row0_flagged_as_cmu_calibration_pose(self):
        self.assertEqual(len(self.rows), 317)
        det = b.detect_calibration_frame(self.channels, self.rows)
        self.assertTrue(det["row0_likely_prepended_calibration_frame"])
        self.assertEqual(det["detection"], "cmu_prepended_calibration_pose")

    def test_keep_calibration_frames_reproduces_published_example(self):
        table, _, meta = b.compute(WALK, keep_calibration_frames=True)
        self.assertEqual(meta["calibration_mode"], "keep_all_rows")
        self.assertFalse(meta["calibration_frame_excluded"])
        with open(EX / "cmu_07_01_walk_angular_velocity.csv", encoding="utf-8-sig") as fh:
            pub = list(csv.DictReader(fh))
        self.assertEqual(len(pub), 317)
        for i, row in enumerate(pub):
            self.assertEqual(int(row["frame"]), int(table["source_frame"][i]))
            for key in row:
                if key.endswith("_deg_s"):
                    self.assertEqual(float(row[key]), float(table[key][i]), (i, key))

    def test_peaks_unchanged_but_first_motion_rows_change(self):
        _, summary, _ = b.compute(WALK)
        s = {r["channel"]: r for r in summary}
        left = s["LeftLeg.Xrotation"]
        right = s["RightLeg.Xrotation"]
        self.assertEqual((left["all_rows_count"], left["motion_rows_count"]), (317, 316))
        self.assertEqual(left["all_rows_peak_abs_deg_s"], 694.102)
        self.assertEqual(left["motion_rows_peak_abs_deg_s"], 694.102)
        self.assertEqual(right["all_rows_peak_abs_deg_s"], 573.125)
        self.assertEqual(right["motion_rows_peak_abs_deg_s"], 573.125)
        self.assertEqual(left["all_rows_peak_source_frame"], 262)
        self.assertEqual(right["all_rows_peak_source_frame"], 198)
        self.assertEqual(right["motion_source_frames_changed_by_row0"], "1 2 3")
        self.assertEqual(s["RightUpLeg.Zrotation"]["motion_source_frames_changed_by_row0"], "1 2 3")
        self.assertEqual(left["motion_source_frames_changed_by_row0"], "")

    def test_skip_preserves_source_frame_and_resets_time(self):
        table, _, meta = b.compute(WALK, skip_calibration_frame=True)
        self.assertTrue(meta["calibration_frame_excluded"])
        self.assertEqual(meta["exported_rows"], 316)
        self.assertEqual(int(table["source_frame"][0]), 1)
        self.assertEqual(int(table["frame"][0]), 1)
        self.assertEqual(float(table["time_s"][0]), 0.0)
        self.assertEqual(int(table["source_frame"][-1]), 316)
        self.assertAlmostEqual(float(table["time_s"][1]), 0.008333, places=6)
        self.assertEqual(float(table["RightLeg.Xrotation_deg_s"][0]), 91.348)

    def test_take003_zero_rotation_bind_pose_flagged(self):
        ch, _, rows = b.parse_bvh(ROOT / "take003_chr01.bvh")
        self.assertEqual(b.detect_calibration_frame(ch, rows)["detection"], "zero_rotation_bind_pose")

    def test_committed_motion_rows_file_matches(self):
        table, _, _ = b.compute(WALK, skip_calibration_frame=True)
        with open(EX / "cmu_07_01_walk_angular_velocity_motion_rows.csv") as fh:
            rows = list(csv.DictReader(fh))
        self.assertEqual(len(rows), 316)
        self.assertEqual(rows[0]["source_frame"], "1")
        self.assertEqual(float(rows[0]["time_s"]), 0.0)
        for i, row in enumerate(rows):
            self.assertEqual(float(row["RightLeg.Xrotation_deg_s"]), float(table["RightLeg.Xrotation_deg_s"][i]))


if __name__ == "__main__":
    unittest.main()
