# R44 candidate: retire only the unused multi-round semantic planning adapter

Base 560acb44a76258d21c8816dbc23b31007faa3071. Do not remove semantic_recovery or semantic_admission.

Source evidence: the production persistent agent stores semantic_completion without consuming it in resolve; live backup_query directly constructs ResearchEpisode and ResearchSemanticSession and invokes interpret. The live admitted_chat path uses AdmittedCompletion and semantic_admission imports PlanningIdentity. The old deterministic fallback still accepts query_plan/semantic_session. Keep these paths, identity format and model prompt/validation unchanged.

Candidate removes PlanningRound, SemanticQueryPlanner, bounded_session_factory and plan_queries, retaining PlanningIdentity and its existing import path. The adapter-specific episode merge/observation-claim tests are retired; retained session history isolation, call limit, deadline, context degradation, identity validation and query executor tests are exercised directly. Add a real backup-query regression with fake model completion. No new paid calls.

Before merge: local full-tree reference audit of the four removed symbols (including imports/monkeypatches/scripts), check external consumers and explicit legacy compositions, verify that no other production path uses the adapter, and exact-head full CI. Remote code-search results are incomplete and cannot establish absence. This is an independent draft, not a conclusion that every semantic recovery path is obsolete. No changes to main or #754/#755.
