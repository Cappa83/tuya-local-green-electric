# Green Electric account onboarding

## Status

The integration code contains the Green Electric email-and-verification-code
flow, but it fails closed until an approved provisioning endpoint is configured.
It must not be described as available to end users before that endpoint,
security review, and full release tests exist.

## Why a dedicated flow is required

The supported air conditioners are enrolled through a manufacturer-specific
Green Electric app and OEM cloud partition. The account and QR-code workflow is
not interchangeable with the standard consumer apps. This project therefore
has its own account flow, strict product-ID filter, and Home Assistant domain.

Local communication requires a device ID and per-device local key. Reusable OEM
application signing material must not be distributed in the public HACS
package, source tree, browser code, or release artifacts.

## User flow

1. Select Green Electric account setup.
2. Enter the email address and numeric calling code used by the manufacturer
   app.
3. Request and enter the short-lived verification code.
4. Select a returned Green Electric unit with the supported product ID.
5. Store only its local connection material in Home Assistant.
6. Discard account, verification-code, and cloud-session state.
7. Continue control directly on the local network.

## Provisioning boundary

The external service is deliberately not a general-purpose cloud proxy. It may
expose only the fixed start and complete operations needed for onboarding. It
must enforce short-lived challenges, rate limits, supported-product filtering,
TLS, secret rotation, redacted logging, and deletion of transient state.

The service operator, processed fields, retention, and incident channel must be
disclosed before public activation. End users must not need ADB, root access,
packet capture, or APK analysis.

## Release gate

Automatic onboarding may be released only after clean-install, expiry,
cancellation, rejection, re-pairing, and rotation tests pass; English and German
texts match the actual service; no shared secret appears in source or artifacts;
and HACS, hassfest, lint, unit, integration, and upgrade validation all pass.
