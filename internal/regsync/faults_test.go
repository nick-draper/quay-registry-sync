package regsync

import (
	"bytes"
	"context"
	"log/slog"
	"reflect"
	"strings"
	"testing"
)

// The token endpoint of a registry that is restarting answers 503 for a
// moment. A nightly run asks it for one token per repository, so one such
// answer must not fail the run: the request is tried again, as a 503 on the
// registry request itself already is.
func TestTokenEndpointHiccupIsRetried(t *testing.T) {
	e := newEnv(t)
	e.src.authFails = 1
	rep, err := Run(context.Background(), e.opts)
	if err != nil {
		t.Fatalf("one 503 from the token endpoint failed the run: %v", err)
	}
	if rep.Repos != 3 {
		t.Fatalf("repos=%d, want 3", rep.Repos)
	}
}

// A token endpoint that stays down is still an error, after the retries.
func TestTokenEndpointDownIsAnError(t *testing.T) {
	e := newEnv(t)
	e.src.authFails = 1000
	if _, err := Run(context.Background(), e.opts); err == nil || !strings.Contains(err.Error(), "503") {
		t.Fatalf("want the 503 reported, got %v", err)
	}
}

// A next-page link that cannot be followed must stop the run. Leaving it out
// would shorten the list without a word: the run would compare the first
// page only and end as in sync.
func TestCatalogNextLinkToAnotherHostIsAnError(t *testing.T) {
	e := newEnv(t)
	e.src.linkBase = "https://other.example"
	_, err := e.opts.Source.Catalog(context.Background())
	if err == nil || !strings.Contains(err.Error(), "next page") {
		t.Fatalf("a catalog cut short after its first page was accepted: err=%v", err)
	}
}

func TestTagsNextLinkToAnotherHostIsAnError(t *testing.T) {
	e := newEnv(t)
	e.src.linkBase = "https://other.example"
	_, err := e.opts.Source.Tags(context.Background(), "ops-4.21/compliance/operator")
	if err == nil || !strings.Contains(err.Error(), "next page") {
		t.Fatalf("a tag list cut short after its first page was accepted: err=%v", err)
	}
}

// The catalog lists only what the source login can read. An organisation
// that was asked for and has no repository in that list is either empty or
// not readable, and the run cannot tell which. It must say so: otherwise a
// run that copied nothing for that organisation ends as in sync.
func TestOrgWithoutRepositoriesIsReported(t *testing.T) {
	e := newEnv(t)
	var logs bytes.Buffer
	e.opts.Log = slog.New(slog.NewTextHandler(&logs, nil))
	e.opts.Namespaces = []string{"ops-4.20", "ops-4.21", "team-unreadable"}
	rep, err := Run(context.Background(), e.opts)
	if err != nil {
		t.Fatal(err)
	}
	if want := []string{"team-unreadable"}; !reflect.DeepEqual(rep.OrgsWithoutRepos, want) {
		t.Fatalf("orgsWithoutRepos=%v, want %v", rep.OrgsWithoutRepos, want)
	}
	if !strings.Contains(logs.String(), "team-unreadable") || !strings.Contains(logs.String(), "level=WARN") {
		t.Fatalf("no warning names the organisation:\n%s", logs.String())
	}
}

// With --all-orgs the organisations to expect come from the proxy config.
func TestAllOrgsReportsAnExpectedOrgWithoutRepositories(t *testing.T) {
	e := newEnv(t)
	e.opts.AllOrgs, e.opts.Namespaces = true, nil
	e.opts.ExpectOrgs = []string{"ops-4.20", "team-unreadable"}
	rep, err := Run(context.Background(), e.opts)
	if err != nil {
		t.Fatal(err)
	}
	if want := []string{"team-unreadable"}; !reflect.DeepEqual(rep.OrgsWithoutRepos, want) {
		t.Fatalf("orgsWithoutRepos=%v, want %v", rep.OrgsWithoutRepos, want)
	}
}
