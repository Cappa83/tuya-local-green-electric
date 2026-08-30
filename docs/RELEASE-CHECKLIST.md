# Release checklist

Every item applies to the exact release commit.

## Scope and product identity

- [ ] Name is **Green Electric HVAC** everywhere visible to users.
- [ ] Home Assistant domain is `green_electric`.
- [ ] Only product ID `hw50w7qvxluhslkk` and its verified schema are shipped.
- [ ] Generic devices and standard consumer-app accounts are not implied to work.
- [ ] Technical-origin and MIT attribution remain present without presenting
      the upstream project as the product identity.

## Security and privacy

- [ ] Full tree and history contain no private account, network, device, key,
      session, application-secret, APK, or packet-capture data.
- [ ] Logs and diagnostics redact sensitive fields.
- [ ] Dependencies and licenses are reviewed.
- [ ] Private vulnerability reporting is enabled.
- [ ] Provisioning has TLS, operation allow-listing, product filtering, short
      expiry, rate limits, redacted logs, deletion, secret rotation, and an
      operator/privacy disclosure.

## Compatibility

- [ ] Minimum Home Assistant and HACS versions are accurate.
- [ ] Manifest version matches the release tag.
- [ ] Fresh install, restart, reload, reauthentication, and re-pairing pass.
- [ ] Upgrade and rollback paths are tested and documented.
- [ ] Existing entries under other integration domains remain untouched.

## Validation

- [ ] HACS validation and hassfest pass.
- [ ] Unit and integration tests pass on supported Home Assistant versions.
- [ ] Lint, formatting, JSON, YAML, and translation checks pass.
- [ ] Profile tests cover product matching and every exposed entity.
- [ ] Provisioner expiry, rejection, redaction, and unsupported-product tests pass.

## Documentation and release

- [ ] HACS and setup buttons point to `green_electric` and the final repository.
- [ ] English and German setup text matches the implemented flow.
- [ ] Repository name, description, topics, issue templates, and artwork identify
      only Green Electric HVAC.
- [ ] Release notes disclose limitations, data transfers, migration, and rollback.
- [ ] Exact release commit is merged, tagged, and published as a GitHub release.
- [ ] Published archive is scanned for secrets and installed once through HACS.
