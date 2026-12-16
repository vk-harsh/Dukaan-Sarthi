"""
Privacy Router Skill - Guarantee small-business financial data stays private.
Blocks all outbound cloud API calls when local_mode_enabled=True (default).
"""

import logging
from typing import Literal, Dict, Any
from dataclasses import dataclass
from enum import Enum

logger = logging.getLogger(__name__)


class ProviderType(Enum):
    LOCAL_OLLAMA = "local_ollama"
    LOCAL_WHISPER = "local_whisper"
    CLOUD_API = "cloud_api"


class RequestType(Enum):
    LLM = "llm"
    VISION = "vision"
    STT = "stt"


@dataclass
class PrivacyDecision:
    provider: ProviderType
    network_allowed: bool
    reason: str


class PrivacyRouterSkill:
    """
    Skill for routing AI requests to local or cloud providers based on privacy mode.
    When local_mode_enabled=True (default), ALL outbound cloud calls are blocked.
    """

    def __init__(self, local_mode_enabled: bool = True):
        self.local_mode_enabled = local_mode_enabled
        self._cloud_providers = {
            RequestType.LLM: ["gemini", "openai", "anthropic", "azure"],
            RequestType.VISION: ["gemini_vision", "gpt4v", "claude_vision"],
            RequestType.STT: ["google_stt", "azure_stt", "aws_transcribe"],
        }

    def set_local_mode(self, enabled: bool):
        """Enable or disable local-only mode."""
        self.local_mode_enabled = enabled
        logger.info(f"Privacy mode: {'LOCAL ONLY' if enabled else 'CLOUD ALLOWED'}")

    def is_local_mode(self) -> bool:
        """Check if local mode is enabled."""
        return self.local_mode_enabled

    def route_request(
        self,
        request_type: RequestType,
        preferred_provider: str = "auto"
    ) -> PrivacyDecision:
        """
        Route a request to the appropriate provider.
        Returns PrivacyDecision with provider, network_allowed, and reason.
        """
        if self.local_mode_enabled:
            # Local mode: always route to local providers
            local_provider = self._get_local_provider(request_type)
            return PrivacyDecision(
                provider=local_provider,
                network_allowed=False,
                reason=f"Local mode enabled - routing to {local_provider.value}"
            )

        # Cloud mode: check if preferred provider is cloud
        if preferred_provider != "auto" and preferred_provider in self._cloud_providers.get(request_type, []):
            return PrivacyDecision(
                provider=ProviderType.CLOUD_API,
                network_allowed=True,
                reason=f"Cloud mode - using {preferred_provider}"
            )

        # Default to local even in cloud mode for privacy
        local_provider = self._get_local_provider(request_type)
        return PrivacyDecision(
            provider=local_provider,
            network_allowed=False,
            reason=f"Defaulting to local provider: {local_provider.value}"
        )

    def _get_local_provider(self, request_type: RequestType) -> ProviderType:
        """Get the appropriate local provider for a request type."""
        mapping = {
            RequestType.LLM: ProviderType.LOCAL_OLLAMA,
            RequestType.VISION: ProviderType.LOCAL_OLLAMA,  # qwen3-vl via ollama
            RequestType.STT: ProviderType.LOCAL_WHISPER,
        }
        return mapping.get(request_type, ProviderType.LOCAL_OLLAMA)

    def validate_provider_access(self, provider: str, request_type: RequestType) -> bool:
        """
        Validate if a provider can be accessed given current privacy settings.
        Returns True if allowed, False if blocked.
        """
        if self.local_mode_enabled:
            # In local mode, only local providers allowed
            local_provider = self._get_local_provider(request_type)
            return provider in [local_provider.value, "local"]

        return True  # Cloud mode allows all

    def get_status(self) -> Dict[str, Any]:
        """Get current privacy router status."""
        return {
            "local_mode_enabled": self.local_mode_enabled,
            "network_access": "blocked" if self.local_mode_enabled else "allowed",
            "default_providers": {
                "llm": self._get_local_provider(RequestType.LLM).value,
                "vision": self._get_local_provider(RequestType.VISION).value,
                "stt": self._get_local_provider(RequestType.STT).value,
            }
        }


# Global singleton instance
_privacy_router: PrivacyRouterSkill = None


def get_privacy_router(local_mode_enabled: bool = True) -> PrivacyRouterSkill:
    """Get or create the global privacy router instance."""
    global _privacy_router
    if _privacy_router is None:
        _privacy_router = PrivacyRouterSkill(local_mode_enabled)
    return _privacy_router


def create_privacy_router(local_mode_enabled: bool = True) -> PrivacyRouterSkill:
    """Factory function to create PrivacyRouterSkill instance."""
    return PrivacyRouterSkill(local_mode_enabled)