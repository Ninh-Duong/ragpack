package ratelimit

import (
	"testing"
	"time"
)

func TestAllowStopsWhenEmpty(t *testing.T) {
	b := NewBucket(2, 1)
	b.now = func() time.Time { return b.last }
	if !b.Allow() || !b.Allow() {
		t.Fatal("expected two tokens")
	}
	if b.Allow() {
		t.Fatal("expected an empty bucket")
	}
}

func TestRefillAfterOneSecond(t *testing.T) {
	b := NewBucket(1, 1)
	start := b.last
	b.now = func() time.Time { return start }
	b.Allow()
	b.now = func() time.Time { return start.Add(time.Second) }
	if !b.Allow() {
		t.Fatal("expected a refilled token")
	}
}
