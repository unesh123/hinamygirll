"""HINA NPR subscription plans & exact token-budget unit economics.

Single source of truth shared between `/api/v1/billing/plans`, the Admin
Control Panel, and the Pricing UI. Every price/cost uses integer NPR (zero
float drift) at a conservative planning FX rate (`1 USD = 138 NPR`).

Starter (NPR 999/mo) supports assigning an isolated dedicated upstream API
key per verified customer after manual QR/payment verification in the Admin
Panel — guaranteeing NPR 249+ floor profit even at 100% consumption of a $5
upstream key, and NPR 500+ typical profit at normal monthly usage.
"""

from __future__ import annotations

from typing import Any

FX_NPR_PER_USD = 138

BILLING_PLANS: list[dict[str, Any]] = [
    {
        "id": "free",
        "name": "Free",
        "badge": "Always free",
        "priceNpr": 0,
        "priceUsdApprox": 0,
        "monthlyCredits": 150_000,
        "dailyRefillCredits": 10_000,
        "maxDepth": "balanced",
        "bestOfN": 1,
        "mp4ExportsPerMonth": 3,
        "webBuildsPerMonth": 5,
        "modelTier": "HINA Core Pool (fast routed + daily refill)",
        "keyMode": "shared_pool",
        "defaultAllowedModels": ["core-fast"],
        "upstreamBudgetNpr": 40,
        "gatewayAndInfraNpr": 15,
        "netProfitNpr": -55,
        "marginPct": 0,
        "features": [
            "Daily credit refill so chat never hard-locks",
            "HINA Core fast models for everyday chat & learning",
            "3 watermark-free MP4 previews per month",
            "5 live HTML/CSS/JS site & prototype builds per month",
            "Reference beat/palette measurement & library uploads",
        ],
        "limitsNote": "Shared low-cost pool; dedicated keys & 6.2-sol frontier reasoning start on Starter.",
    },
    {
        "id": "starter",
        "name": "Starter",
        "badge": "Best value",
        "priceNpr": 999,
        "priceUsdApprox": 7,
        "monthlyCredits": 1_500_000,
        "dailyRefillCredits": 0,
        "maxDepth": "deep",
        "bestOfN": 1,
        "mp4ExportsPerMonth": 20,
        "webBuildsPerMonth": 40,
        "modelTier": "Dedicated Key · 6.2-sol + Vision",
        "keyMode": "dedicated_per_customer",
        "defaultAllowedModels": ["openai/gpt-6.2-sol"],
        "upstreamBudgetNpr": 690,
        "gatewayAndInfraNpr": 60,
        "netProfitNpr": 249,
        "marginPct": 25,
        "typicalProfitNote": "Floor NPR 249 at 100% $5 key burn; typical NPR 500–650 profit on normal usage.",
        "features": [
            "Isolated dedicated customer API key assigned after payment verification",
            "Full 6.2-sol reasoning + vision access for chat, code & motion",
            "20 beat-synced MP4 exports with real reference song muxing",
            "40 interactive website & prototype builds + Playwright QA",
            "Devanagari + English kinetic typography & Studio PDF exports",
        ],
        "limitsNote": "Admin assigns a dedicated $5-tier key after verifying eSewa/Khalti/Bank QR payment.",
    },
    {
        "id": "pro",
        "name": "Creator Pro",
        "badge": "Popular",
        "priceNpr": 1_999,
        "priceUsdApprox": 14,
        "monthlyCredits": 3_800_000,
        "dailyRefillCredits": 0,
        "maxDepth": "ultra",
        "bestOfN": 3,
        "mp4ExportsPerMonth": 60,
        "webBuildsPerMonth": 120,
        "modelTier": "Dedicated Key · Frontier + Ultra Best-of-3",
        "keyMode": "dedicated_per_customer",
        "defaultAllowedModels": ["openai/gpt-6.2-sol", "anthropic/claude-opus-4"],
        "upstreamBudgetNpr": 1_100,
        "gatewayAndInfraNpr": 120,
        "netProfitNpr": 779,
        "marginPct": 39,
        "features": [
            "Dedicated high-quota API key with frontier reasoning models",
            "Ultra mode (48 steps · best-of-3 QA selection · target 9/10)",
            "60fps pop-art & kinetic typography MP4 renders with real song sync",
            "Full-stack React + FastAPI + SQLite project scaffolding",
            "Persistent cross-session checkpoints & shot example library",
        ],
        "limitsNote": "Dedicated customer key caps upstream spend at NPR 1,100 (~$8) per month.",
    },
    {
        "id": "studio",
        "name": "Studio",
        "badge": "Power users",
        "priceNpr": 4_490,
        "priceUsdApprox": 33,
        "monthlyCredits": 9_000_000,
        "dailyRefillCredits": 0,
        "maxDepth": "max",
        "bestOfN": 5,
        "mp4ExportsPerMonth": 180,
        "webBuildsPerMonth": 350,
        "modelTier": "Dedicated Priority Key · Max Best-of-5",
        "keyMode": "dedicated_per_customer",
        "defaultAllowedModels": ["openai/gpt-6.2-sol", "anthropic/claude-opus-4", "google/gemini-2.5-pro"],
        "upstreamBudgetNpr": 2_200,
        "gatewayAndInfraNpr": 290,
        "netProfitNpr": 2_000,
        "marginPct": 45,
        "features": [
            "Dedicated priority key for heavy creators & indie dev studios",
            "Max (96 steps · best-of-5) & Persistent (240 steps) runs",
            "Priority Docker sandbox builds, Playwright QA & FFmpeg rendering",
            "GitHub / Cloudflare / VPS deploy bundle generation",
            "Full Studio PDF & brand kit exports",
        ],
        "limitsNote": "Dedicated customer key caps upstream spend at NPR 2,200 (~$16) per month.",
    },
    {
        "id": "enterprise",
        "name": "Agency",
        "badge": "Scale",
        "priceNpr": 11_900,
        "priceUsdApprox": 86,
        "monthlyCredits": 25_000_000,
        "dailyRefillCredits": 0,
        "maxDepth": "persistent",
        "bestOfN": 5,
        "mp4ExportsPerMonth": 500,
        "webBuildsPerMonth": 1000,
        "modelTier": "Dedicated Team Keys · All Frontier + SLA",
        "keyMode": "dedicated_per_customer",
        "defaultAllowedModels": ["*"],
        "upstreamBudgetNpr": 5_500,
        "gatewayAndInfraNpr": 700,
        "netProfitNpr": 5_700,
        "marginPct": 48,
        "features": [
            "Multi-key dedicated allocation with isolated team workspaces",
            "All frontier models + custom model routing allowlist",
            "Custom domain, VPS & CI/CD deploy pipelines",
            "Commercial audio/video/document generation allowances",
            "Direct admin onboarding & instant key top-ups",
        ],
        "limitsNote": "Dedicated key pool capped at NPR 5,500 (~$40); net profit NPR 5,700/mo floor.",
    },
]


def get_plan_by_id(plan_id: str) -> dict[str, Any] | None:
    pid = (plan_id or "").strip().lower()
    return next((p for p in BILLING_PLANS if p["id"] == pid), None)


def get_billing_plans_payload() -> dict[str, Any]:
    """Return NPR plans plus transparent payment & admin-activation metadata."""
    return {
        "currency": "NPR",
        "fxPlanningRate": FX_NPR_PER_USD,
        "activationModel": "manual_qr_verify_then_dedicated_key",
        "paymentAutomationStatus": {
            "esewa": "manual_qr_verify_via_admin",
            "khalti": "manual_qr_verify_via_admin",
            "fonepay": "manual_qr_verify_via_admin",
            "stripe": "merchant_keys_required",
            "note": "Customers submit QR payment ref; Admin verifies payment and assigns an encrypted dedicated API key inside the Admin Control Panel.",
        },
        "creditWeights": {
            "coreFastPool": 1,
            "proReasoning": 4,
            "frontierVision": 6,
            "ultraBestOf3": 12,
        },
        "plans": BILLING_PLANS,
    }
