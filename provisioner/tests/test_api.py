from __future__ import annotations

from collections.abc import Sequence

import httpx
import pytest

from green_electric_provisioner.api import create_app
from green_electric_provisioner.errors import OemRejected
from green_electric_provisioner.models import ProvisionedDevice
from green_electric_provisioner.security import InMemoryChallengeStore, SubjectHasher
from green_electric_provisioner.service import ProvisioningService


class AllowAllLimiter:
    def check(self, bucket: str, subject: str) -> None:
        del bucket, subject


class FakeBackend:
    async def request_otp(self, email: str, country_code: str) -> None:
        del email, country_code

    async def complete(
        self, email: str, country_code: str, otp: str
    ) -> Sequence[ProvisionedDevice]:
        del email, country_code, otp
        return [
            ProvisionedDevice(
                "synthetic-device",
                "Synthetic climate",
                "hw50w7qvxluhslkk",
                "synthetic-local-key",
            )
        ]


class RejectingBackend(FakeBackend):
    async def complete(
        self, email: str, country_code: str, otp: str
    ) -> Sequence[ProvisionedDevice]:
        del country_code, otp
        raise OemRejected(f"REMOTE_ECHO_{email}")


def service() -> ProvisioningService:
    return ProvisioningService(
        FakeBackend(),
        InMemoryChallengeStore(ttl_seconds=120, token_factory=lambda _: "D" * 43),
        AllowAllLimiter(),
        subject_hasher=SubjectHasher(b"a" * 32),
    )


def rejecting_service() -> ProvisioningService:
    return ProvisioningService(
        RejectingBackend(),
        InMemoryChallengeStore(ttl_seconds=120, token_factory=lambda _: "E" * 43),
        AllowAllLimiter(),
        subject_hasher=SubjectHasher(b"b" * 32),
    )


@pytest.mark.asyncio
async def test_only_start_and_complete_are_exposed_and_all_responses_are_no_store() -> (
    None
):
    app = create_app(service())
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        start = await client.post(
            "/v1/provisioning/start",
            json={"email": "person@example.invalid", "country_code": "49"},
        )
        complete = await client.post(
            "/v1/provisioning/complete",
            json={"challenge": start.json()["challenge"], "otp": "123456"},
        )
        docs = await client.get("/docs")
        root = await client.get("/")

    assert start.status_code == 200
    assert complete.status_code == 200
    assert complete.json() == {
        "devices": [
            {
                "id": "synthetic-device",
                "name": "Synthetic climate",
                "product_id": "hw50w7qvxluhslkk",
                "local_key": "synthetic-local-key",
            }
        ]
    }
    assert docs.status_code == 404
    assert root.status_code == 404
    for response in (start, complete, docs, root):
        assert response.headers["cache-control"] == "no-store, max-age=0"
        assert response.headers["pragma"] == "no-cache"
        assert response.headers["referrer-policy"] == "no-referrer"
        assert response.headers["x-request-id"]


@pytest.mark.asyncio
async def test_validation_error_is_generic_no_store_and_extra_fields_are_rejected() -> (
    None
):
    app = create_app(service())
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/v1/provisioning/start",
            json={
                "email": "person@example.invalid",
                "country_code": "49",
                "unexpected": "not-accepted",
            },
        )

    assert response.status_code == 422
    assert response.json()["error"] == "invalid_request"
    assert response.headers["cache-control"] == "no-store, max-age=0"
    assert "person@example.invalid" not in response.text


@pytest.mark.asyncio
async def test_oversized_body_is_rejected_before_parsing() -> None:
    app = create_app(service())
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/v1/provisioning/start",
            content=b"x" * 9000,
            headers={"content-type": "application/json"},
        )

    assert response.status_code == 413
    assert response.json()["error"] == "request_too_large"
    assert response.headers["cache-control"] == "no-store, max-age=0"


@pytest.mark.asyncio
async def test_oversized_chunked_body_is_also_rejected() -> None:
    async def chunks():
        yield b"x" * 5000
        yield b"y" * 5000

    app = create_app(service())
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        response = await client.post(
            "/v1/provisioning/start",
            content=chunks(),
            headers={"content-type": "application/json"},
        )

    assert response.status_code == 413
    assert response.json()["error"] == "request_too_large"
    assert response.headers["cache-control"] == "no-store, max-age=0"


@pytest.mark.asyncio
async def test_oem_rejection_does_not_reflect_remote_message_or_identity() -> None:
    app = create_app(rejecting_service())
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
        start = await client.post(
            "/v1/provisioning/start",
            json={"email": "person@example.invalid", "country_code": "49"},
        )
        response = await client.post(
            "/v1/provisioning/complete",
            json={"challenge": start.json()["challenge"], "otp": "123456"},
        )

    assert response.status_code == 400
    assert response.json()["error"] == "otp_or_account_rejected"
    assert "person@example.invalid" not in response.text
    assert "REMOTE_ECHO" not in response.text
    assert response.headers["cache-control"] == "no-store, max-age=0"
