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

    def test_tomb_scenes_prioritize_the_narrated_visual_subject(self):
        scenes = [
            {"index": 1, "narration": "For centuries, this ancient tomb remained hidden beneath the desert sands."},
            {"index": 2, "narration": "Explorers finally uncovered its entrance."},
            {"index": 3, "narration": "Golden artifacts and mysterious inscriptions filled the chamber."},
        ]
        buried = build_scene_image_prompt(scenes[0], scenes, "mystery").lower()
        excavation = build_scene_image_prompt(scenes[1], scenes, "mystery").lower()
        artifacts = build_scene_image_prompt(scenes[2], scenes, "mystery").lower()

        self.assertIn("almost concealed beneath", buried)
        self.assertIn("only part of its structure visible", buried)
        self.assertIn("active archaeological excavation", excavation)
        self.assertIn("gold artifacts", artifacts)
        self.assertIn("not a doorway or corridor", artifacts)

    def test_burial_question_shows_archaeological_evidence_not_an_empty_doorway(self):
        scenes = [
            {"index": 1, "narration": "Who had been buried there, and why was the tomb hidden?"},
        ]
        prompt = build_scene_image_prompt(scenes[0], scenes, "mystery").lower()
        self.assertIn("interior of an ancient burial chamber", prompt)
        self.assertIn("sealed stone sarcophagus", prompt)
        self.assertIn("no exposed human remains", prompt)
        self.assertIn("no empty doorway as the main subject", prompt)

    def test_inscriptions_get_their_own_clear_visual_focus(self):
        scenes = [
            {"index": 1, "narration": "Inside, they found golden artifacts and mysterious inscriptions."},
        ]
        prompt = build_scene_image_prompt(scenes[0], scenes, "historical mystery").lower()
        self.assertIn("extreme close-up of mysterious ancient inscriptions", prompt)
        self.assertIn("gold artifacts softly visible in the background", prompt)
        self.assertIn("inscription itself must dominate", prompt)


    def test_visuals_prioritize_real_camera_photorealism(self):
        scenes = [{"index": 1, "narration": "A detective enters an abandoned railway station."}]
        prompt = build_scene_image_prompt(scenes[0], scenes, "mystery").lower()
        self.assertIn("live-action documentary camera frame", prompt)
        self.assertIn("professional real-world documentary camera", prompt)
        self.assertIn("avoid cgi", prompt)
        self.assertIn("avoid close-up faces", prompt)
        self.assertIn("distant", prompt)

    def test_people_are_allowed_but_not_the_visual_focus(self):
        scenes = [{"index": 1, "narration": "Archaeologists carefully excavate an ancient tomb."}]
        prompt = build_scene_image_prompt(scenes[0], scenes, "historical mystery").lower()
        self.assertIn("one or two archaeologists seen from behind", prompt)
        self.assertIn("keep faces out of view", prompt)
        self.assertIn("avoid close-up faces, portrait framing, crowds", prompt)

    def test_first_scene_gets_a_truthful_scroll_stopping_hook(self):
        scenes = [
            {"index": 1, "narration": "At dawn, the sealed tomb was finally uncovered beneath the desert."},
            {"index": 2, "narration": "Archaeologists carefully examined the stone inscriptions."},
        ]
        first = build_scene_image_prompt(scenes[0], scenes, "historical mystery").lower()
        second = build_scene_image_prompt(scenes[1], scenes, "historical mystery").lower()
        self.assertIn("opening hook", first)
        self.assertIn("stop the scroll immediately", first)
        self.assertIn("exact discovery or reveal", first)
        self.assertNotIn("opening hook", second)
        self.assertIn("no worship imagery", first)

    def test_opening_hook_does_not_invent_a_generic_spectacle(self):
        scenes = [{"index": 1, "narration": "The Great Library of Alexandria gathered knowledge from across the world."}]
        prompt = build_scene_image_prompt(scenes[0], scenes, "history").lower()
        self.assertIn("specific place named in the narration", prompt)
        self.assertIn("do not add events, danger, people", prompt)
        self.assertIn("no map imagery", prompt)

    def test_generic_mystery_does_not_invent_archaeological_props(self):
        scenes = [{"index": 1, "narration": "Nobody knew why the old signal stopped working."}]
        prompt = build_scene_image_prompt(scenes[0], scenes, "mystery").lower()
        self.assertNotIn("ancient map, weathered scroll, carved tablet", prompt)
        self.assertNotIn("old house window", prompt)
        self.assertIn("exact scene to depict", prompt)

    def test_light_alone_does_not_turn_into_a_house_window(self):
        scenes = [{"index": 1, "narration": "A sudden light appeared across the distant mountain ridge."}]
        prompt = build_scene_image_prompt(scenes[0], scenes, "documentary").lower()
        self.assertNotIn("old house window", prompt)
        self.assertIn("distant mountain ridge", prompt)

    def test_scene_prompt_is_bounded(self):
        scenes = [{"index": 1, "narration": "A long story " * 400}]
        prompt = build_scene_image_prompt(scenes[0], scenes)
        self.assertLessEqual(len(prompt), 2048)


    def test_top_down_shot_does_not_invent_maps_or_documents(self):
        scenes = [{"index": 4, "narration": "A lone lighthouse stands above the rocky coast."}]
        prompt = build_scene_image_prompt(scenes[0], scenes, "documentary").lower()
        self.assertIn("top-down composition using only the exact objects", prompt)
        self.assertIn("never add maps, documents, scrolls, artifacts or tools unless the script mentions them", prompt)
        self.assertNotIn("revealing artifacts, maps, documents", prompt)

    def test_macro_shot_does_not_assume_every_scene_has_a_clue(self):
        scenes = [{"index": 6, "narration": "A quiet fishing village wakes at sunrise."}]
        prompt = build_scene_image_prompt(scenes[0], scenes, "documentary").lower()
        self.assertIn("only when the narration names a physical clue or object", prompt)


if __name__ == "__main__":
    unittest.main()


    def test_alexandria_knowledge_scene_does_not_invent_scrolls_or_scholars(self):
        scenes = [{"index": 3, "narration": "The Great Library of Alexandria gathered knowledge from across the world."}]
        prompt = build_scene_image_prompt(scenes[0], scenes, "history").lower()
        self.assertIn("exterior architecture of the great library", prompt)
        self.assertIn("do not add scrolls, scholars, crowds", prompt)
        self.assertNotIn("papyrus scrolls visible", prompt)
        self.assertNotIn("scholar's hands", prompt)

    def test_alexandria_scrolls_are_shown_only_when_narrated(self):
        scenes = [{"index": 3, "narration": "Ancient papyrus scrolls were stored inside the Great Library of Alexandria."}]
        prompt = build_scene_image_prompt(scenes[0], scenes, "history").lower()
        self.assertIn("specific papyrus scrolls or manuscripts named", prompt)
        self.assertIn("do not add scholars, extra objects", prompt)

    def test_alexandria_library_does_not_invent_map_visuals(self):
        scenes = [{"index": 1, "narration": "The Great Library of Alexandria gathered knowledge from across the world."}]
        prompt = build_scene_image_prompt(scenes[0], scenes, "history").lower()
        self.assertIn("great library of alexandria", prompt)
        self.assertIn("no map imagery", prompt)
        self.assertNotIn("ancient map, weathered scroll, carved tablet", prompt)

    def test_faded_history_is_not_mistaken_for_a_map_scene(self):
        scenes = [{"index": 1, "narration": "The library faded into history, leaving knowledge lost."}]
        prompt = build_scene_image_prompt(scenes[0], scenes, "history").lower()
        self.assertIn("empty wooden scroll shelves", prompt)
        self.assertIn("not a map, atlas", prompt)


    def test_neighboring_scenes_are_used_to_prevent_repeated_visual_beats(self):
        scenes = [
            {"index": 1, "narration": "A ship approaches the ancient harbor at sunrise."},
            {"index": 2, "narration": "Merchants unload amphorae from the ship onto the stone quay."},
            {"index": 3, "narration": "The city market fills with traders and customers."},
        ]
        prompt = build_scene_image_prompt(scenes[1], scenes, "history").lower()
        self.assertIn("previous beat: a ship approaches the ancient harbor", prompt)
        self.assertIn("current beat: merchants unload amphorae", prompt)
        self.assertIn("next beat: the city market fills", prompt)
        self.assertIn("visibly different camera distance", prompt)
