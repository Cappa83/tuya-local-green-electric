# Repository instructions

- Product identity is **Green Electric HVAC**.
- Home Assistant domain and package are `green_electric`.
- Only Green Electric split air conditioners with product ID
  `hw50w7qvxluhslkk` are in scope.
- Do not add generic device profiles or standard consumer-app onboarding.
- Keep OEM signing material and all user-specific data out of source, tests,
  logs, documentation, and release artifacts.
- Preserve MIT attribution for the third-party local-protocol foundation without
  presenting that separate integration as this project's product identity.
- Run unit, provisioner, lint, formatting, JSON, YAML, translation, HACS, and
  hassfest validation before release.
