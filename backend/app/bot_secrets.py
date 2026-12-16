"""Runtime lookup for bot and voice credentials stored in AWS Secrets Manager.

Deployments pass secret identifiers only. Local tests and development can continue
to set the legacy value environment variables directly.
"""
from __future__ import annotations

import os
from threading import Lock
import time

_cache: dict[tuple[str, str], tuple[str, float]] = {}
_CACHE_SECONDS = 300
_lock = Lock()


def get_secret(env_name: str, *, default: str = "") -> str:
    """Read ``<ENV_NAME>_SECRET_ID`` from Secrets Manager, falling back locally.

    A secret may be plain text or a JSON object with a matching environment key
    or a ``value`` field. Values are cached for the Lambda execution environment.
    """
    secret_id = os.getenv(f"{env_name}_SECRET_ID", "").strip()
    if not secret_id:
        return os.getenv(env_name, default)
    cache_key = (secret_id, env_name)
    with _lock:
        cached = _cache.get(cache_key)
        if cached and cached[1] > time.monotonic():
            return cached[0]
        try:
            import boto3
            result = boto3.client("secretsmanager").get_secret_value(SecretId=secret_id)
            value = result.get("SecretString")
            if value is None:
                value = result.get("SecretBinary", b"").decode()
            value = str(value or "")
            if value.startswith("{"):
                import json
                parsed = json.loads(value)
                value = str(parsed.get(env_name) or parsed.get("value") or "")
            if not value:
                raise ValueError("secret is empty")
            _cache[cache_key] = (value, time.monotonic() + _CACHE_SECONDS)
            return value
        except Exception as error:
            # Never log secret content or provider exceptions that may include request data.
            raise RuntimeError(f"Could not load configured secret for {env_name}") from error


def clear_cache() -> None:
    """Clear the process cache, primarily for tests and explicit rotation reloads."""
    with _lock:
        _cache.clear()
