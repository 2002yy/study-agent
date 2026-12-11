# R63P6b — live paired research-phase qualification

This experiment calls the real persistent agent, not the mock server, but excludes final chat answer generation, UI and simultaneous research runs. Never interpret it as a completed end-to-end acceptance. No live call is authorized by this PR.

## Offline plan (no network)
```powershell
py -3.12 tools/benchmark_research_live.py --repeats 3
```
Four fixed questions, three arms, three repetitions, two cache states = 72 research runs. A = #830 fixed batches / 2; C = #840 dynamic / 8; D = C + parallel search. Rotate arm order for each matched question/repetition. Worktrees must contain exact tracked-clean pinned commits. For an initial smoke use a JSON case file with one question and --repeats 1 (six runs). Add a fixed public video URL, part and range via a case file when the local ASR runtime is ready.

## Local execution (explicit paid authorization required)
Create separate worktrees for the two pinned revisions, install their dependencies into the Python used to launch the tool, configure the local search/browser as usual, and pass a trusted DeepSeek config file. Example command with an operator-chosen cap:
```powershell
py -3.12 tools/benchmark_research_live.py --base D:\study-base --candidate D:\study-candidate --config D:\study-config\.env --artifact-dir D:\study-bench --experiment-id r63p6b --attempt first --repeats 1 --budget-cny <approved-cap> --allow-paid --execute
```
The cap and experiment ID are required; reuse the same root ledger for subsequent attempts. Each attempt directory is create-only. Paid independent DeepSeek Search/Fetch endpoints are forcibly disabled because their request caps are separate from the model spend ledger. Model pricing/allowlist reuse studyctl_live's existing guarded DeepSeek configuration; reservations are not actual billed cost. Do not use live personal credentials or outputs in a public PR. No remote paid execution in CI.

Each trial has an isolated runtime database, exports and media cache. A fresh process runs the question twice; warm_repeat means repeated execution in that same process, not a verified cache hit. Local search server, system DNS, browser profile and external caches are not reset. Outputs contain query, trace, run ID, elapsed research/outer wall time, usable/failed/unusable reads, selected sources, model usage and optional sampled worker RSS (psutil); CPU time is worker only, excludes child processes. Network bytes and semantic quality remain unknown, not zero. Compare same question/repetition/cache state; failed/incomplete cases remain visible; do not decide on latency without reviewing evidence. No hard P95 inference from three repetitions.

## Known limitations
The runner requires real local dependencies, configuration, network and a guarded paid budget; it was not executed against live services in this batch. It is a research-phase harness, not a full chat/answer or load benchmark. The baseline/candidate heads predate this tool and the candidate's historical fake-clock test fix; P6b does not alter their measured production code. Other application settings/environment and external cache effects require operator control. No external tool API spend is included. A timeout stops the child but does not prove remote/descendant work stopped. Review raw outputs before approving a default change.


## P6c audit amendment

Report direct C-to-D comparisons as well as A-to-C/A-to-D. Only completed, identified, error-free runs with positive finite wall time enter latency medians; partial runs remain recorded as incomplete pairs with reasons. This is not a quality pass. Observations must match the frozen plan's query, revision, concurrency and search switch. The worker writes each sample by temporary file plus replacement. Trial receipts include ledger totals when available and malformed sample diagnostics. Existing exhausted or differently capped experiments fail before worker launch. Run the artifact root outside both worktrees. Independent Firecrawl and hosted Jina fallbacks are also disabled. Worker uses isolated Python mode and validates the resolved DeepSeek provider/model before the first run; the configured search/browser services and operator-approved pricing still need preflight on the actual machine. Untracked/importable files in a worktree can affect results; use fresh dedicated worktrees. No paid run or full runtime acceptance is claimed by P6c.
