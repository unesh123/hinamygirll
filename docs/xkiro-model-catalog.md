# xKiro model visibility and selection

A working key and base URL do not expand Hina's configured model allowlist.
The owner's source env currently allows one model. The earlier private live-eval
preview deliberately replaced it with the single approved FREE model. Neither
list represented the account's complete catalog.

The owner requested their available Pro catalog. Authenticated GET /models returned
HTTP 200: 148 entries, 138 with confirmed chat access, 5 denied with
`plan_tier_too_low` and 5 `discontinued`. These are provider-reported metadata,
not proof that all 138 models successfully complete inference. No paid test
prompts were sent. Evidence: [desktop/mobile checks](evidence/p2a-xkiro-pro-selection.json).

The running private preview now uses those 138 exact IDs. The source env and keys
were not rewritten. Its unsaved default comes from the owner's env; an explicit
browser choice takes precedence. The free-only evaluation scripts stay free-only.

## Reusable opt-in startup

From the repository root, this checks only metadata and exits:

```powershell
apps/api/.venv/Scripts/python.exe apps/api/scripts/run_xkiro_catalog.py --env-file apps/api/.env.local --catalog-only
```

To start the normal local API with the authenticated catalog, stop the existing
API on that port first, then run:

```powershell
apps/api/.venv/Scripts/python.exe apps/api/scripts/run_xkiro_catalog.py --env-file apps/api/.env.local --port 8199 --web-origin http://127.0.0.1:4199
```

This is an explicit override of the narrow env allowlist for this process only.
It retains the env's other application settings, credentials and database;
it is not the isolated free-evaluation profile. Selecting or sending paid-model
requests can consume the account's allowance. Discovery itself uses only GET /models.
Ordinary application startup continues to respect its configured allowlist.
Restart after changing the key, URL, default model or account entitlement.

Discovery never inserts `*`, follows redirects with the credential, includes
unconfirmed access, or silently chooses another default. If the configured
default is unavailable, startup stops with an explicit error. Provider-denied
or discontinued models cannot be enabled by changing the frontend.

## Reload regression

The settings validator was rewriting every saved xKiro Qwen or MiniMax ID to
`mistralai/codestral-2508` on load. That substitution has been removed. Six new
round-trip tests cover free/paid Qwen, MiniMax and unaffected model families.
Choices already overwritten by the old build must be selected again.

Desktop 1440x900 and mobile 390x844 checks confirmed all 138 choices enabled,
six model-family choices surviving reload, no horizontal overflow, no page or
console errors, and zero inference requests. The router accepted all 138 IDs
as-is and rejected the ten denied/discontinued IDs with network calls prohibited.
