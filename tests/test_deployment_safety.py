from app.deployment_safety import deployment_safety_errors


def test_local_development_does_not_require_public_storage_settings():
    assert deployment_safety_errors({}) == []


def test_public_deployment_requires_secret_data_path_and_persistence_attestation():
    errors = deployment_safety_errors({"DREAMVIDEO_PUBLIC_DEPLOYMENT": "1"})
    assert any("DREAMVIDEO_SECRET" in error for error in errors)
    assert any("DREAMVIDEO_DATA" in error for error in errors)
    assert any("DREAMVIDEO_HTTPS" in error for error in errors)
    assert any("DREAMVIDEO_STORAGE_PERSISTENT" in error for error in errors)


def test_public_deployment_accepts_explicit_durable_configuration():
    env = {
        "DREAMVIDEO_PUBLIC_DEPLOYMENT": "1",
        "DREAMVIDEO_SECRET": "s" * 40,
        "DREAMVIDEO_HTTPS": "1",
        "DREAMVIDEO_DATA": "/srv/dreamvideo-data",
        "DREAMVIDEO_STORAGE_PERSISTENT": "1",
    }
    assert deployment_safety_errors(env) == []
