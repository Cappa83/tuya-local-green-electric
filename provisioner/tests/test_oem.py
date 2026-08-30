from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

import pytest
from helpers import profile

from green_electric_provisioner.errors import OemUnavailable
from green_electric_provisioner.oem import OemProtocolClient, OemProvisioningBackend


class ScriptedTransport:
    def __init__(self, *, omit_local_key: bool = False) -> None:
        self.omit_local_key = omit_local_key
        self.calls: list[dict[str, str]] = []

    async def post_form(
        self, url: str, fields: Mapping[str, str], headers: Mapping[str, str]
    ) -> bytes:
        del url, headers
        request = dict(fields)
        self.calls.append(request)
        action = request["a"]
        if action == "test.otp.send":
            result: Any = None
        elif action == "test.otp.login":
            result = {"sid": "synthetic-session"}
        elif action == "test.home.list":
            result = {"spaces": [{"devices": [{"devId": "synthetic-device"}]}]}
        elif action == "test.device.get":
            result = {
                "devId": "synthetic-device",
                "name": "Synthetic climate",
                "productId": "synthetic-product",
            }
            if not self.omit_local_key:
                result["localKey"] = "synthetic-local-key"
        else:  # pragma: no cover - an unexpected action is itself a test failure
            raise AssertionError(f"Unexpected action: {action}")
        return json.dumps({"success": True, "result": result}).encode()


def recording_factory(created: list[OemProtocolClient]):
    def factory(oem_profile: Any, transport: Any) -> OemProtocolClient:
        client = OemProtocolClient(
            oem_profile,
            transport,
            clock=lambda: 1_700_000_000,
            request_id_factory=lambda: "synthetic-request-id",
        )
        created.append(client)
        return client

    return factory


@pytest.mark.asyncio
async def test_complete_uses_session_only_after_login_and_then_clears_it() -> None:
    transport = ScriptedTransport()
    created: list[OemProtocolClient] = []
    backend = OemProvisioningBackend(
        profile(), transport, client_factory=recording_factory(created)
    )

    devices = await backend.complete("person@example.invalid", "49", "123456")

    assert [call["a"] for call in transport.calls] == [
        "test.otp.login",
        "test.home.list",
        "test.device.get",
    ]
    assert "sid" not in transport.calls[0]
    assert transport.calls[1]["sid"] == "synthetic-session"
    assert transport.calls[2]["sid"] == "synthetic-session"
    assert devices[0].as_response() == {
        "id": "synthetic-device",
        "name": "Synthetic climate",
        "product_id": "synthetic-product",
        "local_key": "synthetic-local-key",
    }
    assert not created[0].has_session


@pytest.mark.asyncio
async def test_session_is_cleared_when_device_response_is_invalid() -> None:
    transport = ScriptedTransport(omit_local_key=True)
    created: list[OemProtocolClient] = []
    backend = OemProvisioningBackend(
        profile(), transport, client_factory=recording_factory(created)
    )

    with pytest.raises(OemUnavailable):
        await backend.complete("person@example.invalid", "49", "123456")

    assert not created[0].has_session


@pytest.mark.asyncio
async def test_start_sends_only_allow_listed_otp_action_without_session() -> None:
    transport = ScriptedTransport()
    created: list[OemProtocolClient] = []
    backend = OemProvisioningBackend(
        profile(), transport, client_factory=recording_factory(created)
    )

    await backend.request_otp("person@example.invalid", "49")

    assert len(transport.calls) == 1
    assert transport.calls[0]["a"] == "test.otp.send"
    assert "sid" not in transport.calls[0]
    assert not created[0].has_session


def test_device_repr_omits_local_key() -> None:
    from green_electric_provisioner.models import ProvisionedDevice

    device = ProvisionedDevice("id", "name", "product", "sensitive-local-key")

    assert "sensitive-local-key" not in repr(device)
