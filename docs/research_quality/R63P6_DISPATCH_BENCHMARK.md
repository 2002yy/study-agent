# R63P6a — controlled dispatch benchmark (not live research)

> Historical offline benchmark asset migrated from #846 without restoring the
> old search scheduling implementation. It extracts the dispatcher from the
> two pinned historical revisions below; it does not measure current `main`.
> The old paid live qualification runner/protocol is intentionally not migrated
> here and requires separate authorization. Do not change production defaults
> from this small controlled sample.

## Reproduction
Run from a git checkout containing both immutable revisions:
```powershell
py -3.12 tools/benchmark_tool_dispatch.py --repeats 5 --output _evidence/r63p6a.json
```
The tool extracts only the dispatcher AST from the two pinned versions of src/llm_client.py, uses a real loopback HTTP server with artificial delays, bypasses proxies, and validates each returned result at its original position. No paid calls, public network or production database. For source-file fallback the provenance is explicitly labeled; only use trusted source files.

Baseline #830 a2b6cc8173c911835fdd383792b66c951714743c (fixed batches, 2 workers), candidate #840 73a078c80920b6b64f27adf8fa509dabd99fe87f (dynamic refill). A2 retains 2 workers to examine algorithm effects; B/C use 4/8 workers and 2 per logical key, D enables parallel search with 8/2, E uses 16/4 and parallel search. All arms use identical 16-call workloads, five repetitions, rotated ordering.

## Observed P50 milliseconds (one controlled container run)
| Workload | A | A2 | B | C | D | E |
|---|---:|---:|---:|---:|---:|---:|
| distributed | 274.43 | 339.17 | 173.94 | 93.75 | 126.79 | 75.84 |
| host_skew | 303.60 | 275.16 | 179.29 | 195.17 | 156.74 | 123.06 |
| mixed | 349.17 | 387.45 | 271.92 | 237.86 | 133.86 | 75.60 |

90 dispatch trials, 1440 local HTTP operations, all valid. Actual source fragments supplied because container DNS could not access GitHub; trimmed text length and FNV-1a32 matched independent connector reads (2638/081579d3 and 3919/7100bbe7). Not a full checkout test. These are logical host identities, all socket traffic is loopback. Provider admission, cache/dedup, browser, ASR, external DNS/TLS, evidence quality, real model planning and production budgets are not exercised. Five samples per arm make nearest-rank P95 the maximum, not a reliable tail estimate. C and D are identical on read-only workloads; their differing timings demonstrate environmental noise. A2 does not show a consistent advantage. Do not change defaults based on this small benchmark.

## P6b live qualification protocol
Use separate worktrees and fresh isolated runtime/cache directories, matched model/provider and query set, identical budgets, explicit authorization for paid calls and a shared persistent spend ledger. Start with A/C/D; add B/E only if justified. At least three paired runs per representative question, rotate ordering, separate cold/warm runs, record exact revision/config and environment. Include multi-host documentation, same-domain reads, multi-query research, site-specific browser and media cases. Export actual run trace and use tools/audit_research_run.py; compare research wall time, completion and stop reason, usable/failed/unusable reads, distinct URL count, selected source quality, model calls and tokens, actual cost, and locally sampled CPU/RAM/network peaks. Record browser/provider failures and quotas. Do not treat repeated URL count as proof of duplicate fetches (ranges/modes can differ). Compare paired query results and quality before speed, no timing-only CI threshold. No real live run has been performed in this batch.
