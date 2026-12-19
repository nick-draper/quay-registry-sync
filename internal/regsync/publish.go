package regsync

import (
	"archive/tar"
	"bytes"
	"compress/gzip"
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"time"
)

// ConfigFileName is the one file inside a published proxy config image.
const ConfigFileName = "config.json"

// ConfigImage is a proxy config file packed as a one-layer OCI image in the
// `dir:` layout skopeo reads. The bytes are the same for the same input, so
// the manifest digest tells whether the destination already has this config.
type ConfigImage struct {
	Dir    string // folder holding manifest.json and the blobs
	Digest string // manifest digest, sha256:...
}

// BuildConfigImage packs data as config.json into a one-layer image under
// dir. Nothing in it depends on the clock or the machine.
func BuildConfigImage(dir string, data []byte) (*ConfigImage, error) {
	if len(data) == 0 {
		return nil, errors.New("proxy config is empty")
	}
	var tarBuf bytes.Buffer
	tw := tar.NewWriter(&tarBuf)
	if err := tw.WriteHeader(&tar.Header{
		Name: ConfigFileName, Mode: 0o644, Size: int64(len(data)),
		ModTime: time.Unix(0, 0).UTC(), Typeflag: tar.TypeReg, Format: tar.FormatUSTAR,
	}); err != nil {
		return nil, err
	}
	if _, err := tw.Write(data); err != nil {
		return nil, err
	}
	if err := tw.Close(); err != nil {
		return nil, err
	}
	diffID := sum(tarBuf.Bytes())

	var layer bytes.Buffer
	zw, _ := gzip.NewWriterLevel(&layer, gzip.BestCompression) // header carries no time or name
	if _, err := zw.Write(tarBuf.Bytes()); err != nil {
		return nil, err
	}
	if err := zw.Close(); err != nil {
		return nil, err
	}

	imgConfig, err := json.Marshal(map[string]any{
		"architecture": "amd64",
		"os":           "linux",
		"config":       map[string]any{"Labels": map[string]string{"org.opencontainers.image.title": "quay-virtual-repos config"}},
		"rootfs":       map[string]any{"type": "layers", "diff_ids": []string{diffID}},
	})
	if err != nil {
		return nil, err
	}
	type desc struct {
		MediaType string `json:"mediaType"`
		Digest    string `json:"digest"`
		Size      int    `json:"size"`
	}
	manifest, err := json.Marshal(struct {
		SchemaVersion int    `json:"schemaVersion"`
		MediaType     string `json:"mediaType"`
		Config        desc   `json:"config"`
		Layers        []desc `json:"layers"`
	}{
		SchemaVersion: 2,
		MediaType:     "application/vnd.oci.image.manifest.v1+json",
		Config:        desc{"application/vnd.oci.image.config.v1+json", sum(imgConfig), len(imgConfig)},
		Layers:        []desc{{"application/vnd.oci.image.layer.v1.tar+gzip", sum(layer.Bytes()), layer.Len()}},
	})
	if err != nil {
		return nil, err
	}

	if err := os.MkdirAll(dir, 0o700); err != nil {
		return nil, err
	}
	files := map[string][]byte{
		"manifest.json":           manifest,
		"version":                 []byte("Directory Transport Version: 1.1\n"),
		hexOf(sum(imgConfig)):     imgConfig,
		hexOf(sum(layer.Bytes())): layer.Bytes(),
	}
	for name, body := range files {
		if err := os.WriteFile(filepath.Join(dir, name), body, 0o600); err != nil {
			return nil, err
		}
	}
	return &ConfigImage{Dir: dir, Digest: sum(manifest)}, nil
}

// PublishResult says what PublishConfig did.
type PublishResult struct {
	Ref     string // host/repo:tag on the destination
	Digest  string
	Changed bool // false when the destination already had this exact config
}

// PublishConfig makes sure repo:tag on dst holds data as a config image. With
// push false it only reports whether a push would be needed.
func PublishConfig(ctx context.Context, dst *Registry, s *Skopeo, repoTag string, data []byte, workDir string, push bool) (*PublishResult, error) {
	repo, tag, err := splitRepoTag(repoTag)
	if err != nil {
		return nil, err
	}
	dir, err := os.MkdirTemp(workDir, "proxy-config-*")
	if err != nil {
		return nil, err
	}
	defer os.RemoveAll(dir)
	img, err := BuildConfigImage(dir, data)
	if err != nil {
		return nil, err
	}
	res := &PublishResult{Ref: dst.Host() + "/" + repo + ":" + tag, Digest: img.Digest}
	have, err := dst.Digest(ctx, repo, tag)
	if err != nil && !errors.Is(err, ErrNotFound) {
		return nil, err
	}
	if have == img.Digest {
		return res, nil
	}
	res.Changed = true
	if !push {
		return res, nil
	}
	if s == nil {
		return nil, errors.New("no copier to publish the proxy config with")
	}
	if err := s.Push(ctx, img.Dir, dst.Host()+"/"+repo+":"+tag); err != nil {
		return nil, err
	}
	got, err := dst.Digest(ctx, repo, tag)
	if err != nil {
		return nil, fmt.Errorf("pushed the proxy config but cannot read it back: %w", err)
	}
	if got != img.Digest {
		return nil, fmt.Errorf("pushed the proxy config but %s now has %s, wanted %s", res.Ref, got, img.Digest)
	}
	return res, nil
}

func splitRepoTag(s string) (repo, tag string, err error) {
	s = strings.Trim(strings.TrimSpace(s), "/")
	i := strings.LastIndex(s, ":")
	if i <= 0 || i == len(s)-1 || strings.Contains(s[i:], "/") {
		return "", "", fmt.Errorf("%q must be org/repository:tag", s)
	}
	repo, tag = s[:i], s[i+1:]
	if !strings.Contains(repo, "/") || strings.Contains(repo, "://") || strings.Contains(repo, "@") {
		return "", "", fmt.Errorf("%q must be org/repository:tag, without the registry host", s)
	}
	return repo, tag, nil
}

func sum(b []byte) string {
	h := sha256.Sum256(b)
	return "sha256:" + hex.EncodeToString(h[:])
}

func hexOf(digest string) string { return strings.TrimPrefix(digest, "sha256:") }
