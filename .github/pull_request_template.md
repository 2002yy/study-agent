<!-- Default PR template. Use not_run/not_applicable; never invent test or model evidence. -->
## User task, priority and causal owner

- Priority: P0 / P1 / P2 / P3 (choose one)
- Loop: static / dynamic / combined
- Owner: model / retrieval / orchestration-contract / UI / infrastructure
- User-visible problem and expected behavior:
- Locked scope, non-scope and affected branch/base/head:

## Static evidence (exact head)

- Exact HEAD and relevant diff:
- Failing reproduction and negative control:
- L0/L1/L2/L3 as applicable:
- CI run on exact head and its required outcomes:

## Dynamic evidence (actual or not_run)

- Actual Study Agent assistant_message and user-visible behavior:
- Real ChatGPT comparison on the same task (with tool differences noted):
- First substantive answer, answer completeness, failure/correction observations:
- Dynamic state: observed / not_run / not_applicable (why):
- Trace/artifacts and verified facts (never infer model quality from CI):

## Safety, cost and decision

- Provider/model and permission to spend, or not_applicable:
- Durable experiment ID, shared budget ledger and remaining cap, or not_applicable:
- Privacy, evidence, misleading-claim and regression checks:
- Decision: engineering-only / product-go / product-no-go
- Known limitations and one next slice:

## Adjacent findings (unfixed)

- Findings noticed but deliberately left out of this PR (priority, file:line, suggested fix, risk), or `none`:
- Backlog or document where recorded:

<!-- See docs/PRODUCT_ITERATION_POLICY.md; docs/PROJECT_STATUS.md owns current progress. -->
