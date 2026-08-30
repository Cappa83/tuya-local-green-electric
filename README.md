# Green Electric HVAC for Home Assistant

<p align="center">
  <img src="custom_components/green_electric/brand/logo@2x.png" width="180" alt="Green Electric manufacturer-app icon">
</p>

[![HACS validation](https://github.com/Cappa83/green-electric-hvac/actions/workflows/hacs-validate.yml/badge.svg)](https://github.com/Cappa83/green-electric-hvac/actions/workflows/hacs-validate.yml)
[![hassfest](https://github.com/Cappa83/green-electric-hvac/actions/workflows/hassfest-validate.yml/badge.svg)](https://github.com/Cappa83/green-electric-hvac/actions/workflows/hassfest-validate.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE.md)

Green Electric HVAC is an independent Home Assistant integration for locally
controlling supported Green Electric split air conditioners. It is deliberately
limited to Green Electric's manufacturer-specific app and device schema.

> [!IMPORTANT]
> This project is in release-candidate development. No stable release has been
> published. Automatic account onboarding remains unavailable until the
> privacy-limited provisioning endpoint has been deployed and approved.

## Supported scope

- Manufacturer: Green Electric
- Device class: split air conditioner
- Verified product ID: `hw50w7qvxluhslkk`
- Home Assistant domain: `green_electric`
- Control after setup: direct communication on the local network

Other manufacturers, generic devices, and accounts from the standard Tuya or
Smart Life apps are outside this project's scope. A device is accepted only if
it matches the verified Green Electric product ID and data-point schema.

## Installation

[![Open this repository in HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Cappa83&repository=green-electric-hvac&category=integration)

After HACS installation and a Home Assistant restart, add the integration:

[![Add Green Electric HVAC to Home Assistant.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=green_electric)

Read [Installation](docs/INSTALLATION.md) before using the release candidate.

## Setup paths

The intended automatic setup is ADB-free:

1. Enter the account email address and numeric calling code used by the Green
   Electric app.
2. Request and enter the short-lived verification code.
3. Select a supported Green Electric air conditioner.
4. Home Assistant stores only the selected device credentials required for
   subsequent local communication.

The public HACS package contains no reusable OEM signing key. Automatic setup
therefore uses a narrow provisioning service which permits only account
verification and supported-device import. Until that endpoint is released, the
flow fails closed. Advanced manual setup remains available to users who already
possess the device ID and local key.

## Coexistence

This integration is independent and can be installed alongside other local
device integrations. It neither replaces nor modifies their files or config
entries. Do not configure the same physical Green Electric unit in two local
integrations at once, because concurrent polling and commands can interfere.

## Privacy, updates, and security

- Email address, verification code, and cloud session are used only during the
  onboarding attempt and are not written to the Home Assistant config entry.
- Device ID and local key are sensitive and must never be posted in issues or
  logs.
- HACS updates replace integration files, but keep Home Assistant config
  entries. The Green Electric profile is shipped in this repository, so no
  manual file patch is needed after updates.
- Local control does not by itself prevent the appliance from contacting its
  vendor cloud.

See [Privacy and security](docs/PRIVACY-AND-SECURITY.md), [OEM onboarding](docs/OEM-ONBOARDING.md),
and [Security policy](SECURITY.md).

## Technical origin and license

All credit for the original local-protocol foundation goes to
[make-all/tuya-local](https://github.com/make-all/tuya-local), Jason Rumney, and
its contributors. Their work made this manufacturer-specific integration
possible. The projects remain separate integrations with different
supported-device scopes and configuration domains. See
[ACKNOWLEDGEMENTS.md](ACKNOWLEDGEMENTS.md) and [LICENSE.md](LICENSE.md).

Green Electric, Tuya, Smart Life, Home Assistant, and HACS are trademarks of
their respective owners. This community project is not affiliated with or
endorsed by those companies or projects.

## Support

Use [GitHub Issues](https://github.com/Cappa83/green-electric-hvac/issues)
for reproducible Green Electric HVAC bugs. Never include credentials,
verification codes, session data, device IDs, local keys, or unredacted logs.
