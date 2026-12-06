# R54 staged follow-on: remove unused semantic completion wiring

Parent 8d097761ff0171cb5c48ed042b230f161dc2ed03 is #759's combined candidate, not yet merged. Do not push these changes into #759 while its exact-head checks run. No separate pull request yet.

The complete PersistentWebToolAgent module stores semantic_completion but has no call or read. WebLookupService stores backup_query but has no call or read after removal of the old executor and factory callback. Remove these parameters/attributes, the unused production injection and the old backup query module. Preserve semantic decision validation and generated-query coverage directly through ResearchSemanticSession; extend the tracked reference regression to cover distinctive removed names. Keep configured_completion itself, ResearchEpisode, semantic_session and query_plan, old optional trace write/read contracts, and admitted completion unchanged. No data changes or model calls.

Candidate needs full-tree reference checks for removed constructor arguments and module, exact-head full CI and successful parent retirement acceptance. Targeted remote inspection does not establish absence of all external callers.
