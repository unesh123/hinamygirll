"""HINA NPR subscription plans & exact token-budget unit economics.

Single source of truth shared between the API (`/api/v1/billing/plans`) and
the Pricing UI. Every number is integer NPR (no float drift) based on a
conservative FX planning rate (`1 USD = 138 NPR`).

Note: Automated eSewa / Khalti / Stripe payment webhooks and the per-user
credit ledger require merchant credentials before live charging is enabled.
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
        "modelTier": "HINA Core Pool (fast, low-cost routed models + daily refill)",
        "upstreamBudgetNpr": 40,
        "gatewayAndInfraNpr": 15,
        "netProfitNpr": -55,
        "marginPct": 0,
        "features": [
            "Daily credit refill so chat never feels hard-locked",
            "HINA Core fast models for everyday chat & learning",
            "3 watermark-free 720p/1080p MP4 previews per month",
            "5 live HTML/CSS/JS site & prototype builds per month",
            "Reference beat/palette measurement & library uploads",
        ],
        "limitsNote": "Uses low-cost pool routing; frontier reasoning & Ultra/Max require a paid plan.",
    },
    {
        "id": "starter",
        "name": "Starter",
        "badge": "Best value",
        "priceNpr": 700,
        "priceUsdApprox": 5,
        "monthlyCredits": 1_200_000,
        "dailyRefillCredits": 0,
        "maxDepth": "deep",
        "bestOfN": 1,
        "mp4ExportsPerMonth": 15,
        "webBuildsPerMonth": 30,
        "modelTier": "HINA Pro Reasoning + Vision (strict token cap)",
        "upstreamBudgetNpr": 280,
        "gatewayAndInfraNpr": 60,
        "netProfitNpr": 360,
        "marginPct": 51,
        "features": [
            "1.2M weighted credits/mo (~120–180 chat turns or ~15–20 Deep runs)",
            "Access to frontier reasoning & vision models",
            "15 beat-synced MP4 exports with reference song muxing",
            "30 interactive website & prototype builds + Playwright checks",
            "Devanagari + English kinetic typography & Studio PDF exports",
        ],
        "limitsNote": "Strict upstream API budget cap (NPR 280 / ~$2.03) guarantees NPR 360 net profit per user.",
    },
    {
        "id": "pro",
        "name": "Creator Pro",
        "badge": "Popular",
        "priceNpr": 1_650,
        "priceUsdApprox": 12,
        "monthlyCredits": 3_200_000,
        "dailyRefillCredits": 0,
        "maxDepth": "ultra",
        "bestOfN": 3,
        "mp4ExportsPerMonth": 50,
        "webBuildsPerMonth": 100,
        "modelTier": "HINA Frontier Reasoning + Vision + Ultra Best-of-3",
        "upstreamBudgetNpr": 650,
        "gatewayAndInfraNpr": 110,
        "netProfitNpr": 890,
        "marginPct": 54,
        "features": [
            "3.2M weighted credits/mo across chat, motion & code",
            "Ultra mode (48 steps · best-of-3 QA selection · target 9/10)",
            "60fps pop-art & kinetic typography MP4 renders with real song sync",
            "Full-stack React + FastAPI + SQLite project scaffolding",
            "Auto-save high-scoring shots & persistent cross-session checkpoints",
        ],
        "limitsNote": "Upstream API cap NPR 650 (~$4.71); target net profit NPR 890/user/mo.",
    },
    {
        "id": "studio",
        "name": "Studio",
        "badge": "Power users",
        "priceNpr": 3_990,
        "priceUsdApprox": 29,
        "monthlyCredits": 7_800_000,
        "dailyRefillCredits": 0,
        "maxDepth": "max",
        "bestOfN": 5,
        "mp4ExportsPerMonth": 150,
        "webBuildsPerMonth": 300,
        "modelTier": "Priority Frontier Models + Max Best-of-5 + Persistent",
        "upstreamBudgetNpr": 1_450,
        "gatewayAndInfraNpr": 260,
        "netProfitNpr": 2_280,
        "marginPct": 57,
        "features": [
            "7.8M weighted credits/mo for heavy creators & indie devs",
            "Max (96 steps · best-of-5) & Persistent (240 steps) execution",
            "Priority Docker sandbox builds, Playwright QA & FFmpeg rendering",
            "GitHub/Cloudflare/VPS deploy bundle generation",
            "Full Studio PDF & brand kit generation",
        ],
        "limitsNote": "Upstream API cap NPR 1,450 (~$10.51); target net profit NPR 2,280/user/mo.",
    },
    {
        "id": "enterprise",
        "name": "Agency",
        "badge": "Scale",
        "priceNpr": 10_900,
        "priceUsdApprox": 79,
        "monthlyCredits": 22_000_000,
        "dailyRefillCredits": 0,
        "maxDepth": "persistent",
        "bestOfN": 5,
        "mp4ExportsPerMonth": 500,
        "webBuildsPerMonth": 1000,
        "modelTier": "Dedicated Frontier Pool + Custom Routing + SLA",
        "upstreamBudgetNpr": 3_750,
        "gatewayAndInfraNpr": 650,
        "netProfitNpr": 6_500,
        "marginPct": 60,
        "features": [
            "22M weighted credits/mo with pooled team access",
            "Isolated workspace storage & priority worker queue",
            "Custom domain, VPS & CI/CD deploy pipelines",
            "Commercial audio/video/document generation allowances",
            "Direct support & custom credit top-ups",
        ],
        "limitsNote": "Upstream API cap NPR 3,750 (~$27.17); target net profit NPR 6,500/user/mo.",
    },
]


def get_billing_plans_payload() -> dict[str, Any]:
    """Return NPR plans plus transparent payment readiness metadata."""
    return {
        "currency": "NPR",
        "fxPlanningRate": FX_NPR_PER_USD,
        "paymentAutomationStatus": {
            "esewa": "merchant_keys_required",
            "khalti": "merchant_keys_required",
            "stripe": "merchant_keys_required",
            "ledger": "planned_p0_blocker",
            "note": "Plans and unit economics are live; live charging activates once eSewa/Khalti/Stripe merchant keys and the user credit ledger are configured.",
        },
        "creditWeights": {
            "coreFastPool": 1,
            "proReasoning": 4,
            "frontierVision": 6,
            "ultraBestOf3": 12,
        },
        "plans": BILLING_PLANS,
    }
