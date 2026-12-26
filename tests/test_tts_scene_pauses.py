from app.tts import scene_pause_duration


def test_mystery_and_suspense_get_longer_scene_breaths():
    assert scene_pause_duration({"emotion": "mystery"}) == 0.30
    assert scene_pause_duration({"emotion": "suspense"}) == 0.30


def test_calm_and_reflective_get_soft_scene_breaths():
    assert scene_pause_duration({"emotion": "calm"}) == 0.24
    assert scene_pause_duration({"emotion": "reflective"}) == 0.24


def test_neutral_gets_a_short_natural_scene_breath():
    assert scene_pause_duration({"emotion": "neutral"}) == 0.16
    assert scene_pause_duration(None) == 0.16
