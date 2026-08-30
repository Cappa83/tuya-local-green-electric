from __future__ import annotations

from collections.abc import Sequence

import pytest

from green_electric_provisioner.errors import InvalidChallenge, RateLimitExceeded
from green_electric_provisioner.models import ProvisionedDevice
from green_electric_provisioner.security import InMemoryChallengeStore, SubjectHasher
from green_electric_provisioner.service import ProvisioningService


class RecordingLimiter:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def check(self, bucket: str, subject: str) -> None:
        self.calls.append((bucket, subject))


class FakeBackend:
    def __init__(self) -> None:
        self.requested: list[tuple[str, str]] = []
        self.completed: list[tuple[str, str, str]] = []

    async def request_otp(self, email: str, country_code: str) -> None:
        self.requested.append((email, country_code))

    async def complete(
        self, email: str, country_code: str, otp: str
    ) -> Sequence[ProvisionedDevice]:
        self.completed.append((email, country_code, otp))
        return [
            ProvisionedDevice(
                device_id="synthetic-device",
                name="Synthetic climate",
                product_id="hw50w7qvxluhslkk",
                local_key="synthetic-local-key",
            )
        ]


class ForeignDeviceBackend(FakeBackend):
    async def complete(
        self, email: str, country_code: str, otp: str
    ) -> Sequence[ProvisionedDevice]:
        devices = list(await super().complete(email, country_code, otp))
        devices.append(
            ProvisionedDevice(
                device_id="foreign-device",
                name="Unsupported device",
                product_id="foreign-product",
                local_key="foreign-local-key",
            )
        )
        return devices


def make_service(
    token: str = "C" * 43,
) -> tuple[ProvisioningService, FakeBackend, RecordingLimiter]:
    backend = FakeBackend()
    limiter = RecordingLimiter()
    challenges = InMemoryChallengeStore(ttl_seconds=60, token_factory=lambda _: token)
    service = ProvisioningService(
        backend,
        challenges,
        limiter,
        subject_hasher=SubjectHasher(b"s" * 32),
    )
    return service, backend, limiter


@pytest.mark.asyncio
async def test_start_and_complete_normalize_identity_and_return_devices() -> None:
    service, backend, limiter = make_service()

    started = await service.start(
        "  Person@Example.Invalid ", "+49", client_subject="192.0.2.10"
    )
    devices = await service.complete(
        started.token, " 123456 ", client_subject="192.0.2.10"
    )

    assert backend.requested == [("person@example.invalid", "49")]
    assert backend.completed == [("person@example.invalid", "49", "123456")]
    assert devices[0].device_id == "synthetic-device"
    assert [bucket for bucket, _ in limiter.calls] == [
        "start_client",
        "start_identity",
        "complete_client",
        "complete_challenge",
    ]


@pytest.mark.asyncio
async def test_complete_discards_devices_outside_green_electric_scope() -> None:
    backend = ForeignDeviceBackend()
    service = ProvisioningService(
        backend,
        InMemoryChallengeStore(ttl_seconds=60, token_factory=lambda _: "F" * 43),
        RecordingLimiter(),
        subject_hasher=SubjectHasher(b"f" * 32),
    )
    started = await service.start(
        "person@example.invalid", "49", client_subject="192.0.2.10"
    )
    devices = await service.complete(
        started.token, "123456", client_subject="192.0.2.10"
    )

    assert [device.device_id for device in devices] == ["synthetic-device"]


@pytest.mark.asyncio
async def test_challenge_cannot_be_replayed() -> None:
    service, _, _ = make_service()
    started = await service.start(
        "person@example.invalid", "49", client_subject="192.0.2.10"
    )
    await service.complete(started.token, "123456", client_subject="192.0.2.10")

    with pytest.raises(InvalidChallenge):
        await service.complete(started.token, "123456", client_subject="192.0.2.10")


@pytest.mark.asyncio
async def test_rate_limit_prevents_oem_request() -> None:
    class RejectingLimiter:
        def check(self, bucket: str, subject: str) -> None:
            raise RateLimitExceeded(30)

    backend = FakeBackend()
    service = ProvisioningService(
        backend,
        InMemoryChallengeStore(ttl_seconds=60),
        RejectingLimiter(),
    )

    with pytest.raises(RateLimitExceeded):
        await service.start("person@example.invalid", "49", client_subject="192.0.2.10")
    assert backend.requested == []
