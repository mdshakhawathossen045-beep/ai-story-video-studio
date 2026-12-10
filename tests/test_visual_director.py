import unittest

from app.visual_director import build_scene_image_prompt


class GeneralSceneDirectorTests(unittest.TestCase):
    def test_atlantis_is_not_a_global_default(self):
        scenes = [{"index": 1, "narration": "A detective enters an abandoned railway station."}]
        prompt = build_scene_image_prompt(scenes[0], scenes, "mystery").lower()
        self.assertIn("detective", prompt)
        self.assertIn("mystery style", prompt)
        self.assertNotIn("atlantis", prompt)
        self.assertNotIn("underwater", prompt)

    def test_historical_story_locks_period_accuracy(self):
        scenes = [
            {"index": 1, "narration": "In medieval England, a blacksmith worked beside the castle."},
            {"index": 2, "narration": "The village prepared for winter."},
        ]
        prompt = build_scene_image_prompt(scenes[1], scenes, "history").lower()
        self.assertIn("historical", prompt)
        self.assertIn("period-accurate", prompt)
        self.assertIn("exclude anachronisms", prompt)
        self.assertIn("medieval", prompt)

    def test_modern_topic_stays_modern(self):
        scenes = [{"index": 1, "narration": "A modern researcher studies a smartphone in a laboratory."}]
        prompt = build_scene_image_prompt(scenes[0], scenes, "documentary").lower()
        self.assertIn("modern", prompt)
        self.assertIn("present-day", prompt)
        self.assertNotIn("ancient medieval", prompt)

    def test_sleeping_story_uses_calm_visual_direction(self):
        scenes = [{"index": 1, "narration": "A gentle bedtime story about a quiet village beneath the stars."}]
        prompt = build_scene_image_prompt(scenes[0], scenes, "sleeping-story").lower()
        self.assertIn("sleeping story style", prompt)
        self.assertIn("soothing", prompt)

    def test_scene_prompt_is_bounded(self):
        scenes = [{"index": 1, "narration": "A long story " * 400}]
        prompt = build_scene_image_prompt(scenes[0], scenes)
        self.assertLessEqual(len(prompt), 2048)


if __name__ == "__main__":
    unittest.main()
