import { useEffect, useMemo, useState } from 'react';
import { Calculator, Check, CreditCard, Info, ShieldCheck, Sparkles, X } from 'lucide-react';
import { getBackendUrl } from '@/lib/backend';

interface BillingPlan {
  id: string;
  name: string;
  badge: string;
  priceNpr: number;
  priceUsdApprox: number;
  monthlyCredits: number;
  dailyRefillCredits: number;
  maxDepth: string;
  bestOfN: number;
  mp4ExportsPerMonth: number;
  webBuildsPerMonth: number;
  modelTier: string;
  upstreamBudgetNpr: number;
  gatewayAndInfraNpr: number;
  netProfitNpr: number;
  marginPct: number;
  features: string[];
  limitsNote: string;
}

const FALLBACK_PLANS: BillingPlan[] = [
  {
    id: 'free',
    name: 'Free',
    badge: 'Always free',
    priceNpr: 0,
    priceUsdApprox: 0,
    monthlyCredits: 150_000,
    dailyRefillCredits: 10_000,
    maxDepth: 'balanced',
    bestOfN: 1,
    mp4ExportsPerMonth: 3,
    webBuildsPerMonth: 5,
    modelTier: 'HINA Core Pool (fast routed + daily refill)',
    upstreamBudgetNpr: 40,
    gatewayAndInfraNpr: 15,
    netProfitNpr: -55,
    marginPct: 0,
    features: ['Daily credit refill so chat never hard-locks', 'Core fast models for chat & study', '3 MP4 previews / mo', '5 web prototype builds / mo'],
    limitsNote: 'Low-cost pool models only; frontier reasoning requires Starter+.',
  },
  {
    id: 'starter',
    name: 'Starter',
    badge: 'Best value',
    priceNpr: 999,
    priceUsdApprox: 7,
    monthlyCredits: 1_500_000,
    dailyRefillCredits: 0,
    maxDepth: 'deep',
    bestOfN: 1,
    mp4ExportsPerMonth: 20,
    webBuildsPerMonth: 40,
    modelTier: 'Dedicated Key · 6.2-sol + Vision',
    upstreamBudgetNpr: 690,
    gatewayAndInfraNpr: 60,
    netProfitNpr: 249,
    marginPct: 25,
    features: ['Dedicated API key assigned after QR verification', '6.2-sol reasoning + vision access', '20 beat-synced MP4 exports with song mux', '40 live web builds + Playwright QA'],
    limitsNote: 'Worst-case $5 key cap keeps NPR 249 floor profit (NPR 500+ typical).',
  },
  {
    id: 'pro',
    name: 'Creator Pro',
    badge: 'Popular',
    priceNpr: 1_999,
    priceUsdApprox: 14,
    monthlyCredits: 3_800_000,
    dailyRefillCredits: 0,
    maxDepth: 'ultra',
    bestOfN: 3,
    mp4ExportsPerMonth: 60,
    webBuildsPerMonth: 120,
    modelTier: 'Dedicated Key · Frontier + Ultra Best-of-3',
    upstreamBudgetNpr: 1_100,
    gatewayAndInfraNpr: 120,
    netProfitNpr: 779,
    marginPct: 39,
    features: ['Dedicated frontier API key', 'Ultra (48 steps · best-of-3 · QA 9/10)', '60fps pop-art & kinetic MP4 + song sync', 'Full-stack React + FastAPI scaffolding'],
    limitsNote: 'Hard NPR 1,100 API cap; ~NPR 779+ net profit/user.',
  },
  {
    id: 'studio',
    name: 'Studio',
    badge: 'Power users',
    priceNpr: 4_490,
    priceUsdApprox: 33,
    monthlyCredits: 9_000_000,
    dailyRefillCredits: 0,
    maxDepth: 'max',
    bestOfN: 5,
    mp4ExportsPerMonth: 180,
    webBuildsPerMonth: 350,
    modelTier: 'Dedicated Priority Key · Max Best-of-5',
    upstreamBudgetNpr: 2_200,
    gatewayAndInfraNpr: 290,
    netProfitNpr: 2_000,
    marginPct: 45,
    features: ['Dedicated priority key', 'Max (96 steps · best-of-5) + Persistent', 'Priority Docker sandbox & FFmpeg renders', 'GitHub / Cloudflare / VPS deploy bundles'],
    limitsNote: 'Hard NPR 2,200 API cap; ~NPR 2,000 net profit/user.',
  },
  {
    id: 'enterprise',
    name: 'Agency',
    badge: 'Scale',
    priceNpr: 11_900,
    priceUsdApprox: 86,
    monthlyCredits: 25_000_000,
    dailyRefillCredits: 0,
    maxDepth: 'persistent',
    bestOfN: 5,
    mp4ExportsPerMonth: 500,
    webBuildsPerMonth: 1000,
    modelTier: 'Dedicated Team Keys · All Frontier + SLA',
    upstreamBudgetNpr: 5_500,
    gatewayAndInfraNpr: 700,
    netProfitNpr: 5_700,
    marginPct: 48,
    features: ['Multi-key team allocation', 'Isolated workspaces & priority queue', 'Custom domain & VPS pipelines', 'Direct admin onboarding & top-ups'],
    limitsNote: 'Hard NPR 5,500 API cap; ~NPR 5,700 net profit/user.',
  },
];

const fmtNpr = (n: number) => `NPR ${n.toLocaleString('en-NP')}`;
const fmtCredits = (n: number) => (n >= 1_000_000 ? `${(n / 1_000_000).toFixed(1)}M` : `${Math.round(n / 1000)}K`);

export default function PricingModal({ onClose }: { onClose: () => void }) {
  const [plans, setPlans] = useState<BillingPlan[]>(FALLBACK_PLANS);
  const [tab, setTab] = useState<'plans' | 'economics'>('plans');
  const [annual, setAnnual] = useState(false);
  const [selectedNotice, setSelectedNotice] = useState('');
  const [simCounts, setSimCounts] = useState<Record<string, number>>({ free: 500, starter: 120, pro: 60, studio: 20, enterprise: 5 });

  useEffect(() => {
    const base = getBackendUrl();
    if (!base) return;
    fetch(`${base}/api/v1/billing/plans`)
      .then((r) => (r.ok ? r.json() : null))
      .then((data: { plans?: BillingPlan[] } | null) => {
        if (data?.plans?.length) setPlans(data.plans);
      })
      .catch(() => undefined);
  }, []);

  const sim = useMemo(() => {
    let revenue = 0;
    let apiBudget = 0;
    let infraAndFee = 0;
    for (const pl of plans) {
      const n = simCounts[pl.id] ?? 0;
      revenue += n * pl.priceNpr;
      apiBudget += n * pl.upstreamBudgetNpr;
      infraAndFee += n * pl.gatewayAndInfraNpr;
    }
    const net = revenue - apiBudget - infraAndFee;
    return { revenue, apiBudget, infraAndFee, net, margin: revenue > 0 ? Math.round((net / revenue) * 100) : 0 };
  }, [plans, simCounts]);

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-2 backdrop-blur-sm sm:p-4" role="dialog" aria-modal="true" aria-label="HINA Plans and NPR Pricing">
      <div className="hairline flex max-h-[94vh] w-full max-w-5xl flex-col overflow-hidden rounded-2xl border bg-bg shadow-2xl">
        <div className="flex flex-wrap items-center gap-3 border-b border-line/10 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-2">
            <Sparkles size={16} className="text-accent" />
            <h2 className="font-display text-base font-medium text-ink sm:text-lg">HINA Plans &amp; NPR Token Economics</h2>
          </div>
          <div className="ml-auto flex items-center gap-1 rounded-lg bg-line/[0.06] p-0.5 text-xs">
            <button onClick={() => setTab('plans')} className={`rounded-md px-2.5 py-1 font-medium transition-colors ${tab === 'plans' ? 'bg-surface text-ink shadow-sm' : 'text-faint hover:text-ink'}`}>
              <CreditCard size={12} className="mr-1 inline" /> Plans
            </button>
            <button onClick={() => setTab('economics')} className={`rounded-md px-2.5 py-1 font-medium transition-colors ${tab === 'economics' ? 'bg-surface text-ink shadow-sm' : 'text-faint hover:text-ink'}`}>
              <Calculator size={12} className="mr-1 inline" /> Margin Math
            </button>
          </div>
          <button onClick={onClose} className="btn-ghost !p-1.5" aria-label="Close pricing">
            <X size={16} />
          </button>
        </div>

        <div className="scroll-thin flex-1 overflow-y-auto p-4 sm:p-6">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
            <p className="max-w-2xl text-xs leading-relaxed text-dim sm:text-sm">
              Built for Nepal &amp; global creators in <strong className="text-ink">NPR</strong>. Free users get a daily refill on fast pool models; paid tiers unlock frontier reasoning, Ultra/Max best-of-N video renders, and strict API caps protecting unit margins.
            </p>
            {tab === 'plans' && (
              <button onClick={() => setAnnual((v) => !v)} className="hairline inline-flex items-center gap-2 rounded-full border px-3 py-1 text-xs font-medium text-ink hover:border-accent/60">
                <span>{annual ? 'Annual (15% off)' : 'Monthly'}</span>
                <span className={`h-2 w-2 rounded-full ${annual ? 'bg-ok' : 'bg-faint'}`} />
              </button>
            )}
          </div>

          {tab === 'plans' ? (
            <>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-5">
                {plans.map((pl) => {
                  const displayNpr = annual && pl.priceNpr > 0 ? Math.round(pl.priceNpr * 0.85) : pl.priceNpr;
                  const highlight = pl.id === 'starter' || pl.id === 'pro';
                  return (
                    <div key={pl.id} className={`hairline flex flex-col rounded-xl border p-3.5 ${highlight ? 'border-accent/50 bg-accent/[0.04]' : 'bg-surface/70'}`}>
                      <div className="flex items-center justify-between gap-1">
                        <span className="font-display text-sm font-medium text-ink">{pl.name}</span>
                        <span className={`rounded px-1.5 py-0.5 font-mono text-[9.5px] ${highlight ? 'bg-accent/15 text-accent' : 'bg-line/[0.08] text-faint'}`}>{pl.badge}</span>
                      </div>
                      <div className="mt-2.5 flex items-baseline gap-1">
                        <span className="font-display text-xl font-semibold text-ink">{fmtNpr(displayNpr)}</span>
                        <span className="text-[11px] text-faint">/mo</span>
                      </div>
                      <div className="font-mono text-[10px] text-faint">
                        {pl.priceUsdApprox > 0 ? `~$${annual ? Math.round(pl.priceUsdApprox * 0.85 * 10) / 10 : pl.priceUsdApprox} · ` : ''}
                        {fmtCredits(pl.monthlyCredits)} credits
                      </div>
                      <div className="mt-2.5 rounded-md bg-bg/70 px-2 py-1 text-[10.5px] text-dim">{pl.modelTier}</div>
                      <ul className="mt-3 flex-1 space-y-1.5 text-[11.5px] leading-snug text-dim">
                        {pl.features.map((f) => (
                          <li key={f} className="flex items-start gap-1.5">
                            <Check size={12} className="mt-0.5 shrink-0 text-ok" />
                            <span>{f}</span>
                          </li>
                        ))}
                      </ul>
                      <button
                        onClick={() =>
                          setSelectedNotice(
                            pl.priceNpr === 0
                              ? 'Free plan is active by default once user accounts & credit ledger launch.'
                              : `${pl.name} (${fmtNpr(displayNpr)}/mo) selected — automated eSewa / Khalti / Stripe checkout activates as soon as merchant keys and the credit ledger are wired.`,
                          )
                        }
                        className={`mt-4 w-full rounded-lg px-3 py-2 text-xs font-medium transition-colors ${highlight ? 'bg-accent text-white hover:opacity-90' : 'hairline border text-ink hover:border-accent/60'}`}
                      >
                        {pl.priceNpr === 0 ? 'Current Default' : `Choose ${pl.name}`}
                      </button>
                    </div>
                  );
                })}
              </div>

              {selectedNotice && (
                <div className="mt-4 flex items-start gap-2 rounded-xl border border-accent/30 bg-accent/[0.06] px-3.5 py-2.5 text-xs text-ink">
                  <Info size={14} className="mt-0.5 shrink-0 text-accent" />
                  <span>{selectedNotice}</span>
                </div>
              )}

              <div className="mt-4 flex items-start gap-2 rounded-xl border border-warn/30 bg-warn/[0.05] px-3.5 py-2.5 text-[11.5px] text-dim">
                <ShieldCheck size={14} className="mt-0.5 shrink-0 text-warn" />
                <span>
                  <strong className="text-ink">Payment &amp; ledger status:</strong> eSewa, Khalti, and Stripe merchant webhooks are not live yet. This page shows final NPR pricing and enforces transparent per-tier token caps so you never bleed money on API overages.
                </span>
              </div>
            </>
          ) : (
            <div className="space-y-4">
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                <div className="hairline rounded-xl border bg-surface p-3">
                  <div className="font-mono text-[10px] uppercase text-faint">Monthly Revenue</div>
                  <div className="mt-1 font-display text-lg font-semibold text-ink">{fmtNpr(sim.revenue)}</div>
                </div>
                <div className="hairline rounded-xl border bg-surface p-3">
                  <div className="font-mono text-[10px] uppercase text-faint">Max Upstream API Cap</div>
                  <div className="mt-1 font-display text-lg font-semibold text-amber-400">{fmtNpr(sim.apiBudget)}</div>
                </div>
                <div className="hairline rounded-xl border bg-surface p-3">
                  <div className="font-mono text-[10px] uppercase text-faint">Gateway + Infra</div>
                  <div className="mt-1 font-display text-lg font-semibold text-dim">{fmtNpr(sim.infraAndFee)}</div>
                </div>
                <div className="hairline rounded-xl border border-ok/30 bg-ok/[0.06] p-3">
                  <div className="font-mono text-[10px] uppercase text-ok">Projected Net Profit</div>
                  <div className="mt-1 font-display text-lg font-semibold text-ok">
                    {fmtNpr(sim.net)} <span className="text-xs font-normal">({sim.margin}%)</span>
                  </div>
                </div>
              </div>

              <div className="overflow-x-auto rounded-xl border border-line/10">
                <table className="w-full min-w-[640px] text-left text-xs">
                  <thead className="bg-surface/80 font-mono text-[10px] uppercase text-faint">
                    <tr>
                      <th className="px-3 py-2">Plan</th>
                      <th className="px-3 py-2">Price (NPR)</th>
                      <th className="px-3 py-2">API Cap (NPR)</th>
                      <th className="px-3 py-2">Fee + Infra</th>
                      <th className="px-3 py-2">Net / User</th>
                      <th className="px-3 py-2">Margin</th>
                      <th className="px-3 py-2">Sim. Users</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line/[0.07]">
                    {plans.map((pl) => (
                      <tr key={pl.id} className="hover:bg-line/[0.02]">
                        <td className="px-3 py-2 font-medium text-ink">{pl.name}</td>
                        <td className="px-3 py-2 font-mono text-dim">{fmtNpr(pl.priceNpr)}</td>
                        <td className="px-3 py-2 font-mono text-amber-400">{fmtNpr(pl.upstreamBudgetNpr)}</td>
                        <td className="px-3 py-2 font-mono text-faint">{fmtNpr(pl.gatewayAndInfraNpr)}</td>
                        <td className={`px-3 py-2 font-mono font-medium ${pl.netProfitNpr >= 0 ? 'text-ok' : 'text-err'}`}>{fmtNpr(pl.netProfitNpr)}</td>
                        <td className="px-3 py-2 font-mono text-dim">{pl.priceNpr > 0 ? `${pl.marginPct}%` : 'CAC'}</td>
                        <td className="px-3 py-2">
                          <input
                            type="number"
                            min={0}
                            max={100000}
                            value={simCounts[pl.id] ?? 0}
                            onChange={(e) => setSimCounts((s) => ({ ...s, [pl.id]: Math.max(0, Number(e.target.value) || 0) }))}
                            className="w-20 rounded border border-line/15 bg-bg px-2 py-1 font-mono text-xs text-ink outline-none focus:border-accent"
                          />
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="text-[11px] text-faint">
                Planning FX: 1 USD = 138 NPR. Starter (NPR 999 / ~$7) guarantees <strong className="text-ok">NPR 249 floor profit</strong> even at 100% consumption of a dedicated $5 key (NPR 500–650 typical profit). Free users run on low-cost shared pool capacity with daily refills.
              </p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
