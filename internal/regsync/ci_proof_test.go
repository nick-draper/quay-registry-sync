package regsync

import "testing"

// Temporary. It fails on purpose, to show whether the CI job notices a
// failing unit test. Removed again two commits later.
func TestTemporaryCIProofFailsOnPurpose(t *testing.T) {
	t.Fatal("failing on purpose: the Unit tests job must turn red")
}
