# ratelimit

A token bucket rate limiter for Go programs, with a small demo command.

## Use

    b := ratelimit.NewBucket(10, 5) // capacity 10 tokens, refills 5 tokens per second
    if b.Allow() {
        // handle the request
    }

## Build and test

    make build   # builds bin/ratelimit-demo
    make test    # go test ./...
