from app.emotion_director import apply_voice_profiles, infer_voice_profile


def test_mystery_scene_gets_slow_mysterious_profile():
    profile = infer_voice_profile("Beneath the ancient ocean, a forgotten secret waited.")
    assert profile["emotion"] == "mystery"
    assert profile["rate"] == "-10%"


def test_urgent_scene_gets_faster_profile():
    profile = infer_voice_profile("They had to escape quickly before the storm.")
    assert profile["emotion"] == "urgent"
    assert profile["rate"] == "+8%"


def test_declared_ai_emotion_takes_precedence():
    profile = infer_voice_profile({"narration": "A peaceful night.", "emotion": "sad"})
    assert profile["emotion"] == "sad"
    assert profile["rate"] == "-12%"


def test_apply_profiles_does_not_mutate_input():
    original = [{"narration": "A wonderful discovery appeared."}]
    result = apply_voice_profiles(original)
    assert "voice_profile" not in original[0]
    assert result[0]["voice_profile"]["emotion"] == "wonder"


def test_neutral_scene_has_conservative_slow_default():
    profile = infer_voice_profile("The historian describes the old map.")
    assert profile["emotion"] == "neutral"
    assert profile["rate"] == "-3%"


def test_history_wonder_gets_expressive_warm_delivery():
    profile = infer_voice_profile("A remarkable library gathered knowledge, and scholars travelled thousands of miles.")
    assert profile["emotion"] == "wonder"
    assert profile["delivery"] == "warm_surprised"


def test_lost_knowledge_gets_sad_reflective_delivery():
    profile = infer_voice_profile("The library faded into history, and its knowledge was lost.")
    assert profile["emotion"] == "sad"
    assert profile["delivery"] == "soft_heavy"
