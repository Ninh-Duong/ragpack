// Package ratelimit implements a token bucket rate limiter.
package ratelimit

import (
	"sync"
	"time"
)

// Bucket holds up to capacity tokens and refills at rate tokens per second.
type Bucket struct {
	mu       sync.Mutex
	capacity float64
	rate     float64
	level    float64
	last     time.Time
	now      func() time.Time
}

// NewBucket returns a full bucket.
func NewBucket(capacity, rate float64) *Bucket {
	return &Bucket{capacity: capacity, rate: rate, level: capacity, last: time.Now(), now: time.Now}
}

// Allow takes one token and reports whether one was available.
func (b *Bucket) Allow() bool {
	return b.AllowN(1)
}

// AllowN takes n tokens at once, or none when fewer are left.
func (b *Bucket) AllowN(n float64) bool {
	b.mu.Lock()
	defer b.mu.Unlock()
	b.refill()
	if b.level < n {
		return false
	}
	b.level -= n
	return true
}

// refill adds the tokens earned since the last call, up to capacity.
func (b *Bucket) refill() {
	t := b.now()
	b.level = min(b.capacity, b.level+t.Sub(b.last).Seconds()*b.rate)
	b.last = t
}
