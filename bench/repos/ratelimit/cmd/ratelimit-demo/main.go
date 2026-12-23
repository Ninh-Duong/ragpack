// Command ratelimit-demo sends a burst of requests through a bucket and prints which pass.
package main

import (
	"flag"
	"fmt"

	"example.com/ratelimit"
)

func main() {
	capacity := flag.Float64("capacity", 5, "bucket capacity in tokens")
	rate := flag.Float64("rate", 2, "tokens added per second")
	requests := flag.Int("requests", 10, "number of requests in the burst")
	flag.Parse()
	b := ratelimit.NewBucket(*capacity, *rate)
	for i := 1; i <= *requests; i++ {
		fmt.Printf("request %d allowed=%v\n", i, b.Allow())
	}
}
