package regsync

import (
	"archive/tar"
	"compress/gzip"
	"context"
	"encoding/json"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"testing"
)

const sampleConfig = `{"upstream":"https://quay.example","virtualRepos":{"apps":["team-a","team-b"]}}`

func TestBuildConfigImageIsStableAndHoldsTheFile(t *testing.T) {
	a, err := BuildConfigImage(filepath.Join(t.TempDir(), "a"), []byte(sampleConfig))
	if err != nil {
		t.Fatal(err)
	}
	b, err := BuildConfigImage(filepath.Join(t.TempDir(), "b"), []byte(sampleConfig))
	if err != nil {
		t.Fatal(err)
	}
	if a.Digest != b.Digest {
		t.Fatalf("same input gave two digests: %s and %s", a.Digest, b.Digest)
	}
	c, _ := BuildConfigImage(filepath.Join(t.TempDir(), "c"), []byte(sampleConfig+" "))
	if c.Digest == a.Digest {
		t.Fatal("different input gave the same digest")
	}

	raw, err := os.ReadFile(filepath.Join(a.Dir, "manifest.json"))
	if err != nil {
		t.Fatal(err)
	}
	if sum(raw) != a.Digest {
		t.Fatalf("Digest is not the digest of manifest.json")
	}
	var m struct {
		Config struct{ Digest string }
		Layers []struct {
			Digest string
			Size   int64
		}
	}
	if err := json.Unmarshal(raw, &m); err != nil || len(m.Layers) != 1 {
		t.Fatalf("manifest: %v %+v", err, m)
	}
	if _, err := os.Stat(filepath.Join(a.Dir, hexOf(m.Config.Digest))); err != nil {
		t.Fatalf("image config blob missing: %v", err)
	}
	f, err := os.Open(filepath.Join(a.Dir, hexOf(m.Layers[0].Digest)))
	if err != nil {
		t.Fatal(err)
	}
	defer f.Close()
	if st, _ := f.Stat(); st.Size() != m.Layers[0].Size {
		t.Fatalf("layer size %d, manifest says %d", st.Size(), m.Layers[0].Size)
	}
	zr, err := gzip.NewReader(f)
	if err != nil {
		t.Fatal(err)
	}
	tr := tar.NewReader(zr)
	h, err := tr.Next()
	if err != nil || h.Name != ConfigFileName {
		t.Fatalf("first tar entry: %v %+v", err, h)
	}
	got, _ := io.ReadAll(tr)
	if string(got) != sampleConfig {
		t.Fatalf("file in the layer is %q", got)
	}
	if _, err := tr.Next(); err != io.EOF {
		t.Fatal("layer holds more than one file")
	}
}

func TestBuildConfigImageRejectsEmpty(t *testing.T) {
	if _, err := BuildConfigImage(t.TempDir(), nil); err == nil {
		t.Fatal("empty config was accepted")
	}
}

func TestSplitRepoTag(t *testing.T) {
	for in, want := range map[string][2]string{
		"platform/proxy-config:current": {"platform/proxy-config", "current"},
		"/platform/a/b:1.0/":            {"platform/a/b", "1.0"},
	} {
		repo, tag, err := splitRepoTag(in)
		if err != nil || repo != want[0] || tag != want[1] {
			t.Errorf("%q -> %q %q %v", in, repo, tag, err)
		}
	}
	for _, in := range []string{"", "noorg:tag", "org/repo", "org/repo:", "host:8443/org/repo", "https://h/org/repo:t", "org/repo@sha256:abc"} {
		if _, _, err := splitRepoTag(in); err == nil {
			t.Errorf("%q was accepted", in)
		}
	}
}

func TestPublishConfigComparesBeforePushing(t *testing.T) {
	dst := newFakeReg(t)
	rd, _ := NewRegistry("dest", dst.srv.URL, "sync", "pw", http.DefaultClient)
	ctx := context.Background()

	// Nothing there yet: compare mode reports a push is needed and pushes nothing.
	res, err := PublishConfig(ctx, rd, nil, "platform/proxy-config:current", []byte(sampleConfig), t.TempDir(), false)
	if err != nil || !res.Changed {
		t.Fatalf("want Changed, got %+v %v", res, err)
	}
	if res.Ref != rd.Host()+"/platform/proxy-config:current" {
		t.Fatalf("ref %q", res.Ref)
	}

	// Sync mode without a copier must fail rather than claim success.
	if _, err := PublishConfig(ctx, rd, nil, "platform/proxy-config:current", []byte(sampleConfig), t.TempDir(), true); err == nil {
		t.Fatal("push without a copier did not fail")
	}

	// Destination already has this exact config: nothing to do.
	dst.put("platform/proxy-config", "current", res.Digest)
	res2, err := PublishConfig(ctx, rd, nil, "platform/proxy-config:current", []byte(sampleConfig), t.TempDir(), true)
	if err != nil || res2.Changed {
		t.Fatalf("want unchanged, got %+v %v", res2, err)
	}

	// A different config is a change again.
	res3, _ := PublishConfig(ctx, rd, nil, "platform/proxy-config:current", []byte(sampleConfig+"\n"), t.TempDir(), false)
	if res3 == nil || !res3.Changed {
		t.Fatalf("changed config not noticed: %+v", res3)
	}

	if _, err := PublishConfig(ctx, rd, nil, "bad", []byte(sampleConfig), t.TempDir(), false); err == nil {
		t.Fatal("bad reference was accepted")
	}
}
