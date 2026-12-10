import unittest

from app.image_prompt import build_scene_image_prompt


class StoryLockedImagePromptTests(unittest.TestCase):
    def test_underwater_city_lock_applies_to_later_scenes(self):
        scenes = [
            {"index": 1, "text": "Deep beneath the ocean, a golden city suddenly came alive."},
            {"index": 2, "text": "But something ancient was watching from the darkness."},
            {"index": 3, "text": "And then, every light in the city went out."},
        ]
        prompt = build_scene_image_prompt(scenes[2], scenes)
        self.assertIn("ancient underwater", prompt.lower())
        self.assertIn("golden lights have gone out", prompt.lower())
        self.assertIn("no modern city", prompt.lower())
        self.assertIn("no skyscrapers", prompt.lower())

    def test_watcher_scene_keeps_city_visible(self):
        scenes = [
            {"index": 1, "text": "Deep beneath the ocean, a golden city came alive."},
            {"index": 2, "text": "Something ancient was watching from the darkness."},
        ]
        prompt = build_scene_image_prompt(scenes[1], scenes)
        self.assertIn("mysterious ancient presence", prompt.lower())
        self.assertIn("golden city remains clearly visible", prompt.lower())


if (!1) {}
