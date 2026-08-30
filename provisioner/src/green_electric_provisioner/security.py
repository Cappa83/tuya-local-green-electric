"""Ephemeral challenges, rate limits, and defensive log redaction."""

from __future__ import annotations

import hashlib
import hmac
import logging
import math
import re
import secrets
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Protocol

from .errors import InvalidChallenge, RateLimitExceeded
from .models import Identity, StartedChallenge

_CHALLENGE_RE = re.compile(r"^[A-Za-z0-9_-]{43}$")
_EMAIL_RE = re.compile(r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b")
_NAMED_SECRET_RE = re.compile(
    r"(?i)\b(otp|code|local_?key|sid|sign(?:ing)?_?key|app_?key|ch_?key|authorization)"
    r"(\s*[:=]\s*)([^\s,;]+)"
)


@dataclass(frozen=True, slots=True)
class RatePolicy:
    limit: int
    window_seconds: int

    def __post_init__(self) -> None:
        if self.limit < 1 or self.window_seconds < 1:
            raise ValueError("Rate policy values must be positive")


class RateLimiter(Protocol):
    """Replaceable boundary for local, Redis, or edge-backed limits."""

    def check(self, bucket: str, subject: str) -> None:
        """Consume one allowance or raise RateLimitExceeded."""


class InMemoryRateLimiter:
    """Thread-safe fixed-window limiter for a single service process."""

    def __init__(
        self,
        policies: Mapping[str, RatePolicy],
        *,
        clock: Callable[[], float] = time.monotonic,
        max_entries: int = 50_000,
    ) -> None:
        self._policies = dict(policies)
        self._clock = clock
        self._max_entries = max_entries
        self._entries: dict[tuple[str, str], tuple[float, int]] = {}
        self._lock = threading.Lock()

    def check(self, bucket: str, subject: str) -> None:
        policy = self._policies.get(bucket)
        if policy is None:
            raise KeyError(f"Unknown rate-limit bucket: {bucket}")
        now = self._clock()
        key = (bucket, subject)
        with self._lock:
            if len(self._entries) >= self._max_entries:
                self._prune(now)
            started, count = self._entries.get(key, (now, 0))
            if now - started >= policy.window_seconds:
                started, count = now, 0
            if count >= policy.limit:
                retry_after = math.ceil(policy.window_seconds - (now - started))
                raise RateLimitExceeded(retry_after)
            self._entries[key] = (started, count + 1)

    def _prune(self, now: float) -> None:
        expired = [
            key
            for key, (started, _) in self._entries.items()
            if now - started >= self._policies[key[0]].window_seconds
        ]
        for key in expired:
            del self._entries[key]
        if len(self._entries) >= self._max_entries:
            raise RateLimitExceeded(60)


class InMemoryChallengeStore:
    """Single-use challenges stored by digest, never by bearer token."""

    def __init__(
        self,
        ttl_seconds: int = 300,
        *,
        clock: Callable[[], float] = time.monotonic,
        token_factory: Callable[[int], str] = secrets.token_urlsafe,
        max_entries: int = 10_000,
    ) -> None:
        if ttl_seconds < 30 or ttl_seconds > 1800:
            raise ValueError("Challenge TTL must be between 30 and 1800 seconds")
        self.ttl_seconds = ttl_seconds
        self._clock = clock
        self._token_factory = token_factory
        self._max_entries = max_entries
        self._records: dict[bytes, tuple[Identity, float]] = {}
        self._lock = threading.Lock()

    def issue(self, identity: Identity) -> StartedChallenge:
        now = self._clock()
        with self._lock:
            self._prune(now)
            if len(self._records) >= self._max_entries:
                raise RateLimitExceeded(60)
            for _ in range(3):
                token = self._token_factory(32)
                if not _CHALLENGE_RE.fullmatch(token):
                    raise RuntimeError(
                        "Challenge token factory returned an invalid token"
                    )
                digest = hashlib.sha256(token.encode("ascii")).digest()
                if digest not in self._records:
                    self._records[digest] = (identity, now + self.ttl_seconds)
                    break
            else:
                raise RuntimeError("Could not allocate a unique challenge")
        return StartedChallenge(token=token, expires_in=self.ttl_seconds)

    def consume(self, token: str) -> Identity:
        if not isinstance(token, str) or not _CHALLENGE_RE.fullmatch(token):
            raise InvalidChallenge("Invalid challenge")
        digest = hashlib.sha256(token.encode("ascii")).digest()
        now = self._clock()
        with self._lock:
            record = self._records.pop(digest, None)
        if record is None or record[1] <= now:
            raise InvalidChallenge("Invalid challenge")
        return record[0]

    def _prune(self, now: float) -> None:
        expired = [
            digest for digest, (_, deadline) in self._records.items() if deadline <= now
        ]
        for digest in expired:
            del self._records[digest]


class SubjectHasher:
    """Produce non-reversible, process-local limiter and audit subjects."""

    def __init__(self, key: bytes | None = None) -> None:
        self._key = key or secrets.token_bytes(32)
        if len(self._key) < 32:
            raise ValueError("Subject hash key must contain at least 32 bytes")

    def digest(self, namespace: str, value: str) -> str:
        payload = f"{namespace}\0{value}".encode()
        return hmac.new(self._key, payload, hashlib.sha256).hexdigest()


class RedactingFilter(logging.Filter):
    """Last-resort redaction for accidental sensitive log interpolation."""

    def filter(self, record: logging.LogRecord) -> bool:
        rendered = record.getMessage()
        rendered = _EMAIL_RE.sub("<redacted-email>", rendered)
        rendered = _NAMED_SECRET_RE.sub(r"\1\2<redacted>", rendered)
        record.msg = rendered
        record.args = ()
        return True


def install_redacting_filter(logger: logging.Logger) -> None:
    """Install one filter on the provisioner's own logger."""

    if not any(isinstance(item, RedactingFilter) for item in logger.filters):
        logger.addFilter(RedactingFilter())
