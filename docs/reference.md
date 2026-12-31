# Reference

![The job reads the main registry and adds missing tags to the backup registry](diagrams/sync.svg)

`quay-registry-sync` compares two registries and copies what the destination
is missing, with `skopeo copy --all --preserve-digests`, so digests are
identical on both and a node can pull the same image from either.

## What it does

- **Scope**: every organisation in `--orgs`, plus every organisation a
  quay-virtual-repos config names (`--proxy-config`), or an exact list of
  repositories (`--repos-file`), or everything (`--all-orgs`). See
  [Syncing every organisation](#syncing-every-organisation).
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
  registry does not offer one to the sync user, give `--repos-file`. The
  catalog lists only what the login can see, so a repository the source login
  cannot read is not compared. On Quay the catalog is read with a plain login
  token, because Quay refuses the catalog scope with status 400.
- Organisations are not created: create a new one on **both** registries.
- Each copy is retried up to three times by skopeo and may take up to
  `--copy-timeout`.

## Flags

Each flag also reads an environment variable, shown beside it.

| Flag | Environment | Default | Meaning |
|---|---|---|---|
| `--source` | `SYNC_SOURCE` | required | registry that is the authority, for example `https://quay.apps.example.com` |
| `--dest` | `SYNC_DEST` | required | registry to bring in line, for example `https://mirror.example.com:8443` |
| `--mode` | `SYNC_MODE` | `compare` | `compare` (report only) or `sync` (copy what is missing) |
| `--orgs` | `SYNC_ORGS` | | comma-separated organisations to sync |
| `--all-orgs` | `SYNC_ALL_ORGS=true` | off | sync every repository the source login can read, whatever `--orgs` and `--proxy-config` name. Not together with `--repos-file` |
| `--proxy-config` | `SYNC_PROXY_CONFIG` | | a quay-virtual-repos `config.json`; every organisation under `virtualRepos` is added to `--orgs` |
| `--publish-proxy-config` | `SYNC_PUBLISH_PROXY_CONFIG` | | `org/repository:tag` on the destination; after a sync that completed every organisation it names, the `--proxy-config` file is pushed there as a one-file image. See [Publishing the proxy config](#publishing-the-proxy-config) |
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

## Syncing every organisation

With `--all-orgs` the source catalog decides what is synced, not a list. An
organisation created later is picked up by the next run with no change of
settings. `--proxy-config` can still be given, and is still needed for
`--publish-proxy-config`, but it no longer limits the scope.

- **Everything means everything the source login can read.** The catalog leaves
  out a repository the login has no access to, and the job cannot report what
  it cannot see. Give the login read on every new organisation. A run that
  finds no repositories at all fails.
- **Personal repositories** (under a user name instead of an organisation) are
  included when the login can read them.
- **The destination needs every organisation too**, created beforehand with
  write for the destination login. Until then its images are logged as
  `copy failed` and the run exits 3, while the other organisations are copied.
- **Space**: the destination must hold everything on the source. Run
  `--mode compare` first and read `missing`.
- `summary` and `comparing` count the repositories found. `comparing` also
  lists the organisations, which is the quickest check that one is covered.

## Publishing the proxy config

![After a clean sync the job pushes the proxy config to the backup registry as a one-file image, and a job beside the second proxy reads it back](diagrams/publish.svg)

A second quay-virtual-repos proxy in front of the destination registry needs
the same virtual repository list as the first one. With
`--publish-proxy-config=platform/quay-virtual-repos-config:current` the job
carries that list across with the images:

- After a sync run that left no image of an organisation in the config
  failed, over `--max-copies`, mismatched or in conflict, the file given with `--proxy-config` is packed as a
  one-layer image holding exactly one file, `config.json`, and pushed to that
  repository on the destination. The destination login needs write there.
- The image is built the same way every time, so its digest changes only when
  the file changes. An unchanged config is not pushed again
  (`proxy config already published`).
- Otherwise the run does not publish (`proxy config not published`). Images
  left over in organisations the config does not name (from `--orgs` or
  `--all-orgs`) make the run exit 3 but do not hold the config back. The second proxy therefore never learns of an organisation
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
`virtualRepos` from the published file. This project does not ship the job
that reads the config back: run the commands above from a timer on the second
proxy's host, with a login that can read that one repository. Until the first
clean sync has published, reading the tag answers `unauthorized`, which is how
Quay reports a repository that does not exist yet.

Create the organisation of that repository on the destination before the
first sync, like any other, and give the destination login write there.

## Credentials

Logins come from the environment only, never from flags:

| Variable | Needs |
|---|---|
| `SYNC_SOURCE_USERNAME`, `SYNC_SOURCE_PASSWORD` | read on every synced organisation |
| `SYNC_DEST_USERNAME`, `SYNC_DEST_PASSWORD` | write and repository-create on every synced organisation |

For Quay, a robot account or an application token works. With an application
token the user name is the literal `$app` and the password is the token. Runs
between two Quay registries have used application tokens on both sides. What
each login needs in Quay is in the
[install guide](install-openshift.md#2-logins). Prove each login against its
registry directly (`skopeo login`) before the first run.

## Reading the result

| Exit code | Meaning | A Kubernetes Job shows |
|---|---|---|
| 0 | registries are in sync | Complete |
| 1 | the run itself failed (login, network, bad flags) | Failed |
| 2 | `--mode compare` found differences | Failed |
| 3 | sync finished but differences remain: failed copies, tag mismatches, images left over by `--max-copies`, or a run that was stopped | Failed |

The shipped Job retries once (`backoffLimit: 1`), so a run that ends with
an error code is run a second time before the Job shows Failed.

The log is one JSON object per line, with the message in `msg`:

| `msg` | Level | Meaning |
|---|---|---|
| `comparing` | INFO | The start of a run: both registries, the organisations and the number of repositories found |
| `copied` | INFO | One image was copied. Carries `repo`, `tag` and `seconds` |
| `copy failed` | ERROR | One image could not be copied after skopeo's retries. `err` holds the last line of skopeo's error |
| `difference` | INFO | Something differs and this run did not copy it. `kind` is `missing`, `extra` or `proxy-config`, and `note` says why, for example `over --max-copies for this run` |
| `tag mismatch` | WARN | A tag points at different images on the two registries. Carries both digests. Never repaired by the job |
| `summary` | INFO | The counts of the run, as below |
| `proxy config published` | INFO | The proxy config was pushed |
| `proxy config already published` | INFO | The destination already holds this config |
| `proxy config not published` | WARN or ERROR | WARN: the run left images of an organisation in the config uncopied or in conflict. ERROR: the push failed |
| `run failed` | ERROR | The run stopped with exit code 1. `err` holds the reason |

The `summary` line carries these counts. `--report` writes the same counts
plus every action to a file.

| Field | Meaning |
|---|---|
| `repos`, `tagsCompared` | Repositories and tags looked at |
| `inSync` | Tags that are the same on both registries |
| `missing` | Tags the destination does not have. This is what a sync copies |
| `changed` | Tags that point at different images (tag mismatches) |
| `extraOnDest` | Tags only the destination has. Reported and left alone |
| `conflicts` | With `--two-way`: tags that differ and are never overwritten |
| `copied`, `failed`, `skipped` | What a sync run did. `skipped` counts tag mismatches, images over `--max-copies`, and images not reached when the run was stopped |
| `seconds` | Length of the run |

To watch a run without the `difference` lines:

```bash
oc logs -n quay-registry-sync -f job/JOB \
  | grep -E '"msg":"(summary|copied|copy failed|proxy config[^"]*|run failed)"' | cut -c1-300
```

A `tag mismatch` line names the repository, the tag and both digests. Decide
which side is right, fix it by hand, and run the job again.

`extraOnDest` is not an error. One possible cause is an earlier copy made by
hand under another tag name. The job then copies the image again under the
source's tag name and leaves the old tag in place.

Common errors from Quay:

| Error | Cause |
|---|---|
| `token request status 400` in version 1.1.0 or older | Quay refuses the catalog scope. Fixed in 1.1.1 |
| `login refused for user` | Wrong user name or secret. An application token needs the user name `$app` |
| `authentication required` in a `copy failed` line | Seen when the organisation does not exist on the destination. Also check that the destination login is in a team with the Creator role and Write |
| A repository that exists is never compared | The source login cannot read it, so the catalog does not list it |
| `organisation has no repositories on the source` (a warning) | An organisation named in `--orgs` or in the proxy config has no repository in the source's list. It is empty, or the source login cannot read it. The `summary` line counts these as `orgsWithoutRepos`, and the report lists them. The run's exit code does not change |
| `next page link names another host` | The registry's answer points to its next page under another host name, so the list cannot be read to its end. The run stops, because a shorter list would leave repositories or tags out. Use the registry's own host name in `--source` and `--dest` |
| `token request status 503` (or 502, 429) | The registry's token endpoint did not answer. The request is tried four times over about seven seconds before the run stops |
