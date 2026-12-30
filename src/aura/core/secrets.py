"""Secure credential storage using OS keyring.

Provides a secure way to store and retrieve API keys and other sensitive
credentials using the system's keyring (Windows Credential Manager,
macOS Keychain, Linux Secret Service).
"""
from __future__ import annotations

import importlib.util
import logging
from typing import Any

# Importing keyring pulls in its backend discovery (~1 s on Windows), so only
# probe for it at import time and load the module on first credential access.
KEYRING_AVAILABLE = importlib.util.find_spec("keyring") is not None
keyring = None  # type: ignore[assignment]
_KEYRING_ERRORS: tuple[type[BaseException], ...] = (Exception,)
_keyring_loaded = False

logger = logging.getLogger(__name__)


def _load_keyring() -> bool:
    """Import keyring on first use; returns False when it is unusable."""
    global keyring, _KEYRING_ERRORS, _keyring_loaded, KEYRING_AVAILABLE
    if _keyring_loaded:
        return keyring is not None
    _keyring_loaded = True
    try:
        import keyring as _keyring_module
        from keyring.errors import KeyringError, KeyringLocked

        keyring = _keyring_module
        _KEYRING_ERRORS = (KeyringError, KeyringLocked)
        KEYRING_AVAILABLE = True
        return True
    except Exception:
        keyring = None
        KEYRING_AVAILABLE = False
        return False


class SecretStore:
    """Secure storage for credentials using OS keyring.

    Credentials are stored with a service name and username pattern:
    - Service: "aura-ide"
    - Username: "provider:<provider_name>"

    Example:
        store = SecretStore()
        store.set("openai", "sk-...")
        key = store.get("openai")
    """

    SERVICE_NAME = "aura-ide"

    def __init__(self) -> None:
        self._is_secure = KEYRING_AVAILABLE
        if not KEYRING_AVAILABLE:
            logger.warning("keyring not available - credentials will be stored insecurely")

    def _get_username(self, provider: str) -> str:
        """Generate the username for a provider's credential."""
        return f"provider:{provider}"

    def set(self, provider: str, key: str) -> bool:
        """Store a credential for a provider.

        Args:
            provider: Provider name (e.g., "openai", "anthropic")
            key: The API key or credential to store

        Returns:
            True if stored successfully, False otherwise
        """
        if not KEYRING_AVAILABLE or not _load_keyring():
            self._is_secure = False
            logger.warning("Cannot securely store credential - keyring not available")
            return False

        try:
            username = self._get_username(provider)
            keyring.set_password(self.SERVICE_NAME, username, key)
            return True
        except _KEYRING_ERRORS as e:
            logger.error(f"Failed to store credential for {provider}: {e}")
            return False
        except Exception as e:
            logger.error(f"Unexpected error storing credential for {provider}: {e}")
            return False

    def get(self, provider: str) -> str | None:
        """Retrieve a credential for a provider.

        Args:
            provider: Provider name (e.g., "openai", "anthropic")

        Returns:
            The credential if found, None otherwise
        """
        if not KEYRING_AVAILABLE or not _load_keyring():
            self._is_secure = False
            return None

        try:
            username = self._get_username(provider)
            password = keyring.get_password(self.SERVICE_NAME, username)
            return password
        except _KEYRING_ERRORS as e:
            logger.error(f"Failed to retrieve credential for {provider}: {e}")
            return None
        except Exception as e:
            logger.error(f"Unexpected error retrieving credential for {provider}: {e}")
            return None

    def delete(self, provider: str) -> bool:
        """Delete a credential for a provider.

        Args:
            provider: Provider name (e.g., "openai", "anthropic")

        Returns:
            True if deleted successfully, False otherwise
        """
        if not KEYRING_AVAILABLE or not _load_keyring():
            self._is_secure = False
            return False

        try:
            username = self._get_username(provider)
            keyring.delete_password(self.SERVICE_NAME, username)
            return True
        except _KEYRING_ERRORS as e:
            logger.error(f"Failed to delete credential for {provider}: {e}")
            return False
        except Exception as e:
            logger.error(f"Unexpected error deleting credential for {provider}: {e}")
            return False

    @property
    def is_secure(self) -> bool:
        """Whether the store is using secure keyring storage."""
        return self._is_secure

    def list_providers(self) -> list[str]:
        """List all providers that have stored credentials.

        Returns:
            List of provider names
        """
        if not KEYRING_AVAILABLE or not _load_keyring():
            self._is_secure = False
            return []

        try:
            providers = []
            # Try to get all passwords for the service
            # Note: keyring doesn't have a standard way to list all credentials
            # This is a best-effort implementation
            for provider in ["openai", "anthropic", "ollama", "google", "groq", "openrouter"]:
                if self.get(provider):
                    providers.append(provider)
            return providers
        except Exception as e:
            logger.error(f"Failed to list providers: {e}")
            return []


def migrate_config_to_keyring(config_dict: dict[str, Any], store: SecretStore) -> dict[str, Any]:
    """Migrate API keys from config to keyring.

    Args:
        config_dict: The configuration dictionary (will be modified)
        store: The SecretStore to migrate to

    Returns:
        The modified config dict with keys removed
    """
    migrated = False

    # Check for ai.api_key in config
    ai_config = config_dict.get("ai", {})
    if isinstance(ai_config, dict):
        api_key = ai_config.get("api_key")
        if api_key and isinstance(api_key, str) and api_key.strip():
            # Determine provider from config
            provider = ai_config.get("provider", "openai")
            if store.set(provider, api_key):
                # Remove from config
                ai_config["api_key"] = ""
                migrated = True
                logger.info(f"Migrated API key for {provider} to keyring")

    # Check for provider-specific keys
    providers_config = config_dict.get("providers", {})
    if isinstance(providers_config, dict):
        for provider_name, provider_config in providers_config.items():
            if isinstance(provider_config, dict):
                api_key = provider_config.get("api_key")
                if api_key and isinstance(api_key, str) and api_key.strip():
                    if store.set(provider_name, api_key):
                        provider_config["api_key"] = ""
                        migrated = True
                        logger.info(f"Migrated API key for {provider_name} to keyring")

    if migrated:
        config_dict["ai"] = ai_config
        config_dict["providers"] = providers_config

    return config_dict
