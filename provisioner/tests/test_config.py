from __future__ import annotations

import json
from pathlib import Path

import pytest
from helpers import profile_mapping

from green_electric_provisioner.config import load_profile, profile_from_mapping
from green_electric_provisioner.errors import ConfigurationError


def test_profile_repr_omits_all_oem_credentials() -> None:
    raw = profile_mapping()
    profile = profile_from_mapping(raw)

    rendered = repr(profile)
    for field in ("app_key", "signing_key", "ch_key", "device_id"):
        assert raw[field] not in rendered


def test_load_profile_from_non_writable_secret_file(tmp_path: Path) -> None:
    secret_file = tmp_path / "oem-profile.json"
    secret_file.write_text(json.dumps(profile_mapping()), encoding="utf-8")
    secret_file.chmod(0o400)

    profile = load_profile({"GE_OEM_PROFILE_FILE": str(secret_file.resolve())})

    assert profile.package_name == "example.synthetic.app"


def test_rejects_any_group_or_world_permission_on_secret_file(tmp_path: Path) -> None:
    secret_file = tmp_path / "oem-profile.json"
    secret_file.write_text(json.dumps(profile_mapping()), encoding="utf-8")
    secret_file.chmod(0o620)

    with pytest.raises(ConfigurationError, match="group/world permissions"):
        load_profile({"GE_OEM_PROFILE_FILE": str(secret_file.resolve())})


def test_rejects_secret_file_mixed_with_credential_environment(tmp_path: Path) -> None:
    secret_file = tmp_path / "oem-profile.json"
    secret_file.write_text(json.dumps(profile_mapping()), encoding="utf-8")
    secret_file.chmod(0o400)

    with pytest.raises(ConfigurationError, match="cannot be combined"):
        load_profile(
            {
                "GE_OEM_PROFILE_FILE": str(secret_file.resolve()),
                "GE_OEM_APP_KEY": "ambiguous-source",
            }
        )


def test_rejects_secret_file_mixed_with_noncredential_profile_environment(
    tmp_path: Path,
) -> None:
    secret_file = tmp_path / "oem-profile.json"
    secret_file.write_text(json.dumps(profile_mapping()), encoding="utf-8")
    secret_file.chmod(0o400)

    with pytest.raises(ConfigurationError, match="cannot be combined"):
        load_profile(
            {
                "GE_OEM_PROFILE_FILE": str(secret_file.resolve()),
                "GE_OEM_API_URL": "https://other.invalid/api.json",
            }
        )


def test_rejects_symlink_profile_file(tmp_path: Path) -> None:
    secret_file = tmp_path / "oem-profile.json"
    secret_file.write_text(json.dumps(profile_mapping()), encoding="utf-8")
    secret_file.chmod(0o400)
    link = tmp_path / "profile-link.json"
    link.symlink_to(secret_file)

    with pytest.raises(ConfigurationError, match="not readable JSON"):
        load_profile({"GE_OEM_PROFILE_FILE": str(link)})


def test_load_profile_from_explicit_environment() -> None:
    raw = profile_mapping()
    env = {
        f"GE_OEM_{name.upper()}": str(value)
        for name, value in raw.items()
        if name != "actions"
    }
    env["GE_OEM_ACTIONS_JSON"] = json.dumps(raw["actions"])

    profile = load_profile(env)

    assert profile.api_url == "https://oem.invalid/api.json"


def test_environment_profile_requires_action_catalog() -> None:
    raw = profile_mapping()
    env = {
        f"GE_OEM_{name.upper()}": str(value)
        for name, value in raw.items()
        if name != "actions"
    }

    with pytest.raises(ConfigurationError, match="GE_OEM_ACTIONS_JSON"):
        load_profile(env)


def test_profile_file_must_be_absolute() -> None:
    with pytest.raises(ConfigurationError, match="absolute"):
        load_profile({"GE_OEM_PROFILE_FILE": "relative.json"})


def test_profile_rejects_unknown_fields() -> None:
    raw = profile_mapping()
    raw["unexpected"] = "value"

    with pytest.raises(ConfigurationError, match="Unknown"):
        profile_from_mapping(raw)
