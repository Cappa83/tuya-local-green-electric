"""Public and internal exception types."""

from __future__ import annotations


class ProvisionerError(Exception):
    """Base class for expected provisioner failures."""


class ConfigurationError(ProvisionerError):
    """Runtime configuration is missing or unsafe."""


class InvalidRequest(ProvisionerError):
    """A request field failed framework-neutral validation."""


class InvalidChallenge(ProvisionerError):
    """A challenge is malformed, expired, unknown, or already consumed."""


class RateLimitExceeded(ProvisionerError):
    """A configured rate limit rejected the operation."""

    def __init__(self, retry_after: int) -> None:
        self.retry_after = max(1, retry_after)
        super().__init__("Rate limit exceeded")


class OemError(ProvisionerError):
    """Base class for sanitized OEM failures."""


class OemUnavailable(OemError):
    """The OEM endpoint could not be reached or returned invalid data."""


class OemRejected(OemError):
    """The OEM endpoint rejected a request."""

    def __init__(self, code: str = "UNKNOWN") -> None:
        self.code = code or "UNKNOWN"
        super().__init__("OEM request rejected")
