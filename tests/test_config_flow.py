"""Tests for the Green Electric configuration flow."""

from unittest.mock import AsyncMock

import pytest
import voluptuous as vol
from homeassistant.const import CONF_HOST, CONF_NAME
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ConfigEntryNotReady
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.green_electric import (
    async_setup_entry,
    async_update_entry,
    config_flow,
)
from custom_components.green_electric.const import (
    CONF_COUNTRY_CODE,
    CONF_DEVICE_ID,
    CONF_EMAIL,
    CONF_LOCAL_KEY,
    CONF_OTP,
    CONF_POLL_ONLY,
    CONF_PROTOCOL_VERSION,
    CONF_TYPE,
    DOMAIN,
    GREEN_ELECTRIC_PRODUCT_ID,
)
from custom_components.green_electric.green_electric_provisioner import (
    ExpiredChallenge,
    InvalidOtp,
    RateLimited,
    ServiceUnavailable,
)

TEST_KEY = ")<jO<@)'P1|kR$Kd"
PRODUCT_ID = "hw50w7qvxluhslkk"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Enable loading the custom integration."""
    yield


@pytest.fixture
def bypass_setup(mocker):
    """Prevent runtime setup after a config entry is created."""
    mocker.patch(
        "custom_components.green_electric.async_setup_entry", return_value=True
    )


@pytest.fixture(autouse=True)
def bypass_discovery(mocker):
    """Avoid opening the background LAN rediscovery loop in flow tests."""
    mocker.patch(
        "custom_components.green_electric.async_start_discovery", new=AsyncMock()
    )


def setup_device_mock(mock, mocker):
    """Configure a device mock that matches only the Green Electric profile."""
    mock_type = mocker.MagicMock()
    mock_type.legacy_type = "green_electric_hvac"
    mock_type.config_type = "green_electric_hvac"
    mock_type.match_quality.return_value = 101
    mock_type.product_display_entries.return_value = [(None, None)]
    mock.async_possible_types = AsyncMock(return_value=[mock_type])


def provisioned_devices():
    """Return one normalized Green Electric device without real credentials."""
    return {
        "green-device-1": {
            "category": "kt",
            "id": "green-device-1",
            "ip": "",
            CONF_LOCAL_KEY: "test-local-key",
            "name": "Bedroom AC",
            "node_id": "",
            "online": True,
            "product_id": PRODUCT_ID,
            "product_name": "Green Electric AC",
            "uuid": "",
            "support_local": True,
            "direct_local": True,
            "is_hub": False,
            "exists": False,
            "version": None,
        }
    }


async def start_account_flow(hass):
    """Start the user flow and select automatic Green Electric onboarding."""
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], user_input={"setup_mode": "green_electric"}
    )
    assert result["step_id"] == "green_electric_account"
    return flow["flow_id"]


@pytest.mark.asyncio
async def test_user_flow_offers_only_green_electric_and_manual(hass):
    """The integration must not expose standard Tuya or Smart Life onboarding."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": "user"}
    )
    schema = result["data_schema"]
    assert schema({"setup_mode": "green_electric"})["setup_mode"] == "green_electric"
    assert schema({"setup_mode": "manual"})["setup_mode"] == "manual"
    with pytest.raises(vol.Invalid):
        schema({"setup_mode": "cloud"})


@pytest.mark.asyncio
async def test_manual_mode_opens_advanced_local_form(hass):
    """Manual credentials remain available as an advanced recovery path."""
    flow = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    result = await hass.config_entries.flow.async_configure(
        flow["flow_id"], user_input={"setup_mode": "manual"}
    )
    assert result["step_id"] == "local"


@pytest.mark.asyncio
async def test_unconfigured_provisioner_fails_closed(hass):
    """No public endpoint means the account flow remains unavailable."""
    flow_id = await start_account_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        flow_id,
        user_input={CONF_EMAIL: "person@example.com", CONF_COUNTRY_CODE: "49"},
    )
    assert result["step_id"] == "green_electric_account"
    assert result["errors"] == {"base": "green_electric_not_configured"}


@pytest.mark.asyncio
async def test_account_step_requests_otp(hass, mocker):
    """The account step sends only email and numeric calling code."""
    provisioner = mocker.MagicMock()
    provisioner.async_start = AsyncMock(return_value="challenge-1")
    mocker.patch.object(
        config_flow, "GREEN_ELECTRIC_PROVISIONER_URL", "https://provisioner.example"
    )
    mocker.patch(
        "custom_components.green_electric.config_flow.GreenElectricProvisioner",
        return_value=provisioner,
    )
    flow_id = await start_account_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        flow_id,
        user_input={CONF_EMAIL: " person@example.com ", CONF_COUNTRY_CODE: "49"},
    )
    provisioner.async_start.assert_awaited_once_with("person@example.com", "49")
    assert result["step_id"] == "green_electric_otp"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("error", "flow_error"),
    [
        (RateLimited(), "green_electric_rate_limited"),
        (ServiceUnavailable(), "green_electric_service_unavailable"),
    ],
)
async def test_account_step_errors(hass, mocker, error, flow_error):
    """Provisioning start failures are presented without leaking details."""
    provisioner = mocker.MagicMock()
    provisioner.async_start = AsyncMock(side_effect=error)
    mocker.patch.object(
        config_flow, "GREEN_ELECTRIC_PROVISIONER_URL", "https://provisioner.example"
    )
    mocker.patch(
        "custom_components.green_electric.config_flow.GreenElectricProvisioner",
        return_value=provisioner,
    )
    flow_id = await start_account_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        flow_id,
        user_input={CONF_EMAIL: "person@example.com", CONF_COUNTRY_CODE: "49"},
    )
    assert result["errors"] == {"base": flow_error}


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("error", "step_id", "flow_error"),
    [
        (InvalidOtp(), "green_electric_otp", "green_electric_invalid_otp"),
        (
            ExpiredChallenge(),
            "green_electric_account",
            "green_electric_expired_challenge",
        ),
        (RateLimited(), "green_electric_otp", "green_electric_rate_limited"),
        (
            ServiceUnavailable(),
            "green_electric_otp",
            "green_electric_service_unavailable",
        ),
    ],
)
async def test_otp_step_errors(hass, mocker, error, step_id, flow_error):
    """OTP errors stay inside the short-lived setup flow."""
    provisioner = mocker.MagicMock()
    provisioner.async_start = AsyncMock(return_value="challenge-1")
    provisioner.async_complete = AsyncMock(side_effect=error)
    mocker.patch.object(
        config_flow, "GREEN_ELECTRIC_PROVISIONER_URL", "https://provisioner.example"
    )
    mocker.patch(
        "custom_components.green_electric.config_flow.GreenElectricProvisioner",
        return_value=provisioner,
    )
    flow_id = await start_account_flow(hass)
    await hass.config_entries.flow.async_configure(
        flow_id,
        user_input={CONF_EMAIL: "person@example.com", CONF_COUNTRY_CODE: "49"},
    )
    result = await hass.config_entries.flow.async_configure(
        flow_id, user_input={CONF_OTP: "123456"}
    )
    assert result["step_id"] == step_id
    assert result["errors"] == {"base": flow_error}


@pytest.mark.asyncio
async def test_automatic_flow_creates_only_local_entry(
    hass, bypass_setup, mocker, caplog
):
    """Email, OTP, challenge and cloud session never enter the config entry."""
    email = "private-person@example.com"
    otp = "654321"
    provisioner = mocker.MagicMock()
    provisioner.async_start = AsyncMock(return_value="challenge-secret")
    provisioner.async_complete = AsyncMock(return_value=provisioned_devices())
    mocker.patch.object(
        config_flow, "GREEN_ELECTRIC_PROVISIONER_URL", "https://provisioner.example"
    )
    mocker.patch(
        "custom_components.green_electric.config_flow.GreenElectricProvisioner",
        return_value=provisioner,
    )
    mocker.patch(
        "custom_components.green_electric.config_flow.scan_for_device",
        return_value={
            "ip": "192.0.2.41",
            "version": "3.3",
            "productKey": PRODUCT_ID,
        },
    )
    mock_device = mocker.MagicMock()
    mock_device._protocol_configured = 3.3
    setup_device_mock(mock_device, mocker)
    mocker.patch(
        "custom_components.green_electric.config_flow.async_test_connection",
        return_value=mock_device,
    )

    flow_id = await start_account_flow(hass)
    await hass.config_entries.flow.async_configure(
        flow_id, user_input={CONF_EMAIL: email, CONF_COUNTRY_CODE: "49"}
    )
    result = await hass.config_entries.flow.async_configure(
        flow_id, user_input={CONF_OTP: otp}
    )
    assert result["step_id"] == "choose_device"
    result = await hass.config_entries.flow.async_configure(
        flow_id, user_input={"device_id": "green-device-1"}
    )
    assert result["step_id"] == "search"
    result = await hass.config_entries.flow.async_configure(flow_id, user_input={})
    assert result["step_id"] == "local"
    result = await hass.config_entries.flow.async_configure(
        flow_id,
        user_input={
            CONF_DEVICE_ID: "green-device-1",
            CONF_HOST: "192.0.2.41",
            CONF_LOCAL_KEY: "test-local-key",
            CONF_PROTOCOL_VERSION: "3.3",
            CONF_POLL_ONLY: False,
        },
    )
    assert result["step_id"] == "select_type"
    result = await hass.config_entries.flow.async_configure(
        flow_id, user_input={CONF_TYPE: "green_electric_hvac||||"}
    )
    assert result["step_id"] == "choose_entities"
    result = await hass.config_entries.flow.async_configure(
        flow_id, user_input={CONF_NAME: "Bedroom AC"}
    )

    assert result["type"] == FlowResultType.CREATE_ENTRY
    assert result["data"][CONF_TYPE] == "green_electric_hvac"
    assert result["data"][CONF_DEVICE_ID] == "green-device-1"
    assert result["data"][CONF_LOCAL_KEY] == "test-local-key"
    for forbidden in {
        CONF_EMAIL,
        CONF_COUNTRY_CODE,
        CONF_OTP,
        "challenge",
        "challenge_id",
        "session",
        "sid",
    }:
        assert forbidden not in result["data"]
    assert email not in caplog.text
    assert otp not in caplog.text
    assert "challenge-secret" not in caplog.text


@pytest.mark.asyncio
async def test_runtime_setup_failure_cleans_cached_device(hass, mocker):
    """Failed setup leaves no stale connection object behind."""
    mock_device = mocker.MagicMock()
    mock_device.async_refresh = AsyncMock(side_effect=RuntimeError("boom"))

    def fake_setup_device(hass, config):
        hass.data.setdefault(DOMAIN, {})
        hass.data[DOMAIN]["deviceid"] = {
            "device": mock_device,
            "tuyadevice": mock_device._api,
        }
        return mock_device

    mocker.patch(
        "custom_components.green_electric.setup_device", side_effect=fake_setup_device
    )
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=1,
        minor_version=1,
        title="Test",
        data={
            CONF_DEVICE_ID: "deviceid",
            CONF_HOST: "192.0.2.10",
            CONF_LOCAL_KEY: TEST_KEY,
            CONF_POLL_ONLY: False,
            CONF_PROTOCOL_VERSION: 3.3,
            CONF_TYPE: "green_electric_hvac",
        },
    )
    with pytest.raises(ConfigEntryNotReady):
        await async_setup_entry(hass, entry)
    assert "deviceid" not in hass.data.get(DOMAIN, {})


@pytest.mark.asyncio
async def test_entry_update_schedules_reload(hass, mocker):
    """Option changes are applied through a normal Home Assistant reload."""
    entry = MockConfigEntry(domain=DOMAIN, data={CONF_DEVICE_ID: "deviceid"})
    schedule_reload = mocker.patch.object(hass.config_entries, "async_schedule_reload")
    await async_update_entry(hass, entry)
    schedule_reload.assert_called_once_with(entry.entry_id)


@pytest.mark.asyncio
async def test_integration_discovery_aborts_for_existing_device(hass):
    """A discovered device already configured in this domain is ignored."""
    entry = MockConfigEntry(domain=DOMAIN, unique_id="bfdiscovered000000")
    entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": "integration_discovery"},
        data={
            CONF_DEVICE_ID: "bfdiscovered000000",
            CONF_HOST: "192.0.2.77",
            "product_id": GREEN_ELECTRIC_PRODUCT_ID,
        },
    )
    assert result["type"] == "abort"
    assert result["reason"] == "already_configured"


@pytest.mark.asyncio
@pytest.mark.parametrize("product_id", ["another-tuya-product", None])
async def test_integration_discovery_rejects_non_green_electric_products(
    hass, product_id
):
    """A foreign or unidentified Tuya device must not enter the setup flow."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN,
        context={"source": "integration_discovery"},
        data={
            CONF_DEVICE_ID: "bfdiscovered000000",
            CONF_HOST: "192.0.2.77",
            "product_id": product_id,
        },
    )
    assert result["type"] == "abort"
    assert result["reason"] == "not_supported"
