from __future__ import annotations

import requests

from app import cloudflare_images


class FakeResponse:
    def __init__(self, status_code=200, text="", headers=None):
        self.status_code = status_code
        self.text = text
        self.headers = headers or {}

    def raise_for_status(self):
        if self.status_code >= 400:
            error = requests.HTTPError(f"HTTP {self.status_code}")
            error.response = self
            raise error


def test_compact_fallback_keeps_primary_scene_subject():
    prompt = (
        "Create one frame. PRIMARY SUBJECT: an ancient stone sarcophagus "
        "inside a sealed burial chamber; keep the evidence in focus. "
        + ("extra direction " * 300)
    )
    fallback = cloudflare_images._compact_fallback_prompt(prompt)
    assert "ancient stone sarcophagus" in fallback
    assert len(fallback) < 600


def test_http_400_retries_once_with_compact_scene_prompt(monkeypatch):
    calls = []
    responses = [
        FakeResponse(400, '{"success":false,"errors":[{"message":"prompt rejected"}]}'),
        FakeResponse(200, headers={"Content-Type": "image/png"}),
    ]

    def fake_post(url, headers, json, timeout):
        calls.append(json["prompt"])
        return responses.pop(0)

    monkeypatch.setattr(cloudflare_images.requests, "post", fake_post)
    result = cloudflare_images._request_image(
        "https://example.test/ai", "test-token",
        "PRIMARY SUBJECT: a buried ancient stone tomb beneath desert dunes. " + ("details " * 400),
    )

    assert result.status_code == 200
    assert len(calls) == 2
    assert "buried ancient stone tomb" in calls[1]
    assert len(calls[1]) < len(calls[0])


def test_non_400_http_error_is_not_retried(monkeypatch):
    calls = []

    def fake_post(url, headers, json, timeout):
        calls.append(json["prompt"])
        return FakeResponse(503, "service unavailable")

    monkeypatch.setattr(cloudflare_images.requests, "post", fake_post)
    import pytest

    with pytest.raises(requests.HTTPError):
        cloudflare_images._request_image(
            "https://example.test/ai", "test-token", "A documentary scene"
        )
    assert len(calls) == 1
