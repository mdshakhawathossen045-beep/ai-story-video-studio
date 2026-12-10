import wave

from app import tts


def test_synthesize_scenes_uses_each_scene_profile_and_offsets_word_timings(tmp_path, monkeypatch):
    calls = []

    def fake_synthesize(text, out_path, voice=None, lang=None, rate="+0%", pitch="+0Hz", volume="+0%"):
        calls.append((text, rate, pitch))
        out_path.parent.mkdir(parents=True, exist_ok=True)
        # A short valid WAV payload is sufficient; FFmpeg detects the content
        # even though the temporary filename uses the normal MP3 suffix.
        with wave.open(str(out_path), "wb") as wf:
            wf.setnchannels(2)
            wf.setsampwidth(2)
            wf.setframerate(44100)
            wf.writeframes(b"\x00\x00\x00\x00" * 44100)
        return tts.Narration(
            path=out_path,
            duration=1.0,
            words=[tts.WordTiming(text.split()[0], 0.10, 0.35)],
        )

    monkeypatch.setattr(tts, "synthesize", fake_synthesize)
    scenes = [
        {"index": 1, "narration": "Ancient secrets waited.", "voice_profile": {"emotion": "mystery", "rate": "-10%", "pitch": "-1Hz"}},
        {"index": 2, "narration": "They escaped quickly.", "voice_profile": {"emotion": "urgent", "rate": "+8%", "pitch": "+1Hz"}},
    ]

    result = tts.synthesize_scenes(scenes, tmp_path / "joined.mp3", voice="Male 1")

    assert [call[1] for call in calls] == ["-10%", "+8%"]
    assert [call[2] for call in calls] == ["-1Hz", "+1Hz"]
    assert len(result.words) == 2
    assert result.words[0].start == 0.1
    assert result.words[1].start >= 1.0
    assert result.path.exists()
    assert result.duration >= 1.9
