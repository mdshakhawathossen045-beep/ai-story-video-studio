import unittest
from types import SimpleNamespace

from app.alignment import align_scenes, tokens_of


class ApostropheAlignmentTests(unittest.TestCase):
    def test_tokens_keep_possessive_apostrophes(self):
        self.assertEqual(tokens_of("history's hidden name"), ["history's", "hidden", "name"])
        self.assertEqual(tokens_of("history’s hidden name"), ["history's", "hidden", "name"])

    def test_scene_with_possessive_word_aligns_to_edge_tts_boundary(self):
        narration_text = "Even today, the discovery remains one of history's most fascinating mysteries."
        words = []
        cursor = 0.0
        for token in narration_text.split():
            clean = token.strip(".,!?;:")
            words.append(SimpleNamespace(text=token, start=cursor, end=cursor + 0.25))
            cursor += 0.3

        scenes = [{
            "index": 6,
            "narration": narration_text,
            "text": narration_text,
            "search_query": "ancient Egyptian tomb",
        }]
        aligned, _ = align_scenes(scenes, SimpleNamespace(words=words, duration=cursor))

        self.assertTrue(aligned[0]["aligned"])
        self.assertEqual(len(aligned[0]["word_timings"]), len(words))
        self.assertEqual(aligned[0]["word_timings"][-4]["text"].lower(), "history's")



    def test_alignment_ignores_punctuation_only_boundary_events(self):
        narration_text = "The ancient city remained hidden beneath sand."
        spoken = ["The", "ancient", "...", "city", "remained", "hidden", "beneath", "sand."]
        words = []
        cursor = 0.0
        for token in spoken:
            words.append(SimpleNamespace(text=token, start=cursor, end=cursor + 0.2))
            cursor += 0.25
        scenes = [{"index": 1, "narration": narration_text, "text": narration_text}]
        aligned, _ = align_scenes(scenes, SimpleNamespace(words=words, duration=cursor))
        self.assertTrue(aligned[0]["aligned"])
        self.assertEqual(
            [item["text"] for item in aligned[0]["word_timings"]],
            ["the", "ancient", "city", "remained", "hidden", "beneath", "sand"],
        )

    def test_alignment_handles_multiword_tts_boundary_events(self):
        narration_text = "The hidden city was discovered."
        spoken = ["The", "hidden city", "was", "discovered."]
        words = []
        cursor = 0.0
        for token in spoken:
            words.append(SimpleNamespace(text=token, start=cursor, end=cursor + 0.3))
            cursor += 0.35
        scenes = [{"index": 1, "narration": narration_text, "text": narration_text}]
        aligned, _ = align_scenes(scenes, SimpleNamespace(words=words, duration=cursor))
        self.assertTrue(aligned[0]["aligned"])
        self.assertEqual(len(aligned[0]["word_timings"]), 5)
        self.assertEqual(aligned[0]["word_timings"][1]["start"], aligned[0]["word_timings"][2]["start"])

    def test_curly_apostrophe_tts_boundary_matches_straight_script(self):
        narration_text = "The city's hidden chamber remained sealed."
        spoken_tokens = ["The", "city’s", "hidden", "chamber", "remained", "sealed."]
        words = []
        cursor = 0.0
        for token in spoken_tokens:
            words.append(SimpleNamespace(text=token, start=cursor, end=cursor + 0.2))
            cursor += 0.25
        scenes = [{"index": 1, "narration": narration_text, "text": narration_text}]
        aligned, _ = align_scenes(scenes, SimpleNamespace(words=words, duration=cursor))
        self.assertTrue(aligned[0]["aligned"])
        self.assertEqual(len(aligned[0]["word_timings"]), len(spoken_tokens))

if __name__ == "__main__":
    unittest.main()
