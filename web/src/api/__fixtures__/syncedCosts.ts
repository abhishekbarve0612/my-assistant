// Captured from the synced backend cost_report with a disposable SQLite database.
// Synthetic local, paid (3 microdollars) and unpriced calls; no provider traffic or owner data.
export const syncedCosts = {
  "days": 30,
  "total_usd": "0.000003",
  "by_model": [
    {
      "model": "paid:fixture",
      "calls": 1,
      "cost_usd": "0.000003"
    },
    {
      "model": "unknown:fixture",
      "calls": 1,
      "cost_usd": "0.00"
    },
    {
      "model": "local:fixture",
      "calls": 1,
      "cost_usd": "0.00"
    }
  ],
  "lines": [
    {
      "day": "2026-10-23",
      "model": "unknown:fixture",
      "tier": "background",
      "calls": 1,
      "failed_calls": 0,
      "input_tokens": 100,
      "output_tokens": 10,
      "cache_read_tokens": 0,
      "cache_write_tokens": 0,
      "unpriced_calls": 1,
      "cost_usd": "0.00"
    },
    {
      "day": "2026-10-23",
      "model": "paid:fixture",
      "tier": "conversation",
      "calls": 1,
      "failed_calls": 0,
      "input_tokens": 100,
      "output_tokens": 10,
      "cache_read_tokens": 0,
      "cache_write_tokens": 0,
      "unpriced_calls": 0,
      "cost_usd": "0.000003"
    },
    {
      "day": "2026-10-23",
      "model": "local:fixture",
      "tier": "light",
      "calls": 1,
      "failed_calls": 0,
      "input_tokens": 100,
      "output_tokens": 10,
      "cache_read_tokens": 0,
      "cache_write_tokens": 0,
      "unpriced_calls": 0,
      "cost_usd": "0.00"
    }
  ]
};
