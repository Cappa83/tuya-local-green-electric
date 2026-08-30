"""Narrow FastAPI adapter exposing only start and complete."""

from __future__ import annotations

import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from .config import load_profile
from .errors import (
    ConfigurationError,
    InvalidChallenge,
    InvalidRequest,
    OemRejected,
    OemUnavailable,
    RateLimitExceeded,
)
from .oem import OemProvisioningBackend, StdlibHttpsTransport
from .security import InMemoryChallengeStore, InMemoryRateLimiter, RatePolicy
from .service import ProvisioningService

_MAX_BODY_BYTES = 8 * 1024


class StartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    email: Annotated[str, Field(min_length=3, max_length=254)]
    country_code: Annotated[str, Field(min_length=1, max_length=5)]


class CompleteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    challenge: Annotated[str, Field(min_length=43, max_length=43)]
    otp: Annotated[str, Field(min_length=4, max_length=10)]


def build_default_service() -> ProvisioningService:
    profile = load_profile()
    backend = OemProvisioningBackend(profile, StdlibHttpsTransport())
    ttl = _bounded_integer("GE_CHALLENGE_TTL_SECONDS", 300, minimum=30, maximum=1800)
    challenges = InMemoryChallengeStore(ttl_seconds=ttl)
    limiter = InMemoryRateLimiter(
        {
            "start_client": RatePolicy(5, 900),
            "start_identity": RatePolicy(3, 900),
            "complete_client": RatePolicy(10, 900),
            "complete_challenge": RatePolicy(5, 900),
        }
    )
    return ProvisioningService(backend, challenges, limiter)


def create_app(service: ProvisioningService | None = None) -> FastAPI:
    """Create the adapter; runtime secrets are loaded only during startup."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if service is None:
            app.state.provisioning_service = build_default_service()
        yield

    app = FastAPI(
        title="Green Electric Provisioner",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    if service is not None:
        app.state.provisioning_service = service

    @app.middleware("http")
    async def security_headers(request: Request, call_next: Any) -> Any:
        request_id = str(uuid4())
        request.state.request_id = request_id
        content_length = request.headers.get("content-length")
        if content_length and (
            not content_length.isdigit() or int(content_length) > _MAX_BODY_BYTES
        ):
            response = _error(413, "request_too_large", request_id)
        else:
            body = await request.body() if content_length is None else b""
            if len(body) > _MAX_BODY_BYTES:
                response = _error(413, "request_too_large", request_id)
            else:
                response = await call_next(request)
        response.headers["Cache-Control"] = "no-store, max-age=0"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Request-ID"] = request_id
        return response

    @app.exception_handler(RequestValidationError)
    async def validation_handler(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        del exc
        return _error(422, "invalid_request", _request_id(request))

    @app.exception_handler(InvalidRequest)
    async def invalid_request_handler(
        request: Request, exc: InvalidRequest
    ) -> JSONResponse:
        del exc
        return _error(422, "invalid_request", _request_id(request))

    @app.exception_handler(InvalidChallenge)
    async def challenge_handler(
        request: Request, exc: InvalidChallenge
    ) -> JSONResponse:
        del exc
        return _error(400, "invalid_challenge", _request_id(request))

    @app.exception_handler(RateLimitExceeded)
    async def rate_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
        response = _error(429, "rate_limited", _request_id(request))
        response.headers["Retry-After"] = str(exc.retry_after)
        return response

    @app.exception_handler(OemRejected)
    async def rejected_handler(request: Request, exc: OemRejected) -> JSONResponse:
        del exc
        return _error(400, "otp_or_account_rejected", _request_id(request))

    @app.exception_handler(OemUnavailable)
    async def unavailable_handler(
        request: Request, exc: OemUnavailable
    ) -> JSONResponse:
        del exc
        return _error(502, "oem_unavailable", _request_id(request))

    @app.exception_handler(ConfigurationError)
    async def config_handler(request: Request, exc: ConfigurationError) -> JSONResponse:
        logging.getLogger("green_electric_provisioner").critical(
            "event=configuration_error"
        )
        del exc
        return _error(503, "service_unavailable", _request_id(request))

    @app.post("/v1/provisioning/start")
    async def start(payload: StartRequest, request: Request) -> dict[str, Any]:
        result = await _service(request).start(
            payload.email,
            payload.country_code,
            client_subject=_client_subject(request),
        )
        return {"challenge": result.token, "expires_in": result.expires_in}

    @app.post("/v1/provisioning/complete")
    async def complete(payload: CompleteRequest, request: Request) -> dict[str, Any]:
        devices = await _service(request).complete(
            payload.challenge,
            payload.otp,
            client_subject=_client_subject(request),
        )
        return {"devices": [device.as_response() for device in devices]}

    return app


def _service(request: Request) -> ProvisioningService:
    return request.app.state.provisioning_service


def _client_subject(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def _request_id(request: Request) -> str:
    return getattr(request.state, "request_id", "unavailable")


def _error(status: int, code: str, request_id: str) -> JSONResponse:
    return JSONResponse(
        status_code=status,
        content={"error": code, "request_id": request_id},
    )


def _bounded_integer(name: str, default: int, *, minimum: int, maximum: int) -> int:
    raw = os.environ.get(name, str(default))
    try:
        value = int(raw)
    except ValueError as err:
        raise ConfigurationError(f"{name} must be an integer") from err
    if not minimum <= value <= maximum:
        raise ConfigurationError(f"{name} is outside the allowed range")
    return value
