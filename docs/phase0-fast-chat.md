# Fast Chat selection
The single ordered preference is apps/web/src/features/providers/fastChat.ts.
MiniMax M2.5 Highspeed is the preferred fast model. The previous measurements supplied by the owner were 1.0–1.4 seconds. No new live benchmark was run in Phase 0.
DeepSeek is a compatible alternate only when the preferred model is absent.
The button requires the backend to advertise a configured model. It does not overwrite an explicit saved selection.
Upstream permits only Qwen through its default xKiro allowlist. This restriction is preserved with its tests. A deployment must explicitly configure an approved MiniMax model before Fast Chat can appear. This is an unresolved configuration difference with the original checkout.
