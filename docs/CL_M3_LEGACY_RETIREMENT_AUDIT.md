# CL-M3 legacy runtime retirement (R42)

Baseline: main `560acb44a76258d21c8816dbc23b31007faa3071`. Decision: retire the obsolete CL-M3 research execution and read API as one subsystem; keep historical schema migrations and data.

## Evidence supplied by the local deployment audit

The user's local read-only report (not independently executed in this remote session) found no production creation path or concrete in-repo executor, both coordinator/factory flags unset, no frontend/observed log callers of the three legacy GET routes, and zero rows in all five CL-M3 tables in the actual v31 runtime database. The autonomous engine had 16 web_lookup_runs (15 completed, 1 failed). External clients and other installations were not exhaustively observable.

Remote source inspection confirmed the old API was read-only, startup required an explicitly supplied executor, the checked autonomous entry points did not use the old coordinator/state/tier repositories, and the old tests used ScriptedExecutor. Preserve autonomous run, ownership, budget, cancellation, recovery and event paths unchanged.

## Scope and migration decision

Remove nine legacy runtime modules, the four runtime factories, old app worker lifecycle and three mounted GET endpoints, thirteen legacy-only test files plus their shared fixture. No runtime compatibility shim; no drop/delete of stored rows. Do not retire live similarly named research state block, progress trace, semantic recovery, spend or web lookup tests.

Retain the original DDL migrations 27–29 and SCHEMA_VERSION=31, rather than skipping them: the settlement suite constructs genuine v29 databases and verifies failed migration 30 leaves version 29. Reusing or skipping old migrations would alter that test and historical upgrade semantics. These DDL-only modules are not active research execution. New installations may still create empty legacy tables; no cleanup migration is included.

Add regression checks for absence of the three old routes, presence of autonomous endpoints, and preservation of representative historical rows across all five tables on a v29→current upgrade. The existing historical CL-M3 contract and archive documents remain intact.

Exact-head full CI, remaining references, migration checks, and autonomous behavior tests are required before merge. The remote session cannot independently inspect the deployed database or external clients. PR #753's small refactor of the retired modules is superseded by this deletion, not to be merged.
