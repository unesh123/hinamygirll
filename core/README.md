# HINA Core

A small, solid restart of HINA: **1 agent loop, 1 model, real memory, honest tools.** About 900 lines instead of 2,000+ files. The old code on `main` is untouched.

## What she does

- **Agent loop**: think → call tools → read the receipts → repeat → answer. Streams live, up to 12 steps per message.
- **Memory**: saves lasting facts about you to SQLite and loads them into every chat. You can see and delete them in the Memory tab.
- **Tools**: `web_search`, `fetch_url`, `run_python`, `read_file` / `write_file` / `list_files` (inside `core/data/workspace` only), `github` (read-only), `remember` / `update_memory` / `forget`.
- **Receipts**: every tool returns `ok: true/false`. HINA is told never to claim success without `ok: true`, and the UI shows a green ✓ or red ✗ card for each call.
- **Fast / Deep**: 2 models you choose. If xKiro refuses one, she says so. She never silently switches.
- **Voice**: mic input (Chrome, Edge, Safari) and ElevenLabs replies, both optional.

## Run it

```bash
cd core
python -m venv .venv && .venv\Scripts\activate      # Windows (macOS/Linux: source .venv/bin/activate)
pip install -r requirements.txt
copy .env.example .env                                # then fill in .env
python -m hina                                        # open http://127.0.0.1:8800
```

In `.env` you need at least `XKIRO_API_KEY` and `HINA_MODEL_FAST`. To see the model ids your key can use, start the server and open `http://127.0.0.1:8800/api/models`. Choose models that support tool calling. `EXA_API_KEY` is strongly recommended, since free DuckDuckGo search gets blocked sometimes.

## Tests

```bash
cd core && python -m pytest -q
```

10 tests run against a fake xKiro that speaks the real streaming protocol: casual chat (no tools), the memory round trip, failed-tool honesty, real Python runs, workspace escape blocking, a bad key, no silent model switching, the step limit, and the full HTTP API.

## Safety notes

- `run_python` runs real code on your machine with a timeout. Only run HINA locally, or set `HINA_ALLOW_CODE=false`.
- There's no login. Keep it on `127.0.0.1` and don't expose it to the internet.
- Keys live in `core/.env` only, which is git-ignored.

## What's next (1 PR each, only after it works for real)

1. Port the best of the old UI (avatar, voice call screen) on top of this loop.
2. GitHub write tools (branch, commit, PR) with approval.
3. Scheduled tasks and reminders.
4. Gmail and Calendar.
