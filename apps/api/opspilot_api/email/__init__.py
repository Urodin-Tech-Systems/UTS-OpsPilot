"""Email delivery provider integration package (MVP 3.3)."""

from .provider import (
    DeliveryResult,
    EmailAdapter,
    EmailConfigError,
    EmailMessageCategory,
    EmailProviderType,
    OutboundEmail,
    VerificationResult,
)

__all__ = [
    "DeliveryResult",
    "EmailAdapter",
    "EmailConfigError",
    "EmailMessageCategory",
    "EmailProviderType",
    "OutboundEmail",
    "VerificationResult",
]
