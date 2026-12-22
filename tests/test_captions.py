import unittest
from app.captions import caption_blocks, build_ass, make_hook_title
from app.pipeline import _script_caption_setting
from app.assembler import _prepare_part
from pathlib import Path
import tempfile

class CaptionChunkTests(unittest.TestCase):
    def test_caption_blocks_never_exceed_three_words(self):
        words = [
            {"text": f"word{i}", "start": i * 0.2, "end": (i + 1) * 0.2}
            for i in range(7)
        ]
        blocks = caption_blocks([{"word_timings": words}])
        self.assertEqual([len(b["words"]) for b in blocks], [3, 3, 1])
        self.assertEqual(blocks[0]["start"], 0)
        self.assertAlmostEqual(blocks[0]["end"], 0.6)

    def test_caption_blocks_stop_at_sentence_boundaries(self):
        words = [
            {"text": "Egyptian", "start": 0.0, "end": 0.25},
            {"text": "sands.", "start": 0.26, "end": 0.55},
            {"text": "They", "start": 0.60, "end": 0.82},
            {"text": "entered.", "start": 0.83, "end": 1.10},
        ]
        blocks = caption_blocks([{"word_timings": words}])
        self.assertEqual([[w["text"] for w in b["words"]] for b in blocks],
                         [["Egyptian", "sands."], ["They", "entered."]])

    def test_caption_blocks_split_at_spoken_pauses(self):
        words = [
            {"text": "They", "start": 0.0, "end": 0.2},
            {"text": "waited", "start": 0.25, "end": 0.5},
            {"text": "silently", "start": 1.0, "end": 1.3},
        ]
        blocks = caption_blocks([{"word_timings": words}])
        self.assertEqual([len(b["words"]) for b in blocks], [2, 1])

    def test_karaoke_highlight_waits_for_next_word_start(self):
        words = [
            {"text": "Ancient", "start": 0.0, "end": 0.2},
            {"text": "secrets", "start": 0.4, "end": 0.7},
        ]
        ass = build_ass([{"word_timings": words}])
        self.assertIn(r"\kf40", ass)

    def test_reference_style_hook_banner_is_persistent_and_separate(self):
        words = [{"text": "They", "start": 0.0, "end": 0.2}]
        ass = build_ass([{"word_timings": words}], width=1080, height=1920,
                        title="They found Atlantis?")
        self.assertIn("Style: Hook", ass)
        self.assertIn("Dialogue: 1,0:00:00.00,0:00:00.20,Hook", ass)
        self.assertIn("THEY FOUND ATLANTIS?", ass)

    def test_hook_title_uses_opening_narration_not_scene_heading(self):
        title = make_hook_title("[SCENE 1]\\nThey found Atlantis? [CAPTIONS: ON]")
        self.assertEqual(title, "THEY FOUND ATLANTIS?")

    def test_inline_subtitle_directive_is_control_only(self):
        cleaned, enabled = _script_caption_setting("[SCENE 1] Narration. [SUBTITLES: ON]")
        self.assertTrue(enabled)
        self.assertEqual(cleaned, "[SCENE 1] Narration.")
        cleaned, enabled = _script_caption_setting("Narration [CAPTIONS: OFF]")
        self.assertFalse(enabled)
        self.assertEqual(cleaned, "Narration")

    def test_still_images_are_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(RuntimeError, "still image rejected"):
                _prepare_part("ffmpeg", Path(tmp) / "photo.jpg", Path(tmp) / "out.mp4", 1, 1920, 1080, 0)

    def test_parrot_pop_uses_white_base_and_rare_single_vivid_highlights(self):
        words = [
            {"text": "Lost.", "start": 0.0, "end": 0.3},
            {"text": "inside.", "start": 0.5, "end": 0.8},
            {"text": "darkness.", "start": 1.0, "end": 1.3},
            {"text": "waiting.", "start": 1.5, "end": 1.8},
            {"text": "outside.", "start": 2.0, "end": 2.3},
            {"text": "silently.", "start": 2.5, "end": 2.8},
            {"text": "tonight.", "start": 3.0, "end": 3.3},
        ]
        ass = build_ass([{"word_timings": words}], width=1920, height=1080,
                        style="Parrot Pop")
        self.assertIn("Style: Cap,DejaVu Sans,121", ass)
        self.assertIn("&H00FFFFFF", ass)
        self.assertIn("&H004D4DFF", ass)
        self.assertIn("&H006BD955", ass)
        self.assertIn("&H004DD8FF", ass)
        # Each caption chunk gets only one highlight accent; red and green
        # must never appear together in the same caption event.
        for event in (line for line in ass.splitlines() if line.startswith("Dialogue: 0,")):
            self.assertFalse("&H004D4DFF" in event and "&H006BD955" in event)

    def test_words_pop_in_sequentially_from_their_own_spoken_start(self):
        words = [
            {"text": "First", "start": 0.0, "end": 0.2},
            {"text": "second", "start": 0.3, "end": 0.5},
            {"text": "third.", "start": 0.5, "end": 0.8},
        ]
        ass = build_ass([{"word_timings": words}], width=1080, height=1920)
        self.assertIn(r"\alpha&HFF&", ass)
        self.assertIn(r"\t(30,100,\alpha&H00&", ass)
        self.assertIn(r"\t(50,120,\alpha&H00&", ass)

    def test_default_ass_style_is_bold_parrot_pop(self):
        words = [{"text": "Hello", "start": 0.0, "end": 0.3}]
        ass = build_ass([{"word_timings": words}])
        self.assertIn("Style: Cap,DejaVu Sans", ass)
        # Cinematic preset has bold enabled and a quick fade/scale pop.
        self.assertIn(",-1,0,0,0,100,100", ass)
        self.assertIn(r"\fad(35,110)", ass)
        self.assertIn(r"\fscx72\fscy72", ass)
        self.assertIn(r"\t(0,70", ass)


class ScriptSyncedCtaTests(unittest.TestCase):
    def test_subscribe_graphic_uses_the_spoken_word_timing(self):
        words = [
            {"text": "Please", "start": 0.0, "end": 0.2},
            {"text": "subscribe", "start": 2.0, "end": 2.5},
            {"text": "today.", "start": 2.6, "end": 2.9},
            {"text": "Thank", "start": 3.0, "end": 3.2},
            {"text": "you.", "start": 3.3, "end": 3.5},
        ]
        ass = build_ass([{"word_timings": words}], width=1080, height=1920)
        self.assertIn("Dialogue: 2,0:00:02.00", ass)
        self.assertIn("SUBSCRIBE", ass)
        self.assertIn(r"\p1", ass)
        self.assertIn(r"\fad(120,220)", ass)


    def test_click_bell_phrase_triggers_subscribe_graphic(self):
        words = [
            {"text": "Click", "start": 1.0, "end": 1.2},
            {"text": "the", "start": 1.2, "end": 1.3},
            {"text": "bell", "start": 1.3, "end": 1.5},
            {"text": "icon.", "start": 1.5, "end": 1.8},
        ]
        ass = build_ass([{"word_timings": words}])
        self.assertIn("SUBSCRIBE", ass)
        self.assertIn(r"\p1", ass)

    def test_part_two_graphic_only_appears_when_script_says_part_two(self):
        words = [
            {"text": "Watch", "start": 0.0, "end": 0.2},
            {"text": "part", "start": 1.0, "end": 1.2},
            {"text": "two.", "start": 1.2, "end": 1.5},
        ]
        ass = build_ass([{"word_timings": words}])
        self.assertIn("PART 2?", ass)
        self.assertIn("Dialogue: 2,0:00:01.00", ass)

    def test_no_subscribe_or_part_two_graphic_is_invented(self):
        words = [
            {"text": "The", "start": 0.0, "end": 0.2},
            {"text": "secret", "start": 0.2, "end": 0.5},
            {"text": "remains.", "start": 0.5, "end": 0.9},
        ]
        ass = build_ass([{"word_timings": words}])
        self.assertNotIn("SUBSCRIBE", ass)
        self.assertNotIn("PART 2?", ass)


if __name__ == "__main__":
    unittest.main()
