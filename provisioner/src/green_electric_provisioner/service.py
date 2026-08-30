"""Framework-neutral provisioning workflow."""

from __future__ import annotations

import logging
import re
from collections.abc import Sequence
from typing import Protocol

from .errors import InvalidRequest
from .models import Identity, ProvisionedDevice, StartedChallenge
from .security import (
    InMemoryChallengeStore,
    RateLimiter,
    SubjectHasher,
    install_redacting_filter,
)

_EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")
_COUNTRY_RE = re.compile(r"^[0-9]{1,4}$")
_OTP_RE = re.compile(r"^[0-9]{4,10}$")
_CHALLENGE_RE = re.compile(r"^[A-Za-z0-9_-]{43}$")
_SUPPORTED_PRODUCT_ID = "hw50w7qvxluhslkk"


class ProvisioningBackend(Protocol):
    """Only the two OEM capabilities exposed to the core workflow."""

    async def request_otp(self, email: str, country_code: str) -> None: ...

    async def complete(
        self, email: str, country_code: str, otp: str
    ) -> Sequence[ProvisionedDevice]: ...


class ProvisioningService:
    """Coordinate one-shot OTP provisioning without retaining cloud sessions."""

    def __init__(
        self,
        backend: ProvisioningBackend,
        challenges: InMemoryChallengeStore,
        rate_limiter: RateLimiter,
        *,
        subject_hasher: SubjectHasher | None = None,
        logger: logging.Logger | None = None,
    ) -> None:
        self._backend = backend
        self._challenges = challenges
        self._rate_limiter = rate_limiter
        self._subjects = subject_hasher or SubjectHasher()
        self._logger = logger or logging.getLogger("green_electric_provisioner")
        install_redacting_filter(self._logger)

    async def start(
        self, email: str, country_code: str, *, client_subject: str
    ) -> StartedChallenge:
        identity = _normalize_identity(email, country_code)
        client_key = self._subjects.digest("client", _normalize_client(client_subject))
        identity_key = self._subjects.digest(
            "identity", f"{identity.country_code}:{identity.email}"
        )
        self._rate_limiter.check("start_client", client_key)
        self._rate_limiter.check("start_identity", identity_key)

        await self._backend.request_otp(identity.email, identity.country_code)
        challenge = self._challenges.issue(identity)
        self._logger.info("event=otp_requested subject=%s", identity_key[:12])
        return challenge

    async def complete(
        self, challenge_token: str, otp: str, *, client_subject: str
    ) -> list[ProvisionedDevice]:
        normalized_challenge = _normalize_challenge(challenge_token)
        normalized_otp = _normalize_otp(otp)
        client_key = self._subjects.digest("client", _normalize_client(client_subject))
        challenge_key = self._subjects.digest("challenge", normalized_challenge)
        self._rate_limiter.check("complete_client", client_key)
        self._rate_limiter.check("complete_challenge", challenge_key)

        identity = self._challenges.consume(normalized_challenge)
        devices = [
            device
            for device in (
                await self._backend.complete(
                    identity.email, identity.country_code, normalized_otp
                )
            )
            if device.product_id == _SUPPORTED_PRODUCT_ID
        ]
        self._logger.info(
            "event=provisioning_completed subject=%s devices=%d",
            self._subjects.digest(
                "identity", f"{identity.country_code}:{identity.email}"
            )[:12],
            len(devices),
        )
        return devices


def _normalize_identity(email: str, country_code: str) -> Identity:
    if not isinstance(email, str) or len(email) > 254:
        raise InvalidRequest("Invalid email")
    normalized_email = email.strip().casefold()
    if not _EMAIL_RE.fullmatch(normalized_email):
        raise InvalidRequest("Invalid email")
    if not isinstance(country_code, str):
        raise InvalidRequest("Invalid country code")
    normalized_country = country_code.strip().lstrip("+")
    if not _COUNTRY_RE.fullmatch(normalized_country):
        raise InvalidRequest("Invalid country code")
    return Identity(email=normalized_email, country_code=normalized_country)


def _normalize_otp(otp: str) -> str:
    if not isinstance(otp, str):
        raise InvalidRequest("Invalid OTP")
    normalized = otp.strip()
    if not _OTP_RE.fullmatch(normalized):
        raise InvalidRequest("Invalid OTP")
    return normalized


def _normalize_challenge(challenge: str) -> str:
    if not isinstance(challenge, str) or not _CHALLENGE_RE.fullmatch(challenge):
        raise InvalidRequest("Invalid challenge")
    return challenge


def _normalize_client(value: str) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > 256:
        raise InvalidRequest("Invalid client identity")
    return value.strip()
