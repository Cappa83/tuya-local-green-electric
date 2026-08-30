"""Minimal allow-listed OEM client and provisioning backend."""

from __future__ import annotations

import asyncio
import http.client
import json
import ssl
import time
from collections.abc import Callable, Mapping
from contextlib import AbstractAsyncContextManager
from typing import Any, Protocol
from urllib.parse import urlencode, urlsplit
from uuid import uuid4

from .config import ApiAction, OemProfile
from .errors import OemRejected, OemUnavailable
from .models import ProvisionedDevice
from .signing import encode_post_data, sign_params

_MAX_RESPONSE_BYTES = 2 * 1024 * 1024
_MAX_DISCOVERED_DEVICES = 100
_MAX_DISCOVERY_NODES = 10_000


class OemTransport(Protocol):
    """Transport seam used by the real HTTPS client and deterministic tests."""

    async def post_form(
        self, url: str, fields: Mapping[str, str], headers: Mapping[str, str]
    ) -> bytes:
        """POST form data and return a bounded response body."""


class StdlibHttpsTransport:
    """Verified HTTPS transport with no redirects and a strict body limit."""

    def __init__(self, timeout_seconds: float = 15.0) -> None:
        if timeout_seconds <= 0:
            raise ValueError("Timeout must be positive")
        self._timeout = timeout_seconds
        self._ssl_context = ssl.create_default_context()

    async def post_form(
        self, url: str, fields: Mapping[str, str], headers: Mapping[str, str]
    ) -> bytes:
        return await asyncio.to_thread(self._post_form, url, fields, headers)

    def _post_form(
        self, url: str, fields: Mapping[str, str], headers: Mapping[str, str]
    ) -> bytes:
        parsed = urlsplit(url)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username is not None
            or parsed.password is not None
            or parsed.path != "/api.json"
            or parsed.query
            or parsed.fragment
        ):
            raise OemUnavailable("Unsafe OEM endpoint")
        body = urlencode(fields).encode("utf-8")
        connection = http.client.HTTPSConnection(
            parsed.hostname,
            parsed.port or 443,
            timeout=self._timeout,
            context=self._ssl_context,
        )
        try:
            connection.request("POST", parsed.path, body=body, headers=dict(headers))
            response = connection.getresponse()
            if response.status < 200 or response.status >= 300:
                raise OemUnavailable("OEM HTTP error")
            raw = response.read(_MAX_RESPONSE_BYTES + 1)
            if len(raw) > _MAX_RESPONSE_BYTES:
                raise OemUnavailable("OEM response too large")
            return raw
        except (OSError, TimeoutError, ssl.SSLError, http.client.HTTPException) as err:
            raise OemUnavailable("OEM transport failed") from err
        finally:
            connection.close()


class OemProtocolClient(AbstractAsyncContextManager["OemProtocolClient"]):
    """Per-operation client whose OEM session is never persisted."""

    def __init__(
        self,
        profile: OemProfile,
        transport: OemTransport,
        *,
        clock: Callable[[], float] = time.time,
        request_id_factory: Callable[[], str] = lambda: str(uuid4()),
    ) -> None:
        self._profile = profile
        self._transport = transport
        self._clock = clock
        self._request_id_factory = request_id_factory
        self._sid = ""

    @property
    def has_session(self) -> bool:
        return bool(self._sid)

    async def __aenter__(self) -> "OemProtocolClient":
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, traceback: Any) -> None:
        self.clear_session()

    def clear_session(self) -> None:
        self._sid = ""

    async def send_otp(self, email: str, country_code: str) -> None:
        await self._call(
            self._profile.actions.otp_send,
            {"countryCode": country_code, "email": email, "title": "Smart Life"},
            include_session=False,
        )

    async def login(self, email: str, country_code: str, otp: str) -> None:
        result = await self._call(
            self._profile.actions.otp_login,
            {"countryCode": country_code, "email": email, "code": otp},
            include_session=False,
        )
        if not isinstance(result, Mapping) or not isinstance(result.get("sid"), str):
            raise OemUnavailable("OEM login response has no session")
        sid = result["sid"].strip()
        if not sid:
            raise OemUnavailable("OEM login response has no session")
        self._sid = sid

    async def discover_devices(self) -> list[ProvisionedDevice]:
        if not self._sid:
            raise OemUnavailable("OEM session is absent")
        home_payload = await self._call(self._profile.actions.home_list)
        device_ids = sorted(_extract_device_ids(home_payload))
        if len(device_ids) > _MAX_DISCOVERED_DEVICES:
            raise OemUnavailable("OEM response contains too many devices")
        devices: list[ProvisionedDevice] = []
        for device_id in device_ids:
            payload = await self._call(
                self._profile.actions.device_get, {"devId": device_id}
            )
            devices.append(_parse_device(payload))
        return devices

    async def _call(
        self,
        action: ApiAction,
        post_data: Any = None,
        *,
        include_session: bool = True,
    ) -> Any:
        params = {
            "a": action.name,
            "v": action.version,
            "time": str(int(self._clock())),
            "appVersion": self._profile.app_version,
            "chKey": self._profile.ch_key,
            "clientId": self._profile.app_key,
            "deviceCoreVersion": self._profile.device_core_version,
            "deviceId": self._profile.device_id,
            "et": self._profile.et,
            "nd": "1",
            "lang": "de_DE",
            "os": "Android",
            "requestId": self._request_id_factory(),
            "sdkVersion": self._profile.sdk_version,
            "ttid": self._profile.ttid,
        }
        if include_session and self._sid:
            params["sid"] = self._sid
        if post_data is not None:
            params["postData"] = encode_post_data(post_data)
        params["sign"] = sign_params(params, self._profile.signing_key)
        headers = {
            "Accept": "application/json",
            "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": (
                "Thing-UA=APP/Android/"
                f"{self._profile.app_version}/SDK/{self._profile.sdk_version}"
            ),
        }
        raw = await self._transport.post_form(self._profile.api_url, params, headers)
        try:
            payload = json.loads(raw.decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError) as err:
            raise OemUnavailable("OEM response is not valid JSON") from err
        if not isinstance(payload, Mapping):
            raise OemUnavailable("OEM response root is invalid")
        if payload.get("success") not in (True, 1, "true", "True"):
            code = payload.get("errorCode") or payload.get("code") or "UNKNOWN"
            raise OemRejected(str(code))
        return payload.get("result")


class OemProvisioningBackend:
    """One-shot backend: login, collect local keys, then destroy the session."""

    def __init__(
        self,
        profile: OemProfile,
        transport: OemTransport,
        *,
        client_factory: Callable[
            [OemProfile, OemTransport], OemProtocolClient
        ] = OemProtocolClient,
    ) -> None:
        self._profile = profile
        self._transport = transport
        self._client_factory = client_factory

    async def request_otp(self, email: str, country_code: str) -> None:
        client = self._client_factory(self._profile, self._transport)
        async with client:
            await client.send_otp(email, country_code)

    async def complete(
        self, email: str, country_code: str, otp: str
    ) -> list[ProvisionedDevice]:
        client = self._client_factory(self._profile, self._transport)
        try:
            await client.login(email, country_code, otp)
            return await client.discover_devices()
        finally:
            client.clear_session()


def _extract_device_ids(payload: Any) -> set[str]:
    result: set[str] = set()
    pending = [payload]
    visited = 0
    while pending:
        value = pending.pop()
        visited += 1
        if visited > _MAX_DISCOVERY_NODES:
            raise OemUnavailable("OEM discovery response is too complex")
        if isinstance(value, Mapping):
            for key in ("devId", "deviceId"):
                device_id = value.get(key)
                if isinstance(device_id, str) and device_id.strip():
                    result.add(device_id.strip())
            pending.extend(value.values())
        elif isinstance(value, list):
            pending.extend(value)
    return result


def _parse_device(payload: Any) -> ProvisionedDevice:
    if not isinstance(payload, Mapping):
        raise OemUnavailable("OEM device response is invalid")
    device_id = _first_text(payload, "devId", "deviceId")
    local_key = _first_text(payload, "localKey", "local_key")
    product_id = _first_text(payload, "productId", "productKey", "product_id")
    if not device_id or not local_key or not product_id:
        raise OemUnavailable("OEM device response lacks required credentials")
    return ProvisionedDevice(
        device_id=device_id,
        name=_first_text(payload, "name", "devName", "deviceName") or "Green Electric",
        product_id=product_id,
        local_key=local_key,
    )


def _first_text(payload: Mapping[str, Any], *names: str) -> str:
    for name in names:
        value = payload.get(name)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""
