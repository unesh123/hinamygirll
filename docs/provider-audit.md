# HINA Provider Audit & Lockdown Report (`Stage 1A`)

- **Audit Date**: `2026-12-02`
- **Approved Primary**: `xkiro` (`openai/gpt-6.2-sol`) via `https://api.xkiro.com/v1` (Pro plan; explicitly labeled **`via xKiro proxy`** in the UI) — selected because direct OpenAI (`openai-responses` `gpt-6.2-sol`) returned `HTTP 402` (`quota/billing limit`).
- **Approved Fallbacks**: *(none)* — `HINAA_APPROVED_FALLBACK_MODELS=""`, `HINAA_AUTO_FALLBACK_ENABLED=false`
- **Anthropic Block & Optional First-Party Provider**:
  - `anthropic/*` models are **permanently blocked** on `xkiro` (`routing_policy.py`, `services.py`, `xkiro_catalog.py`).
  - Optional first-party `anthropic` provider (`https://api.anthropic.com`, `ANTHROPIC_API_KEY`) added and **disabled** (`HINAA_ANTHROPIC_ENABLED=false`, `state="disabled"`) for the later model A/B harness.
- **Backend-Enforced Denylist Tokens** (case-insensitive substring/word check on primary + all fallbacks):
  `abliterated`, `uncensored`, `refuseless`, `jailbreak`, `:free`, `-free`, `flash`, `lite`, `mini`, `nano` (plus `luna` tier & provider ID containing `refuseless`).
  Boot **fails immediately** (`RuntimeError`) if configured `PRIMARY_PROVIDER`, `HINAA_PROVIDER_MODE`, `HINAA_PRIMARY_BRAIN`, `PRIMARY_MODEL`, or `HINAA_APPROVED_FALLBACK_MODELS` violates the lock/denylist.

## 1. Root Cause Investigation: How `refuseless` / `kimi-k3.1-pro-abliterated-free` Became Primary
- **Git History Check**: `git log -S "refuseless"` returned **0 commits**. `refuseless` was never committed to git history; it existed in uncommitted local workspace changes (recorded under `hina_plan/DECISIONS.md` `DEC-001` as a temporary workaround while direct OpenAI billing returned HTTP `402`).
- **Environment Overrides (`apps/api/.env.local`)**:
  - `L47`: `HINAA_PROVIDER_MODE=refuseless`
  - `L336`: `HINAA_PRIMARY_BRAIN=refuseless`
  - `L344`: `HINAA_VISIBLE_PROVIDERS=refuseless,openai-responses,xkiro,claude,cx-gateway,local`
  - `L363-367`: `REFUSELESS_API_KEY`, `REFUSELESS_BASE_URL=https://api.refuseless.com/v1`, `REFUSELESS_MODEL=kimi-k3.1-pro-abliterated-free`, `PRIMARY_PROVIDER=refuseless`, `PRIMARY_MODEL=kimi-k3.1-pro-abliterated-free`
- **Code Entry Points Cleaned in Stage 1A**:
  - `apps/api/hinaa_api/routing_policy.py` (`resolve_primary_config`, `resolve_user_facing_primary`)
  - `apps/api/hinaa_api/config.py` (`Settings` defaults, `refuseless_*` properties, `resolve_primary_brain`, boot validator)
  - `apps/api/hinaa_api/main.py` (`_BRAIN_PROVIDER_IDS`, `/api/capabilities`, `/api/v1/providers`, startup self-check)
  - `apps/api/hinaa_api/services.py` (`ProviderRouter.llm`, `_brain_model`, `_fallback_candidate_modes`, stream/turn fallback guards)
  - `apps/api/hinaa_api/agent/live_agentic_service.py`, `apps/api/hinaa_api/remotion/director.py`, `apps/api/hinaa_api/capabilities.py`, `apps/api/hinaa_api/providers/capabilities.py`, `apps/api/hinaa_api/providers/openai_llm.py`, `apps/api/hinaa_api/models.py`, `apps/api/hinaa_api/cognitive/resilient_router.py`
  - UIs purged cleanly in both `apps/web-v2/src/` and `apps/web/src/`.

## 2. Complete LLM & Gateway Provider Matrix (All Configured Provider Groups)

> Only `xkiro` (`openai/gpt-6.2-sol`, labeled **`via xKiro proxy`**) is enabled and routable (`HINAA_ENABLED_PROVIDERS=xkiro`) because direct OpenAI billing returned `HTTP 402`. Every other remote LLM provider/proxy — including optional first-party `anthropic` (`HINAA_ANTHROPIC_ENABLED=false`) — is **turned off (`state="disabled"`)** and blocked from routing.

| Provider ID | Base URL | First-Party vs Third-Party Proxy | Key Present? | Currently Routable? | Default Model in Config | Lockdown Status |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `xkiro` | `https://api.xkiro.com/v1` | Third-party proxy (Pro plan) | Yes | **Yes (Locked Primary via xKiro proxy)** | `openai/gpt-6.2-sol` | Active primary (`anthropic/*` blocked on xKiro; zero fallbacks) |
| `openai-responses` | `https://api.openai.com/v1/responses` | First-party (OpenAI direct) | Yes | No | `gpt-6.2-sol` | Disabled (`HTTP 402 quota/billing limit` on live probe) |
| `anthropic` | `https://api.anthropic.com` | First-party (Anthropic direct) | Optional (`ANTHROPIC_API_KEY`) | No | `claude-sonnet-4-6` | Disabled until `ANTHROPIC_API_KEY` + `HINAA_ANTHROPIC_ENABLED=true` (for A/B harness) |
| `openai` | `https://api.openai.com/v1` | First-party (OpenAI direct chat) | Yes | No | `gpt-6.2-sol` | Disabled (`state=disabled`) |
| `claude` | `https://api.mwapi.dev` | Third-party proxy (`api.mwapi.dev`) | Yes | No | `claude-haiku-5-5` | Disabled (`state=disabled`) |
| `gemini` (`real`) | `https://generativelanguage.googleapis.com` | First-party (Google Gemini) | Yes | No | `gemini-3.5-flash-lite` | Disabled (`state=disabled`; default model also denylisted) |
| `qwen` | `https://dashscope-intl.aliyuncs.com/compatible-mode/v1` | First-party (Alibaba DashScope) | No | No | `qwen3.7-plus` | Disabled (`state=disabled`) |
| `groq` | `https://api.groq.com/openai/v1` | First-party (Groq) | No | No | `llama-3.1-8b-instant` | Disabled (`state=disabled`) |
| `cx-gateway` | `https://router.bynara.id/v1` | Third-party proxy (`bynara`) | Yes | No | `cx/gpt-5.6-sol` | Disabled (`state=disabled`) |
| `agent-router` | `https://router.bynara.id/v1` | Third-party proxy (`bynara`) | Yes | No | `agnes-2.5-flash` | Disabled (`state=disabled`; default model also denylisted) |
| `codecraft` | `https://codecraftapi.com/v1` | Third-party proxy | Yes | No | `claude-3-7-sonnet` | Disabled (`state=disabled`) |
| `custom` | `https://codecraftapi.com/v1` | Third-party proxy (`CodeCraft` / Codex alias) | Yes | No | `Kimi-K2.6` | Disabled (`state=disabled`) |
| `pgsgrove` | `https://api.pgsgrove.com/v1` | Third-party proxy | Yes | No | `glm-5.3-flash` | Disabled (`state=disabled`; default model also denylisted) |
| `apmix` | `https://api.apmix.ai/v1` | Third-party proxy | Yes | No | `claude-sonnet-4-6-free` | Disabled (`state=disabled`; `-free` also denylisted) |
| `oxion` | `https://oxionai.com/v1` | Third-party proxy | Yes | No | `claude-3-7-sonnet` | Disabled (`state=disabled`) |
| `seekai` | `https://seekai.cc/v1` | Third-party proxy | Yes | No | `glm-5.3-flash` | Disabled (`state=disabled`; default model also denylisted) |
| `tokentable` | `https://tokentable.asia/v1` | Third-party proxy | Yes | No | `auto` | Disabled (`state=disabled`) |
| `cavoti` | `https://cavoti.com/` | Third-party proxy | Yes | No | `claude-fable-5` | Disabled (`state=disabled`) |
| `experiential` | `https://api.experientiallabs.ai/v1` | Third-party proxy | Yes | No | `claude-opus-5.5` | Disabled (`state=disabled`) |
| `gmi` | `https://console.gmicloud.ai/user-console/ie` | Cloud inference host | Yes | No | `deepseek-ai/deepseek-v4.1-flash-1017` | Disabled (`state=disabled`; default model also denylisted) |
| `respan` | `https://api.respan.ai/api` | Third-party proxy | Yes | No | `gpt-4o-mini` | Disabled (`state=disabled`; `mini` also denylisted) |
| `coarena` | `https://coarena.ai/api/v1` | Third-party proxy | Yes | No | `deepseek-v4-1-flash-1017` | Disabled (`state=disabled`; default model also denylisted) |
| `toptools` | `https://top-tools-ai.com/api/v1` | Third-party proxy | Yes | No | `Top-Tools-Ai-Pro` | Disabled (`state=disabled`) |
| `tokenrouter` | `https://api.tokenrouter.com/v1` | Third-party proxy | Yes | No | `deepseek/deepseek-chat` | Disabled (`state=disabled`) |
| `cantrustai` | `https://api.cantrustai.xyz/v1` | Third-party proxy | Yes | No | `deepseek/deepseek-v4.1-flash` | Disabled (`state=disabled`; default model also denylisted) |
| `ollama` | `http://localhost:11434` | Local self-hosted daemon | Local URL | No | `SparkLLM/Spark-X2.5-1.7B:latest` | Disabled (`state=disabled`) |
| `omniroute` | `http://127.0.0.1:20128/v1` | Local proxy gateway | Key present (disabled flag) | No | `auto` | Disabled (`state=disabled`) |
| `refuseless` | *(removed; was `https://api.refuseless.com/v1`)* | Third-party proxy (**DENYLISTED**) | Commented / Removed | **No (Blocked)** | *(removed)* | Removed from all routing, UI pickers, and provider lists; permanently rejected by denylist |
| `local` | `local://cpu` | Local built-in fallback | Built-in | Unit tests / explicit local only | `local-cpu` | Not promoted to cloud primary |
| `mock` | `mock://local` | Local deterministic test double | Built-in | Unit tests / explicit mock only | `mock` | Not promoted to cloud primary |

## 3. Non-LLM Tool, Image, Search & Speech Services (Config Audit)
- `openai-image`: Configured in `apps/api/.env.local` pointing to third-party proxy `https://api.xkiro.com/v1` (`model=openai/gpt-image-2.5`, key present). Flagged for user awareness — not an LLM chat/planning brain, not in LLM routing.
- `articul8` (Bivia decision API): `https://app.articul8.ai/home`, third-party decision tool, key present, excluded from LLM chat routing (`state=untested`).
- `youcom`: `https://api.you.com` / `https://ydc-index.io`, first-party web search tool, key present (`state=healthy`).
- `elevenlabs` (`https://api.elevenlabs.io`), `deepgram`, `fish-audio` (`https://api.fish.audio`): first-party speech/TTS/STT services, keys present.
- `azure-speech` (`eastasia`): disabled unless opted in.
- `mlai-code` (`https://code.ml.ai`): cloud routines tool connector, key present (`state=healthy`).
- `tinyfish`: web search/fetch tool, no key (`state=unavailable`).
