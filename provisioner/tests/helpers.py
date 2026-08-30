"""Synthetic test fixtures with no production or user-specific values."""

from __future__ import annotations

from typing import Any

from green_electric_provisioner.config import OemProfile, profile_from_mapping


def profile_mapping() -> dict[str, Any]:
    return {
        "app_key": "synthetic-app-key",
        "signing_key": "synthetic-signing-key",
        "ch_key": "synthetic-channel-key",
        "device_id": "synthetic-client-device",
        "package_name": "example.synthetic.app",
        "app_version": "0.0.0-test",
        "sdk_version": "0.0-test",
        "device_core_version": "0.0-test",
        "et": "test",
        "api_url": "https://oem.invalid/api.json",
        "actions": {
            "otp_send": {"name": "test.otp.send", "version": "1.0"},
            "otp_login": {"name": "test.otp.login", "version": "1.0"},
            "home_list": {"name": "test.home.list", "version": "1.0"},
            "device_get": {"name": "test.device.get", "version": "1.0"},
        },
    }


def profile() -> OemProfile:
    return profile_from_mapping(profile_mapping())
