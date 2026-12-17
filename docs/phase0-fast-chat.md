# Fast Chat selection
The single ordered preference is apps/web/src/features/providers/fastChat.ts.
MiniMax M2.5 Highspeed is the preferred fast model. The previous measurements supplied by the owner were 1.0 to 1.4 seconds. No new live benchmark was run in Phase 0.
DeepSeek is a compatible alternate only when the preferred model is absent.
The button requires the backend to advertise a configured model. It does not overwrite an explicit saved selection.
The owner selected option A on December 17. The default allowlist now explicitly includes MiniMax Highspeed and DeepSeek V3.2 alongside existing Qwen entries, in config.py only. Unknown IDs remain rejected. Configuration still requires an xKiro credential; no live benchmark was run.
