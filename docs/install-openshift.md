# Install on OpenShift

The job runs as a CronJob, weekly, and can be started by hand at any time.

> The manifests render with Kustomize and pass the repository's checks. They
> have not yet been run on a live cluster, so read what you apply.

## 1. Image

Copy the image to a registry the job can still reach when the source registry
is down (normally the backup registry itself):

```bash
skopeo copy --all --preserve-digests \
  docker://ghcr.io/nick-draper/quay-registry-sync:1.1.1 \
  docker://mirror.example.com:8443/platform/quay-registry-sync:1.1.1
```

To build it yourself, including in a disconnected environment, see
[development](development.md#build).

## 2. Logins

Two logins: one that can read every organisation on the source, one that can
write and create repositories on the destination. Create each organisation on
the destination first; the job does not create organisations.

Prove both before going further:

```bash
skopeo login quay.apps.example.com
skopeo login mirror.example.com:8443
```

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

## 5. First run

Do not wait for the schedule. Keep the `quay-registry-sync-` prefix on the job
name, because the `RegistrySyncFailed` alert matches on it.

```bash
JOB=quay-registry-sync-manual-$(date +%s)
oc create job -n $NS --from=cronjob/quay-registry-sync $JOB
oc logs -n $NS -f job/$JOB
```

The last log line is the summary. `failed: 0` and a Complete job mean the
registries match. Exit codes are in the [reference](reference.md#reading-the-result).

Run it the same way after each mirroring session.

## 6. Alerts

The monitoring component (included by both overlays) needs user workload
monitoring. It loads two rules:

| Alert | Fires when |
|---|---|
| `RegistrySyncFailed` | a run failed, including a tag mismatch |
| `RegistrySyncStale` | no successful scheduled run for 8 days |
