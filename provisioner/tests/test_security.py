from __future__ import annotations

import logging

import pytest

from green_electric_provisioner.errors import InvalidChallenge, RateLimitExceeded
from green_electric_provisioner.models import Identity
from green_electric_provisioner.security import (
    InMemoryChallengeStore,
    InMemoryRateLimiter,
    RatePolicy,
    RedactingFilter,
    SubjectHasher,
)


def test_challenge_is_single_use_and_stored_only_as_digest() -> None:
    token = "A" * 43
    store = InMemoryChallengeStore(
        ttl_seconds=60, clock=lambda: 10.0, token_factory=lambda _: token
    )
    identity = Identity("person@example.invalid", "49")

    issued = store.issue(identity)

    assert issued.token == token
    assert token not in repr(store._records)
    assert store.consume(token) == identity
    with pytest.raises(InvalidChallenge):
        store.consume(token)


def test_expired_challenge_is_rejected() -> None:
    now = [10.0]
    token = "B" * 43
    store = InMemoryChallengeStore(
        ttl_seconds=30, clock=lambda: now[0], token_factory=lambda _: token
    )
    store.issue(Identity("person@example.invalid", "49"))
    now[0] = 40.0

    with pytest.raises(InvalidChallenge):
        store.consume(token)


def test_rate_limiter_returns_retry_after_and_resets() -> None:
    now = [100.0]
    limiter = InMemoryRateLimiter(
        {"operation": RatePolicy(limit=2, window_seconds=10)},
        clock=lambda: now[0],
    )
    limiter.check("operation", "subject")
    limiter.check("operation", "subject")

    with pytest.raises(RateLimitExceeded) as raised:
        limiter.check("operation", "subject")
    assert raised.value.retry_after == 10

    now[0] = 110.0
    limiter.check("operation", "subject")


def test_subject_hash_is_keyed_and_namespaced() -> None:
    hasher = SubjectHasher(b"x" * 32)
    first = hasher.digest("email", "person@example.invalid")

    assert "person" not in first
    assert first != hasher.digest("client", "person@example.invalid")


def test_redacting_filter_removes_email_and_named_secrets() -> None:
    record = logging.LogRecord(
        "test",
        logging.INFO,
        __file__,
        1,
        "email=%s otp=123456 local_key=abcdefghijklmnop sid=session-value",
        ("person@example.invalid",),
        None,
    )

    assert RedactingFilter().filter(record)
    rendered = record.getMessage()
    assert "person@example.invalid" not in rendered
    assert "123456" not in rendered
    assert "abcdefghijklmnop" not in rendered
    assert "session-value" not in rendered
