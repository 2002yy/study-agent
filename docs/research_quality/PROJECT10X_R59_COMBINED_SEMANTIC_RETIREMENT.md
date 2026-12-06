# R59 combined semantic retirement acceptance

Base main c0a9710fde9ffdf0f680296776c32b167cc7d08b passed push CI 47670216527. Original #760 head 9dc8fa73 failed CI 47670271359: 4959 passed, 3 failed, 14 skipped; full checkout audit scanned 1259 files and identified exactly three residual semantic constructor arguments in two tests and the real-stack research server. Browser gates also failed. Remove those obsolete arguments; replace vacuous callback assertions with actual fallback run-kind and deep loop invocation assertions. Preserve browser fixtures and all current production gates.

Integrate consecutive R56–R58 candidates on the existing #760 branch for one complete CI run, not four independent PRs. Exact-head CI and reference check required before merge; R57 multi-facet behavior and R58 migrated quota/settlement tests require specific scrutiny. No local full checkout or paid calls.
