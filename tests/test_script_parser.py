import unittest
from app.script_parser import parse_script

class SceneParserTests(unittest.TestCase):
    def test_bracketed_scene_headings_are_visual_metadata(self):
        script = """[SUBTITLES: ON]

[SCENE 1 — DEEP OCEAN]
Beneath the endless blue ocean, sunlight slowly dances through the water.

[SCENE 2 — UNDERWATER RUINS]
Strange stone towers rise from the ocean floor, covered with ancient secrets.

[SCENE 3 — MOVING SEA LIFE]
Small fish swim between broken columns as ocean currents move through the forgotten streets.

[SCENE 4 — ANCIENT PALACE]
In the distance, a magnificent palace appears, its golden walls glowing beneath the sunlight.

[SCENE 5 — FINAL CINEMATIC SHOT]
Perhaps this city was never meant to be found. Its story remains hidden beneath the waves, waiting for the world to remember."""
        scenes = parse_script(script)
        self.assertEqual(len(scenes), 5)
        self.assertEqual(scenes[0]["visual"], "DEEP OCEAN")
        self.assertIn("sunlight slowly dances", scenes[0]["narration"])
        self.assertNotIn("SCENE 1", scenes[0]["narration"])
        self.assertNotIn("DEEP OCEAN", scenes[0]["narration"])
        self.assertIn("underwater ruins", scenes[1]["search_query"])

    def test_flattened_github_input_keeps_scenes_separate(self):
        script = "[SCENE 1 — THE MYSTERIOUS OCEAN]  Beneath the moonlit ocean, an ancient ship slowly emerged from the darkness.  [SCENE 2 — THE GOLDEN LIGHT]  Suddenly, a mysterious golden light appeared beneath the waves.  [SCENE 3 — THE SECRET]  Was this a forgotten kingdom, or simply a secret lost to time?  [SUBTITLES: ON]"
        scenes = parse_script(script)
        self.assertEqual(len(scenes), 3)
        self.assertEqual(scenes[0]["visual"], "THE MYSTERIOUS OCEAN")
        self.assertIn("ancient ship", scenes[0]["narration"])
        self.assertEqual(scenes[1]["visual"], "THE GOLDEN LIGHT")
        self.assertIn("golden light", scenes[1]["narration"])
        self.assertEqual(scenes[2]["visual"], "THE SECRET")
        self.assertIn("forgotten kingdom", scenes[2]["narration"])
        for scene in scenes:
            self.assertNotIn("[SCENE", scene["narration"])

    def test_inline_subtitle_directive_is_removed_from_narration(self):
        script = "[SCENE 1 — THE SECRET] The lost city slept beneath the waves. [SUBTITLES: ON]"
        scenes = parse_script(script)
        self.assertEqual(len(scenes), 1)
        self.assertEqual(scenes[0]["narration"], "The lost city slept beneath the waves.")
        self.assertNotIn("SUBTITLES", scenes[0]["narration"])

    def test_legacy_scene_heading_is_not_narrated(self):
        scenes = parse_script("Scene 1: underwater palace\nA golden palace appears beneath the waves.\n\nScene 2: ocean floor\nFish swim above ancient stone streets.")
        self.assertEqual(len(scenes), 2)
        self.assertEqual(scenes[0]["visual"], "underwater palace")
        self.assertEqual(scenes[0]["text"], "A golden palace appears beneath the waves.")

    def test_plain_paragraphs_still_work(self):
        scenes = parse_script("The sea is calm.\n\nA ship crosses the horizon.")
        self.assertEqual(len(scenes), 2)
        self.assertEqual(scenes[0]["narration"], "The sea is calm.")

    def test_empty_script_returns_no_scenes(self):
        self.assertEqual(parse_script("  "), [])


    def test_production_prompt_speaks_only_story_script(self):
        prompt = """# Title: Lost City
Genre: Mystery

## Story Script

A forgotten city lay buried.
Who built it?

## Visual Direction

Show a desert and ruins.

## Voice Direction

Use a mysterious voice.
"""
        scenes = parse_script(prompt)
        self.assertEqual(" ".join(s["narration"] for s in scenes),
                         "A forgotten city lay buried. Who built it?")


    def test_flattened_production_prompt_speaks_only_story_script(self):
        prompt = ("Title: Lost City  Genre: Mystery  Video Style: Cinematic  "
                  "Story Script  A forgotten city lay buried. Who built it?  "
                  "Visual Direction  Show a desert and ruins.  "
                  "Voice Direction  Use a mysterious voice.  "
                  "Caption Direction  Use bold captions.")
        scenes = parse_script(prompt)
        self.assertEqual(" ".join(s["narration"] for s in scenes),
                         "A forgotten city lay buried. Who built it?")

    def test_story_narration_prompt_excludes_all_production_instructions(self):
        prompt = """Create a 12-second cinematic video.

**STORY / NARRATION:**

Deep beneath the desert sands, archaeologists uncovered a tomb hidden for thousands of years. But one discovery raised a terrifying question: who was buried here, and why was the tomb sealed?

**1. VISUAL STORYTELLING — STRICT NARRATION MATCH**

Show a buried tomb, then archaeologists excavating it.

**2. VISUAL QUALITY**

Use realistic historical documentary cinematography.

**3. VOICE / NARRATION**

Use a deep American English male voice.

**4. SUBTITLES**

Show one to three words at a time.

**5. CAMERA AND EDITING**

Use cinematic camera movement.

**6. FINAL QUALITY RULE**

Match every visual to the narration.

Output: 9:16 MP4."""
        scenes = parse_script(prompt)
        narration = " ".join(s["narration"] for s in scenes)
        expected = (
            "Deep beneath the desert sands, archaeologists uncovered a tomb hidden "
            "for thousands of years. But one discovery raised a terrifying question: "
            "who was buried here, and why was the tomb sealed?"
        )
        self.assertEqual(narration, expected)
        self.assertNotIn("VISUAL STORYTELLING", narration)
        self.assertNotIn("SUBTITLES", narration)
        self.assertNotIn("American English", narration)

    def test_flattened_story_narration_prompt_excludes_instructions(self):
        prompt = (
            "Create a 12-second video **STORY / NARRATION:** "
            "A hidden tomb was discovered. Who was buried there? "
            "**1. VISUAL STORYTELLING — STRICT MATCH** Show an excavation. "
            "**2. VOICE / NARRATION** Use a deep voice. "
            "**3. SUBTITLES** Show bold captions. "
            "**4. CAMERA AND EDITING** Use cinematic movement."
        )
        scenes = parse_script(prompt)
        self.assertEqual(
            " ".join(s["narration"] for s in scenes),
            "A hidden tomb was discovered. Who was buried there?",
        )

    def test_plain_story_is_unchanged(self):
        story = "A forgotten city lay buried. Explorers arrived."
        scenes = parse_script(story)
        self.assertEqual(" ".join(s["narration"] for s in scenes), story)


    def test_labeled_narration_section_excludes_visual_and_production_directions(self):
        prompt = (
            "Create a cinematic documentary-style mystery video. "
            "Title: The Mystery of the Abandoned House "
            "Narration: “Deep in the heart of a forgotten forest, an abandoned house "
            "stands in silence. Locals say its windows glow at night, even though "
            "nobody has lived there for decades. But what really happened inside?” "
            "Visual direction: Show a mysterious abandoned house and an old window. "
            "Voice: Use a deep American male voice. "
            "Subtitles: Use large bold captions. Output: 9:16 MP4."
        )
        scenes = parse_script(prompt)
        narration = " ".join(scene["narration"] for scene in scenes)
        self.assertEqual(
            narration,
            "Deep in the heart of a forgotten forest, an abandoned house stands in "
            "silence. Locals say its windows glow at night, even though nobody has "
            "lived there for decades. But what really happened inside?",
        )
        self.assertNotIn("Visual direction", narration)
        self.assertNotIn("American male voice", narration)
        self.assertNotIn("Subtitles", narration)

    def test_multiline_narration_heading_extracts_only_story(self):
        prompt = """Title: The Lost City

Narration:
A forgotten city lay beneath the sand.
Who built it?

Visual direction:
Show ancient ruins and a desert.

Voice:
Use a calm voice."""
        scenes = parse_script(prompt)
        self.assertEqual(
            " ".join(scene["narration"] for scene in scenes),
            "A forgotten city lay beneath the sand. Who built it?",
        )


if __name__ == "__main__":
    unittest.main()
