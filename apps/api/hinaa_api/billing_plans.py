"""Public-safe HINA subscription plans & private admin cost-basis defaults.

IMPORTANT SECURITY RULE:
- `get_public_billing_plans_payload()` strips ALL private cost, profit, and
  margin fields so customers NEVER see owner costs or profit margins!
- `get_admin_plans_payload()` returns full cost/profit advisory metadata and is
  reachable ONLY behind authenticated `/api/v1/admin/*` endpoints.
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
        "compareAtNpr": 0,
        "priceUsdApprox": 0,
        "monthlyCredits": 150_000,
        "dailyRefillCredits": 10_000,
        "maxDepth": "balanced",
        "bestOfN": 1,
        "mp4ExportsPerMonth": 3,
        "webBuildsPerMonth": 5,
        "schedulerMaxJobs": 1,
        "schedulerMinIntervalMin": 1440,
        "purchasable": False,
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
            "1 daily scheduled agent job",
        ],
        "limitsNote": "Shared pool. Dedicated keys & frontier reasoning start on Pro.",
    },
    {
        "id": "pro",
        "name": "Pro",
        "badge": "Starter",
        "priceNpr": 999,
        "compareAtNpr": 1_499,
        "priceUsdApprox": 5,
        "monthlyCredits": 50_000_000,
        "dailyRefillCredits": 0,
        "maxDepth": "deep",
        "bestOfN": 1,
        "mp4ExportsPerMonth": 30,
        "webBuildsPerMonth": 60,
        "schedulerMaxJobs": 10,
        "schedulerMinIntervalMin": 60,
        "purchasable": True,
        "modelTier": "Dedicated Key · Opus 5, GPT-6.2 Sol, DeepSeek V4.1",
        "keyMode": "dedicated_per_customer",
        "allowanceHeadline": "Up to $75 Claude/GPT value · 50M free tokens/mo",
        "defaultAllowedModels": [
            "openai/gpt-6.2-sol",
            "anthropic/claude-opus-5",
            "deepseek/v4.1-flash",
            "glm/5.3",
            "qwen/3.8-max",
            "kimi/k3.1-pro",
        ],
        "upstreamBudgetNpr": 690,
        "gatewayAndInfraNpr": 60,
        "netProfitNpr": 249,
        "marginPct": 25,
        "features": [
            "Dedicated API key linked to your Google account",
            "Up to $75 shared Claude/GPT allowance + 50M free tokens/mo",
            "Opus 5 · GPT-6.2 Sol · GLM-5.3 · DeepSeek V4.1 · Qwen3.8 · Kimi K3.1",
            "25 images/day · 100 web searches/day · 10 scheduled agent jobs",
            "30 beat-synced MP4 exports with real reference song muxing",
        ],
        "limitsNote": "Activated on your Google account after QR payment verification.",
    },
    {
        "id": "max",
        "name": "Max",
        "badge": "Recommended",
        "priceNpr": 3_499,
        "compareAtNpr": 4_999,
        "priceUsdApprox": 20,
        "monthlyCredits": 200_000_000,
        "dailyRefillCredits": 0,
        "maxDepth": "ultra",
        "bestOfN": 3,
        "mp4ExportsPerMonth": 120,
        "webBuildsPerMonth": 250,
        "schedulerMaxJobs": 50,
        "schedulerMinIntervalMin": 15,
        "purchasable": True,
        "modelTier": "Dedicated Key · Unlocks Opus 5.5 + 5 more",
        "keyMode": "dedicated_per_customer",
        "allowanceHeadline": "Up to $300 Claude/GPT value · 200M free tokens/mo",
        "defaultAllowedModels": [
            "openai/gpt-6.2-sol",
            "anthropic/claude-opus-5.5",
            "anthropic/claude-opus-5",
            "google/gemini-2.5-pro",
            "deepseek/v4.1-flash",
        ],
        "upstreamBudgetNpr": 2_760,
        "gatewayAndInfraNpr": 140,
        "netProfitNpr": 599,
        "marginPct": 17,
        "features": [
            "Everything in Pro + unlocks Opus 5.5 & 5 extra frontier models",
            "Up to $300 shared Claude/GPT allowance + 200M free tokens/mo",
            "Ultra mode (48 steps · best-of-3 QA selection · target 9/10)",
            "100 images/day · 300 searches/day · 50 scheduled agent jobs",
            "60fps pop-art & kinetic MP4 + full-stack React/FastAPI builds",
        ],
        "limitsNote": "Activated on your Google account after QR payment verification.",
    },
    {
        "id": "ultra",
        "name": "Ultra",
        "badge": "All-day agents",
        "priceNpr": 15_999,
        "compareAtNpr": 19_999,
        "priceUsdApprox": 100,
        "monthlyCredits": 1_000_000_000,
        "dailyRefillCredits": 0,
        "maxDepth": "persistent",
        "bestOfN": 5,
        "mp4ExportsPerMonth": 500,
        "webBuildsPerMonth": 1000,
        "schedulerMaxJobs": 250,
        "schedulerMinIntervalMin": 5,
        "purchasable": True,
        "modelTier": "Dedicated Priority Key · Unlocks GPT-6.3 Astra + 11 more",
        "keyMode": "dedicated_per_customer",
        "allowanceHeadline": "Up to $1,500 Claude/GPT value · 1B free tokens/mo",
        "defaultAllowedModels": ["*"],
        "upstreamBudgetNpr": 13_800,
        "gatewayAndInfraNpr": 400,
        "netProfitNpr": 1_799,
        "marginPct": 11,
        "features": [
            "Everything in Max + unlocks GPT-6.3 Astra & 11 extra frontier models",
            "Up to $1,500 shared Claude/GPT allowance + 1B free tokens/mo",
            "Max (96 steps · Bo5) & Persistent (240 steps) autonomous agents",
            "300 images/day · 1,500 searches/day · 250 scheduled agent jobs",
            "Priority Docker sandbox, FFmpeg renders & dedicated onboarding",
        ],
        "limitsNote": "Activated on your Google account after QR payment verification.",
    },
]

_PRIVATE_PLAN_KEYS = {"upstreamBudgetNpr", "gatewayAndInfraNpr", "netProfitNpr", "marginPct", "typicalProfitNote"}


def strip_private_plan_fields(plan: dict[str, Any]) -> dict[str, Any]:
    """Never leak owner cost basis, net profit, or margin math to public clients."""
    return {k: v for k, v in plan.items() if k not in _PRIVATE_PLAN_KEYS}


def get_plan_by_id(plan_id: str) -> dict[str, Any] | None:
    pid = (plan_id or "").strip().lower()
    aliases = {"starter": "pro", "studio": "max", "enterprise": "ultra"}
    resolved = aliases.get(pid, pid)
    return next((p for p in BILLING_PLANS if p["id"] == resolved), None)


def get_billing_plans_payload() -> dict[str, Any]:
    """Public-safe plans payload (ZERO cost, profit, or margin data exposed)."""
    return {
        "currency": "NPR",
        "activationModel": "bank_qr_whatsapp_verify_google_account",
        "plans": [strip_private_plan_fields(p) for p in BILLING_PLANS],
    }


def get_admin_plans_payload() -> dict[str, Any]:
    """Admin-only plans payload including private cost/margin advisory fields."""
    return {
        "currency": "NPR",
        "fxPlanningRate": FX_NPR_PER_USD,
        "plans": BILLING_PLANS,
    }
