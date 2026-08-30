# Installation

## Current status

Green Electric HVAC is release-candidate software. It supports only the
verified Green Electric split-air-conditioner profile with product ID
`hw50w7qvxluhslkk`. Automatic account onboarding is not usable until the public
provisioning endpoint is deployed and approved.

## Install through HACS

1. Create a current Home Assistant backup.
2. Add this repository as a custom HACS integration:

   [![Open this repository in HACS.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=Cappa83&repository=green-electric-hvac&category=integration)

3. Download **Green Electric HVAC** and restart Home Assistant.
4. Add the integration:

   [![Add Green Electric HVAC to Home Assistant.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=green_electric)

## Automatic setup

When the provisioning endpoint is released, choose **Green Electric account**,
enter the email address and numeric calling code used in the Green Electric
manufacturer app, then enter the received verification code. The flow lists
only devices with the supported product ID.

Account email, verification code, and cloud session are not stored in the Home
Assistant config entry. The service returns only the selected device material
required for local communication.

## Manual setup

Until automatic onboarding is released, choose **Manual setup** only if the
device ID, local key, protocol version, and local network address are already
known. These values are device credentials; do not post them in public issues.

## Coexistence and existing devices

The integration domain is `green_electric`. It can coexist with other local
device integrations because it has its own package and config entries. Existing
entries from another integration are not silently adopted or modified.

A deliberate migration tool will be required to transfer an already configured
unit while preserving entity history and automations. Until that migration has
been tested and released, keep the existing entry active and do not configure
the same physical unit twice.

## Updates and rollback

HACS updates the files under `custom_components/green_electric` and preserves
Home Assistant config entries. Read the release notes and create a backup before
upgrading a release candidate. To roll back, select the previous repository
release in HACS, restart Home Assistant, and restore the backup if that release
cannot read a newer config-entry format.
