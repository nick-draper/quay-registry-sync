# quay-registry-sync: common tasks. `make help` lists them.
VERSION      ?= 1.1.1
IMAGE        ?= quay-registry-sync
ENGINE       ?= $(shell command -v podman >/dev/null 2>&1 && echo podman || echo docker)
BASE_REGISTRY ?= registry.access.redhat.com/ubi9
KUSTOMIZE    ?= $(shell command -v kustomize >/dev/null 2>&1 && echo "kustomize build" || echo "kubectl kustomize")
LDFLAGS      := -s -w -X main.version=$(VERSION)
DIST_PLATFORMS := linux/amd64 linux/arm64

.DEFAULT_GOAL := help
.PHONY: diagrams help build test cover fmt fmt-check vet lint deps-check shellcheck manifests e2e image dist clean check

help: ## Show this help
	@grep -E '^[a-z0-9-]+:.*## ' $(MAKEFILE_LIST) | awk -F ':.*## ' '{printf "  %-14s %s\n", $$1, $$2}'

build: ## Build the binary into ./bin
	CGO_ENABLED=0 go build -trimpath -ldflags="$(LDFLAGS)" -o bin/ ./cmd/...

test: ## Unit tests with the race detector
	go test -race ./...

cover: ## Unit tests with a coverage report (coverage.out, coverage.html)
	go test -race -covermode=atomic -coverprofile=coverage.out ./...
	go tool cover -func=coverage.out | tail -1
	go tool cover -html=coverage.out -o coverage.html

fmt: ## Format the Go code
	gofmt -w cmd internal

fmt-check: ## Fail if any Go file is not gofmt-formatted
	@out=$$(gofmt -l cmd internal); if [ -n "$$out" ]; then echo "not formatted:"; echo "$$out"; exit 1; fi

vet: ## go vet
	go vet ./...

deps-check: ## Fail if anything outside the standard library is imported
	@out=$$(go list -deps -f '{{if not .Standard}}{{.ImportPath}}{{end}}' ./... | grep -v '^github.com/nick-draper/quay-registry-sync' || true); \
	if [ -n "$$out" ]; then echo "non-standard-library imports:"; echo "$$out"; exit 1; fi

shellcheck: ## Lint the shell scripts
	shellcheck -S warning build/*.sh test/*.sh test/e2e/*.sh

manifests: ## Render every kustomization and check the YAML file rules
	$(KUSTOMIZE) deploy/cluster/base >/dev/null
	$(KUSTOMIZE) deploy/cluster/overlays/standalone >/dev/null
	$(KUSTOMIZE) deploy/cluster/overlays/with-quay-virtual-repos >/dev/null
	test/check-manifests.sh

lint: fmt-check vet deps-check shellcheck manifests ## All static checks

e2e: build ## End-to-end test with two real registries and skopeo (see test/e2e/e2e.sh)
	BIN_DIR=./bin test/e2e/e2e.sh

check: lint test e2e ## Everything CI runs, except the image build

image: ## Build the image
	$(ENGINE) build --platform linux/amd64 --build-arg BASE_REGISTRY=$(BASE_REGISTRY) \
	  --build-arg APP_VERSION=$(VERSION) -t $(IMAGE):$(VERSION) -f build/Containerfile .

dist: ## Static release binaries and checksums into ./dist
	@mkdir -p dist
	@for p in $(DIST_PLATFORMS); do \
	  os=$${p%/*}; arch=$${p#*/}; \
	  echo "building quay-registry-sync $$os/$$arch"; \
	  CGO_ENABLED=0 GOOS=$$os GOARCH=$$arch go build -trimpath -ldflags="$(LDFLAGS)" \
	    -o dist/quay-registry-sync-$(VERSION)-$$os-$$arch ./cmd/quay-registry-sync || exit 1; \
	done
	@cd dist && sha256sum quay-registry-sync-* > SHA256SUMS && cat SHA256SUMS

diagrams: ## Redraw the SVG diagram in docs/diagrams (needs python3)
	python3 docs/diagrams/diagrams.py

clean: ## Remove build output
	rm -rf bin dist coverage.out coverage.html
