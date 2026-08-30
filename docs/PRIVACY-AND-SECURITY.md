# Privacy and security

## Scope

Green Electric HVAC supports one verified Green Electric split-air-conditioner
schema. It has a dedicated Home Assistant domain and a manufacturer-specific
account flow. Generic devices and standard consumer-app accounts are outside
scope.

## Data flow

During automatic onboarding, Home Assistant sends the account email address and
numeric calling code to the disclosed provisioning endpoint. The endpoint asks
the OEM cloud to deliver a short-lived verification code. Home Assistant then
sends that code with the short-lived challenge. Only supported Green Electric
device records are returned.

After selection, the Home Assistant config entry stores the device ID, local
key, protocol version, and local network address required for direct local
communication. It does not store the account email, verification code, OEM
session, or provisioning challenge.

| Data | Retention |
| --- | --- |
| Email and calling code | In memory for the onboarding attempt |
| Verification code | In memory until use, cancellation, or timeout |
| OEM cloud session | Server memory until completion or timeout |
| Unselected device metadata | Not retained by Home Assistant |
| Selected device ID and local key | Home Assistant config entry |
| Shared OEM signing material | Service side only; never in HACS artifacts |

## Trust boundaries

The onboarding path includes Home Assistant, the narrowly scoped provisioning
service, and the manufacturer OEM cloud. Transport encryption does not prevent
the provisioning operator from temporarily processing onboarding data. The
operator and retention policy must therefore be disclosed before activation.

The service must reject arbitrary cloud operations, isolate challenges, expire
state, avoid body logging, rate-limit requests, filter the supported product ID,
and support service-side secret rotation without a HACS update.

## Local control

After setup, commands and state updates use the local device protocol. This
does not prove that the appliance itself is offline or prevent separate vendor
cloud traffic. Network isolation is an independent decision and must be tested
against the appliance's behavior.

## User responsibilities

- Protect Home Assistant backups and configuration storage.
- Never publish account data, device IDs, local keys, or unredacted diagnostics.
- Re-pair a unit after suspected local-key disclosure.
- Read release notes and create a backup before release-candidate updates.

No onboarding telemetry is implemented. Adding telemetry would require a
separate explicit opt-in design and documented data inventory.
