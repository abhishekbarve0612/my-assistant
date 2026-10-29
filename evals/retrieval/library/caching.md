# Caching notes

## Cache-aside

The application reads the cache first. On a miss it loads the row from the database, writes it into the cache with a TTL, and returns it. Writes go to the database and then delete the cache key, so the next read reloads it. Deleting is safer than updating the key, because two concurrent writers can leave a stale value behind if both update the cache.

## Write-through and write-behind

Write-through writes the cache and the database in the same request, so reads after a write never miss, but every write pays both latencies. Write-behind acknowledges after the cache write and flushes to the database later in batches; it is fast but loses data if the cache node dies before the flush.

## Eviction policies

When memory is full the cache must drop something. LRU drops the entry used longest ago and suits recency-heavy traffic. LFU keeps entries used most often, which protects popular keys from a one-off scan. Redis approximates both by sampling a few keys instead of keeping an exact list.

## Stampedes and TTL jitter

If a hot key expires, hundreds of requests miss at once and hit the database together. Fixes: let one request rebuild the value while the others wait or serve the old value, refresh early before expiry, and add random jitter to TTLs so many keys don't expire in the same second.

## CDN edge caching

A CDN keeps copies of static files at edge locations close to users. Cache-Control headers decide how long an edge may serve a copy. Versioned file names let you set long lifetimes and still ship changes instantly, because a new version is a new URL.
