# Rate limiting

## Why limit

A rate limiter protects a service from bursts and abuse by rejecting or delaying requests above a set rate. It is usually applied per user, per API key or per IP address.

## Token bucket

A token bucket holds up to a fixed number of tokens and refills at a steady rate. Each request takes one token; a request that finds the bucket empty is rejected. A bucket of capacity 10 refilled at 5 tokens per second allows bursts of 10 and a sustained rate of 5 requests per second.

## Sliding window

A fixed window counter resets at the start of each minute, so a client can send twice the limit around the boundary. A sliding window log or sliding window counter smooths this by weighting the previous window.

## In a distributed system

When many servers share one limit, the counts usually live in a shared store such as Redis, updated atomically with a script. Clients should get HTTP 429 with a Retry-After header so they can back off.
