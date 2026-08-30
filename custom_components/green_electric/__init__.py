"""Local Home Assistant integration for Green Electric HVAC devices."""

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryNotReady

from .const import CONF_DEVICE_CID, CONF_DEVICE_ID, CONF_TYPE, DOMAIN
from .device import async_delete_device, get_device_id, setup_device
from .discovery import async_start_discovery, async_stop_discovery
from .helpers.device_config import get_config

_LOGGER = logging.getLogger(__name__)
NOT_FOUND = "Green Electric device profile %s not found"


def get_device_unique_id(entry: ConfigEntry) -> str | None:
    """Return the stable local device identifier for an entry."""
    return (
        entry.unique_id
        or entry.data.get(CONF_DEVICE_CID)
        or entry.data.get(CONF_DEVICE_ID)
    )


def cleanup_failed_device(hass: HomeAssistant, device_id: str) -> None:
    """Drop cached device objects left behind by failed setup."""
    domain_data = hass.data.get(DOMAIN, {})
    stale = domain_data.pop(device_id, None)
    if not stale:
        return

    api = stale.get("tuyadevice")
    if api:
        api.set_socketPersistent(False)
        if api.parent:
            api.parent.set_socketPersistent(False)


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Accept entries created by released Green Electric versions."""
    return True


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up one Green Electric HVAC device."""
    device_id = get_device_id(entry.data)
    _LOGGER.debug("Setting up Green Electric device %s", device_id)
    await async_start_discovery(hass)
    config = {**entry.data, **entry.options, "name": entry.title}

    try:
        device = await hass.async_add_executor_job(setup_device, hass, config)
        await device.async_refresh()
    except Exception as err:
        cleanup_failed_device(hass, device_id)
        raise ConfigEntryNotReady("Green Electric device not ready") from err

    if not device.has_returned_state:
        cleanup_failed_device(hass, device_id)
        raise ConfigEntryNotReady("Green Electric device offline")

    device_conf = await hass.async_add_executor_job(get_config, entry.data[CONF_TYPE])
    if device_conf is None:
        _LOGGER.error(NOT_FOUND, config[CONF_TYPE])
        return False

    platforms = {entity.entity for entity in device_conf.all_entities()}
    await hass.config_entries.async_forward_entry_setups(entry, platforms)
    entry.add_update_listener(async_update_entry)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload one Green Electric HVAC device."""
    device_id = get_device_id(entry.data)
    _LOGGER.debug("Unloading Green Electric device %s", device_id)
    domain_data = hass.data.get(DOMAIN, {})
    data = domain_data.get(device_id)
    if data is None:
        await async_delete_device(hass, entry.data)
        return True

    device_conf = await hass.async_add_executor_job(get_config, entry.data[CONF_TYPE])
    if device_conf is None:
        _LOGGER.error(NOT_FOUND, entry.data[CONF_TYPE])
        return False

    platforms = {
        entity.entity
        for entity in device_conf.all_entities()
        if entity.config_id in data
    }
    unload_results = [
        await hass.config_entries.async_forward_entry_unload(entry, platform)
        for platform in platforms
    ]
    if not all(unload_results):
        return False

    await async_delete_device(hass, entry.data)
    domain_data.pop(device_id, None)

    remaining = [
        candidate
        for candidate in hass.config_entries.async_entries(DOMAIN)
        if candidate.entry_id != entry.entry_id
    ]
    if not remaining:
        async_stop_discovery(hass)
    return True


async def async_update_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload a Green Electric entry after its options change."""
    _LOGGER.debug("Updating Green Electric device %s", get_device_id(entry.data))
    hass.config_entries.async_schedule_reload(entry.entry_id)
