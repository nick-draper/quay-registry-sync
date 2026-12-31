# Changelog

All notable changes to this project are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Fixed

- A 5xx, a 429 or no answer from the token endpoint is tried again, like the
  same answer to the registry request itself. One such answer during a long
  run failed the whole run.
- A next-page link that cannot be followed stops the run. It was left out,
  which cut the catalog or a tag list short without a word, so the run
  compared a part of the registry and could end as in sync.
- An organisation that was asked for (`--orgs`, or the proxy config) and has
  no repository in the source's list is named in a warning, counted in the
  `summary` line as `orgsWithoutRepos` and listed in the report. The catalog
  lists only what the source login can read, so such an organisation was
  skipped in silence.

## [1.2.0] - not yet released

### Added

- `--all-orgs` (`SYNC_ALL_ORGS=true`): sync every repository the source login
  can read, whatever `--orgs` and `--proxy-config` name. The report has a new
  field `allOrgs`, and its `orgs` field lists the organisations found.

### Changed

- `--publish-proxy-config` publishes when every organisation the config names
  is complete. Images left uncopied in other organisations still make the run
  exit 3, but no longer hold the config back.

## [1.1.1] - not yet released

### Fixed

- Listing repositories on Quay. The tool asked the token endpoint for the
  scope `registry:catalog:*`, which Quay rejects with 400, so every run that
  discovers repositories from `--orgs` or `--proxy-config` stopped with
  `token request status 400`. When the scope is refused the catalog is now
  listed with a plain login token, which is what Quay expects.

### Changed

- Docs, after the first runs between two real Quay registries on OpenShift
  4.20. The install guide now covers the Quay team roles and application
  tokens for the two logins, a compare run before the first sync, a large
  first fill (throttles, a capped trial run, the 12 hour job limit and how to
  extend a running job), and how a job started by hand counts for the
  CronJob's history limits and for both alerts, and has a tested overlay for
  sites that prefix every object name. The reference lists the log
  messages, the summary counts and common errors from Quay, and has a second
  diagram, `docs/diagrams/publish.svg`, of how the proxy config travels.
  Comments in the CronJob manifest say the same; no object changes.
- Docs: the two login checks in the install guide are now two blocks, so a
  pasted block cannot feed the second command to the first one's password
  prompt, and the guide says why a token login is safer than a password on
  Quay.

## [1.1.0] - not yet released

### Added

- `--publish-proxy-config` (`SYNC_PUBLISH_PROXY_CONFIG`): after a clean sync
  the `--proxy-config` file is pushed to the destination as a one-file image,
  so a second quay-virtual-repos proxy can follow the first one's virtual
  repository list. Not pushed after a run that left images uncopied or in
  conflict, and not pushed again while the file is unchanged.

## [1.0.0] - not yet released

First release as its own project. The code was developed as the sync job of
[quay-virtual-repos](https://github.com/nick-draper/quay-virtual-repos) and
moved here unchanged in behaviour.

### Added

- `quay-registry-sync`: compares two registries and copies what the
  destination is missing with `skopeo copy --all --preserve-digests`. Adds
  only; tag mismatches are flagged and never replaced; nothing is deleted.
- Compare mode, two-way mode, a copy cap, a JSON report and exit codes
  0, 1, 2 and 3.
- Kustomize deployment for OpenShift: a base, a monitoring component (two
  alert rules), a proxy-config component, and the overlays `standalone` and
  `with-quay-virtual-repos`.
- End-to-end test with two real registries and real skopeo.
- CI and release workflows; the release image is signed and carries an SBOM
  and build provenance.

### Changed, compared with the job inside quay-virtual-repos

- The binary is `quay-registry-sync` (was `quay-virtual-repos-sync`) and has
  its own image (was part of the `quay-virtual-repos-tools` image).
- `--namespaces` and `SYNC_NAMESPACES` are now `--orgs` and `SYNC_ORGS`.
- `--vrepo-config` and `SYNC_VREPO_CONFIG` are now `--proxy-config` and
  `SYNC_PROXY_CONFIG`. Only the `virtualRepos` key of the file is read, so
  the proxy can add settings without breaking the sync.
- The report's `namespaces` field is now `orgs`.
- Objects are named `quay-registry-sync`, `quay-registry-sync-service-account`,
  `quay-registry-sync-trusted-ca-config-map`, `quay-registry-sync-prometheus-rule`
  and the Secret is `quay-registry-sync-credentials`.
- Hand-run jobs should be named `quay-registry-sync-manual-<time>` so the
  `RegistrySyncFailed` alert matches them.

[Unreleased]: https://github.com/nick-draper/quay-registry-sync/compare/v1.1.0...HEAD
[1.1.0]: https://github.com/nick-draper/quay-registry-sync/compare/v1.0.0...v1.1.0
[1.0.0]: https://github.com/nick-draper/quay-registry-sync/releases/tag/v1.0.0
