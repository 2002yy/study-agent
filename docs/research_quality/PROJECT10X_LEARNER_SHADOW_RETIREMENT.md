# R43 candidate: retire learner-state shadow measurement

Base: main 560acb44a76258d21c8816dbc23b31007faa3071. Independent draft; not a change to #754.

Production evidence: runtime_repository.get_chat_service constructs ExternalDataPolicyChatService with task-aware routing, pedagogy evaluation and web resolver, but no read_learner_model or shadow telemetry. PolicyChatService overrides _start_turn and has no learner shadow call. The base ChatService shadow read has an independent default-off flag and requires an injected reader; only telemetry consumes its result. The historical acceptance suite injects a fake reader and sink into the base service. The reviewed production composition therefore cannot execute the learner shadow path.

Retire the measurement hook, comparison model/observer/seam, bounded worker/telemetry implementation and their dedicated suites, and remove the retired acceptance suite from the teaching_voice impact manifest. Preserve learner_model, durable adapter, read_learner_model dependency and G1 adjudication/persistence restoration in base ChatService; preserve policy service, learning truth, learning authority and all current business behavior. No data/schema changes.

Limitations: exact full-tree references and local deployment configuration have not been established. GitHub code search returned incomplete zero results even for known references, so do not treat that as absence evidence. The shared shadow isolation/sink names may have external consumers. Before merging: full git grep for shadow modules, shadow_telemetry, LEARNER_STATE_SHADOW_READ, BSEARCH_STANDARD_SHADOW_LOG, BestEffortTelemetry, run_shadow_bounded, submit_shadow_bounded; inspect local configuration and actual telemetry usage; verify stage-gate references, full exact-head tests and Ruff/mypy. Restore any genuinely consumed generic utility rather than deleting it. No claim that every external caller is absent.

Separate finding: semantic_recovery.configured_completion is live in get_web_lookup_service backup_query. Do not retire that callback with obsolete semantic planner/recovery APIs without a caller and behavior audit.
