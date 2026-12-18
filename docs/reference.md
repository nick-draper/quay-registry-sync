# Reference

![The job reads the main registry and adds missing tags to the backup registry](diagrams/sync.svg)

`quay-registry-sync` compares two registries and copies what the destination
is missing, with `skopeo copy --all --preserve-digests`, so digests are
identical on both and a node can pull the same image from either.

## What it does

- **Scope**: every organisation in `--orgs`, plus every organisation a
  quay-virtual-repos config names (`--proxy-config`), or an exact list of
  repositories (`--repos-file`).
- **One-way by default**: `--source` is the authority, `--dest` is brought in
  line. Missing tags are copied.
- **Adds only, never replaces.** A tag that exists on both but points at
  different images is logged as a `tag mismatch` warning with both digests and
  left alone; the run then exits 3. `--overwrite-changed` exists for a
  deliberate manual repair; the shipped CronJob does not set it.
- **Never deletes.** Tags only on the destination are logged as `extra`.
- **`--two-way`**: also copies destination-only images back to the source.
  A tag that differs is a `conflict`: reported, never overwritten.
- **`--mode compare`**: report only. Exit code 2 when the registries differ.
- Tags that are a 64-character hex digest (a common convention for images
  mirrored without a tag) are matched by name, with no manifest requests.
- Repository discovery uses the registry catalog (`/v2/_catalog`). If a
  registry does not offer one to the sync user, give `--repos-file`.
- Organisations are not created: create a new one on **both** registries.

## Flags

Each flag also reads an environment variable, shown beside it.

| Flag | Environment | Default | Meaning |
|---|---|---|---|
| `--source` | `SYNC_SOURCE` | required | registry that is the authority, for example `https://quay.apps.example.com` |
| `--dest` | `SYNC_DEST` | required | registry to bring in line, for example `https://mirror.example.com:8443` |
| `--mode` | `SYNC_MODE` | `compare` | `compare` (report only) or `sync` (copy what is missing) |
| `--orgs` | `SYNC_ORGS` | | comma-separated organisations to sync |
| `--proxy-config` | `SYNC_PROXY_CONFIG` | | a quay-virtual-repos `config.json`; every organisation under `virtualRepos` is added to `--orgs` |
| `--publish-proxy-config` | `SYNC_PUBLISH_PROXY_CONFIG` | | `org/repository:tag` on the destination; after a clean sync the `--proxy-config` file is pushed there as a one-file image. See [Publishing the proxy config](#publishing-the-proxy-config) |
| `--repos-file` | `SYNC_REPOS_FILE` | | file with one repository path per line; skips the registry catalog |
| `--two-way` | `SYNC_TWO_WAY=true` | off | also copy destination-only images back to the source |
| `--overwrite-changed` | `SYNC_OVERWRITE_CHANGED=true` | off | repoint a destination tag that differs from the source |
| `--report` | `SYNC_REPORT` | | write the JSON report to this file |
| `--ca-file` | `SYNC_CA_FILE` | | extra PEM CA bundle for the compare requests |
| `--skopeo` | `SYNC_SKOPEO` | `skopeo` | skopeo binary |
| `--concurrency` | | `8` | repositories compared in parallel |
| `--copy-concurrency` | | `2` | images copied in parallel |
| `--max-copies` | | `0` | copy at most this many images in one run (0 means no cap) |
| `--copy-timeout` | | `30m` | time limit for one image copy |
| `--insecure` | | off | allow plain HTTP and unverified TLS (tests only) |
| `--version` | | | print the version and exit |

## Publishing the proxy config

A second quay-virtual-repos proxy in front of the destination registry needs
the same virtual repository list as the first one. With
`--publish-proxy-config=platform/quay-virtual-repos-config:current` the job
carries that list across with the images:

- After a sync run in which nothing failed, was left over by `--max-copies`,
  or conflicted, the file given with `--proxy-config` is packed as a
  one-layer image holding exactly one file, `config.json`, and pushed to that
  repository on the destination. The destination login needs write there.
- The image is built the same way every time, so its digest changes only when
  the file changes. An unchanged config is not pushed again
  (`proxy config already published`).
- A run that ends with exit 3 does not publish (`proxy config not
  published`). The second proxy therefore never learns of an organisation
  before its images have arrived.
- `--mode compare` pushes nothing and logs a `difference` of kind
  `proxy-config` when a sync would publish.
- A failed push ends the run with exit 1.

This tag is the one place the job replaces a tag on the destination. Reading
it back on the other side takes skopeo and tar:

```bash
skopeo copy docker://mirror.example.com:8443/platform/quay-virtual-repos-config:current dir:/tmp/cfg
layer=$(grep -o '"layers":\[{[^]]*' /tmp/cfg/manifest.json | grep -o 'sha256:[0-9a-f]\{64\}' | head -1)
tar -xzf /tmp/cfg/${layer#sha256:} -C /tmp/cfg config.json
```

The second proxy's own `upstream` differs from the first one's, so take only
`virtualRepos` from the published file.

## Credentials

Logins come from the environment only, never from flags:

| Variable | Needs |
|---|---|
| `SYNC_SOURCE_USERNAME`, `SYNC_SOURCE_PASSWORD` | read on every synced organisation |
| `SYNC_DEST_USERNAME`, `SYNC_DEST_PASSWORD` | write and repository-create on every synced organisation |

For Quay, a robot account or an application token works. Prove each login
against its registry directly (`skopeo login`) before the first run.

## Reading the result

| Exit code | Meaning | A Kubernetes Job shows |
|---|---|---|
| 0 | registries are in sync | Complete |
| 1 | the run itself failed (login, network, bad flags) | Failed |
| 2 | `--mode compare` found differences | Failed |
| 3 | sync finished but differences remain: failed copies or tag mismatches | Failed |

The log is one JSON object per line. The last line is the `summary`, with
counts for repositories, tags compared, in sync, missing, changed, extra,
copied, failed and skipped. `--report` writes the same counts plus every
action to a file.

A `tag mismatch` line names the repository, the tag and both digests. Decide
which side is right, fix it by hand, and run the job again.
