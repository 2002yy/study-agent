# Project 10x R5: legacy evidence closure retirement (candidate)

Parent 0104fa76c1f50e7e196824d62cee6126f632b650. User-approved B-Search retirement (scheme C); no production behavior change intended.

R4 full-checkout reverse-reference audit (run 47549386022, job 145765321255): the old research_claims, research_claim_verifier, research_gap_planner and research_notebook modules have no observed production caller outside the retired B-Search closure. link_discovery is NOT in the closure: answer_evidence imports prose_blocks and question_terms. Retain link_discovery, its direct tests, goal derivation/classification tests, RSS/Atom parser, HTTP safety, learner shadow isolation and telemetry sink. Retain distinct src/web/research/gap_planner.py and tests/test_research_gap_planner.py. The R4 audit rejected the retained BSEARCH_STANDARD_SHADOW_LOG configuration because its regex matched a prefix of the log setting; the new check matches exact retired switch names, not that retained path.

Current production contract mapping:
- fabricated citations, unknown evidence IDs, unsupported conclusions: src/application/answer_claim_binder.py::_claim_support_bindings and tests/test_answer_claim_binder.py, tests/test_answer_claim_crosslingual.py (wrong-source, fabricated quotation, wrong number, insufficient material).
- locatable quotation, numeric/version evidence: binder's _paraphrase_confidence and _specific_tokens_within; current tests above. The old loose/elided span matching and independent coverage/number-corroboration algorithms are NOT asserted to be identical.
- preserve read bodies, identity, recovery, bounded evidence: src/tools/research_budget.py::_record_read and recall; tests/test_autonomous_research.py (stable source, per-read bodies, cache/recall); tests/test_persistent_web_agent.py (checkpoint/resume/preview) and tests/test_research_process_recovery.py; src/web/answer_evidence.py and tests/test_answer_evidence.py (source allocation, deduplication, cross-language body, raw body retention).
- missing material and publication: existing autonomous task ledger, evidence gate and binder; no claim of identical old goal coverage, attribution/ranking, or follow-up heuristics. Historical scenarios (foreign subject, both comparison sides, late source window, numerical conflicts) remain accessible at parent. They should be replayed against the current engine as explicit research quality experiments, not kept as a second inactive executor.

Remove four disconnected modules and four exclusively legacy test files. The retained production tests are not rewritten or removed to force a pass. This deliberately retires standalone old experimental Python interfaces, not live product features. Current semantic quality is not demonstrated equivalent; no paid calls. Full non-documentation dependency scan (including test-module references), retained current tests, full backend regression, mypy and browser acceptance required before main merge. Exact baseline and parent stay recoverable in Git.

R2 exact-head full backend: 5818 passed / 14 skipped; R3: 160 passed. R4 L0/retained tests and mypy passed; full backend was still running when checked. R5 unmerged, not accepted yet.

Touched code: 1698 physical lines retired, 31 legacy test functions retired, not counted as passes.
