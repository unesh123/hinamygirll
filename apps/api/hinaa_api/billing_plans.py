"""HINA NPR subscription plans & exact token-budget unit economics.

Single source of truth for `/api/v1/billing/plans`, the Pricing modal
(Bank QR -> WhatsApp verification flow), and the Enterprise Admin Panel
(assign encrypted dedicated API key to the customer's Google account).

Exact 3 paid tiers mapped cleanly to upstream $5 / $20 / $100 plans at a
conservative planning FX rate (`1 USD = 138 NPR`):
- Pro   ($5   -> NPR 999/mo):    cost NPR 690 + infra NPR 60   = NPR 249 floor profit (NPR 450-600 typical)
- Max   ($20  -> NPR 3,499/mo):  cost NPR 2,760 + infra NPR 140 = NPR 599 net profit
- Ultra ($100 -> NPR 15,999/mo): cost NPR 13,800 + infra NPR 400 = NPR 1,799 net profit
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
        "modelTier": "HINA Core Pool (42 fast models + daily refill)",
        "keyMode": "shared_pool",
        "allowanceHeadline": "Daily refill · never hard-locked",
        "defaultAllowedModels": ["core-fast"],
        "upstreamBudgetNpr": 40,
        "gatewayAndInfraNpr": 15,
        "netProfitNpr": -55,
        "marginPct": 0,
        "features": [
            "Daily credit refill so chat never feels stuck",
            "42 fast core models for everyday chat & learning",
            "3 MP4 previews & 5 live web builds / month",
            "Reference beat/palette analysis & uploads",
        ],
        "limitsNote": "Shared low-cost pool. Dedicated keys & frontier reasoning start on Pro.",
    },
    {
        "id": "pro",
        "name": "Pro",
        "badge": "Starter · $5 tier",
        "priceNpr": 999,
        "priceUsdApprox": 5,
        "monthlyCredits": 50_000_000,
        "dailyRefillCredits": 0,
        "maxDepth": "deep",
        "bestOfN": 1,
        "mp4ExportsPerMonth": 30,
        "webBuildsPerMonth": 60,
        "modelTier": "Dedicated Key · Opus 5, GPT-6.2 Sol, DeepSeek V4.1",
        "keyMode": "dedicated_per_customer",
        "allowanceHeadline": "Up to $75 Claude/GPT value · 50M free tokens/mo",
        "defaultAllowedModels": ["openai/gpt-6.2-sol", "anthropic/claude-opus-5", "deepseek/v4.1-flash", "glm/5.3", "qwen/3.8-max", "kimi/k3.1-pro"],
        "upstreamBudgetNpr": 690,
        "gatewayAndInfraNpr": 60,
        "netProfitNpr": 249,
        "marginPct": 25,
        "typicalProfitNote": "NPR 249 floor profit at 100% $5 key burn; NPR 450–600 typical.",
        "features": [
            "Dedicated API key linked to your Google account",
            "Up to $75 shared Claude/GPT allowance + 50M free tokens/mo",
            "Opus 5 · GPT-6.2 Sol · GLM-5.3 · DeepSeek V4.1 · Qwen3.8 · Kimi K3.1",
            "25 images/day · 100 web searches/day · 3 web research runs/mo",
            "30 beat-synced MP4 exports with real reference song muxing",
        ],
        "limitsNote": "Bank QR checkout -> WhatsApp verification -> Admin activates your Google account.",
    },
    {
        "id": "max",
        "name": "Max",
        "badge": "Recommended · $20 tier",
        "priceNpr": 3_499,
        "priceUsdApprox": 20,
        "monthlyCredits": 200_000_000,
        "dailyRefillCredits": 0,
        "maxDepth": "ultra",
        "bestOfN": 3,
        "mp4ExportsPerMonth": 120,
        "webBuildsPerMonth": 250,
        "modelTier": "Dedicated Key · Unlocks Opus 5.5 + 5 more",
        "keyMode": "dedicated_per_customer",
        "allowanceHeadline": "Up to $300 Claude/GPT value · 200M free tokens/mo",
        "defaultAllowedModels": ["openai/gpt-6.2-sol", "anthropic/claude-opus-5.5", "anthropic/claude-opus-5", "google/gemini-2.5-pro", "deepseek/v4.1-flash"],
        "upstreamBudgetNpr": 2_760,
        "gatewayAndInfraNpr": 140,
        "netProfitNpr": 599,
        "marginPct": 17,
        "typicalProfitNote": "Exact NPR 599 net profit per verified $20 customer.",
        "features": [
            "Everything in Pro + unlocks Opus 5.5 & 5 extra frontier models",
            "Up to $300 shared Claude/GPT allowance + 200M free tokens/mo",
            "Ultra mode (48 steps · best-of-3 QA selection · target 9/10)",
            "100 images/day · 300 web searches/day · 10 web research runs/mo",
            "60fps pop-art & kinetic MP4 + full-stack React/FastAPI builds",
        ],
        "limitsNote": "Dedicated $20-tier key assigned to your Google account after WhatsApp verification.",
    },
    {
        "id": "ultra",
        "name": "Ultra",
        "badge": "All-day agents · $100 tier",
        "priceNpr": 15_999,
        "priceUsdApprox": 100,
        "monthlyCredits": 1_000_000_000,
        "dailyRefillCredits": 0,
        "maxDepth": "persistent",
        "bestOfN": 5,
        "mp4ExportsPerMonth": 500,
        "webBuildsPerMonth": 1000,
        "modelTier": "Dedicated Priority Key · Unlocks GPT-6.3 Astra + 11 more",
        "keyMode": "dedicated_per_customer",
        "allowanceHeadline": "Up to $1,500 Claude/GPT value · 1B free tokens/mo",
        "defaultAllowedModels": ["*"],
        "upstreamBudgetNpr": 13_800,
        "gatewayAndInfraNpr": 400,
        "netProfitNpr": 1_799,
        "marginPct": 11,
        "typicalProfitNote": "Exact NPR 1,799 net profit per verified $100 customer (within 1K–2K target).",
        "features": [
            "Everything in Max + unlocks GPT-6.3 Astra & 11 extra frontier models",
            "Up to $1,500 shared Claude/GPT allowance + 1B free tokens/mo",
            "Max (96 steps · Bo5) & Persistent (240 steps) autonomous agents",
            "300 images/day · 1,500 web searches/day · 40 web research runs/mo",
            "Priority Docker sandbox, FFmpeg renders & dedicated onboarding",
        ],
        "limitsNote": "Dedicated $100-tier key assigned to your Google account after WhatsApp verification.",
    },
]


def get_plan_by_id(plan_id: str) -> dict[str, Any] | None:
    pid = (plan_id or "").strip().lower()
    aliases = {"starter": "pro", "studio": "max", "enterprise": "ultra"}
    resolved = aliases.get(pid, pid)
    return next((p for p in BILLING_PLANS if p["id"] == resolved), None)


def get_billing_plans_payload() -> dict[str, Any]:
    """Return exact 3 paid NPR plans (+ Free) & WhatsApp QR activation metadata."""
    return {
        "currency": "NPR",
        "fxPlanningRate": FX_NPR_PER_USD,
        "activationModel": "bank_qr_whatsapp_verify_google_account",
        "paymentAutomationStatus": {
            "bank_qr": "live_manual_whatsapp_verify",
            "esewa_qr": "live_manual_whatsapp_verify",
            "khalti_qr": "live_manual_whatsapp_verify",
            "note": "Customer scans Bank QR, pays in NPR, sends screenshot + Google signup email on WhatsApp. Admin verifies & assigns a dedicated encrypted key in the Admin Panel.",
        },
        "plans": BILLING_PLANS,
    }
