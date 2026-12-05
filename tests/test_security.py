from __future__ import annotations

import pytest

from voiceguard.security import HMACConfigurationError, load_hmac_key, validate_hmac_key


def test_development_fallback_is_explicit_and_valid():
    assert load_hmac_key(environment="development", configured_key=None)


@pytest.mark.parametrize("key", [None, "", "short"])
def test_invalid_hmac_keys_are_rejected(key):
    with pytest.raises(HMACConfigurationError):
        validate_hmac_key(key)


def test_production_requires_a_long_configured_hmac_key():
    with pytest.raises(HMACConfigurationError):
        load_hmac_key(environment="production", configured_key=None)
    with pytest.raises(HMACConfigurationError):
        load_hmac_key(environment="production", configured_key="too-short")
    assert load_hmac_key(environment="production", configured_key="p" * 32) == "p" * 32
