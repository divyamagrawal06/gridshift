from types import SimpleNamespace

from app import bot_secrets


def test_secret_lookup_keeps_local_environment_fallback(monkeypatch):
    bot_secrets.clear_cache()
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN_SECRET_ID", raising=False)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "fixture-token")
    assert bot_secrets.get_secret("TELEGRAM_BOT_TOKEN") == "fixture-token"


def test_secret_manager_values_are_cached_and_never_need_raw_env(monkeypatch):
    calls = []

    class Secrets:
        def get_secret_value(self, *, SecretId):
            calls.append(SecretId)
            return {"SecretString": "stored-value"}

    monkeypatch.setitem(__import__("sys").modules, "boto3", SimpleNamespace(client=lambda name: Secrets()))
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN_SECRET_ID", "arn:aws:secretsmanager:region:acct:secret:bot")
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)
    bot_secrets.clear_cache()
    assert bot_secrets.get_secret("TELEGRAM_BOT_TOKEN") == "stored-value"
    assert bot_secrets.get_secret("TELEGRAM_BOT_TOKEN") == "stored-value"
    assert len(calls) == 1


def test_secret_manager_supports_json_value(monkeypatch):
    class Secrets:
        def get_secret_value(self, *, SecretId):
            return {"SecretString": '{"value":"nested-secret"}'}

    monkeypatch.setitem(__import__("sys").modules, "boto3", SimpleNamespace(client=lambda name: Secrets()))
    monkeypatch.setenv("VOICE_TOOL_TOKEN_SECRET_ID", "voice-secret")
    bot_secrets.clear_cache()
    assert bot_secrets.get_secret("VOICE_TOOL_TOKEN") == "nested-secret"


def test_shared_json_secret_is_cached_per_requested_credential(monkeypatch):
    class Secrets:
        def get_secret_value(self, *, SecretId):
            return {"SecretString": '{"TELEGRAM_BOT_TOKEN":"telegram-value","WHATSAPP_ACCESS_TOKEN":"whatsapp-value"}'}

    monkeypatch.setitem(__import__("sys").modules, "boto3", SimpleNamespace(client=lambda name: Secrets()))
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN_SECRET_ID", "shared-secret")
    monkeypatch.setenv("WHATSAPP_ACCESS_TOKEN_SECRET_ID", "shared-secret")
    bot_secrets.clear_cache()
    assert bot_secrets.get_secret("TELEGRAM_BOT_TOKEN") == "telegram-value"
    assert bot_secrets.get_secret("WHATSAPP_ACCESS_TOKEN") == "whatsapp-value"
