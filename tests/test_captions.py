import unittest
from app.captions import caption_blocks, build_ass
from app.pipeline import _script_caption_setting
from app.assembler import _prepare_part
from pathlib import Path
import tempfile

class CaptionChunkTests(unittest.TestCase):
    def test_caption_blocks_never_exceed_two_words(self):
        words = [
            {"text": f"word{i}", "start": i * 0.2, "end": (i + 1) * 0.2}
            for i in range(7)
        ]
        blocks = caption_blocks([{"word_timings": words}])
        self.assertEqual([len(b["words"]) for b in blocks], [2, 2, 2, 1])
        self.assertEqual(blocks[0]["start"], 0)
        self.assertAlmostEqual(blocks[0]["end"], 0.4)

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

    def test_default_ass_style_is_bold_cinematic(self):
        words = [{"text": "Hello", "start": 0.0, "end": 0.3}]
        ass = build_ass([{"word_timings": words}])
        self.assertIn("Style: Cap,DejaVu Sans", ass)
        # Cinematic preset has bold enabled.
        self.assertIn(",-1,0,0,0,100,100", ass)
        self.assertIn("\\\\fad(85,130)", ass)
        self.assertIn("\\\\fscx88", ass)

if __name__ == "__main__":
    unittest.main()
