"""Load the OEM app profile exclusively from runtime secret sources."""

from __future__ import annotations

import json
import os
import stat
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from .errors import ConfigurationError

_MAX_PROFILE_BYTES = 64 * 1024
_PROFILE_FILE_ENV = "GE_OEM_PROFILE_FILE"
_PROFILE_ENV_FIELDS = {
    "app_key": "GE_OEM_APP_KEY",
    "signing_key": "GE_OEM_SIGNING_KEY",
    "ch_key": "GE_OEM_CH_KEY",
    "device_id": "GE_OEM_DEVICE_ID",
    "package_name": "GE_OEM_PACKAGE_NAME",
    "app_version": "GE_OEM_APP_VERSION",
    "sdk_version": "GE_OEM_SDK_VERSION",
    "device_core_version": "GE_OEM_DEVICE_CORE_VERSION",
    "et": "GE_OEM_ET",
    "api_url": "GE_OEM_API_URL",
}
_PROFILE_VALUE_ENV_NAMES = frozenset(_PROFILE_ENV_FIELDS.values()) | {
    "GE_OEM_ACTIONS_JSON"
}
_REQUIRED_FIELDS = frozenset(_PROFILE_ENV_FIELDS)
_ALLOWED_FIELDS = _REQUIRED_FIELDS | {"actions"}


@dataclass(frozen=True, slots=True)
class ApiAction:
    """One allow-listed OEM API action."""

    name: str
    version: str


@dataclass(frozen=True, slots=True)
class ActionCatalog:
    """The only OEM operations the provisioner can invoke."""

    otp_send: ApiAction
    otp_login: ApiAction
    home_list: ApiAction
    device_get: ApiAction


@dataclass(frozen=True, slots=True)
class OemProfile:
    """Runtime-only OEM app material; credential fields never appear in repr."""

    app_key: str = field(repr=False)
    signing_key: str = field(repr=False)
    ch_key: str = field(repr=False)
    device_id: str = field(repr=False)
    package_name: str
    app_version: str
    sdk_version: str
    device_core_version: str
    et: str
    api_url: str
    actions: ActionCatalog

    @property
    def ttid(self) -> str:
        return f"sdk_international@{self.app_key}"


def load_profile(environ: Mapping[str, str] | None = None) -> OemProfile:
    """Load exactly one profile source: an absolute file or explicit variables."""

    env = os.environ if environ is None else environ
    path_value = env.get(_PROFILE_FILE_ENV, "").strip()
    profile_env_present = sorted(
        name for name in _PROFILE_VALUE_ENV_NAMES if env.get(name)
    )

    if path_value:
        if profile_env_present:
            raise ConfigurationError(
                f"{_PROFILE_FILE_ENV} cannot be combined with OEM profile variables"
            )
        raw = _read_secret_file(path_value)
    else:
        raw = _profile_from_environment(env)

    return profile_from_mapping(raw)


def _read_secret_file(path_value: str) -> Mapping[str, Any]:
    path = Path(path_value)
    if not path.is_absolute():
        raise ConfigurationError(f"{_PROFILE_FILE_ENV} must be an absolute path")

    flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
    file_descriptor = -1
    try:
        file_descriptor = os.open(path, flags)
        file_stat = os.fstat(file_descriptor)
        if not stat.S_ISREG(file_stat.st_mode):
            raise ConfigurationError("OEM profile path must be a regular file")
        if file_stat.st_size > _MAX_PROFILE_BYTES:
            raise ConfigurationError("OEM profile file exceeds the 64 KiB limit")
        if file_stat.st_mode & 0o077:
            raise ConfigurationError(
                "OEM profile file must not grant group/world permissions"
            )
        with os.fdopen(file_descriptor, "r", encoding="utf-8") as profile_file:
            file_descriptor = -1
            raw = json.load(profile_file)
    except ConfigurationError:
        raise
    except (OSError, UnicodeError, json.JSONDecodeError) as err:
        raise ConfigurationError("OEM profile file is not readable JSON") from err
    finally:
        if file_descriptor >= 0:
            os.close(file_descriptor)

    if not isinstance(raw, Mapping):
        raise ConfigurationError("OEM profile root must be a JSON object")
    return raw


def _profile_from_environment(env: Mapping[str, str]) -> dict[str, Any]:
    raw = {
        field_name: env.get(env_name, "").strip()
        for field_name, env_name in _PROFILE_ENV_FIELDS.items()
    }
    missing = sorted(
        _PROFILE_ENV_FIELDS[field_name]
        for field_name, value in raw.items()
        if not value
    )
    if missing:
        raise ConfigurationError("Missing OEM profile variables: " + ", ".join(missing))

    actions_json = env.get("GE_OEM_ACTIONS_JSON", "").strip()
    if not actions_json:
        raise ConfigurationError("Missing OEM profile variable: GE_OEM_ACTIONS_JSON")
    try:
        raw["actions"] = json.loads(actions_json)
    except json.JSONDecodeError as err:
        raise ConfigurationError("GE_OEM_ACTIONS_JSON is not valid JSON") from err
    return raw


def profile_from_mapping(raw: Mapping[str, Any]) -> OemProfile:
    """Validate parsed runtime data without consulting defaults or source files."""

    unknown = sorted(set(raw) - _ALLOWED_FIELDS)
    if unknown:
        raise ConfigurationError("Unknown OEM profile fields: " + ", ".join(unknown))
    missing = sorted(_REQUIRED_FIELDS - set(raw))
    if missing:
        raise ConfigurationError("Missing OEM profile fields: " + ", ".join(missing))

    values = {name: _required_text(raw, name) for name in _REQUIRED_FIELDS}
    _validate_api_url(values["api_url"])
    actions = _parse_actions(raw.get("actions"))
    return OemProfile(**values, actions=actions)


def _required_text(raw: Mapping[str, Any], name: str) -> str:
    value = raw.get(name)
    if not isinstance(value, str) or not value.strip():
        raise ConfigurationError(
            f"OEM profile field '{name}' must be a non-empty string"
        )
    if "\x00" in value:
        raise ConfigurationError(f"OEM profile field '{name}' contains invalid data")
    return value.strip()


def _parse_actions(value: Any) -> ActionCatalog:
    if not isinstance(value, Mapping):
        raise ConfigurationError("OEM profile field 'actions' must be an object")
    expected = {"otp_send", "otp_login", "home_list", "device_get"}
    if set(value) != expected:
        raise ConfigurationError(
            "OEM action catalog must contain exactly: " + ", ".join(sorted(expected))
        )

    parsed: dict[str, ApiAction] = {}
    for field_name in sorted(expected):
        action = value[field_name]
        if not isinstance(action, Mapping) or set(action) != {"name", "version"}:
            raise ConfigurationError(
                f"OEM action '{field_name}' requires name and version"
            )
        parsed[field_name] = ApiAction(
            name=_required_text(action, "name"),
            version=_required_text(action, "version"),
        )
    return ActionCatalog(**parsed)


def _validate_api_url(value: str) -> None:
    parsed = urlsplit(value)
    if (
        parsed.scheme != "https"
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or parsed.path != "/api.json"
    ):
        raise ConfigurationError(
            "OEM api_url must be an HTTPS /api.json URL without credentials, "
            "query, or fragment"
        )
