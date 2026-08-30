"""Credential-safe data models used across service boundaries."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True, slots=True)
class ProvisionedDevice:
    """The four values required by the Green Electric integration."""

    device_id: str
    name: str
    product_id: str
    local_key: str = field(repr=False)

    def as_response(self) -> dict[str, str]:
        """Serialize only for the authenticated one-shot API response."""

        return {
            "id": self.device_id,
            "name": self.name,
            "product_id": self.product_id,
            "local_key": self.local_key,
        }


@dataclass(frozen=True, slots=True)
class StartedChallenge:
    """Non-sensitive challenge metadata returned after OTP dispatch."""

    token: str = field(repr=False)
    expires_in: int


@dataclass(frozen=True, slots=True)
class Identity:
    """Account identity retained only until the challenge is consumed."""

    email: str = field(repr=False)
    country_code: str = field(repr=False)
