# Install on OpenShift

The job runs as a CronJob, weekly, and can be started by hand at any time.

> **Status.** Jobs started by hand from this CronJob have run on OpenShift
> 4.20 between two Quay registries: a compare run and sync runs, with a site
> overlay on top of `overlays/with-quay-virtual-repos`. The weekly schedule
> and the alert rules have not been left to run yet, and
> `--publish-proxy-config` has not yet been seen pushing to a real Quay. Read
> what you apply.

- [1. Image](#1-image)
- [2. Logins](#2-logins)
- [3. Choose an overlay and set your values](#3-choose-an-overlay-and-set-your-values)
- [4. Secrets, then apply](#4-secrets-then-apply)
- [5. Compare first](#5-compare-first)
- [6. First sync](#6-first-sync)
- [7. Jobs started by hand belong to the CronJob](#7-jobs-started-by-hand-belong-to-the-cronjob)
- [8. Alerts](#8-alerts)

## 1. Image

Copy the image to a registry the job can still reach when the source registry
is down (normally the backup registry itself):

```bash
skopeo copy --all --preserve-digests \
  docker://ghcr.io/nick-draper/quay-registry-sync:1.2.0 \
  docker://mirror.example.com:8443/platform/quay-registry-sync:1.2.0
```

To build it yourself, including in a disconnected environment, see
[development](development.md#build).

## 2. Logins

Two logins: one that can read every organisation on the source, one that can
write and create repositories on the destination. Create each organisation on
the destination first. The job does not create organisations, and Quay does
not create one on a push unless `CREATE_NAMESPACE_ON_PUSH` is set: the push
fails with `authentication required`.

On Quay each login needs this in every synced organisation:

| Login | Team role | Default permission | On repositories that already exist |
|---|---|---|---|
| Source | Member | Read | Read |
| Destination | **Creator** (a plain member cannot create repositories) | Write | Write |

A default permission only covers repositories created after it, which is why
the last column is needed for an organisation that already holds images.

An application token suits both logins. It is made under the account's
**Account Settings**, it keeps working when the password changes, and it can
be revoked by itself. Its user name is the literal `$app`: keep it in single
quotes so the shell does not expand it. A Quay that signs users in through
OIDC gives them no password, so there an application token or a robot account
is the only choice.

A token has one more advantage on a Quay that keeps its own passwords. Quay
counts failed password logins per account, and after each one it refuses
every password login for that account for a time that grows with each
failure, the right password included (it answers `429`). One client with an
old password can so keep a service account closed. Logins with an
application token or a robot token are not counted and not refused in this
way (read in the Quay 3.12 source).

The catalog lists what a login can see. A repository the source login cannot
read is therefore not compared at all, and nothing reports it.

Prove both logins before going further, with the exact user name and secret
that will go into the Secret:

```bash
skopeo login -u '$app' quay.apps.example.com
```

Paste the token at the `Password:` prompt. Then, as a paste of its own:

```bash
skopeo login -u '$app' mirror.example.com:8443
```

A command that asks a question is the last line of its block in these
guides. Many server terminals hand a pasted block to the shell one line at a
time, and a waiting prompt then takes the next pasted line as its answer.

## 3. Choose an overlay and set your values

```
deploy/cluster/
  base/                              the CronJob, its ServiceAccount and CA bundle
  components/monitoring/             alert rules (opt in)
  components/proxy-config/           read the organisation list from a quay-virtual-repos config (opt in)
  overlays/standalone/               own namespace, organisations listed in SYNC_ORGS
  overlays/with-quay-virtual-repos/  in the proxy's namespace, organisations from its config
```

In the overlay you chose, edit:

| File | Set |
|---|---|
| `kustomization.yaml` | `images:` to where you put the image, exact tag; `namespace:` in the proxy overlay |
| `patches/workload/cron-job/cron-job-quay-registry-sync.yaml` | `SYNC_SOURCE`, `SYNC_DEST`, `SYNC_ORGS` |

To mirror the whole registry instead of a list, add this to `env` in the same
patch. It works in both overlays:

```yaml
                - name: SYNC_ALL_ORGS
                  value: "true"
```

Both logins then need access to every organisation, new ones included. Read
[Syncing every organisation](reference.md#syncing-every-organisation) first.

`--concurrency`, `--copy-concurrency` and `--max-copies` are flags only, with
no environment variable. To change one, give the container's `args` in the
same patch file. `args` is a plain list, so repeat it in full, including
`--proxy-config` when the proxy-config component is in use:

```yaml
          containers:
            - name: sync
              args:
                - --mode=sync
                - --report=/tmp/report.json
                - --concurrency=2
                - --copy-concurrency=1
                - --max-copies=0
                - --proxy-config=/etc/quay-virtual-repos/config.json
```

To keep the schedule off until the first sync is done, add
`spec.suspend: true` to the same patch. A suspended CronJob can still be
started by hand.

### A name prefix for every object

If your site wants a prefix on every object name, add one more overlay on top
of the one you chose and apply that one instead. Kustomize renames the
objects, but not the proxy's ConfigMap that the job mounts, because that
belongs to the proxy's overlay, and not the names inside the two alert
expressions. This example uses `acme-` on top of
`overlays/with-quay-virtual-repos`, beside a proxy deployed with the same
prefix; it rendered correctly with Kustomize 5.7.1.

```yaml
---
# deploy/cluster/overlays/acme/kustomization.yaml
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization

namespace: acme-quay-virtual-repos
namePrefix: acme-

resources:
  - ../with-quay-virtual-repos

patches:
  # The proxy's ConfigMap belongs to the proxy's overlay, so give its new name.
  - target:
      kind: CronJob
      name: quay-registry-sync
    patch: |-
      apiVersion: batch/v1
      kind: CronJob
      metadata:
        name: quay-registry-sync
      spec:
        jobTemplate:
          spec:
            template:
              spec:
                volumes:
                  - name: proxy-config
                    configMap:
                      name: acme-quay-virtual-repos-config
  # Both alerts match on the names of the CronJob and its jobs.
  - target:
      kind: PrometheusRule
      name: quay-registry-sync-prometheus-rule
    patch: |-
      - op: test
        path: /spec/groups/0/rules/0/alert
        value: RegistrySyncFailed
      - op: replace
        path: /spec/groups/0/rules/0/expr
        value: kube_job_failed{job_name=~"acme-quay-registry-sync-.*"} > 0
      - op: test
        path: /spec/groups/0/rules/1/alert
        value: RegistrySyncStale
      - op: replace
        path: /spec/groups/0/rules/1/expr
        value: time() - kube_cronjob_status_last_successful_time{cronjob="acme-quay-registry-sync"} > 691200
...
```

The Secrets of step 4 are made by hand, so they keep the names the manifests
refer to unless you patch those references too. With a prefix, the CronJob in
every command below is `acme-quay-registry-sync`, and a job started by hand
must be named `acme-quay-registry-sync-manual-...` for the failure alert to
match it.

## 4. Secrets, then apply

Use the namespace of your overlay (`quay-registry-sync`, or the proxy's).

```bash
NS=quay-registry-sync
oc kustomize deploy/cluster/overlays/standalone | less      # read it first
oc apply -k deploy/cluster/overlays/standalone

# pull secret for the job's own image
oc create secret docker-registry mirror-registry-pull -n $NS \
  --docker-server=mirror.example.com:8443 \
  --docker-username='REPLACE' --docker-password='REPLACE'

# the two registry logins
oc create secret generic quay-registry-sync-credentials -n $NS \
  --from-literal=source-username='REPLACE' --from-literal=source-password='REPLACE' \
  --from-literal=dest-username='REPLACE'   --from-literal=dest-password='REPLACE'
```

With application tokens both user names are `'$app'`, in single quotes, and
the passwords are the tokens.

## 5. Compare first

A compare run copies nothing and shows how much a sync would copy. Make a
one-off job from the CronJob with the mode changed. Keep the
`quay-registry-sync-` prefix on the job name, because the
`RegistrySyncFailed` alert matches on it.

```bash
JOB=quay-registry-sync-manual-$(date +%s)
oc create job -n $NS --from=cronjob/quay-registry-sync $JOB --dry-run=client -o yaml \
  | sed 's/--mode=sync/--mode=compare/; s/backoffLimit: 1/backoffLimit: 0/' | oc apply -f -
oc wait -n $NS --for=condition=Ready pod -l job-name=$JOB --timeout=120s
oc logs -n $NS -f job/$JOB | tail -40
```

The last line is the `summary`. `missing` is the number of images a sync
would copy, `changed` the number of tag mismatches, and `extraOnDest` the
tags only the destination has. As a guide, comparing 489 repositories and
1,770 tags between two Quay registries took 48 seconds with
`--concurrency=2`.

A compare run that finds differences ends with exit code 2, so its job shows
Failed. Delete it when you have read it, or the `RegistrySyncFailed` alert
stays on:

```bash
oc delete job -n $NS $JOB
```

## 6. First sync

Do not wait for the schedule:

```bash
JOB=quay-registry-sync-manual-$(date +%s)
oc create job -n $NS --from=cronjob/quay-registry-sync $JOB
oc wait -n $NS --for=condition=Ready pod -l job-name=$JOB --timeout=120s
oc logs -n $NS -f job/$JOB \
  | grep -E '"msg":"(summary|copied|copy failed|proxy config[^"]*|run failed)"' | cut -c1-300
```

One `copied` line is written per image. The last line is the `summary`:
`failed: 0`, `skipped: 0` and a Complete job mean the registries match. Exit
codes and log messages are in the [reference](reference.md#reading-the-result).

Run it the same way after each mirroring session.

### A large first fill

The first sync of a registry that already holds many images is different
from the weekly run that follows. Plan for it:

| Topic | What to know |
|---|---|
| Space | Check the destination has room for everything the source holds before you start |
| Load | Each copy is one `skopeo copy --all --preserve-digests`, `--copy-concurrency` at a time. For a small destination, such as a single-worker Quay, start with `--copy-concurrency=1` and `--concurrency=2` |
| A shared host | If the destination registry runs in a container on a host it shares with other services, give that container a memory and CPU limit before the first fill |
| A trial run | `--max-copies=N` copies N images and stops. Images are then left over, so the run exits 3. The Job retries once (`backoffLimit: 1`), which copies up to another N, and shows Failed if images are still left over. That is the expected end of a capped run. Delete the job afterwards |
| Time limit | A job may run for 12 hours (`activeDeadlineSeconds: 43200`), counted from its start and across the retry. After that it ends Failed with reason `DeadlineExceeded` |
| Stopping | `oc delete job -n $NS $JOB`. The job only adds, so images already copied stay and the next run carries on from there |

Hitting the time limit loses nothing, because the next run continues. To let
a running job go on for longer, raise its limit (here to 24 hours):

```bash
oc get job -n $NS $JOB -o jsonpath='{"started "}{.status.startTime}{"  limit in seconds "}{.spec.activeDeadlineSeconds}{"\n"}'
oc patch job -n $NS $JOB --type merge -p '{"spec":{"activeDeadlineSeconds":86400}}'
```

Kubernetes 1.33 allows this field to change on a running Job. The patch has
not yet been tried by this project on a live cluster. To change the limit
for every run instead, patch `activeDeadlineSeconds` in the job template of
your overlay.

As a guide, in one first fill with one copy at a time the first images took
between 5 and 46 seconds each.

## 7. Jobs started by hand belong to the CronJob

`oc create job --from=cronjob/...` writes the CronJob into the new Job as its
owner, and the CronJob controller handles every Job it owns. This is how
Kubernetes 1.33 (OpenShift 4.20) behaves. It was read in the source of
`kubectl create job` and of the CronJob controller, and has not yet been
watched on a cluster by this project.

| Consequence | Detail |
|---|---|
| History limits apply | The CronJob keeps its 3 newest successful and 5 newest failed Jobs (`successfulJobsHistoryLimit`, `failedJobsHistoryLimit`). Older ones are deleted with their logs, hand runs included, even before `ttlSecondsAfterFinished` (30 days) is over |
| A successful hand run counts | It sets `status.lastSuccessfulTime` of the CronJob, also while the CronJob is suspended |
| A hand run does not block the schedule | A running hand run is not on the CronJob's active list, so `concurrencyPolicy: Forbid` does not hold back a scheduled run. Two runs at once are safe, because the job only adds, but they double the load |
| A warning event | `oc describe cronjob` shows `UnexpectedJob` for a hand run. It is harmless |
| Deleting the CronJob deletes its Jobs | A running one included. `oc apply` of a changed CronJob deletes nothing |

## 8. Alerts

The monitoring component (included by both overlays) needs user workload
monitoring. It loads two rules:

| Alert | Fires when |
|---|---|
| `RegistrySyncFailed` | a Job whose name starts with `quay-registry-sync-` has failed, including a tag mismatch |
| `RegistrySyncStale` | the CronJob's last successful run is more than 8 days old |

- `RegistrySyncFailed` stays on for as long as the failed Job exists. That
  includes a compare run that found differences and a capped run that left
  images over. Delete the Job to clear it.
- `RegistrySyncStale` reads `status.lastSuccessfulTime`, which a successful
  hand run also sets. With the schedule suspended it therefore fires 8 days
  after the last successful hand run. Before the first successful run there
  is no value and it cannot fire.
- An overlay that renames the CronJob, for example with `namePrefix`, must
  patch both alert expressions, because they match on the name
  ([example](#a-name-prefix-for-every-object)).
