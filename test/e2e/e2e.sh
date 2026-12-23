#!/usr/bin/env bash
# End-to-end test: two real registries, the real binary and real skopeo.
#
# Starts two throwaway registries (CNCF Distribution), pushes two small
# generated images into two organisations on the first, then runs
# quay-registry-sync from the first registry to the second. Nothing is
# downloaded except the registry image (when docker or podman is used to run
# it).
#
# Needs: bash, curl, skopeo, sha256sum, tar, and either
#   - a container engine (docker or podman), or
#   - REGISTRY_BIN=/path/to/registry (a Distribution v3 binary).
#
# Usage: make e2e        (builds ./bin first)
#        BIN_DIR=./bin test/e2e/e2e.sh
#
# The registries here have no login, so this test proves compare, copy,
# digest preservation, the add-only rule and the exit codes. Quay's token
# login is covered by the unit tests (a fake registry with token auth).
set -uo pipefail

BIN_DIR=${BIN_DIR:-./bin}
REGISTRY_IMAGE=${REGISTRY_IMAGE:-docker.io/library/registry:3.0.0}
REGISTRY_BIN=${REGISTRY_BIN:-}
ENGINE=${ENGINE:-}
SRC_PORT=${SRC_PORT:-5001}
DST_PORT=${DST_PORT:-5002}

SYNC="$BIN_DIR/quay-registry-sync"
[[ -x $SYNC ]] || { echo "build first: make build (looked in $BIN_DIR)"; exit 2; }
for t in curl skopeo sha256sum tar; do
  command -v "$t" >/dev/null || { echo "missing tool: $t"; exit 2; }
done
if [[ -z $REGISTRY_BIN && -z $ENGINE ]]; then
  if command -v docker >/dev/null && docker info >/dev/null 2>&1; then ENGINE=docker
  elif command -v podman >/dev/null; then ENGINE=podman
  else echo "need docker, podman or REGISTRY_BIN"; exit 2; fi
fi

WORK=$(mktemp -d)
PIDS=() CONTAINERS=()
cleanup() {
  for p in "${PIDS[@]:-}"; do [[ -n $p ]] && kill "$p" 2>/dev/null; done
  for c in "${CONTAINERS[@]:-}"; do [[ -n $c ]] && "$ENGINE" rm -f "$c" >/dev/null 2>&1; done
  rm -rf "$WORK"
}
trap cleanup EXIT

PASS=0 FAIL=0
ok()  { echo "PASS  $1"; PASS=$((PASS+1)); }
bad() { echo "FAIL  $1"; FAIL=$((FAIL+1)); }
check() { local name=$1; shift; if "$@"; then ok "$name"; else bad "$name"; fi; }
code() { curl -s -o /dev/null -w '%{http_code}' "$@"; }
wait_for() { # url, wanted status
  for _ in $(seq 1 60); do [[ $(code "$1") == "$2" ]] && return 0; sleep 0.5; done
  echo "timed out waiting for $1"; return 1
}

start_registry() { # name, port
  local name=$1 port=$2
  if [[ -n $REGISTRY_BIN ]]; then
    mkdir -p "$WORK/$name"
    cat > "$WORK/$name.yml" <<YML
version: 0.1
log: {level: error}
storage:
  filesystem: {rootdirectory: $WORK/$name}
  delete: {enabled: true}
http:
  addr: 127.0.0.1:$port
YML
    "$REGISTRY_BIN" serve "$WORK/$name.yml" >"$WORK/$name.log" 2>&1 &
    PIDS+=($!)
  else
    local id
    id=$("$ENGINE" run -d --rm -p "127.0.0.1:$port:5000" "$REGISTRY_IMAGE") || return 1
    CONTAINERS+=("$id")
  fi
  wait_for "http://127.0.0.1:$port/v2/" 200
}

# A one-layer image as an OCI layout, made by hand so the test needs no pull.
make_image() { # dir, text
  local dir=$1 text=$2 layer config manifest
  mkdir -p "$dir/blobs/sha256" "$dir/rootfs"
  echo "$text" > "$dir/rootfs/hello.txt"
  tar -C "$dir/rootfs" --sort=name --mtime='2026-01-01 00:00:00' --owner=0 --group=0 --numeric-owner \
      -cf "$dir/layer.tar" hello.txt
  rm -rf "$dir/rootfs"
  layer=$(sha256sum "$dir/layer.tar" | cut -d' ' -f1)
  local lsize; lsize=$(stat -c %s "$dir/layer.tar")
  mv "$dir/layer.tar" "$dir/blobs/sha256/$layer"
  printf '{"architecture":"amd64","os":"linux","config":{},"rootfs":{"type":"layers","diff_ids":["sha256:%s"]}}' \
    "$layer" > "$dir/config.json"
  config=$(sha256sum "$dir/config.json" | cut -d' ' -f1)
  local csize; csize=$(stat -c %s "$dir/config.json")
  mv "$dir/config.json" "$dir/blobs/sha256/$config"
  printf '{"schemaVersion":2,"mediaType":"application/vnd.oci.image.manifest.v1+json","config":{"mediaType":"application/vnd.oci.image.config.v1+json","digest":"sha256:%s","size":%s},"layers":[{"mediaType":"application/vnd.oci.image.layer.v1.tar","digest":"sha256:%s","size":%s}]}' \
    "$config" "$csize" "$layer" "$lsize" > "$dir/manifest.json"
  manifest=$(sha256sum "$dir/manifest.json" | cut -d' ' -f1)
  local msize; msize=$(stat -c %s "$dir/manifest.json")
  mv "$dir/manifest.json" "$dir/blobs/sha256/$manifest"
  echo '{"imageLayoutVersion":"1.0.0"}' > "$dir/oci-layout"
  printf '{"schemaVersion":2,"manifests":[{"mediaType":"application/vnd.oci.image.manifest.v1+json","digest":"sha256:%s","size":%s}]}' \
    "$manifest" "$msize" > "$dir/index.json"
  echo "sha256:$manifest"
}
push() { skopeo copy -q --preserve-digests --dest-tls-verify=false "oci:$1" "docker://$2"; }
digest_of() { skopeo inspect --tls-verify=false --creds e2e:e2e --format '{{.Digest}}' "docker://$1" 2>/dev/null; }

SRC=127.0.0.1:$SRC_PORT DST=127.0.0.1:$DST_PORT

echo "== Setup"
start_registry src "$SRC_PORT" || { echo "source registry did not start"; exit 1; }
start_registry dst "$DST_PORT" || { echo "destination registry did not start"; exit 1; }
OLD_DIGEST=$(make_image "$WORK/img-old" "version one")
NEW_DIGEST=$(make_image "$WORK/img-new" "version two")
# team-old has 1.0 and stable; team-new has 2.0 and its own stable.
push "$WORK/img-old" "$SRC/team-old/apps/demo:1.0"    || { echo "push failed"; exit 1; }
push "$WORK/img-old" "$SRC/team-old/apps/demo:stable" || { echo "push failed"; exit 1; }
push "$WORK/img-new" "$SRC/team-new/apps/demo:2.0"    || { echo "push failed"; exit 1; }
push "$WORK/img-new" "$SRC/team-new/apps/demo:stable" || { echo "push failed"; exit 1; }

run() { "$SYNC" --insecure --source "http://$SRC" --dest "http://$DST" "$@"; }

echo "== Compare, then sync, with --orgs"
run --mode compare --orgs team-new,team-old >"$WORK/sync1.log" 2>&1
check "compare reports differences (exit 2)" test $? = 2
run --mode sync --orgs team-new,team-old --report "$WORK/report.json" >"$WORK/sync2.log" 2>&1
rc=$?
check "sync copies everything (exit 0)" test $rc = 0
[[ $rc == 0 ]] || tail -20 "$WORK/sync2.log"
check "digests are identical on the destination" test "$(digest_of "$DST/team-new/apps/demo:2.0")" = "$NEW_DIGEST"
check "second org was copied too" test "$(digest_of "$DST/team-old/apps/demo:1.0")" = "$OLD_DIGEST"
check "the report file is written" grep -q '"copied": 4' "$WORK/report.json"
run --mode compare --orgs team-new,team-old >"$WORK/sync3.log" 2>&1
check "compare is clean after the sync (exit 0)" test $? = 0

echo "== Organisations from a quay-virtual-repos config"
cat > "$WORK/proxy.json" <<JSON
{ "upstream": "http://$SRC", "virtualRepos": { "apps": ["team-new", "team-old"] }, "streamBlobs": true }
JSON
run --mode compare --proxy-config "$WORK/proxy.json" >"$WORK/sync4.log" 2>&1
check "--proxy-config finds the same organisations (exit 0)" test $? = 0
check "both organisations were compared" grep -q '"orgs":\["team-new","team-old"\]' "$WORK/sync4.log"

echo "== Proxy config published to the destination"
CFG_REF=platform/proxy-config:current
run --mode compare --proxy-config "$WORK/proxy.json" --publish-proxy-config "$CFG_REF" >"$WORK/pub1.log" 2>&1
check "compare says the config would be published" grep -q '"kind":"proxy-config"' "$WORK/pub1.log"
check "compare pushes nothing" test -z "$(digest_of "$DST/$CFG_REF")"
run --mode sync --proxy-config "$WORK/proxy.json" --publish-proxy-config "$CFG_REF" >"$WORK/pub2.log" 2>&1
check "sync publishes the config (exit 0)" test $? = 0
check "publish is logged" grep -q '"msg":"proxy config published"' "$WORK/pub2.log"
rm -rf "$WORK/cfg-out"
skopeo copy -q --src-tls-verify=false "docker://$DST/$CFG_REF" "dir:$WORK/cfg-out" 2>/dev/null
LAYER=$(grep -o '"layers":\[{[^]]*' "$WORK/cfg-out/manifest.json" | grep -o 'sha256:[0-9a-f]\{64\}' | head -1)
tar -xzf "$WORK/cfg-out/${LAYER#sha256:}" -C "$WORK/cfg-out" config.json 2>/dev/null
check "the published image holds the exact config file" cmp -s "$WORK/proxy.json" "$WORK/cfg-out/config.json"
run --mode sync --proxy-config "$WORK/proxy.json" --publish-proxy-config "$CFG_REF" >"$WORK/pub3.log" 2>&1
check "an unchanged config is not pushed again" grep -q '"msg":"proxy config already published"' "$WORK/pub3.log"
FIRST_CFG=$(digest_of "$DST/$CFG_REF")
sed 's/"team-old"\]/"team-old", "team-next"]/' "$WORK/proxy.json" > "$WORK/proxy2.json"
run --mode sync --proxy-config "$WORK/proxy2.json" --publish-proxy-config "$CFG_REF" >"$WORK/pub4.log" 2>&1
check "a changed config replaces the published one" test "$(digest_of "$DST/$CFG_REF")" != "$FIRST_CFG"
run --mode sync --orgs team-new --publish-proxy-config "$CFG_REF" >"$WORK/pub5.log" 2>&1
check "--publish-proxy-config without --proxy-config is an error (exit 1)" test $? = 1

echo "== Add only"
# A tag that points at different images on the two sides must be flagged and left alone.
push "$WORK/img-old" "$DST/team-new/apps/demo:2.0" || bad "could not create the mismatch"
run --mode sync --orgs team-new,team-old >"$WORK/sync5.log" 2>&1
check "tag mismatch fails the run (exit 3)" test $? = 3
check "tag mismatch is logged" grep -q 'tag mismatch' "$WORK/sync5.log"
check "mismatched tag is not replaced" test "$(digest_of "$DST/team-new/apps/demo:2.0")" = "$OLD_DIGEST"
CFG_BEFORE=$(digest_of "$DST/$CFG_REF")
run --mode sync --proxy-config "$WORK/proxy.json" --publish-proxy-config "$CFG_REF" >"$WORK/pub6.log" 2>&1
check "a run that ends with a mismatch does not publish the config" grep -q '"msg":"proxy config not published"' "$WORK/pub6.log"
check "the published config is left as it was" test "$(digest_of "$DST/$CFG_REF")" = "$CFG_BEFORE"
# A tag only the destination has is reported and never deleted.
push "$WORK/img-new" "$DST/team-old/apps/demo:extra" || bad "could not create the extra tag"
run --mode sync --orgs team-old >"$WORK/sync6.log" 2>&1
check "a destination-only tag is left in place" test "$(digest_of "$DST/team-old/apps/demo:extra")" = "$NEW_DIGEST"

echo "== Every organisation"
# img-old is on both sides in team-new since the mismatch above; team-extra is
# named by no --orgs and no proxy config.
push "$WORK/img-new" "$SRC/team-extra/tools/demo:1.0" || bad "could not create the unlisted organisation"
run --mode sync --all-orgs --proxy-config "$WORK/proxy.json" >"$WORK/all1.log" 2>&1
check "the tag mismatch still fails the run (exit 3)" test $? = 3
check "--all-orgs copies an organisation nobody listed" test "$(digest_of "$DST/team-extra/tools/demo:1.0")" = "$NEW_DIGEST"
push "$WORK/img-old" "$SRC/team-extra/tools/demo:2.0" && push "$WORK/img-new" "$DST/team-extra/tools/demo:2.0" || bad "could not create the mismatch"
cat > "$WORK/proxy3.json" <<JSON
{ "upstream": "http://$SRC", "virtualRepos": { "apps": ["team-old"] } }
JSON
run --mode sync --all-orgs --proxy-config "$WORK/proxy3.json" --publish-proxy-config "$CFG_REF" >"$WORK/all2.log" 2>&1
check "a mismatch outside the proxy config does not hold back publishing" grep -q '"msg":"proxy config published"' "$WORK/all2.log"
echo "team-old/apps/demo" > "$WORK/repos.txt"
run --mode compare --all-orgs --repos-file "$WORK/repos.txt" >"$WORK/all3.log" 2>&1
check "--all-orgs with --repos-file is an error (exit 1)" test $? = 1

echo "== Bad input"
run --mode sync >"$WORK/sync7.log" 2>&1
check "no organisations is an error (exit 1)" test $? = 1

echo
echo "passed: $PASS   failed: $FAIL"
[[ $FAIL == 0 ]]
