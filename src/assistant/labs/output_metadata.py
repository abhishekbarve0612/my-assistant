"""Declarative output contracts. Catalogue reads never run a calculation."""

OUTPUT_METADATA = {
    "server-pool": {
        "utilization": {"label": "Server utilization", "unit": "%", "type": "number"},
        "wait_probability": {"label": "Requests that wait", "unit": "%", "type": "number"},
        "mean_wait_ms": {"label": "Mean wait in queue", "unit": "ms", "type": "number"},
        "p95_wait_ms": {"label": "95th percentile wait", "unit": "ms", "type": "number"},
        "mean_response_ms": {"label": "Mean response time", "unit": "ms", "type": "number"},
        "servers_needed": {"label": "Servers for 70% utilization", "unit": "", "type": "number"},
    },
    "cache": {
        "avg_latency_ms": {"label": "Average read latency", "unit": "ms", "type": "number"},
        "speedup": {"label": "Speed-up over no cache", "unit": "×", "type": "number"},
        "db_reads_per_s": {"label": "Reads reaching the database", "unit": "/s", "type": "number"},
        "db_utilization": {"label": "Database utilization", "unit": "%", "type": "number"},
        "db_utilization_cold": {
            "label": "Database utilization with a cold cache",
            "unit": "%",
            "type": "number",
        },
    },
    "quorum": {
        "strong_reads": {"label": "Reads see the latest write", "unit": "", "type": "boolean"},
        "reads_available": {"label": "Reads succeed now", "unit": "", "type": "boolean"},
        "writes_available": {"label": "Writes succeed now", "unit": "", "type": "boolean"},
        "read_failures_tolerated": {
            "label": "Failures reads tolerate",
            "unit": "",
            "type": "number",
        },
        "write_failures_tolerated": {
            "label": "Failures writes tolerate",
            "unit": "",
            "type": "number",
        },
    },
    "kafka-partitions": {
        "active_consumers": {"label": "Consumers doing work", "unit": "", "type": "number"},
        "idle_consumers": {"label": "Idle consumers", "unit": "", "type": "number"},
        "busiest_load": {"label": "Load on the busiest consumer", "unit": "/s", "type": "number"},
        "busiest_utilization": {
            "label": "Busiest consumer utilization",
            "unit": "%",
            "type": "number",
        },
        "lag_growth": {"label": "Lag growth", "unit": "/s", "type": "number"},
        "max_throughput": {"label": "Group's maximum throughput", "unit": "/s", "type": "number"},
    },
    "hashmap": {
        "capacity": {"label": "Final bucket count", "unit": "", "type": "number"},
        "resizes": {"label": "Resizes", "unit": "", "type": "number"},
        "load": {"label": "Entries per bucket", "unit": "", "type": "number"},
        "empty_buckets": {"label": "Empty buckets", "unit": "%", "type": "number"},
        "chain_length": {"label": "Average chain in a used bucket", "unit": "", "type": "number"},
        "probes_hit": {"label": "Comparisons for a found key", "unit": "", "type": "number"},
    },
    "token-bucket": {
        "requests": {"label": "Requests", "unit": "", "type": "number"},
        "accepted": {"label": "Accepted", "unit": "", "type": "number"},
        "rejected": {"label": "Rejected", "unit": "", "type": "number"},
        "rejected_share": {"label": "Rejected share", "unit": "%", "type": "number"},
        "first_reject_s": {"label": "First rejection at", "unit": "s", "type": "number"},
    },
    "consistent-hashing": {
        "busiest_share": {"label": "Busiest node vs fair share", "unit": "×", "type": "number"},
        "quietest_share": {"label": "Quietest node vs fair share", "unit": "×", "type": "number"},
        "keys_moved": {"label": "Keys moved by the change", "unit": "%", "type": "number"},
        "ideal_moved": {"label": "Least possible to move", "unit": "%", "type": "number"},
        "modulo_moved": {"label": "Moved with hash mod N", "unit": "%", "type": "number"},
    },
    "cache-eviction": {
        "lru_hits": {"label": "LRU hit ratio", "unit": "%", "type": "number"},
        "lfu_hits": {"label": "LFU hit ratio", "unit": "%", "type": "number"},
        "fifo_hits": {"label": "FIFO hit ratio", "unit": "%", "type": "number"},
        "cached_share": {"label": "Keys that fit", "unit": "%", "type": "number"},
    },
    "btree-index": {
        "fanout": {"label": "Children per inner page", "unit": "", "type": "number"},
        "rows_per_leaf": {"label": "Rows per leaf page", "unit": "", "type": "number"},
        "height": {"label": "Levels", "unit": "", "type": "number"},
        "disk_reads": {"label": "Disk reads per lookup", "unit": "", "type": "number"},
        "size_mb": {"label": "Index size", "unit": "MB", "type": "number"},
    },
    "retries": {
        "amplification": {
            "label": "Load multiplier on the failing service",
            "unit": "×",
            "type": "number",
        },
        "bottom_rps": {"label": "Requests reaching it", "unit": "/s", "type": "number"},
        "success": {"label": "Requests that succeed in the end", "unit": "%", "type": "number"},
        "top_only_amplification": {
            "label": "Multiplier, retrying at the top only",
            "unit": "×",
            "type": "number",
        },
        "top_only_success": {
            "label": "Success, retrying at the top only",
            "unit": "%",
            "type": "number",
        },
    },
}
