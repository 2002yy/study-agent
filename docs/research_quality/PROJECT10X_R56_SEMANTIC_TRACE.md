# R56 staged semantic trace retirement

Parent 9dc8fa73aecc6c8dd49bde63b9d6a054fa883cc7 (#760), not yet merged. PersistentWebToolAgent._record_trace supplies no semantic episode or event kwargs. Remove the optional old semantic trace writer and specialized active episode reader; retain generic historical run reads and stored context fields. Preserve the existing false barrier for ordinary traces and the cancellation/failure checkpoint behavior when calls exist. No migration or historical record rewrite. Keep ResearchEpisode, ResearchSemanticSession, semantic admission, query_plan and deterministic recovery unchanged.

The extended checkout regression guards the removed reader name and direct record_tool_trace keyword calls. Existing owner test checks ordinary traces do not manufacture episodes or events. Full-tree tests and CI must pass before merge; dynamic kwargs and external clients are not fully proven absent. Staged follow-on branch only, to avoid restarting #760 checks.
