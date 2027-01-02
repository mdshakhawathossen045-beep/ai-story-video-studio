import pytest

from app import cloudflare_images, script_writer


def test_word_target_follows_length():
    assert "about 675 words" in script_writer.build_messages("Petra", "history", 5)[1]["content"]


@pytest.mark.parametrize("topic,minutes", [("", 3), ("Petra", 0), ("Petra", 11)])
def test_rejects_bad_input(topic, minutes):
    with pytest.raises(ValueError):
        script_writer.write_script(topic, "history", minutes)


def test_cached_image_is_reused_without_network(tmp_path, monkeypatch):
    monkeypatch.setenv("DREAMVIDEO_IMAGE_CACHE", str(tmp_path / "cache"))
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "x")
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "y")
    cached = cloudflare_images._cache_path("a quiet desert")
    cached.parent.mkdir()
    cached.write_bytes(b"png")
    monkeypatch.setattr(cloudflare_images, "_request_image", lambda *a: pytest.fail("network used"))
    out = cloudflare_images.generate_scene_image("a quiet desert", tmp_path / "out.png")
    assert out.read_bytes() == b"png"
