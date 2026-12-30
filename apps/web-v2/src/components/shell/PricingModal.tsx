import { useEffect, useMemo, useState } from 'react';
import { Calculator, Check, Copy, CreditCard, Download, ExternalLink, Loader2, MessageCircle, QrCode, ShieldCheck, Sparkles, X } from 'lucide-react';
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
  allowanceHeadline?: string;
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
    modelTier: 'HINA Core Pool (42 fast models + daily refill)',
    allowanceHeadline: 'Daily refill · never hard-locked',
    upstreamBudgetNpr: 40,
    gatewayAndInfraNpr: 15,
    netProfitNpr: -55,
    marginPct: 0,
    features: ['Daily credit refill so chat never feels stuck', '42 fast core models for chat & study', '3 MP4 previews & 5 web builds / mo', 'Reference beat/palette analysis'],
    limitsNote: 'Shared pool; dedicated keys start on Pro.',
  },
  {
    id: 'pro',
    name: 'Pro',
    badge: 'Starter · $5 tier',
    priceNpr: 999,
    priceUsdApprox: 5,
    monthlyCredits: 50_000_000,
    dailyRefillCredits: 0,
    maxDepth: 'deep',
    bestOfN: 1,
    mp4ExportsPerMonth: 30,
    webBuildsPerMonth: 60,
    modelTier: 'Dedicated Key · Opus 5, GPT-6.2 Sol, DeepSeek V4.1',
    allowanceHeadline: 'Up to $75 Claude/GPT value · 50M free tokens/mo',
    upstreamBudgetNpr: 690,
    gatewayAndInfraNpr: 60,
    netProfitNpr: 249,
    marginPct: 25,
    features: ['Dedicated key linked to your Google account', 'Up to $75 Claude/GPT value + 50M free tokens/mo', '25 images/day · 100 web searches/day', '30 beat-synced MP4 exports with real song mux'],
    limitsNote: 'Floor profit NPR 249 (typical NPR 450–600).',
  },
  {
    id: 'max',
    name: 'Max',
    badge: 'Recommended · $20 tier',
    priceNpr: 3_499,
    priceUsdApprox: 20,
    monthlyCredits: 200_000_000,
    dailyRefillCredits: 0,
    maxDepth: 'ultra',
    bestOfN: 3,
    mp4ExportsPerMonth: 120,
    webBuildsPerMonth: 250,
    modelTier: 'Dedicated Key · Unlocks Opus 5.5 + 5 more',
    allowanceHeadline: 'Up to $300 Claude/GPT value · 200M free tokens/mo',
    upstreamBudgetNpr: 2_760,
    gatewayAndInfraNpr: 140,
    netProfitNpr: 599,
    marginPct: 17,
    features: ['Unlocks Opus 5.5 + 5 extra frontier models', 'Up to $300 Claude/GPT value + 200M free tokens/mo', 'Ultra mode (48 steps · best-of-3 · QA 9/10)', '100 images/day · 300 searches/day · 60fps MP4'],
    limitsNote: 'Exact NPR 599 net profit per verified customer.',
  },
  {
    id: 'ultra',
    name: 'Ultra',
    badge: 'All-day agents · $100 tier',
    priceNpr: 15_999,
    priceUsdApprox: 100,
    monthlyCredits: 1_000_000_000,
    dailyRefillCredits: 0,
    maxDepth: 'persistent',
    bestOfN: 5,
    mp4ExportsPerMonth: 500,
    webBuildsPerMonth: 1000,
    modelTier: 'Dedicated Priority Key · GPT-6.3 Astra + 11 more',
    allowanceHeadline: 'Up to $1,500 Claude/GPT value · 1B free tokens/mo',
    upstreamBudgetNpr: 13_800,
    gatewayAndInfraNpr: 400,
    netProfitNpr: 1_799,
    marginPct: 11,
    features: ['Unlocks GPT-6.3 Astra + 11 extra frontier models', 'Up to $1,500 Claude/GPT value + 1B free tokens/mo', 'Max (Bo5) & Persistent (240-step) agents', '300 images/day · 1,500 searches/day · priority queue'],
    limitsNote: 'Exact NPR 1,799 net profit per verified customer.',
  },
];

const fmtNpr = (n: number) => `NPR ${n.toLocaleString('en-NP')}`;
const LOCAL_PHONE = '9702910130';
const WA_NUMBER = String(import.meta.env.VITE_ADMIN_WHATSAPP ?? '9779702910130').replace(/\D/g, '') || '9779702910130';

export default function PricingModal({ onClose }: { onClose: () => void }) {
  const [plans, setPlans] = useState<BillingPlan[]>(FALLBACK_PLANS);
  const [tab, setTab] = useState<'plans' | 'economics'>('plans');
  const [checkoutPlan, setCheckoutPlan] = useState<BillingPlan | null>(null);
  const [fullName, setFullName] = useState('');
  const [googleEmail, setGoogleEmail] = useState('');
  const [txnRef, setTxnRef] = useState('');
  const [qrMissing, setQrMissing] = useState(false);
  const [copiedPhone, setCopiedPhone] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [submitErr, setSubmitErr] = useState('');
  const [createdOrder, setCreatedOrder] = useState<{ orderId: string; planName: string; amountNpr: number } | null>(null);
  const [simCounts, setSimCounts] = useState<Record<string, number>>({ free: 500, pro: 80, max: 30, ultra: 6 });

  useEffect(() => {
    const base = getBackendUrl();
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

  const buildWaHref = (orderId?: string) => {
    if (!checkoutPlan) return '#';
    const msg = [
      `Hi HINA Admin! I paid ${fmtNpr(checkoutPlan.priceNpr)} for the *${checkoutPlan.name}* plan via Bank QR.`,
      orderId ? `Order ID: ${orderId}` : '',
      fullName ? `Name: ${fullName}` : '',
      `Google Signup Email: ${googleEmail || '(paste email)'}`,
      `Txn / Ref ID: ${txnRef || '(screenshot attached)'}`,
      'Please verify payment and activate my dedicated key.',
    ]
      .filter(Boolean)
      .join('\n');
    return `https://wa.me/${WA_NUMBER}?text=${encodeURIComponent(msg)}`;
  };

  const handleCheckoutSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!checkoutPlan) return;
    setSubmitErr('');
    if (!fullName.trim() || !googleEmail.trim().includes('@')) {
      setSubmitErr('Please enter your full name and valid Google signup email.');
      return;
    }
    setSubmitting(true);
    let orderId: string | undefined;
    try {
      const base = getBackendUrl();
      const res = await fetch(`${base}/api/v1/orders/submit`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          name: fullName.trim(),
          googleEmail: googleEmail.trim(),
          phone: '',
          planId: checkoutPlan.id,
          paymentRef: txnRef.trim(),
          paymentMethod: 'bank_qr',
        }),
      });
      if (res.ok) {
        const data = (await res.json()) as { orderId: string; planName: string; amountNpr: number };
        orderId = data.orderId;
        setCreatedOrder(data);
      }
    } catch {
      /* Even if offline, still let customer open WhatsApp with full proof details. */
    } finally {
      setSubmitting(false);
    }
    window.open(buildWaHref(orderId), '_blank', 'noopener,noreferrer');
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-2 backdrop-blur-sm sm:p-4" role="dialog" aria-modal="true" aria-label="HINA Plans and NPR Pricing">
      <div className="hairline flex max-h-[94vh] w-full max-w-5xl flex-col overflow-hidden rounded-2xl border bg-bg shadow-2xl">
        <div className="flex flex-wrap items-center gap-3 border-b border-line/10 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-2">
            <Sparkles size={16} className="text-accent" />
            <h2 className="font-display text-base font-medium text-ink sm:text-lg">HINA Plans · Bank QR &amp; WhatsApp Activation</h2>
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
          {tab === 'plans' ? (
            <>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                {plans.map((pl) => {
                  const highlight = pl.id === 'max';
                  const starter = pl.id === 'pro';
                  return (
                    <div key={pl.id} className={`hairline flex flex-col rounded-xl border p-4 ${highlight ? 'border-ok/60 bg-ok/[0.04]' : starter ? 'border-accent/50 bg-accent/[0.04]' : 'bg-surface/70'}`}>
                      <div className="flex items-center justify-between gap-1">
                        <span className="font-display text-base font-medium text-ink">{pl.name}</span>
                        <span className={`rounded px-1.5 py-0.5 font-mono text-[9.5px] ${highlight ? 'bg-ok/15 text-ok' : starter ? 'bg-accent/15 text-accent' : 'bg-line/[0.08] text-faint'}`}>{pl.badge}</span>
                      </div>
                      <div className="mt-2.5 flex items-baseline gap-1">
                        <span className="font-display text-2xl font-semibold text-ink">{fmtNpr(pl.priceNpr)}</span>
                        <span className="text-xs text-faint">/mo</span>
                      </div>
                      {pl.allowanceHeadline && (
                        <div className="mt-1 font-mono text-[10.5px] text-accent">{pl.allowanceHeadline}</div>
                      )}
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
                        onClick={() => pl.priceNpr > 0 && setCheckoutPlan(pl)}
                        disabled={pl.priceNpr === 0}
                        className={`mt-4 w-full rounded-lg px-3 py-2 text-xs font-medium transition-colors disabled:opacity-60 ${highlight ? 'bg-ok text-black hover:opacity-90' : starter ? 'bg-accent text-white hover:opacity-90' : 'hairline border text-ink hover:border-accent/60'}`}
                      >
                        {pl.priceNpr === 0 ? 'Current Default' : `Pay via Bank QR · ${fmtNpr(pl.priceNpr)}`}
                      </button>
                    </div>
                  );
                })}
              </div>

              {checkoutPlan && (
                <form onSubmit={(e) => void handleCheckoutSubmit(e)} className="mt-4 grid gap-4 rounded-2xl border border-accent/40 bg-surface p-4 sm:grid-cols-[220px_1fr]">
                  <div className="flex flex-col items-center justify-center rounded-xl border border-line/15 bg-bg p-3 text-center">
                    {!qrMissing ? (
                      <img src="/bank-qr.png" alt="HINA Bank QR code" onError={() => setQrMissing(true)} className="h-44 w-44 rounded-lg bg-white object-contain p-1.5 shadow-sm" />
                    ) : (
                      <div className="flex h-44 w-44 flex-col items-center justify-center gap-1.5 rounded-lg border border-dashed border-line/25 text-faint">
                        <QrCode size={42} className="text-accent" />
                        <span className="text-[10.5px] leading-tight">QR image unavailable</span>
                      </div>
                    )}
                    <div className="mt-2 font-mono text-[11px] font-semibold text-ink">Scan &amp; Pay {fmtNpr(checkoutPlan.priceNpr)}</div>
                    <div className="mt-1.5 flex w-full gap-1.5">
                      <a
                        href="/bank-qr.png"
                        download="hina-bank-qr.png"
                        className="hairline inline-flex flex-1 items-center justify-center gap-1 rounded-md border px-2 py-1 text-[10.5px] text-dim hover:border-accent/60 hover:text-ink"
                      >
                        <Download size={11} /> Save QR
                      </a>
                      <button
                        type="button"
                        onClick={() => {
                          void navigator.clipboard?.writeText(LOCAL_PHONE);
                          setCopiedPhone(true);
                          window.setTimeout(() => setCopiedPhone(false), 2000);
                        }}
                        className="hairline inline-flex flex-1 items-center justify-center gap-1 rounded-md border px-2 py-1 font-mono text-[10.5px] text-dim hover:border-accent/60 hover:text-ink"
                      >
                        <Copy size={11} /> {copiedPhone ? 'Copied' : LOCAL_PHONE}
                      </button>
                    </div>
                  </div>

                  <div className="flex flex-col justify-between gap-3">
                    <div>
                      <div className="flex items-center justify-between">
                        <h3 className="font-display text-sm font-medium text-ink">Checkout · {checkoutPlan.name} ({fmtNpr(checkoutPlan.priceNpr)}/mo)</h3>
                        <button type="button" onClick={() => { setCheckoutPlan(null); setCreatedOrder(null); setSubmitErr(''); }} className="text-faint hover:text-ink"><X size={14} /></button>
                      </div>
                      <p className="mt-1 text-xs leading-relaxed text-dim">
                        1. Scan Bank QR &amp; pay <strong className="text-ink">{fmtNpr(checkoutPlan.priceNpr)}</strong>. &nbsp;2. Fill your <strong className="text-ink">Google signup email</strong> below. &nbsp;3. Submit to register your order &amp; send screenshot proof on WhatsApp (<strong className="font-mono text-ink">+977 {LOCAL_PHONE}</strong>).
                      </p>
                      <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2">
                        <input
                          required
                          value={fullName}
                          onChange={(e) => setFullName(e.target.value)}
                          placeholder="Your Full Name"
                          className="rounded-lg border border-line/15 bg-bg px-3 py-2 text-xs text-ink outline-none focus:border-accent"
                        />
                        <input
                          required
                          type="email"
                          value={googleEmail}
                          onChange={(e) => setGoogleEmail(e.target.value)}
                          placeholder="Your Google Signup Email"
                          className="rounded-lg border border-line/15 bg-bg px-3 py-2 text-xs text-ink outline-none focus:border-accent"
                        />
                        <input
                          value={txnRef}
                          onChange={(e) => setTxnRef(e.target.value)}
                          placeholder="Bank Txn / Ref ID (optional)"
                          className="rounded-lg border border-line/15 bg-bg px-3 py-2 font-mono text-xs text-ink outline-none focus:border-accent sm:col-span-2"
                        />
                      </div>
                      {submitErr && <p className="mt-2 text-xs text-err">{submitErr}</p>}
                      {createdOrder && (
                        <div className="mt-2.5 flex items-center gap-2 rounded-lg border border-ok/30 bg-ok/10 px-3 py-2 text-xs text-ok">
                          <Check size={13} />
                          <span>Order <strong className="font-mono">{createdOrder.orderId}</strong> logged ({createdOrder.planName} · {fmtNpr(createdOrder.amountNpr)}). Send your payment screenshot on WhatsApp to unlock.</span>
                        </div>
                      )}
                    </div>
                    <div className="flex flex-wrap items-center gap-2">
                      <button
                        type="submit"
                        disabled={submitting}
                        className="inline-flex items-center gap-2 rounded-lg bg-[#25D366] px-4 py-2 text-xs font-semibold text-black hover:opacity-90 disabled:opacity-60"
                      >
                        {submitting ? <Loader2 size={14} className="animate-spin" /> : <MessageCircle size={14} />}
                        Submit Order &amp; Send on WhatsApp <ExternalLink size={12} />
                      </button>
                      <span className="text-[11px] text-faint">Fast activation via +977 {LOCAL_PHONE}</span>
                    </div>
                  </div>
                </form>
              )}

              <div className="mt-4 flex items-start gap-2 rounded-xl border border-accent/25 bg-accent/[0.04] px-3.5 py-2.5 text-[11.5px] text-dim">
                <ShieldCheck size={14} className="mt-0.5 shrink-0 text-accent" />
                <span>
                  <strong className="text-ink">Fast manual activation:</strong> Pay via Bank / eSewa / Khalti QR → send confirmation on WhatsApp → Admin verifies in the Admin Control Panel and links an encrypted dedicated API key to your Google account.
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
                  <div className="font-mono text-[10px] uppercase text-faint">Upstream Key Cost</div>
                  <div className="mt-1 font-display text-lg font-semibold text-amber-400">{fmtNpr(sim.apiBudget)}</div>
                </div>
                <div className="hairline rounded-xl border bg-surface p-3">
                  <div className="font-mono text-[10px] uppercase text-faint">Fee + Infra</div>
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
                      <th className="px-3 py-2">Key Cost (NPR)</th>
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
                FX: 1 USD = 138 NPR. <strong className="text-ok">Pro ($5 → NPR 999)</strong> = NPR 249 floor profit · <strong className="text-ok">Max ($20 → NPR 3,499)</strong> = NPR 599 net profit · <strong className="text-ok">Ultra ($100 → NPR 15,999)</strong> = NPR 1,799 net profit.
              </p>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
