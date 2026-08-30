"""Tuya/ThingClips OEM mobile request signing."""

from __future__ import annotations

import hashlib
import hmac
import json
from collections.abc import Mapping
from typing import Any

_SIGNED_FIELDS = frozenset(
    {
        "a",
        "v",
        "lat",
        "lon",
        "lang",
        "deviceId",
        "appVersion",
        "ttid",
        "isH5",
        "h5Token",
        "os",
        "clientId",
        "postData",
        "time",
        "requestId",
        "et",
        "n4h5",
        "sid",
        "chKey",
        "sp",
    }
)


def encode_post_data(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


def _post_data_digest(value: str) -> str:
    digest = hashlib.md5(value.encode(), usedforsecurity=False).hexdigest()
    return digest[8:16] + digest[0:8] + digest[24:32] + digest[16:24]


def sign_params(params: Mapping[str, Any], signing_key: str) -> str:
    """Return the lowercase HMAC-SHA256 signature for allowed fields."""

    filtered: dict[str, str] = {}
    for key, value in params.items():
        if key not in _SIGNED_FIELDS or value is None:
            continue
        normalized = (
            "true" if value is True else "false" if value is False else str(value)
        )
        if normalized:
            filtered[key] = normalized
    if post_data := filtered.get("postData"):
        filtered["postData"] = _post_data_digest(post_data)
    signing_string = "||".join(f"{key}={filtered[key]}" for key in sorted(filtered))
    return hmac.new(
        signing_key.encode(), signing_string.encode(), hashlib.sha256
    ).hexdigest()
