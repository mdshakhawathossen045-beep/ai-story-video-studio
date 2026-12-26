from unittest.mock import patch

from webapp import AI_VISUALS_SETUP_MESSAGE, ai_visuals_ready


def test_ai_visuals_readiness_reflects_provider_configuration():
    with patch("app.cloudflare_images.is_configured", return_value=True):
        assert ai_visuals_ready() is True
    with patch("app.cloudflare_images.is_configured", return_value=False):
        assert ai_visuals_ready() is False


def test_ai_visuals_readiness_fails_closed_when_provider_check_errors():
    with patch("app.cloudflare_images.is_configured", side_effect=RuntimeError("missing config")):
        assert ai_visuals_ready() is False


def test_setup_message_explains_free_tier_and_no_paid_billing():
    assert "free allocation" in AI_VISUALS_SETUP_MESSAGE
    assert "Do not enable paid billing" in AI_VISUALS_SETUP_MESSAGE
