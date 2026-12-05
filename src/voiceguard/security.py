"""Configuration checks for local-only privacy primitives.

The HMAC key protects deterministic redaction fingerprints, not authentication.
Production deployments must inject it through the environment; the checked-in
development fallback exists only for synthetic local demos and tests.
"""

from __future__ import annotations

import os


DEVELOPMENT_FALLBACK_HMAC_KEY = "voiceguard-development-key"
MIN_DEVELOPMENT_HMAC_KEY_LENGTH = 8
MIN_PRODUCTION_HMAC_KEY_LENGTH = 32


class HMACConfigurationError(ValueError):
    """Raised before storage starts when the configured redaction key is unsafe."""


def is_production_mode(environment: str | None = None) -> bool:
    return (environment or os.environ.get("VOICEGUARD_ENV", "development")).casefold() == "production"


def validate_hmac_key(key: str | None, *, production: bool = False) -> str:
    if not isinstance(key, str) or not key.strip():
        raise HMACConfigurationError("VOICEGUARD_HMAC_KEY must be a non-empty string")
    minimum = MIN_PRODUCTION_HMAC_KEY_LENGTH if production else MIN_DEVELOPMENT_HMAC_KEY_LENGTH
    if len(key) < minimum:
        raise HMACConfigurationError(f"VOICEGUARD_HMAC_KEY must be at least {minimum} characters")
    return key


def load_hmac_key(*, environment: str | None = None, configured_key: str | None = None) -> str:
    production = is_production_mode(environment)
    key = configured_key if configured_key is not None else os.environ.get("VOICEGUARD_HMAC_KEY")
    if key is None and not production:
        key = DEVELOPMENT_FALLBACK_HMAC_KEY
    return validate_hmac_key(key, production=production)
