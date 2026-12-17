# Phase 0 integration baseline
Integrates selected fixes on origin/main without importing generated data from the divergent local branch.

| Area | Result | Decision |
| --- | --- | --- |
| Explicit Fast Chat | Ported | MiniMax preference in one TypeScript config, offered only if server advertises it |
| Chat history controls | Ported | Fix nested controls and panel layering |
| Fresh chat restoration | Ported | Skip unsaved draft lookups, preserve saved thread lookup |
| Complaint classified as app launch | Ported | Keep explicit launch requests and exclude background work complaints |
| Test identity and screenshots | Fixed | Store test output outside tracked source, generated screenshot fixture |
| Credentials | Preserved upstream CI and strengthened | Detect xKiro secrets even in docs and test fixtures |
| Python versions | Verified isolated venv | pydantic 2.13.4, huggingface_hub 0.34.0 |
| Fast Chat allowlist | Resolved | Owner chose A, exact MiniMax and DeepSeek IDs are now defaults; unknown IDs remain rejected |
| Local swarm, studio, voice and creative features | Skipped | Require separate dependency and acceptance review |
| Runtime data and generated output | Skipped | Original working directory retained intact |

No live paid provider benchmark was run. MiniMax's 1.0 to 1.4 seconds is an earlier user-supplied measurement.
Review docs/phase0-inventory.md for path overlap counts. No automatic merge or branch deletion.
