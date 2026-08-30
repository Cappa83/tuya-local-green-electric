"""Tests for the Green Electric onboarding provisioner client."""

from __future__ import annotations

from typing import Any

import pytest
from aiohttp import ClientConnectionError

from custom_components.green_electric.green_electric_provisioner import (
    ExpiredChallenge,
    GreenElectricProvisioner,
    InvalidOtp,
    InvalidProvisionerResponse,
    ProvisionerNotConfigured,
    RateLimited,
    ServiceUnavailable,
)


class _Response:
    def __init__(self, status: int, payload: Any) -> None:
        self.status = status
        self.payload = payload

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, traceback):
        return False

    async def json(self, *, content_type=None):
        return self.payload


class _Session:
    def __init__(self, *responses: _Response) -> None:
        self.responses = list(responses)
        self.calls = []

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return self.responses.pop(0)


def _client(hass, mocker, *responses):
    session = _Session(*responses)
    mocker.patch(
        "custom_components.green_electric.green_electric_provisioner.async_get_clientsession",
        return_value=session,
    )
    return GreenElectricProvisioner(hass, "https://provisioner.example"), session


def test_provisioner_requires_an_approved_endpoint(hass):
    """An empty, malformed, or insecure remote endpoint stays disabled."""
    with pytest.raises(ProvisionerNotConfigured):
        GreenElectricProvisioner(hass, "")
    with pytest.raises(ProvisionerNotConfigured):
        GreenElectricProvisioner(hass, "http://provisioner.example")
    with pytest.raises(ProvisionerNotConfigured):
        GreenElectricProvisioner(hass, "https://user:secret@provisioner.example")


def test_provisioner_allows_plain_http_only_for_local_endpoints(hass, mocker):
    """Private and loopback development provisioners may use plain HTTP."""
    mocker.patch(
        "custom_components.green_electric.green_electric_provisioner.async_get_clientsession"
    )
    GreenElectricProvisioner(hass, "http://127.0.0.1:8080")
    GreenElectricProvisioner(hass, "http://192.168.10.5:8080")
    GreenElectricProvisioner(hass, "http://provisioner.local:8080")


@pytest.mark.asyncio
async def test_start_uses_expected_contract_and_no_store_headers(hass, mocker):
    """Starting onboarding sends only account fields to the fixed endpoint."""
    client, session = _client(
        hass, mocker, _Response(200, {"challenge": "challenge-1"})
    )

    assert await client.async_start("person@example.com", "49") == "challenge-1"

    url, kwargs = session.calls[0]
    assert url == "https://provisioner.example/v1/provisioning/start"
    assert kwargs["json"] == {
        "email": "person@example.com",
        "country_code": "49",
    }
    assert kwargs["headers"] == {
        "Cache-Control": "no-store",
        "Pragma": "no-cache",
    }
    assert kwargs["timeout"].total == 20
    assert not ({"signing_key", "app_key", "channel_key"} & kwargs["json"].keys())


@pytest.mark.asyncio
async def test_complete_normalizes_devices_and_discards_session_data(hass, mocker):
    """Completing onboarding exposes only the local device credentials."""
    client, session = _client(
        hass,
        mocker,
        _Response(
            200,
            {
                "session": "must-not-leave-client",
                "devices": [
                    {
                        "device_id": "device-1",
                        "localKey": "local-key-1",
                        "name": "Bedroom",
                        "productName": "Green Electric AC",
                        "productId": "hw50w7qvxluhslkk",
                        "online": True,
                    }
                ],
            },
        ),
    )

    devices = await client.async_complete("challenge-1", "123456")

    assert devices == {
        "device-1": {
            "category": "kt",
            "id": "device-1",
            "ip": "",
            "local_key": "local-key-1",
            "name": "Bedroom",
            "node_id": "",
            "online": True,
            "product_id": "hw50w7qvxluhslkk",
            "product_name": "Green Electric AC",
            "uuid": "",
            "support_local": True,
            "direct_local": True,
            "is_hub": False,
            "exists": False,
            "version": None,
        }
    }
    assert "session" not in repr(devices)
    url, kwargs = session.calls[0]
    assert url == "https://provisioner.example/v1/provisioning/complete"
    assert kwargs["json"] == {
        "challenge": "challenge-1",
        "otp": "123456",
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "payload", "error"),
    [
        (422, {"code": "invalid_otp"}, InvalidOtp),
        (410, {"code": "expired_challenge"}, ExpiredChallenge),
        (429, {"code": "rate_limited"}, RateLimited),
        (503, {"code": "service_unavailable"}, ServiceUnavailable),
    ],
)
async def test_complete_maps_provisioner_errors(hass, mocker, status, payload, error):
    """Provisioner failures map to stable, non-sensitive flow exceptions."""
    client, _ = _client(hass, mocker, _Response(status, payload))

    with pytest.raises(error):
        await client.async_complete("challenge-1", "123456")


@pytest.mark.asyncio
async def test_start_maps_network_failure_to_service_unavailable(hass, mocker):
    """Transport errors do not leak implementation details to the flow."""
    session = mocker.MagicMock()
    session.post.side_effect = ClientConnectionError
    mocker.patch(
        "custom_components.green_electric.green_electric_provisioner.async_get_clientsession",
        return_value=session,
    )
    client = GreenElectricProvisioner(hass, "https://provisioner.example")

    with pytest.raises(ServiceUnavailable):
        await client.async_start("person@example.com", "49")


@pytest.mark.asyncio
async def test_success_response_requires_challenge_and_devices(hass, mocker):
    """Malformed successful responses are rejected deterministically."""
    client, _ = _client(hass, mocker, _Response(200, {}))
    with pytest.raises(InvalidProvisionerResponse):
        await client.async_start("person@example.com", "49")

    client, _ = _client(hass, mocker, _Response(200, {}))
    with pytest.raises(InvalidProvisionerResponse):
        await client.async_complete("challenge-1", "123456")
