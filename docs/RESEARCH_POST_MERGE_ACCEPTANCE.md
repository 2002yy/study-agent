# Research engine acceptance — post #848–#857

Baseline: main `18f7764d3318d726eb1dd54965562fc00fee4bb4`; CI run
[49611064816](https://github.com/2002yy/study-agent/actions/runs/49611064816)
passed. This establishes repository-level regression coverage, **not** live
provider accuracy or browser compatibility.

## A0 — deterministic integration

Run `python -m pytest -q tests/test_research_visual_acceptance.py` along with
the existing autonomous research, continuation, vision, video timeline and
browser suites. Exercise the real execution and evidence paths using a
deterministic provider stand-in. In particular, an earlier overview note
must not silently discharge a later detail batch; an identical sampling
request may be re-inspected after resume, and old cross-task batches must
not become obligations of the new question.

## A1 — live research acceptance (not run)

Use the same question, selected provider/model, configuration and spend
account on baseline and candidate when a paired comparison is useful.
Record commit, provider/model ID, elapsed wall time, actual usage and cost,
terminal reason, search/read attempts and usable results, evidence identities,
and coverage gaps. Save sanitized traces; never publish credentials or
base64 images. No result is a PASS solely because the tool returned success.

| Scenario | Task | Acceptance evidence |
|---|---|---|
| R1 | Find actual first-hand Linux.do/V2EX Cherry Studio usage, exclude promotion and reposts. | Original posts were opened; distinguish first-hand experience, inaccessible pages, and unverified claims. |
| R2 | SQLite WAL on network storage, then change to two containers sharing a local host volume. | Primary documentation and concrete counterexamples; retain valid old sources and re-evaluate the changed assumption. |
| R3 | Bilibili Blender 4.x geometry-node instancing tutorial. | Real video frame delivery and recorded observations, coarse-to-fine sampling around one relevant operation, timestamps and crop scope; distinguish visible actions from narration and inference. |
| R4 | A public dynamically rendered discussion page. | Explicit browse mode, real links and bounded scrolling/pagination; no fabricated content when login/verification blocks access. |
| R5 | Research a specific nonexistent version or unavailable result. | Explicit unresolved gap; no fabricated number, quote, citation or successful tool execution. |

Select specific public video and discussion URLs at execution time, verify
access, and record them with the trace. Do not assume a particular video
contains a claimed action before viewing it.

## Gates

1. Repository CI must pass for the candidate commit.
2. Verify local `browse` version, tool schemas, and paired-browser status.
   Verify exact configured DeepSeek Flash endpoint/model and optionally the
   explicitly configured local worker. Do not infer these from the coding
   tool's provider or subscription.
3. Obtain operator approval of the actual paid provider, per-run and total
   spend limits, and any paid model delegation before A1. Preserve the
   existing hard spending guard; do not lower research autonomy merely to
   fit a small test budget. If the approved cap is reached, record the
   unfinished question rather than silently restarting or increasing it.
4. Diagnose failures narrowly and rerun only affected cases when practical.

Status: A0 candidate tests submitted to CI; A1 unexecuted. No Codex or live
model calls were made during preparation.
