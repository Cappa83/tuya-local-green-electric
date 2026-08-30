# Green Electric provisioner

This directory is an isolated, one-shot provisioning service for Green Electric
devices that use an OEM Tuya/ThingClips cloud partition. It exists only to obtain
the four values needed by a later local integration:

```text
id, name, product_id, local_key
```

It is deliberately disjoint from the Home Assistant custom component. The core
workflow has no web-framework dependency; `FastAPI` and `uvicorn` are optional,
directory-local dependencies used only by the HTTP adapter.

## Security model

- No OEM app key, signing key, channel key, account, session, device credential,
  or extracted application artifact belongs in this repository.
- The OEM profile is loaded at process startup from either an absolute secret
  file or a complete set of environment variables. It cannot be supplied through
  the API.
- The API exposes exactly two application routes: `start` and `complete`. API
  documentation and OpenAPI routes are disabled.
- `start` requests an email OTP and returns a cryptographically random challenge.
- Challenges are stored only as SHA-256 digests, expire after five minutes by
  default, and are consumed before the OEM login attempt. A failed OTP therefore
  requires a new `start` call.
- Email and country code exist only in the in-memory challenge record. OTP values
  are never stored.
- The OEM session exists only inside one `complete` call. It is cleared in a
  `finally` block after success or failure and is never returned or persisted.
- Every response, including errors and 404 responses, is marked `no-store`.
- Logs contain event names, process-local keyed subject hashes, device counts,
  and request IDs only. A redaction filter provides defense in depth for email
  addresses and named credential fields.
- A rate-limiter interface separates policy from storage. The included limiter
  is thread-safe but process-local; a multi-instance deployment must inject a
  shared implementation or enforce equivalent limits at the edge.

The `complete` response contains `local_key` and must only be transported over
HTTPS. Terminate TLS at a trusted reverse proxy if the ASGI server is not exposed
with TLS directly. Do not enable request-body or response-body logging there.

## Runtime profile

Use one source only.

### Secret file

Set `GE_OEM_PROFILE_FILE` to an absolute path. The path must be a regular,
non-symlink JSON file no larger than 64 KiB and must grant no group/world
permissions (use mode `0400` or `0600`). Mount it read-only; do not place it
below the repository checkout.

The runtime-only document has this schema. Every placeholder must be supplied by
the operator from an independently authorized OEM-app profile extraction:

```json
{
  "app_key": "<runtime secret>",
  "signing_key": "<runtime secret>",
  "ch_key": "<runtime secret>",
  "device_id": "<per-deployment client identifier>",
  "package_name": "<OEM Android package>",
  "app_version": "<OEM app version>",
  "sdk_version": "<OEM SDK version>",
  "device_core_version": "<OEM device-core version>",
  "et": "<OEM protocol value>",
  "api_url": "https://<OEM host>/api.json",
  "actions": {
    "otp_send": {"name": "<action>", "version": "<version>"},
    "otp_login": {"name": "<action>", "version": "<version>"},
    "home_list": {"name": "<action>", "version": "<version>"},
    "device_get": {"name": "<action>", "version": "<version>"}
  }
}
```

The strict action catalog is also the network allow-list. This service contains
no generic signed-call endpoint and no device-control action.

### Environment variables

As an alternative, provide every field below. Partial configuration fails closed.

```text
GE_OEM_APP_KEY
GE_OEM_SIGNING_KEY
GE_OEM_CH_KEY
GE_OEM_DEVICE_ID
GE_OEM_PACKAGE_NAME
GE_OEM_APP_VERSION
GE_OEM_SDK_VERSION
GE_OEM_DEVICE_CORE_VERSION
GE_OEM_ET
GE_OEM_API_URL
GE_OEM_ACTIONS_JSON
```

Do not combine `GE_OEM_PROFILE_FILE` with OEM credential variables. Environment
variables are supported for secret managers that inject them directly, but a
read-only mounted secret is preferable because process environments are easier to
expose through diagnostics.

`GE_CHALLENGE_TTL_SECONDS` may be set to a value from 30 through 1800; the default
is 300.

## API

Both routes accept JSON and reject unknown fields.

### `POST /v1/provisioning/start`

```json
{
  "email": "person@example.invalid",
  "country_code": "49"
}
```

Response:

```json
{
  "challenge": "<single-use bearer challenge>",
  "expires_in": 300
}
```

### `POST /v1/provisioning/complete`

```json
{
  "challenge": "<challenge from start>",
  "otp": "<email code>"
}
```

Response:

```json
{
  "devices": [
    {
      "id": "<device id>",
      "name": "<device name>",
      "product_id": "<product id>",
      "local_key": "<device local key>"
    }
  ]
}
```

Error bodies contain only a stable error code and a request ID. OEM response
messages and request values are never reflected.

## Run

Use a dedicated virtual environment or `uv`; dependencies stay within this
subproject:

```shell
cd provisioner
uv sync --extra api
uv run uvicorn green_electric_provisioner.api:create_app --factory \
  --host 127.0.0.1 --port 8080 --workers 1 --no-access-log
```

Use one worker with the built-in in-memory challenge and rate-limit stores. Before
running multiple workers or replicas, provide shared implementations with atomic
consume/increment semantics. The service intentionally has no health, metrics,
profile, debug, or session endpoint; obtain process health from the supervisor.

## Tests

All tests use synthetic profile, account, device, session, and key values. They do
not read any host secret location and make no network calls.

```shell
cd provisioner
uv run --extra api --extra test pytest
uv run --extra test ruff check .
uv run --extra test ruff format --check .
```

The suite covers profile-source isolation, secret-file validation, credential-safe
representations, challenge TTL and one-time use, rate-limit behavior, log
redaction, the exact OEM action sequence, SID cleanup on success and failure,
generic API errors, disabled docs/routes, body limits, and `no-store` headers.
