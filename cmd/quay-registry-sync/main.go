// quay-registry-sync compares two container registries and copies what is
// missing, so a main registry and a backup hold the same images under the
// same paths and digests.
//
// It only ever adds. Nothing is deleted from either registry.
//
// Exit codes: 0 in sync (or everything copied), 1 run failed, 2 compare mode
// found differences, 3 sync mode left differences (failed or skipped copies).
package main

import (
	"bufio"
	"context"
	"crypto/tls"
	"crypto/x509"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"log/slog"
	"net/http"
	"os"
	"os/signal"
	"sort"
	"strings"
	"syscall"
	"time"

	"github.com/nick-draper/quay-registry-sync/internal/regsync"
)

var version = "dev"

func main() {
	var (
		source      = flag.String("source", os.Getenv("SYNC_SOURCE"), "registry that is the authority, e.g. https://image-registry.apps.example")
		dest        = flag.String("dest", os.Getenv("SYNC_DEST"), "registry to bring in line, e.g. https://registry.example:8443")
		mode        = flag.String("mode", envOr("SYNC_MODE", "compare"), "compare (report only) or sync (copy what is missing)")
		twoWay      = flag.Bool("two-way", os.Getenv("SYNC_TWO_WAY") == "true", "also copy images only the destination has back to the source; differing tags are reported, never overwritten")
		overwrite   = flag.Bool("overwrite-changed", os.Getenv("SYNC_OVERWRITE_CHANGED") == "true", "one-way sync: repoint a destination tag that differs from the source. Off by default: the sync only adds tags, and a tag mismatch is flagged and left alone")
		namespaces  = flag.String("orgs", os.Getenv("SYNC_ORGS"), "comma-separated organisations to sync, added to those in --proxy-config")
		allOrgs     = flag.Bool("all-orgs", os.Getenv("SYNC_ALL_ORGS") == "true", "sync every repository the source login can read, whatever --orgs and --proxy-config name")
		vrepoConfig = flag.String("proxy-config", os.Getenv("SYNC_PROXY_CONFIG"), "optional quay-virtual-repos config.json; every organisation it names is synced")
		publish     = flag.String("publish-proxy-config", os.Getenv("SYNC_PUBLISH_PROXY_CONFIG"), "org/repository:tag on the destination; after a sync that left none of the organisations it names incomplete, the --proxy-config file is pushed there as a one-file image, for a second proxy to follow")
		reposFile   = flag.String("repos-file", os.Getenv("SYNC_REPOS_FILE"), "file with one repository path per line; skips the registry catalog")
		report      = flag.String("report", os.Getenv("SYNC_REPORT"), "write the JSON report here")
		caFile      = flag.String("ca-file", os.Getenv("SYNC_CA_FILE"), "extra PEM CA bundle for the compare requests")
		skopeo      = flag.String("skopeo", envOr("SYNC_SKOPEO", "skopeo"), "skopeo binary")
		conc        = flag.Int("concurrency", 8, "repositories compared in parallel")
		copyConc    = flag.Int("copy-concurrency", 2, "images copied in parallel")
		maxCopies   = flag.Int("max-copies", 0, "copy at most this many images in one run (0 = no cap)")
		copyTimeout = flag.Duration("copy-timeout", 30*time.Minute, "time limit for one image copy")
		insecure    = flag.Bool("insecure", false, "allow plain HTTP / unverified TLS (tests only)")
		showVersion = flag.Bool("version", false, "print version and exit")
	)
	flag.Parse()
	if *showVersion {
		fmt.Println(version)
		return
	}
	log := slog.New(slog.NewJSONHandler(os.Stdout, nil))
	fail := func(msg string, args ...any) {
		log.Error(msg, args...)
		os.Exit(1)
	}
	if *source == "" || *dest == "" {
		fail("--source and --dest are required")
	}
	if *mode != "compare" && *mode != "sync" {
		fail("--mode must be compare or sync")
	}

	client, err := httpClient(*caFile, *insecure)
	if err != nil {
		fail("cannot build HTTP client", "err", err)
	}
	src, err := regsync.NewRegistry("source", *source, os.Getenv("SYNC_SOURCE_USERNAME"), os.Getenv("SYNC_SOURCE_PASSWORD"), client)
	if err != nil {
		fail(err.Error())
	}
	dst, err := regsync.NewRegistry("dest", *dest, os.Getenv("SYNC_DEST_USERNAME"), os.Getenv("SYNC_DEST_PASSWORD"), client)
	if err != nil {
		fail(err.Error())
	}
	if src.Host() == dst.Host() {
		fail("source and dest are the same registry")
	}

	if *publish != "" && *vrepoConfig == "" {
		fail("--publish-proxy-config needs --proxy-config")
	}
	if *allOrgs && *reposFile != "" {
		fail("--all-orgs and --repos-file cannot be used together")
	}
	var proxyConfig []byte
	var proxyOrgs []string

	nsSet := map[string]struct{}{}
	for _, n := range strings.Split(*namespaces, ",") {
		if n = strings.TrimSpace(n); n != "" {
			nsSet[n] = struct{}{}
		}
	}
	if *vrepoConfig != "" {
		data, err := os.ReadFile(*vrepoConfig)
		if err != nil {
			fail("cannot read --proxy-config", "err", err)
		}
		orgs, err := orgsFromProxyConfig(data)
		if err != nil {
			fail("bad --proxy-config", "err", err)
		}
		for _, n := range orgs {
			nsSet[n] = struct{}{}
		}
		proxyConfig, proxyOrgs = data, orgs
	}
	var nsList []string
	for n := range nsSet {
		nsList = append(nsList, n)
	}
	sort.Strings(nsList)

	var repos []string
	if *reposFile != "" {
		f, err := os.Open(*reposFile)
		if err != nil {
			fail("cannot read --repos-file", "err", err)
		}
		sc := bufio.NewScanner(f)
		for sc.Scan() {
			if l := strings.TrimSpace(sc.Text()); l != "" && !strings.HasPrefix(l, "#") {
				repos = append(repos, l)
			}
		}
		f.Close()
	}

	opts := regsync.Options{
		Source: src, Dest: dst, AllOrgs: *allOrgs, Namespaces: nsList, ExpectOrgs: proxyOrgs, Repos: repos,
		Sync: *mode == "sync", TwoWay: *twoWay, OverwriteChanged: *overwrite,
		Concurrency: *conc, CopyConcurrency: *copyConc, MaxCopies: *maxCopies, Log: log,
	}
	if opts.Sync {
		authFile, err := regsync.WriteAuthFile(os.TempDir(), src, dst)
		if err != nil {
			fail("cannot write skopeo auth file", "err", err)
		}
		defer os.Remove(authFile)
		opts.Copier = &regsync.Skopeo{Path: *skopeo, AuthFile: authFile, Timeout: *copyTimeout, Retries: 3, TLSVerify: !*insecure}
	}

	ctx, cancel := signal.NotifyContext(context.Background(), syscall.SIGTERM, syscall.SIGINT)
	defer cancel()
	rep, runErr := regsync.Run(ctx, opts)
	if rep.Finished.IsZero() {
		rep.Finished = time.Now()
	}
	if *report != "" {
		if data, err := json.MarshalIndent(rep, "", "  "); err == nil {
			if err := os.WriteFile(*report, data, 0o644); err != nil {
				log.Error("cannot write report", "err", err)
			}
		}
	}
	for _, a := range rep.Actions {
		if a.Result == "reported" || a.Result == "skipped" || (!opts.Sync && a.Result == "pending") {
			if a.Kind == "changed" || a.Kind == "conflict" {
				// Same tag, different image on the two registries. Never
				// repointed unless --overwrite-changed is given by hand.
				log.Warn("tag mismatch", "repo", a.Repo, "tag", a.Tag, "source", a.Digest, "dest", a.Have, "action", "none: existing tags are not replaced")
				continue
			}
			log.Info("difference", "kind", a.Kind, "repo", a.Repo, "tag", a.Tag, "wanted", a.Digest, "have", a.Have, "note", a.Error)
		}
	}
	log.Info("summary", "version", version, "mode", rep.Mode, "source", rep.Source, "dest", rep.Dest,
		"repos", rep.Repos, "tagsCompared", rep.Tags, "inSync", rep.InSync, "missing", rep.Missing,
		"changed", rep.Changed, "extraOnDest", rep.Extra, "conflicts", rep.Conflicts,
		"copied", rep.Copied, "failed", rep.Failed, "skipped", rep.Skipped,
		"orgsWithoutRepos", len(rep.OrgsWithoutRepos),
		"seconds", int(rep.Finished.Sub(rep.Started).Seconds()))

	// The proxy config travels last, and only when every organisation it names
	// is complete: a second proxy that follows it must never learn of an
	// organisation before its images are there. Images left over in other
	// organisations do not hold it back.
	publishFailed := false
	if *publish != "" && runErr == nil {
		clean := rep.Unfinished(proxyOrgs) == 0
		switch {
		case opts.Sync && !clean:
			log.Warn("proxy config not published", "reason", "the run left images of an organisation in the config uncopied or in conflict", "ref", *publish)
		default:
			var sk *regsync.Skopeo
			if opts.Sync {
				sk, _ = opts.Copier.(*regsync.Skopeo)
			}
			res, err := regsync.PublishConfig(ctx, dst, sk, *publish, proxyConfig, os.TempDir(), opts.Sync)
			switch {
			case err != nil:
				publishFailed = true
				log.Error("proxy config not published", "ref", *publish, "err", err)
			case !res.Changed:
				log.Info("proxy config already published", "ref", res.Ref, "digest", res.Digest)
			case opts.Sync:
				log.Info("proxy config published", "ref", res.Ref, "digest", res.Digest)
			default:
				log.Info("difference", "kind", "proxy-config", "ref", res.Ref, "wanted", res.Digest, "note", "a sync run would publish the proxy config")
			}
		}
	}

	switch {
	case runErr != nil:
		log.Error("run failed", "err", runErr)
		os.Remove(authFileOf(opts))
		os.Exit(1)
	case !opts.Sync && rep.Drift():
		os.Exit(2)
	case opts.Sync && (rep.Failed > 0 || rep.Skipped > 0 || rep.Conflicts > 0):
		os.Remove(authFileOf(opts))
		os.Exit(3)
	case publishFailed:
		os.Remove(authFileOf(opts))
		os.Exit(1)
	}
}

// authFileOf returns the temp auth file so it is removed even on os.Exit.
func authFileOf(o regsync.Options) string {
	if s, ok := o.Copier.(*regsync.Skopeo); ok && s != nil {
		return s.AuthFile
	}
	return ""
}

func httpClient(caFile string, insecure bool) (*http.Client, error) {
	pool, err := x509.SystemCertPool()
	if err != nil || pool == nil {
		pool = x509.NewCertPool()
	}
	if caFile != "" {
		pem, err := os.ReadFile(caFile)
		if err != nil {
			return nil, err
		}
		if !pool.AppendCertsFromPEM(pem) {
			return nil, errors.New("no certificates found in " + caFile)
		}
	}
	tr := &http.Transport{
		Proxy:                 http.ProxyFromEnvironment,
		TLSClientConfig:       &tls.Config{RootCAs: pool, MinVersion: tls.VersionTLS12, InsecureSkipVerify: insecure},
		MaxIdleConnsPerHost:   16,
		IdleConnTimeout:       90 * time.Second,
		TLSHandshakeTimeout:   10 * time.Second,
		ResponseHeaderTimeout: 60 * time.Second,
	}
	return &http.Client{Transport: tr}, nil
}

// orgsFromProxyConfig returns every real organisation named in a
// quay-virtual-repos config file: the first path component of each entry under
// "virtualRepos". Other keys in the file are ignored, so the proxy can add
// settings without breaking the sync.
func orgsFromProxyConfig(data []byte) ([]string, error) {
	var c struct {
		VirtualRepos map[string][]string `json:"virtualRepos"`
	}
	if err := json.Unmarshal(data, &c); err != nil {
		return nil, fmt.Errorf("parse proxy config: %w", err)
	}
	if len(c.VirtualRepos) == 0 {
		return nil, errors.New("proxy config has no virtualRepos entries")
	}
	set := map[string]struct{}{}
	for key, orgs := range c.VirtualRepos {
		for _, o := range orgs {
			org := strings.SplitN(strings.Trim(o, "/"), "/", 2)[0]
			if org == "" {
				return nil, fmt.Errorf("proxy config: empty organisation under %q", key)
			}
			set[org] = struct{}{}
		}
	}
	out := make([]string, 0, len(set))
	for o := range set {
		out = append(out, o)
	}
	sort.Strings(out)
	return out, nil
}

func envOr(k, def string) string {
	if v := strings.TrimSpace(os.Getenv(k)); v != "" {
		return v
	}
	return def
}
