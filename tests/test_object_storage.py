from pathlib import Path

from app import object_storage


def test_local_storage_keeps_video_on_local_disk(tmp_path, monkeypatch):
    video = tmp_path / "final.mp4"
    video.write_bytes(b"mp4-data")
    monkeypatch.setenv("DREAMVIDEO_STORAGE_BACKEND", "local")

    stored = object_storage.persist_video(video, "user-1", "project-1")

    assert stored == str(video)
    assert Path(stored).read_bytes() == b"mp4-data"
    assert not object_storage.is_remote_video(stored)


def test_remote_video_uri_is_recognized():
    assert object_storage.is_remote_video("s3://private-bucket/users/u/p/final.mp4")
    assert not object_storage.is_remote_video("/tmp/final.mp4")


def test_s3_upload_uses_private_bucket_key_and_content_type(tmp_path, monkeypatch):
    class FakeS3:
        def __init__(self):
            self.calls = []

        def upload_file(self, *args, **kwargs):
            self.calls.append((args, kwargs))

    fake = FakeS3()
    video = tmp_path / "final.mp4"
    video.write_bytes(b"mp4-data")
    monkeypatch.setenv("DREAMVIDEO_STORAGE_BACKEND", "s3")
    monkeypatch.setenv("S3_BUCKET", "private-videos")
    monkeypatch.setattr(object_storage, "_s3_client", lambda: fake)

    uri = object_storage.persist_video(video, "user-1", "project-1")

    assert uri == "s3://private-videos/users/user-1/projects/project-1/final.mp4"
    assert fake.calls[0][1]["ExtraArgs"]["ContentType"] == "video/mp4"


def test_remote_download_checks_configured_bucket(monkeypatch):
    monkeypatch.setenv("S3_BUCKET", "expected-bucket")
    try:
        object_storage.open_remote_video("s3://other-bucket/users/u/p/final.mp4")
    except RuntimeError as exc:
        assert "does not match" in str(exc)
    else:
        raise AssertionError("Mismatched bucket should be rejected")
