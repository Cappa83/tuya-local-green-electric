"""Client for privacy-preserving Green Electric device provisioning."""

from __future__ import annotations

from ipaddress import ip_address
from typing import Any
from urllib.parse import urlparse

from aiohttp import ClientError, ClientTimeout
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import CONF_LOCAL_KEY, GREEN_ELECTRIC_PRODUCT_ID

_REQUEST_TIMEOUT = ClientTimeout(total=20, connect=5, sock_read=15)
_NO_STORE_HEADERS = {
    "Cache-Control": "no-store",
    "Pragma": "no-cache",
}


class GreenElectricProvisionerError(Exception):
    """Base class for provisioner failures safe to expose in the config flow."""


class ProvisionerNotConfigured(GreenElectricProvisionerError):
    """Raised when no approved endpoint has been configured."""


class InvalidOtp(GreenElectricProvisionerError):
    """Raised when the one-time code is invalid."""


class ExpiredChallenge(GreenElectricProvisionerError):
    """Raised when the onboarding challenge has expired."""


class RateLimited(GreenElectricProvisionerError):
    """Raised when the provisioner applies a rate limit."""


class ServiceUnavailable(GreenElectricProvisionerError):
    """Raised when the provisioner cannot be reached or serve the request."""


class InvalidProvisionerResponse(GreenElectricProvisionerError):
    """Raised when a successful response does not match the API contract."""


def _is_local_host(host: str) -> bool:
    """Return whether a hostname is explicitly local."""
    normalized = host.rstrip(".").lower()
    if normalized == "localhost" or normalized.endswith(".local"):
        return True
    try:
        address = ip_address(normalized)
    except ValueError:
        return False
    return address.is_loopback or address.is_private or address.is_link_local


def _validate_base_url(base_url: str) -> str:
    """Validate and normalize the provisioner base URL."""
    base_url = base_url.strip().rstrip("/")
    if not base_url:
        raise ProvisionerNotConfigured

    parsed = urlparse(base_url)
    if (
        parsed.scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username is not None
        or parsed.password is not None
        or parsed.query
        or parsed.fragment
        or parsed.path not in {"", "/"}
    ):
        raise ProvisionerNotConfigured
    if parsed.scheme != "https" and not _is_local_host(parsed.hostname):
        raise ProvisionerNotConfigured
    return base_url


def _response_data(payload: Any) -> dict[str, Any]:
    """Return the response data object without retaining the full payload."""
    if not isinstance(payload, dict):
        raise InvalidProvisionerResponse
    data = payload.get("data", payload)
    if not isinstance(data, dict):
        raise InvalidProvisionerResponse
    return data


def _error_code(payload: Any) -> str:
    """Extract a non-sensitive machine-readable error code."""
    if not isinstance(payload, dict):
        return ""
    value = payload.get("code") or payload.get("error")
    if isinstance(value, dict):
        value = value.get("code")
    return str(value or "").lower()


class GreenElectricProvisioner:
    """Use an approved provisioner for one-time local credential discovery."""

    def __init__(self, hass: HomeAssistant, base_url: str) -> None:
        self._base_url = _validate_base_url(base_url)
        self._session = async_get_clientsession(hass)

    async def _post(
        self, path: str, payload: dict[str, str], *, completing: bool
    ) -> dict[str, Any]:
        """Post one onboarding request without logging request or response data."""
        try:
            async with self._session.post(
                f"{self._base_url}{path}",
                json=payload,
                headers=_NO_STORE_HEADERS,
                timeout=_REQUEST_TIMEOUT,
            ) as response:
                try:
                    response_payload = await response.json(content_type=None)
                except TypeError, ValueError:
                    response_payload = None
                self._raise_for_error(
                    response.status, response_payload, completing=completing
                )
        except GreenElectricProvisionerError:
            raise
        except (ClientError, TimeoutError) as err:
            raise ServiceUnavailable from err

        return _response_data(response_payload)

    @staticmethod
    def _raise_for_error(status: int, payload: Any, *, completing: bool) -> None:
        """Map HTTP and API errors to stable config-flow errors."""
        code = _error_code(payload)
        if status == 429 or code in {"rate_limit", "rate_limited", "too_many_requests"}:
            raise RateLimited
        if status == 410 or code in {
            "invalid_challenge",
            "challenge_expired",
            "expired_challenge",
            "otp_expired",
        }:
            raise ExpiredChallenge
        if completing and (
            status in {400, 401, 403, 422}
            or code
            in {
                "invalid_code",
                "invalid_otp",
                "otp_invalid",
                "otp_or_account_rejected",
            }
        ):
            raise InvalidOtp
        if status in {502, 503, 504} or code in {
            "service_unavailable",
            "oem_unavailable",
            "temporarily_unavailable",
        }:
            raise ServiceUnavailable
        if status < 200 or status >= 300:
            raise ServiceUnavailable

    async def async_start(self, email: str, country_code: str) -> str:
        """Start onboarding and return its short-lived challenge identifier."""
        data = await self._post(
            "/v1/provisioning/start",
            {"email": email, "country_code": country_code},
            completing=False,
        )
        challenge = data.get("challenge_id") or data.get("challenge")
        if not isinstance(challenge, str) or not challenge:
            raise InvalidProvisionerResponse
        return challenge

    async def async_complete(
        self, challenge: str, otp: str
    ) -> dict[str, dict[str, Any]]:
        """Complete onboarding and normalize Green Electric devices."""
        data = await self._post(
            "/v1/provisioning/complete",
            {"challenge": challenge, "otp": otp},
            completing=True,
        )
        devices = data.get("devices")
        if not isinstance(devices, list):
            raise InvalidProvisionerResponse

        normalized: dict[str, dict[str, Any]] = {}
        for raw_device in devices:
            if not isinstance(raw_device, dict):
                raise InvalidProvisionerResponse
            device_id = raw_device.get("id") or raw_device.get("device_id")
            local_key = raw_device.get(CONF_LOCAL_KEY) or raw_device.get("localKey")
            if not isinstance(device_id, str) or not device_id:
                raise InvalidProvisionerResponse
            if not isinstance(local_key, str) or not local_key:
                raise InvalidProvisionerResponse

            name = raw_device.get("name")
            product_name = raw_device.get("product_name") or raw_device.get(
                "productName"
            )
            product_id = raw_device.get("product_id") or raw_device.get("productId")
            if product_id != GREEN_ELECTRIC_PRODUCT_ID:
                continue
            normalized[device_id] = {
                "category": raw_device.get("category", "kt"),
                "id": device_id,
                "ip": raw_device.get("ip", ""),
                CONF_LOCAL_KEY: local_key,
                "name": name if isinstance(name, str) and name else "Green Electric",
                "node_id": "",
                "online": bool(raw_device.get("online", True)),
                "product_id": product_id if isinstance(product_id, str) else "",
                "product_name": product_name
                if isinstance(product_name, str) and product_name
                else "Green Electric climate device",
                "uuid": raw_device.get("uuid", ""),
                "support_local": True,
                "direct_local": True,
                "is_hub": False,
                "exists": False,
                "version": raw_device.get("version"),
            }
        return normalized
