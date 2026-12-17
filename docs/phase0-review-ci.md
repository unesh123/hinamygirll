# Baseline CI review

Commit 8ac75703, checked December 17. These are the completed jobs requested in review step 1. Correction commits require their own CI and remain a draft until acceptance.

| Check | Result | Run URL |
| --- | --- | --- |
| API tests (SQLite) | success | [Run](https://github.com/unesh123/hinamygirll/actions/runs/49962752820/job/154001761164) |
| web vitest + e2e | success | [Run](https://github.com/unesh123/hinamygirll/actions/runs/49962752820/job/154001761533) |
| API tests on Postgres 16 | success | [Run](https://github.com/unesh123/hinamygirll/actions/runs/49962752851/job/154001879666) |
| secret scan (gitleaks) | success | [Run](https://github.com/unesh123/hinamygirll/actions/runs/49962752838/job/154001760953) |
| dependency audit (pip-audit) | success | [Run](https://github.com/unesh123/hinamygirll/actions/runs/49962752838/job/154001761430) |
| docker build check | success | [Run](https://github.com/unesh123/hinamygirll/actions/runs/49962752838/job/154001761555) |

Vercel reports "Account is blocked." for hinamygirll, web and hinaa-workspace. See phase0-vercel.md. No Vercel settings were changed. Latest correction results are visible on [PR 37 checks](https://github.com/unesh123/hinamygirll/pull/37/checks).
