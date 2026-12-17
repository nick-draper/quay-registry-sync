package main

import (
	"reflect"
	"testing"
)

func TestOrgsFromProxyConfig(t *testing.T) {
	data := []byte(`{
	  "upstream": "https://quay.example.com",
	  "virtualRepos": {
	    "redhat-operators": ["ops-4.21", "ops-4.20"],
	    "apps": ["team-a/sub", "ops-4.20"]
	  },
	  "streamBlobs": true,
	  "somethingNew": 1
	}`)
	got, err := orgsFromProxyConfig(data)
	if err != nil {
		t.Fatal(err)
	}
	want := []string{"ops-4.20", "ops-4.21", "team-a"}
	if !reflect.DeepEqual(got, want) {
		t.Fatalf("got %v, want %v", got, want)
	}
}

func TestOrgsFromProxyConfigRejectsBadFiles(t *testing.T) {
	for name, data := range map[string]string{
		"not json":    `{`,
		"no entries":  `{"upstream": "https://quay.example.com"}`,
		"empty org":   `{"virtualRepos": {"apps": [""]}}`,
		"wrong shape": `{"virtualRepos": ["a"]}`,
	} {
		if _, err := orgsFromProxyConfig([]byte(data)); err == nil {
			t.Errorf("%s: expected an error", name)
		}
	}
}
