# R50 combined retirement candidate

Base 2e5d88573426735d9698239be53f4992ce566c66; combines #755, #756, #758 and original #759 into #759. All four original heads passed their configured CI. Latest main (#757) also passed. Exact tree comparison verifies all copied/removed files match their original base, except chat_service.py where the shadow-only removal is reapplied to current main, preserving all three R46 shared preparation stages.

The new checkout regression scans tracked code/config for removed modules and distinctive symbols, checks direct imports of the retired lookup helpers and plan_queries, and reports only path/line/symbol. It is not a proof against dynamically assembled names or outside-repository callers; local environment, telemetry and third-party compositions remain unverified. CI must pass on the combined exact head before merging; the four original PRs are retained until that result. No production configuration, migration, database or live model calls are changed.
