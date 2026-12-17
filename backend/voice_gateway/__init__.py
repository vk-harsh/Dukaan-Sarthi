"""Isolated LAN Phone-as-Microphone HTTPS gateway package (Phase 15)."""

from voice_gateway.gateway import PhoneMicGateway, validate_gateway_bind_ip, is_rfc1918_ip

__all__ = ["PhoneMicGateway", "validate_gateway_bind_ip", "is_rfc1918_ip"]
