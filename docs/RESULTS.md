# Results

Generated from `latest.json` on 20261211-152025 (2 passes × 42 tickets per mode).

## Headline

| Metric | No memory (baseline) | Meko | Difference |
|---|---|---|---|
| Prompt tokens per ticket | 11,058 | 3,204 | -71.0% |
| Total prompt tokens | 928,902 | 269,147 | 3.45× fewer |
| Agent steps per ticket | 3.0 | 2.83 | -5.7% |
| Quality score (0-100) | 71.7 | 74.5 | +2.8 |
| Runs measured | 84 | 84 |  |

## First time vs repeat (Meko)

| Ticket class | Runs | Steps | Prompt tokens | Quality |
|---|---|---|---|---|
| First time (no verified fix yet) | 16 | 2.88 | 3,045 | 70.6 |
| Repeat (fix already in memory) | 68 | 2.82 | 3,242 | 75.4 |

## Per family

| Family | Baseline tokens | Meko tokens | Baseline quality | Meko quality | Meko steps |
|---|---|---|---|---|---|
| ALR | 11,058 | 2,978 | 80 | 80 | 3.00 |
| API | 11,063 | 3,296 | 70 | 74 | 3.00 |
| BIL | 11,076 | 3,180 | 82 | 81 | 3.00 |
| DSH | 11,008 | 2,575 | 55 | 55 | 3.00 |
| EXP | 11,017 | 3,090 | 68 | 72 | 3.00 |
| ING | 11,109 | 3,277 | 76 | 81 | 2.62 |
| SSO | 11,051 | 3,268 | 64 | 70 | 2.20 |
| WHK | 11,022 | 3,931 | 68 | 72 | 3.00 |

## Per pass (does it get better as memory fills?)

| Pass | Prompt tokens | Steps | Quality |
|---|---|---|---|
| pass 1 | 2,889 | 2.90 | 75.4 |
| pass 2 | 3,520 | 2.76 | 73.7 |

## What the datapack holds after the run

| Field | Value |
|---|---|
| knowledge_count | 76 |
| knowledge_base_file_count | 1 |
| memory_count | 6 |
| collective_memory_count | 2 |
| conversation_count | 123 |

Meko's own accounting: 84 searches, 367,400 tokens sent, 94% saved against sending the whole datapack.

Figures: `figures/tokens-per-ticket.png`, `figures/quality.png`, `figures/first-vs-repeat.png`. Per-run rows: `results/results.csv`. Per-ticket traces: `results/traces/`.
