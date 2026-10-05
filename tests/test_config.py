from crypto_agility.config import Settings


def test_settings_default_values():
    """Verify default configurations are populated properly."""
    s = Settings()
    assert s.APP_NAME == "Crypto-Agility Orchestrator"
    assert s.APP_VERSION == "0.1.0"
    assert s.PORT == 8000
    assert "postgresql" in s.DATABASE_URL or "sqlite" in s.DATABASE_URL


def test_settings_environment_override(monkeypatch):
    """Verify settings can be overridden via environment variables."""
    monkeypatch.setenv("ENVIRONMENT", "production")
    monkeypatch.setenv("PORT", "9000")
    s = Settings()
    assert s.ENVIRONMENT == "production"
    assert s.PORT == 9000
