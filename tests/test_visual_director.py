import unittest

from app.visual_director import build_scene_image_prompt


class SceneContinuityPromptTests(unittest.TestCase):
    def setUp(self):
        self.scenes = [
            {"index": 1, "narration": "Deep beneath the ocean, a golden city suddenly came alive."},
            {"index": 2, "narration": "But something ancient was watching from the darkness."},
            {"index": 3, "narration": "And then, every light in the city went out."},
        ]

    def test_late_scene_keeps_the_underwater_ancient_city_setting(self):
        prompt = build_scene_image_prompt(self.scenes[2], self.scenes).lower()
        self.assertIn("underwater", prompt)
        self.assertIn("ancient underwater golden city", prompt)
        self.assertIn("lights suddenly go out", prompt)
        self.assertIn("modern city", prompt)
        self.assertIn("skyscrapers", prompt)

    def test_each_scene_prompt_is_bounded_for_image_provider(self):
        prompt = build_scene_image_prompt(self.scenes[1], self.scenes)
        self.assertLessEqual(len(prompt), 2048)

    def test_unrelated_story_does_not_get_underwater_lock(self):
        scenes = [{"index": 1, "narration": "A medieval castle stood on a snowy mountain."}]
        prompt = build_scene_image_prompt(scenes[0], scenes).lower()
        self.assertIn("medieval castle", prompt)
        self.assertNotIn("underwater", prompt)


if __name__ == "__main__":
    unittest.main()
