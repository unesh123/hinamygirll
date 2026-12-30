import { useCallback, useEffect, useState } from 'react';
import {
  Activity,
  Check,
  KeyRound,
  Lock,
  Plus,
  Receipt,
  RefreshCw,
  ShieldCheck,
  Trash2,
  Users,
  X,
} from 'lucide-react';
import { authHeaders, getBackendUrl } from '@/lib/backend';

interface Overview {
  totalCustomers: number;
  activeSubscribers: number;
  assignedKeysCount: number;
  pendingOrders: number;
  verifiedRevenueNpr: number;
  pendingRevenueNpr: number;
  mrrEstimateNpr: number;
  planBreakdown: Record<string, number>;
}

interface Customer {
  id: string;
  name: string;
  email: string;
  phone: string;
  planId: string;
  status: string;
  allowedModels: string[];
  monthlyCreditCap: number;
  creditsUsed: number;
  hasApiKey: boolean;
  apiKeyHint: string;
  apiBaseUrl: string;
  keyStatus: string;
  keyAssignedAt?: string | null;
  expiresAt?: string | null;
  notes: string;
  updatedAt: string;
}

interface Order {
  id: string;
  customerId: string;
  customerName?: string | null;
  customerEmail?: string | null;
  planId: string;
  amountNpr: number;
  paymentMethod: string;
  paymentRef: string;
  status: string;
  verifiedBy?: string | null;
  verifiedAt?: string | null;
  notes: string;
  createdAt: string;
}

interface AuditEntry {
  id: number;
  actor: string;
  action: string;
  targetType: string;
  targetId: string;
  detail: string;
  createdAt: string;
}

interface PlanOpt {
  id: string;
  name: string;
  priceNpr: number;
  defaultAllowedModels?: string[];
}

const fmtNpr = (n: number) => `NPR ${n.toLocaleString('en-NP')}`;
const fmtTime = (iso?: string | null) => (iso ? new Date(iso).toLocaleString([], { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' }) : '—');
const MODEL_PRESETS: Record<string, string[]> = {
  pro: ['openai/gpt-6.2-sol', 'anthropic/claude-opus-5', 'deepseek/v4.1-flash', 'glm/5.3', 'qwen/3.8-max', 'kimi/k3.1-pro'],
  max: ['openai/gpt-6.2-sol', 'anthropic/claude-opus-5.5', 'anthropic/claude-opus-5', 'google/gemini-2.5-pro'],
  ultra: ['*'],
};

const STATUS_BADGE: Record<string, string> = {
  active: 'bg-ok/15 text-ok border-ok/30',
  verified: 'bg-ok/15 text-ok border-ok/30',
  pending: 'bg-warn/15 text-warn border-warn/30',
  pending_verification: 'bg-warn/15 text-warn border-warn/30',
  suspended: 'bg-err/15 text-err border-err/30',
  rejected: 'bg-err/15 text-err border-err/30',
  revoked: 'bg-err/15 text-err border-err/30',
  expired: 'bg-line/10 text-faint border-line/20',
  unassigned: 'bg-line/10 text-faint border-line/20',
};

export default function AdminPanelModal({ onClose }: { onClose: () => void }) {
  const [tab, setTab] = useState<'overview' | 'orders' | 'customers' | 'audit'>('overview');
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState('');
  const [toast, setToast] = useState('');
  const [adminToken, setAdminToken] = useState('');
  const [needsAuth, setNeedsAuth] = useState(false);

  const [overview, setOverview] = useState<Overview | null>(null);
  const [plans, setPlans] = useState<PlanOpt[]>([]);
  const [customers, setCustomers] = useState<Customer[]>([]);
  const [orders, setOrders] = useState<Order[]>([]);
  const [audit, setAudit] = useState<AuditEntry[]>([]);

  const [search, setSearch] = useState('');
  const [orderFilter, setOrderFilter] = useState('');
  const [showNewCust, setShowNewCust] = useState(false);
  const [showNewOrder, setShowNewOrder] = useState(false);
  const [assignTarget, setAssignTarget] = useState<Customer | null>(null);

  // Forms
  const [custForm, setCustForm] = useState({ name: '', email: '', phone: '', planId: 'pro', notes: '' });
  const [orderForm, setOrderForm] = useState({ customerId: '', planId: 'pro', amountNpr: '999', paymentMethod: 'bank_qr', paymentRef: '', notes: '' });
  const [keyForm, setKeyForm] = useState({ apiKey: '', baseUrl: '', planId: 'pro', expiresDays: '30', modelsCsv: 'openai/gpt-6.2-sol' });

  const reqHeaders = useCallback((): Record<string, string> => {
    const base = { 'Content-Type': 'application/json', ...authHeaders() };
    if (adminToken.trim()) base.Authorization = `Bearer ${adminToken.trim()}`;
    return base;
  }, [adminToken]);

  const api = useCallback(
    async <T,>(path: string, init?: RequestInit): Promise<T> => {
      const baseUrl = getBackendUrl();
      const res = await fetch(`${baseUrl}${path}`, {
        ...init,
        headers: { ...reqHeaders(), ...(init?.headers as Record<string, string> | undefined) },
      });
      if (res.status === 401) {
        setNeedsAuth(true);
        throw new Error('Admin token required (enter HINAA_ACCESS_TOKEN below).');
      }
      if (!res.ok) {
        let msg = `HTTP ${res.status}`;
        try {
          const j = (await res.json()) as { detail?: string };
          if (j.detail) msg = j.detail;
        } catch {
          /* ignore */
        }
        throw new Error(msg);
      }
      setNeedsAuth(false);
      return (await res.json()) as T;
    },
    [reqHeaders],
  );

  const flash = (msg: string) => {
    setToast(msg);
    window.setTimeout(() => setToast(''), 4000);
  };

  const refreshAll = useCallback(async () => {
    setLoading(true);
    setErr('');
    try {
      const [ov, cs, os, au] = await Promise.all([
        api<{ overview: Overview; plans: PlanOpt[] }>('/api/v1/admin/overview'),
        api<{ customers: Customer[] }>(`/api/v1/admin/customers${search ? `?search=${encodeURIComponent(search)}` : ''}`),
        api<{ orders: Order[] }>(`/api/v1/admin/orders${orderFilter ? `?status=${encodeURIComponent(orderFilter)}` : ''}`),
        api<{ audit: AuditEntry[] }>('/api/v1/admin/audit?limit=80'),
      ]);
      setOverview(ov.overview);
      setPlans(ov.plans);
      setCustomers(cs.customers);
      setOrders(os.orders);
      setAudit(au.audit);
      if (!orderForm.customerId && cs.customers[0]) {
        setOrderForm((f) => ({ ...f, customerId: cs.customers[0].id }));
      }
    } catch (e) {
      setErr((e as Error).message);
    } finally {
      setLoading(false);
    }
  }, [api, orderFilter, orderForm.customerId, search]);

  useEffect(() => {
    void refreshAll();
  }, [refreshAll]);

  const handleCreateCustomer = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      const res = await api<{ customer: Customer }>('/api/v1/admin/customers', {
        method: 'POST',
        body: JSON.stringify(custForm),
      });
      setCustForm({ name: '', email: '', phone: '', planId: 'starter', notes: '' });
      setShowNewCust(false);
      flash(`Created customer ${res.customer.name} (${res.customer.id})`);
      await refreshAll();
    } catch (e2) {
      setErr((e2 as Error).message);
    }
  };

  const handleCreateOrder = async (e: React.FormEvent) => {
    e.preventDefault();
    try {
      await api('/api/v1/admin/orders', {
        method: 'POST',
        body: JSON.stringify({
          customerId: orderForm.customerId,
          planId: orderForm.planId,
          amountNpr: Number(orderForm.amountNpr) || undefined,
          paymentMethod: orderForm.paymentMethod,
          paymentRef: orderForm.paymentRef,
          notes: orderForm.notes,
        }),
      });
      setOrderForm((f) => ({ ...f, paymentRef: '', notes: '' }));
      setShowNewOrder(false);
      flash('QR payment order logged (pending verification).');
      await refreshAll();
    } catch (e2) {
      setErr((e2 as Error).message);
    }
  };

  const handleVerifyOrder = async (oid: string) => {
    try {
      await api(`/api/v1/admin/orders/${oid}/verify`, { method: 'POST', body: JSON.stringify({ notes: 'Payment verified in Admin Panel' }) });
      flash(`Order ${oid} verified — customer activated.`);
      await refreshAll();
    } catch (e2) {
      setErr((e2 as Error).message);
    }
  };

  const handleRejectOrder = async (oid: string) => {
    try {
      await api(`/api/v1/admin/orders/${oid}/reject`, { method: 'POST', body: JSON.stringify({ notes: 'Payment reference could not be verified' }) });
      flash(`Order ${oid} rejected.`);
      await refreshAll();
    } catch (e2) {
      setErr((e2 as Error).message);
    }
  };

  const openAssignKey = (c: Customer) => {
    setAssignTarget(c);
    setKeyForm({
      apiKey: '',
      baseUrl: c.apiBaseUrl || '',
      planId: c.planId || 'starter',
      expiresDays: '30',
      modelsCsv: (c.allowedModels?.length ? c.allowedModels : MODEL_PRESETS[c.planId] ?? ['openai/gpt-6.2-sol']).join(', '),
    });
  };

  const handleAssignKey = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!assignTarget) return;
    try {
      const res = await api<{ customer: Customer; message: string }>(`/api/v1/admin/customers/${assignTarget.id}/assign-key`, {
        method: 'POST',
        body: JSON.stringify({
          apiKey: keyForm.apiKey,
          baseUrl: keyForm.baseUrl,
          planId: keyForm.planId,
          expiresDays: Number(keyForm.expiresDays) || 30,
          allowedModels: keyForm.modelsCsv.split(',').map((s) => s.trim()).filter(Boolean),
        }),
      });
      setAssignTarget(null);
      setKeyForm((f) => ({ ...f, apiKey: '' }));
      flash(res.message);
      await refreshAll();
    } catch (e2) {
      setErr((e2 as Error).message);
    }
  };

  const handleRevokeKey = async (cid: string, name: string) => {
    try {
      await api(`/api/v1/admin/customers/${cid}/revoke-key`, { method: 'POST' });
      flash(`Revoked dedicated key for ${name} & suspended account.`);
      await refreshAll();
    } catch (e2) {
      setErr((e2 as Error).message);
    }
  };

  const handleToggleSuspend = async (c: Customer) => {
    const next = c.status === 'suspended' ? 'active' : 'suspended';
    try {
      await api(`/api/v1/admin/customers/${c.id}`, { method: 'PATCH', body: JSON.stringify({ status: next }) });
      flash(`${c.name} set to ${next}.`);
      await refreshAll();
    } catch (e2) {
      setErr((e2 as Error).message);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-2 backdrop-blur-sm sm:p-4" role="dialog" aria-modal="true" aria-label="HINA Enterprise Admin Control Panel">
      <div className="hairline flex max-h-[94vh] w-full max-w-6xl flex-col overflow-hidden rounded-2xl border bg-bg shadow-2xl">
        {/* Header */}
        <div className="flex flex-wrap items-center gap-2 border-b border-line/10 px-4 py-3 sm:px-6">
          <ShieldCheck size={17} className="text-accent" />
          <h2 className="font-display text-base font-medium text-ink">HINA Admin Control Panel</h2>
          <span className="rounded bg-accent/15 px-1.5 py-0.5 font-mono text-[9.5px] uppercase text-accent">Encrypted Vault</span>
          <div className="ml-auto flex flex-wrap items-center gap-1 rounded-lg bg-line/[0.06] p-0.5 text-xs">
            {(
              [
                ['overview', 'Overview', Activity],
                ['orders', 'Orders', Receipt],
                ['customers', 'Customers & Keys', Users],
                ['audit', 'Audit', Lock],
              ] as const
            ).map(([id, label, Icon]) => (
              <button
                key={id}
                onClick={() => setTab(id)}
                className={`inline-flex items-center gap-1 rounded-md px-2.5 py-1 font-medium transition-colors ${tab === id ? 'bg-surface text-ink shadow-sm' : 'text-faint hover:text-ink'}`}
              >
                <Icon size={12} />
                <span className="hidden sm:inline">{label}</span>
              </button>
            ))}
          </div>
          <button onClick={() => void refreshAll()} className="btn-ghost !p-1.5" aria-label="Refresh admin data" title="Refresh">
            <RefreshCw size={14} className={loading ? 'animate-spin' : ''} />
          </button>
          <button onClick={onClose} className="btn-ghost !p-1.5" aria-label="Close admin panel">
            <X size={16} />
          </button>
        </div>

        {/* Body */}
        <div className="scroll-thin flex-1 overflow-y-auto p-4 sm:p-6">
          {toast && <div className="mb-3 rounded-lg border border-ok/30 bg-ok/10 px-3 py-2 text-xs text-ok">{toast}</div>}
          {err && <div className="mb-3 rounded-lg border border-err/30 bg-err/10 px-3 py-2 text-xs text-err">{err}</div>}

          {needsAuth && (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void refreshAll();
              }}
              className="mb-4 flex flex-wrap items-center gap-2 rounded-xl border border-warn/40 bg-warn/[0.06] p-3"
            >
              <Lock size={14} className="text-warn" />
              <input
                type="password"
                value={adminToken}
                onChange={(e) => setAdminToken(e.target.value)}
                placeholder="Paste HINAA_ACCESS_TOKEN to unlock admin controls"
                className="min-w-[220px] flex-1 rounded-lg border border-line/15 bg-bg px-3 py-1.5 text-xs text-ink outline-none focus:border-accent"
              />
              <button type="submit" className="btn-primary !py-1.5 text-xs">Unlock</button>
            </form>
          )}

          {tab === 'overview' && overview && (
            <div className="space-y-4">
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
                {[
                  ['Verified Revenue', fmtNpr(overview.verifiedRevenueNpr), 'text-ok'],
                  ['Estimated MRR', fmtNpr(overview.mrrEstimateNpr), 'text-accent'],
                  ['Active Paid Subs', String(overview.activeSubscribers), 'text-ink'],
                  ['Pending Orders', `${overview.pendingOrders} (${fmtNpr(overview.pendingRevenueNpr)})`, overview.pendingOrders > 0 ? 'text-amber-400' : 'text-dim'],
                  ['Dedicated Keys', `${overview.assignedKeysCount} / ${overview.totalCustomers}`, 'text-ink'],
                ].map(([label, val, tone]) => (
                  <div key={label} className="hairline rounded-xl border bg-surface p-3">
                    <div className="font-mono text-[10px] uppercase text-faint">{label}</div>
                    <div className={`mt-1 font-display text-base font-semibold sm:text-lg ${tone}`}>{val}</div>
                  </div>
                ))}
              </div>

              <div className="grid gap-4 lg:grid-cols-2">
                <div className="hairline rounded-xl border bg-surface p-4">
                  <div className="mb-3 font-display text-sm font-medium text-ink">Active Plan Breakdown</div>
                  <div className="space-y-2.5">
                    {plans.map((pl) => {
                      const count = overview.planBreakdown[pl.id] ?? 0;
                      const pct = overview.totalCustomers > 0 ? Math.min(100, Math.round((count / Math.max(1, overview.totalCustomers)) * 100)) : 0;
                      return (
                        <div key={pl.id} className="space-y-1">
                          <div className="flex justify-between text-xs">
                            <span className="text-ink">{pl.name} <span className="text-faint">({fmtNpr(pl.priceNpr)})</span></span>
                            <span className="font-mono text-dim">{count} users</span>
                          </div>
                          <div className="h-1.5 overflow-hidden rounded-full bg-line/10">
                            <div className="h-full bg-accent" style={{ width: `${Math.max(count ? 4 : 0, pct)}%` }} />
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>

                <div className="hairline flex flex-col justify-between rounded-xl border bg-surface p-4">
                  <div>
                    <div className="mb-2 font-display text-sm font-medium text-ink">Manual QR → Dedicated Key Flow</div>
                    <ol className="list-decimal space-y-1.5 pl-4 text-xs leading-relaxed text-dim">
                      <li>Customer pays <strong className="text-ink">NPR 999 / 3,499 / 15,999</strong> via Bank QR &amp; sends proof on WhatsApp.</li>
                      <li>Log their order under <strong className="text-ink">Orders</strong> with their transaction ref &amp; Google signup email.</li>
                      <li>Click <strong className="text-ok">Verify</strong> once payment clears in your bank app.</li>
                      <li>Open <strong className="text-ink">Customers &amp; Keys</strong> → <strong className="text-accent">Assign Key</strong> to attach an encrypted dedicated key to their Google account.</li>
                    </ol>
                  </div>
                  <div className="mt-4 flex flex-wrap gap-2">
                    <button onClick={() => { setTab('customers'); setShowNewCust(true); }} className="btn-primary !py-1.5 text-xs">
                      <Plus size={13} /> New Customer
                    </button>
                    <button onClick={() => { setTab('orders'); setShowNewOrder(true); }} className="hairline inline-flex items-center gap-1 rounded-lg border px-3 py-1.5 text-xs text-ink hover:border-accent/60">
                      <Receipt size={13} /> Log QR Order
                    </button>
                  </div>
                </div>
              </div>
            </div>
          )}

          {tab === 'orders' && (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap gap-1">
                  {[['', 'All'], ['pending_verification', 'Pending'], ['verified', 'Verified'], ['rejected', 'Rejected']].map(([val, label]) => (
                    <button
                      key={val}
                      onClick={() => setOrderFilter(val)}
                      className={`rounded-md px-2.5 py-1 text-xs font-medium ${orderFilter === val ? 'bg-accent/15 text-accent' : 'bg-line/[0.06] text-dim hover:text-ink'}`}
                    >
                      {label}
                    </button>
                  ))}
                </div>
                <button onClick={() => setShowNewOrder((v) => !v)} className="btn-primary !py-1.5 text-xs">
                  <Plus size={13} /> Log Payment Order
                </button>
              </div>

              {showNewOrder && (
                <form onSubmit={(e) => void handleCreateOrder(e)} className="hairline grid grid-cols-1 gap-2 rounded-xl border bg-surface p-3 sm:grid-cols-3">
                  <select
                    required
                    value={orderForm.customerId}
                    onChange={(e) => setOrderForm((f) => ({ ...f, customerId: e.target.value }))}
                    className="rounded-lg border border-line/15 bg-bg px-2.5 py-1.5 text-xs text-ink outline-none"
                  >
                    <option value="">Select customer…</option>
                    {customers.map((c) => <option key={c.id} value={c.id}>{c.name} ({c.email || c.id})</option>)}
                  </select>
                  <select
                    value={orderForm.planId}
                    onChange={(e) => {
                      const pl = plans.find((x) => x.id === e.target.value);
                      setOrderForm((f) => ({ ...f, planId: e.target.value, amountNpr: String(pl?.priceNpr ?? 999) }));
                    }}
                    className="rounded-lg border border-line/15 bg-bg px-2.5 py-1.5 text-xs text-ink outline-none"
                  >
                    {plans.filter((p) => p.priceNpr > 0).map((pl) => <option key={pl.id} value={pl.id}>{pl.name} ({fmtNpr(pl.priceNpr)})</option>)}
                  </select>
                  <input type="number" value={orderForm.amountNpr} onChange={(e) => setOrderForm((f) => ({ ...f, amountNpr: e.target.value }))} placeholder="Amount NPR" className="rounded-lg border border-line/15 bg-bg px-2.5 py-1.5 text-xs text-ink outline-none" />
                  <select value={orderForm.paymentMethod} onChange={(e) => setOrderForm((f) => ({ ...f, paymentMethod: e.target.value }))} className="rounded-lg border border-line/15 bg-bg px-2.5 py-1.5 text-xs text-ink outline-none">
                    <option value="esewa">eSewa QR</option>
                    <option value="khalti">Khalti QR</option>
                    <option value="fonepay">Fonepay</option>
                    <option value="bank_qr">Bank QR</option>
                    <option value="manual">Manual / Cash</option>
                  </select>
                  <input value={orderForm.paymentRef} onChange={(e) => setOrderForm((f) => ({ ...f, paymentRef: e.target.value }))} placeholder="Txn / Ref ID (e.g. ESW-928374)" className="rounded-lg border border-line/15 bg-bg px-2.5 py-1.5 text-xs text-ink outline-none" />
                  <button type="submit" className="btn-primary justify-center !py-1.5 text-xs">Save Order</button>
                </form>
              )}

              <div className="overflow-x-auto rounded-xl border border-line/10">
                <table className="w-full min-w-[680px] text-left text-xs">
                  <thead className="bg-surface/80 font-mono text-[10px] uppercase text-faint">
                    <tr>
                      <th className="px-3 py-2">Order</th>
                      <th className="px-3 py-2">Customer</th>
                      <th className="px-3 py-2">Plan</th>
                      <th className="px-3 py-2">Amount</th>
                      <th className="px-3 py-2">Method / Ref</th>
                      <th className="px-3 py-2">Status</th>
                      <th className="px-3 py-2 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line/[0.07]">
                    {orders.length === 0 ? (
                      <tr><td colSpan={7} className="px-3 py-6 text-center text-faint">No orders yet. Log a QR payment order to start tracking.</td></tr>
                    ) : orders.map((o) => (
                      <tr key={o.id} className="hover:bg-line/[0.02]">
                        <td className="px-3 py-2 font-mono text-[11px] text-dim">{o.id}<div className="text-[10px] text-faint">{fmtTime(o.createdAt)}</div></td>
                        <td className="px-3 py-2 font-medium text-ink">{o.customerName || o.customerId}<div className="text-[10px] text-faint">{o.customerEmail}</div></td>
                        <td className="px-3 py-2 capitalize text-dim">{o.planId}</td>
                        <td className="px-3 py-2 font-mono font-medium text-ink">{fmtNpr(o.amountNpr)}</td>
                        <td className="px-3 py-2 font-mono text-[11px] text-dim">{o.paymentMethod}<div className="text-[10px] text-faint">{o.paymentRef || '—'}</div></td>
                        <td className="px-3 py-2"><span className={`rounded border px-1.5 py-0.5 font-mono text-[10px] ${STATUS_BADGE[o.status] ?? ''}`}>{o.status}</span></td>
                        <td className="px-3 py-2 text-right">
                          {o.status === 'pending_verification' && (
                            <div className="inline-flex gap-1">
                              <button onClick={() => void handleVerifyOrder(o.id)} className="inline-flex items-center gap-1 rounded bg-ok/15 px-2 py-1 text-[11px] font-medium text-ok hover:bg-ok/25"><Check size={11} /> Verify</button>
                              <button onClick={() => void handleRejectOrder(o.id)} className="inline-flex items-center gap-1 rounded bg-err/15 px-2 py-1 text-[11px] font-medium text-err hover:bg-err/25"><X size={11} /> Reject</button>
                            </div>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {tab === 'customers' && (
            <div className="space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <input
                  value={search}
                  onChange={(e) => setSearch(e.target.value)}
                  placeholder="Search name, email, phone, or id…"
                  className="min-w-[220px] flex-1 rounded-lg border border-line/15 bg-surface px-3 py-1.5 text-xs text-ink outline-none focus:border-accent"
                />
                <button onClick={() => setShowNewCust((v) => !v)} className="btn-primary !py-1.5 text-xs">
                  <Plus size={13} /> Add Customer
                </button>
              </div>

              {showNewCust && (
                <form onSubmit={(e) => void handleCreateCustomer(e)} className="hairline grid grid-cols-1 gap-2 rounded-xl border bg-surface p-3 sm:grid-cols-3">
                  <input required value={custForm.name} onChange={(e) => setCustForm((f) => ({ ...f, name: e.target.value }))} placeholder="Customer name" className="rounded-lg border border-line/15 bg-bg px-2.5 py-1.5 text-xs text-ink outline-none" />
                  <input value={custForm.email} onChange={(e) => setCustForm((f) => ({ ...f, email: e.target.value }))} placeholder="Google Signup Email" className="rounded-lg border border-line/15 bg-bg px-2.5 py-1.5 text-xs text-ink outline-none" />
                  <input value={custForm.phone} onChange={(e) => setCustForm((f) => ({ ...f, phone: e.target.value }))} placeholder="Phone (optional)" className="rounded-lg border border-line/15 bg-bg px-2.5 py-1.5 text-xs text-ink outline-none" />
                  <select value={custForm.planId} onChange={(e) => setCustForm((f) => ({ ...f, planId: e.target.value }))} className="rounded-lg border border-line/15 bg-bg px-2.5 py-1.5 text-xs text-ink outline-none">
                    {plans.map((pl) => <option key={pl.id} value={pl.id}>{pl.name} ({fmtNpr(pl.priceNpr)})</option>)}
                  </select>
                  <input value={custForm.notes} onChange={(e) => setCustForm((f) => ({ ...f, notes: e.target.value }))} placeholder="Notes" className="rounded-lg border border-line/15 bg-bg px-2.5 py-1.5 text-xs text-ink outline-none" />
                  <button type="submit" className="btn-primary justify-center !py-1.5 text-xs">Create Customer</button>
                </form>
              )}

              {assignTarget && (
                <form onSubmit={(e) => void handleAssignKey(e)} className="hairline space-y-2 rounded-xl border border-accent/40 bg-accent/[0.05] p-3.5">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2 text-xs font-medium text-ink">
                      <KeyRound size={14} className="text-accent" />
                      Assign Encrypted Dedicated API Key → <span className="text-accent">{assignTarget.name}</span>
                    </div>
                    <button type="button" onClick={() => setAssignTarget(null)} className="text-faint hover:text-ink"><X size={14} /></button>
                  </div>
                  <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                    <input
                      required
                      type="password"
                      value={keyForm.apiKey}
                      onChange={(e) => setKeyForm((f) => ({ ...f, apiKey: e.target.value }))}
                      placeholder="Paste dedicated API key (encrypted immediately with Fernet)"
                      className="rounded-lg border border-line/15 bg-bg px-2.5 py-1.5 font-mono text-xs text-ink outline-none focus:border-accent"
                    />
                    <input
                      value={keyForm.baseUrl}
                      onChange={(e) => setKeyForm((f) => ({ ...f, baseUrl: e.target.value }))}
                      placeholder="Custom OpenAI-compatible base URL (optional)"
                      className="rounded-lg border border-line/15 bg-bg px-2.5 py-1.5 font-mono text-xs text-ink outline-none focus:border-accent"
                    />
                    <select
                      value={keyForm.planId}
                      onChange={(e) => {
                        const p = e.target.value;
                        setKeyForm((f) => ({ ...f, planId: p, modelsCsv: (MODEL_PRESETS[p] ?? ['openai/gpt-6.2-sol']).join(', ') }));
                      }}
                      className="rounded-lg border border-line/15 bg-bg px-2.5 py-1.5 text-xs text-ink outline-none"
                    >
                      {plans.filter((p) => p.priceNpr > 0).map((pl) => <option key={pl.id} value={pl.id}>{pl.name} ({fmtNpr(pl.priceNpr)})</option>)}
                    </select>
                    <input type="number" min={1} max={3650} value={keyForm.expiresDays} onChange={(e) => setKeyForm((f) => ({ ...f, expiresDays: e.target.value }))} placeholder="Expires in days" className="rounded-lg border border-line/15 bg-bg px-2.5 py-1.5 text-xs text-ink outline-none" />
                  </div>
                  <input value={keyForm.modelsCsv} onChange={(e) => setKeyForm((f) => ({ ...f, modelsCsv: e.target.value }))} placeholder="Allowed models CSV (e.g. openai/gpt-6.2-sol)" className="w-full rounded-lg border border-line/15 bg-bg px-2.5 py-1.5 font-mono text-xs text-ink outline-none" />
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-[11px] text-faint">Raw key is encrypted at rest and never returned in plaintext after saving.</span>
                    <button type="submit" className="btn-primary !py-1.5 text-xs">Encrypt &amp; Activate</button>
                  </div>
                </form>
              )}

              <div className="overflow-x-auto rounded-xl border border-line/10">
                <table className="w-full min-w-[780px] text-left text-xs">
                  <thead className="bg-surface/80 font-mono text-[10px] uppercase text-faint">
                    <tr>
                      <th className="px-3 py-2">Customer</th>
                      <th className="px-3 py-2">Plan &amp; Status</th>
                      <th className="px-3 py-2">Dedicated Key</th>
                      <th className="px-3 py-2">Allowed Models</th>
                      <th className="px-3 py-2">Usage</th>
                      <th className="px-3 py-2 text-right">Actions</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line/[0.07]">
                    {customers.length === 0 ? (
                      <tr><td colSpan={6} className="px-3 py-6 text-center text-faint">No customers yet. Add your first subscriber above.</td></tr>
                    ) : customers.map((c) => (
                      <tr key={c.id} className="hover:bg-line/[0.02]">
                        <td className="px-3 py-2"><div className="font-medium text-ink">{c.name}</div><div className="text-[10px] text-faint">{c.email || c.phone || c.id}</div></td>
                        <td className="px-3 py-2">
                          <div className="capitalize text-ink">{c.planId}</div>
                          <span className={`inline-block rounded border px-1.5 py-0.5 font-mono text-[9.5px] ${STATUS_BADGE[c.status] ?? ''}`}>{c.status}</span>
                        </td>
                        <td className="px-3 py-2 font-mono text-[11px]">
                          {c.hasApiKey ? (
                            <span className="text-ok">{c.apiKeyHint}</span>
                          ) : (
                            <span className="text-faint">{c.keyStatus}</span>
                          )}
                          {c.expiresAt && <div className="text-[10px] text-faint">exp {fmtTime(c.expiresAt)}</div>}
                        </td>
                        <td className="px-3 py-2 font-mono text-[10px] text-dim">{c.allowedModels.slice(0, 2).join(', ')}{c.allowedModels.length > 2 ? ` +${c.allowedModels.length - 2}` : ''}</td>
                        <td className="px-3 py-2 font-mono text-[10.5px] text-dim">
                          {Math.round(c.creditsUsed / 1000)}K / {Math.round(c.monthlyCreditCap / 1000)}K
                        </td>
                        <td className="px-3 py-2 text-right">
                          <div className="inline-flex gap-1">
                            <button onClick={() => openAssignKey(c)} className="inline-flex items-center gap-1 rounded bg-accent/15 px-2 py-1 text-[11px] font-medium text-accent hover:bg-accent/25">
                              <KeyRound size={11} /> {c.hasApiKey ? 'Rotate Key' : 'Assign Key'}
                            </button>
                            {c.hasApiKey && (
                              <button onClick={() => void handleRevokeKey(c.id, c.name)} className="rounded bg-err/15 p-1 text-err hover:bg-err/25" title="Revoke key & suspend">
                                <Trash2 size={12} />
                              </button>
                            )}
                            <button onClick={() => void handleToggleSuspend(c)} className="hairline rounded border px-2 py-1 text-[10.5px] text-dim hover:text-ink">
                              {c.status === 'suspended' ? 'Restore' : 'Suspend'}
                            </button>
                          </div>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {tab === 'audit' && (
            <div className="overflow-x-auto rounded-xl border border-line/10">
              <table className="w-full min-w-[600px] text-left text-xs">
                <thead className="bg-surface/80 font-mono text-[10px] uppercase text-faint">
                  <tr>
                    <th className="px-3 py-2">Time</th>
                    <th className="px-3 py-2">Actor</th>
                    <th className="px-3 py-2">Action</th>
                    <th className="px-3 py-2">Target</th>
                    <th className="px-3 py-2">Detail (secrets masked)</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line/[0.07]">
                  {audit.length === 0 ? (
                    <tr><td colSpan={5} className="px-3 py-6 text-center text-faint">No audit events recorded yet.</td></tr>
                  ) : audit.map((a) => (
                    <tr key={a.id} className="hover:bg-line/[0.02]">
                      <td className="px-3 py-2 font-mono text-[10.5px] text-faint">{fmtTime(a.createdAt)}</td>
                      <td className="px-3 py-2 font-mono text-[11px] text-dim">{a.actor}</td>
                      <td className="px-3 py-2 font-mono text-[11px] text-accent">{a.action}</td>
                      <td className="px-3 py-2 font-mono text-[10.5px] text-dim">{a.targetId}</td>
                      <td className="px-3 py-2 text-dim">{a.detail}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
