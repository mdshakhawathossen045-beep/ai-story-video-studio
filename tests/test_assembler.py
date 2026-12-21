import unittest

from app.assembler import _camera_motion_expressions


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


if __name__ == "__main__":
    unittest.main()
