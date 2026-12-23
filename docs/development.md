# Development

## Layout

```
cmd/quay-registry-sync/    flags, organisation list, report, exit codes
internal/regsync/          registry client (token login, catalog, tags, digests),
                           compare and copy planning, skopeo runner
build/                     Containerfile, base image tag check
deploy/cluster/base/       CronJob, ServiceAccount, CA bundle ConfigMap
deploy/cluster/components/ opt-in parts: monitoring (alert rules), proxy-config
deploy/cluster/overlays/   standalone and with-quay-virtual-repos: your values go here
test/e2e/e2e.sh            end-to-end test
test/check-manifests.sh    manifest file rules
docs/diagrams/diagrams.py  draws docs/diagrams/sync.svg
```

## Tasks

```bash
make help         # list every task
make test         # unit tests with the race detector
make lint         # gofmt, vet, standard-library check, shellcheck, manifests
make e2e          # two real registries and real skopeo
make check        # all of the above
make image        # build the image (needs access to the UBI base images)
```

## Tests

| Level | What it proves | Run |
|---|---|---|
| Unit | Compare, copy planning, add-only and two-way rules, the copy cap, token login against a fake registry, reading a proxy config | `make test` (also run inside every image build) |
| End to end | The real binary between two real registries with real skopeo: compare, copy, identical digests, tag mismatch, destination-only tags, exit codes | `make e2e` ([`test/e2e/e2e.sh`](../test/e2e/e2e.sh)) |

The end-to-end test uses plain registries with no login, so the token login
is covered by the unit tests only.

CI (`.github/workflows/ci.yml`) runs lint, unit tests with coverage (the total
is shown in the job summary and must stay above a floor), the end-to-end test
and an image build on every pull request.

## Rules

- The Go code imports only the standard library (`make deps-check`), so it
  builds in a disconnected environment with no module downloads.
- Images, tools and actions are pinned; nothing uses `latest`.
- The job only adds. It never deletes, and never replaces a tag unless
  `--overwrite-changed` is given by hand.
- Manifests hold one object per file, with a `---` header and a `...` footer,
  at `<root>/<section>/<group>/<kind>/<kind>-<name>.yaml` under
  `deploy/cluster`. `make manifests` checks this.
- No real host names, organisation names, accounts or credentials. Use
  `example.com` names.

## Build

| Component | Pinned to | Where |
|---|---|---|
| Base image registry | `registry.access.redhat.com/ubi9` (in a disconnected environment pass `--build-arg BASE_REGISTRY=<your registry>/ubi9`) | `ARG BASE_REGISTRY` in `build/Containerfile` |
| Builder image | `ubi9/go-toolset:1.27.4-1797222830` | `ARG GO_TOOLSET_TAG` |
| Runtime image | `ubi9/skopeo:9.9-1797341472` | `ARG SKOPEO_TAG` |
| Go toolchain | `go1.27.4` (`GOTOOLCHAIN=local`, never downloads) | `toolchain` line in `go.mod` |
| Release version | `1.2.0` | `ARG APP_VERSION`; `VERSION` in the `Makefile`; `images:` in the `kustomization.yaml` files |

`go vet` and all unit tests run inside the build, so a failing test stops it:

```bash
./build/check-base-tags.sh          # pinned vs newest tags; bump the ARGs if newer
podman build --platform linux/amd64 \
  -t mirror.example.com:8443/platform/quay-registry-sync:1.2.0 -f build/Containerfile .
podman run --rm mirror.example.com:8443/platform/quay-registry-sync:1.2.0 --version   # 1.2.0
```

In a disconnected environment, mirror the two base images under their pinned
tags first and name that registry in the build. This has been done from a
workspace container on OpenShift, with only the source carried in:

```bash
podman build --platform linux/amd64 --authfile AUTHFILE \
  --build-arg BASE_REGISTRY=mirror.example.com:8443/ubi/ubi9 --build-arg APP_VERSION=1.2.0 \
  -t mirror.example.com:8443/platform/quay-registry-sync:1.2.0 -f build/Containerfile .
podman push --authfile AUTHFILE mirror.example.com:8443/platform/quay-registry-sync:1.2.0
```

Where `podman run` cannot start a container, for example inside such a
workspace, read the version from the image label instead:

```bash
skopeo inspect --authfile AUTHFILE --format '{{.Digest}} {{.Labels.version}}' \
  docker://mirror.example.com:8443/platform/quay-registry-sync:1.2.0
```

## Diagrams

`docs/diagrams/sync.svg` and `docs/diagrams/publish.svg` are drawn by
`docs/diagrams/diagrams.py` (standard library Python). Edit the script, run
`make diagrams` and commit the script and the SVG files.

The script checks its own layout: it fails when cards overlap, a label sits on
a card or an arrowhead, a connector runs through a card, or text does not fit
its card.
