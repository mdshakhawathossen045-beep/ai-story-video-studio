import unittest
from pathlib import Path
from unittest.mock import patch

from app.assembler import _camera_motion_expressions, _join_with_transitions


class CameraMotionTests(unittest.TestCase):
    def test_four_scene_motion_patterns_are_distinct(self):
        patterns = [_camera_motion_expressions(seed) for seed in range(4)]
        self.assertEqual(len(set(patterns)), 4)

    def test_motion_includes_zoom_and_camera_drift(self):
        for seed in range(4):
            zoom, x, y = _camera_motion_expressions(seed)
            self.assertTrue(zoom)
            self.assertTrue(x)
            self.assertTrue(y)
            self.assertTrue("on" in x or "sin" in x)
            self.assertTrue("on" in y or "cos" in y or "sin" in y)

    def test_alternates_push_pull_and_pan_styles(self):
        push, _, _ = _camera_motion_expressions(0)
        pull, _, _ = _camera_motion_expressions(1)
        _, horizontal_pan, _ = _camera_motion_expressions(2)
        _, _, vertical_reveal = _camera_motion_expressions(3)
        self.assertIn("min(", push)
        self.assertIn("max(", pull)
        self.assertIn("on*0.10", horizontal_pan)
        self.assertIn("on*0.08", vertical_reveal)


class CrossDissolveTests(unittest.TestCase):
    def test_multiple_scenes_use_cross_dissolves_and_keep_full_runtime(self):
        parts = [Path("one.mp4"), Path("two.mp4"), Path("three.mp4")]
        with patch("app.assembler._run") as run:
            _join_with_transitions("ffmpeg", parts, [2.0, 3.0, 4.0], Path("joined.mp4"))
        command = run.call_args.args[0]
        graph = command[command.index("-filter_complex") + 1]
        self.assertEqual(graph.count("xfade=transition=fade"), 2)
        self.assertIn("tpad=stop_mode=clone", graph)
        self.assertIn("trim=duration=9.000", graph)
        self.assertIn("fade=t=out", graph)

    def test_single_scene_gets_a_final_fade_without_xfade(self):
        with patch("app.assembler._run") as run:
            _join_with_transitions("ffmpeg", [Path("one.mp4")], [2.0], Path("joined.mp4"))
        command = run.call_args.args[0]
        graph = command[command.index("-filter_complex") + 1]
        self.assertIn("fade=t=out", graph)
        self.assertNotIn("xfade=", graph)


if __name__ == "__main__":
    unittest.main()
