# quay-registry-sync

[![CI](https://github.com/nick-draper/quay-registry-sync/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/nick-draper/quay-registry-sync/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/nick-draper/quay-registry-sync?sort=semver)](https://github.com/nick-draper/quay-registry-sync/releases)
[![Go version](https://img.shields.io/github/go-mod/go-version/nick-draper/quay-registry-sync)](go.mod)
[![Dependencies: none](https://img.shields.io/badge/dependencies-standard%20library%20only-brightgreen)](docs/development.md#rules)
[![License: Apache 2.0](https://img.shields.io/badge/license-Apache%202.0-blue)](LICENSE)

**Keep a backup container registry holding the same images as the main one.**
A small job that compares two registries, organisation by organisation, and
copies what the backup is missing. It only adds: it never deletes and never
replaces a tag.

![The job reads the main registry and adds missing tags to the backup registry](docs/diagrams/sync.svg)

## Why

A disconnected cluster often has two registries: Red Hat Quay on the cluster,
and a small mirror registry on a host beside it that the cluster can still
pull from when Quay is down. That only helps if both hold the same images
under the same paths and digests. Mirroring everything twice by hand drifts.

This job closes the gap:

- **Digests are preserved.** It copies with `skopeo copy --all
  --preserve-digests`, so a node can pull the same image by digest from either
  registry.
- **Adds only.** A tag that exists on both sides but points at different
  images is flagged as a `tag mismatch` and left alone. The run then fails, so
  a person decides which side is right.
- **Never deletes.** Tags only the backup has are reported and kept.
- **Compare mode.** Report what differs without copying anything.
- **No dependencies.** Go standard library plus the `skopeo` binary; builds in
  a disconnected environment.

## Quick start

See it work on a laptop, with no Quay and no cluster. This starts two
throwaway registries, pushes two small images to the first and syncs them to
the second (needs Go, skopeo and docker or podman):

```bash
git clone https://github.com/nick-draper/quay-registry-sync
cd quay-registry-sync
make e2e
```

Against your own registries:

```bash
export SYNC_SOURCE_USERNAME=reader SYNC_SOURCE_PASSWORD=...
export SYNC_DEST_USERNAME=writer   SYNC_DEST_PASSWORD=...

# what would be copied, without copying
quay-registry-sync --mode compare \
  --source https://quay.apps.example.com --dest https://mirror.example.com:8443 \
  --orgs redhat-operators-4.21,redhat-operators-4.20

# copy what the destination is missing
quay-registry-sync --mode sync \
  --source https://quay.apps.example.com --dest https://mirror.example.com:8443 \
  --orgs redhat-operators-4.21,redhat-operators-4.20 --report report.json
```

To mirror the whole registry, use `--all-orgs` in place of `--orgs`: every
repository the source login can read is synced, organisations added later
included.

| Exit code | Meaning |
|---|---|
| 0 | the registries are in sync, or everything missing was copied |
| 1 | the run itself failed (login, network, bad flags) |
| 2 | `--mode compare` found differences |
| 3 | sync finished but differences remain: failed copies, tag mismatches, images left over by `--max-copies`, or a run that was stopped |

## Install

Images are published for each release, by exact version (there is no `latest`):

```
ghcr.io/nick-draper/quay-registry-sync:1.2.0
```

On OpenShift it runs as a weekly CronJob that you can also start by hand:

```bash
oc apply -k deploy/cluster/overlays/standalone
```

The [install guide](docs/install-openshift.md) goes step by step: logins,
a compare run first, a large first fill, and what to expect from the alerts.

## With quay-virtual-repos

[quay-virtual-repos](https://github.com/nick-draper/quay-virtual-repos) is a
proxy that serves several Quay organisations as one repository path. The two
projects are independent, but they fit together: give this job the proxy's
config file with `--proxy-config` and it syncs every organisation the proxy
serves, so adding a version to the proxy is the only edit. Add `--all-orgs`
to sync everything else on the registry as well.
`deploy/cluster/overlays/with-quay-virtual-repos` is set up that way.

A second proxy in front of the destination registry can follow the first one:
with `--publish-proxy-config` the job also pushes that config file to the
destination as a one-file image after each clean sync. See
[Publishing the proxy config](docs/reference.md#publishing-the-proxy-config).

## Documentation

| | |
|---|---|
| [Reference](docs/reference.md) | What it compares, every flag, credentials, the report, log messages, reading the result |
| [Install on OpenShift](docs/install-openshift.md) | Image, logins, the CronJob, a compare run first, a large first fill, jobs started by hand, alerts |
| [Development](docs/development.md) | Layout, tests, build, rules |
| [Releasing](docs/releasing.md) | How a release is made and verified |

## Repository layout

```
build/       Containerfile and the base image tag check
cmd/         entry point: flags, report, exit codes
internal/    registry client, compare and copy planning, skopeo runner
deploy/      Kustomize base, components and overlays for OpenShift
docs/        guides and the diagram
test/        end-to-end test and the manifest checks
```

## Status

| Part | Tested how |
|---|---|
| Compare, copy planning, add-only rule, token login | Unit tests against fake registries, with the race detector |
| The binary end to end | `make e2e`: two real registries and real skopeo, in CI on every pull request |
| Against Red Hat Quay | Version 1.1.1 has run between a Red Hat Quay on OpenShift and a mirror registry (Quay 3.12), with application tokens on both sides: the catalog listing, a compare of 489 repositories and 1,770 tags, and the first copies of a sync all worked. `--all-orgs` (1.2.0) has not yet run against a real Quay. Not part of CI, where the token login is tested against a fake |
| Publishing the proxy config | End-to-end test with two plain registries in CI; not yet seen pushing to a real Quay |
| CronJob | Jobs started by hand from it have run on OpenShift 4.20, in compare and in sync mode. The weekly schedule has not been left to run |
| Alert rules | Render with Kustomize and pass the manifest checks; not yet seen firing |
| Image build | In CI, and inside a disconnected environment from mirrored base images |

## Things to know

- Organisations are not created. Create a new organisation on **both**
  registries before the first sync.
- On Quay, an application token works for both logins. Its user name is the
  literal `$app`.
- Compare before the first sync, and read
  [a large first fill](docs/install-openshift.md#a-large-first-fill) before
  filling an empty registry: a job stops after 12 hours unless you raise the
  limit.
- A job started by hand belongs to the CronJob. It counts for the history
  limits and for both alerts
  ([details](docs/install-openshift.md#7-jobs-started-by-hand-belong-to-the-cronjob)).
- Repository discovery uses the registry catalog (`/v2/_catalog`). If a
  registry does not offer one to the sync user, pass `--repos-file`.
- The destination login needs write and repository-create on every synced
  organisation; the source login needs read.
- This is an independent project. It is not affiliated with, endorsed by or
  supported by Red Hat.

## Licence

[Apache 2.0](LICENSE).
