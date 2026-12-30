import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  ArrowLeft,
  Ban,
  Calculator,
  CalendarClock,
  Check,
  CheckCircle2,
  ClipboardList,
  Clock,
  Copy,
  Crown,
  Download,
  ExternalLink,
  Eye,
  FileCheck2,
  KeyRound,
  LayoutDashboard,
  Loader2,
  Lock,
  LogOut,
  Menu,
  MessageCircle,
  Pause,
  Play,
  Plus,
  QrCode,
  RefreshCw,
  Search,
  Shield,
  ShieldAlert,
  ShieldCheck,
  Sliders,
  Upload,
  Users,
  X,
  XCircle,
} from 'lucide-react';
import { getBackendUrl } from '@/lib/backend';

interface OverviewStats {
  totalCustomers: number;
  activeSubscribers: number;
  assignedKeysCount: number;
  pendingOrders: number;
  fulfilledOrders: number;
  verifiedRevenueNpr: number;
  pendingRevenueNpr: number;
  mrrEstimateNpr: number;
  planBreakdown: Record<string, number>;
  totalScheduledJobs: number;
  activeScheduledJobs: number;
  failedRuns24h: number;
  schedulerKillSwitch: boolean;
  lastCronTickAt: string;
}

interface AdminPlan {
  id: string;
  name: string;
  badge: string;
  priceNpr: number;
  compareAtNpr: number;
  monthlyCredits: number;
  dailyRefillCredits: number;
  maxDepth: string;
  bestOfN: number;
  mp4ExportsPerMonth: number;
  webBuildsPerMonth: number;
  schedulerMaxJobs: number;
  schedulerMinIntervalMin: number;
  purchasable: boolean;
  modelTier: string;
  allowanceHeadline: string;
  limitsNote: string;
  upstreamBudgetNpr: number;
  gatewayAndInfraNpr: number;
  netProfitNpr: number;
  marginPct: number;
  belowCostWarning: boolean;
}

interface AdminOrder {
  id: string;
  orderCode: string;
  customerId: string;
  customerUserCode?: string;
  customerName?: string | null;
  customerEmail?: string | null;
  customerPhone?: string | null;
  customerKeyHint?: string;
  customerHasKey?: boolean;
  planId: string;
  durationDays: number;
  bonusDays: number;
  bonusPerk: string;
  amountNpr: number;
  paymentMethod: string;
  paymentRef: string;
  proofPath: string;
  status: string;
  verifiedBy?: string | null;
  verifiedAt?: string | null;
  notes: string;
  createdAt: string;
}

interface AdminCustomer {
  id: string;
  userCode?: string;
  name: string;
  email: string;
  phone: string;
  planId: string;
  status: string;
  monthlyCreditCap: number;
  creditsUsed: number;
  hasApiKey: boolean;
  apiKeyHint: string;
  keyStatus: string;
  expiresAt?: string | null;
  revokedAt?: string | null;
  notes: string;
  createdAt: string;
  updatedAt: string;
}

interface PaymentQrConfig {
  id: string;
  label: string;
  providerType: string;
  payeeName: string;
  accountNumber: string;
  instructions: string;
  qrImageUrl: string;
  active: boolean;
  updatedAt: string;
}

interface ScheduledJob {
  id: string;
  userId: string;
  userName: string;
  userPlan: string;
  name: string;
  agentType: string;
  cronExpression: string;
  intervalMinutes: number;
  timezone: string;
  nextRunAt?: string | null;
  lastRunAt?: string | null;
  status: string;
  retryCount: number;
  maxRetries: number;
}

interface JobRun {
  id: string;
  jobId: string;
  jobName: string;
  userId: string;
  triggerSource: string;
  status: string;
  startedAt: string;
  durationMs: number;
  outputSummary: string;
  errorMessage: string;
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

type Section = 'dashboard' | 'vip' | 'qrs' | 'scheduler' | 'audit';
type VipBoard = 'orders' | 'members' | 'plans';

const fmtNpr = (n: number) => `NPR ${Number(n || 0).toLocaleString('en-NP')}`;
const fmtNpt = (iso?: string | null) => {
  if (!iso) return '—';
  try {
    return new Date(iso).toLocaleString('en-US', {
      timeZone: 'Asia/Kathmandu',
      month: 'short',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
    });
  } catch {
    return iso.slice(0, 16);
  }
};
const WA_ADMIN = String(import.meta.env.VITE_ADMIN_WHATSAPP ?? '9779702910130').replace(/\D/g, '') || '9779702910130';

const DURATION_OPTIONS = [
  { days: 30, label: '1 Month (30d)' },
  { days: 90, label: '3 Months (90d)' },
  { days: 180, label: '6 Months (180d)' },
  { days: 365, label: '12 Months (365d)' },
  { days: 36500, label: 'Lifetime' },
];
const BONUS_OPTIONS = [0, 7, 15, 30, 90];
const PERK_PRESETS = [
  'Priority WhatsApp Support',
  '+100 Bonus Credits Pack',
  'Dedicated Onboarding Call',
  'Early Frontier Model Access',
];

export default function AdminPortalPage() {
  const [authState, setAuthState] = useState<'checking' | 'login' | 'ready'>('checking');
  const [adminEmail, setAdminEmail] = useState('admin@hina.local');
  const [adminEnv, setAdminEnv] = useState('PRODUCTION');
  const [authMode, setAuthMode] = useState('');
  const [loginEmail, setLoginEmail] = useState('');
  const [loginPassword, setLoginPassword] = useState('');
  const [loginErr, setLoginErr] = useState('');
  const [loginBusy, setLoginBusy] = useState(false);
  // In-memory session token fallback strictly for cross-origin API setups (never localStorage!)
  const memTokenRef = useRef<string>('');

  const [section, setSection] = useState<Section>('dashboard');
  const [vipBoard, setVipBoard] = useState<VipBoard>('orders');
  const [mobileMenu, setMobileMenu] = useState(false);
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState<{ msg: string; kind: 'ok' | 'err' } | null>(null);

  const [overview, setOverview] = useState<OverviewStats | null>(null);
  const [plans, setPlans] = useState<AdminPlan[]>([]);
  const [orders, setOrders] = useState<AdminOrder[]>([]);
  const [customers, setCustomers] = useState<AdminCustomer[]>([]);
  const [qrs, setQrs] = useState<PaymentQrConfig[]>([]);
  const [jobs, setJobs] = useState<ScheduledJob[]>([]);
  const [runs, setRuns] = useState<JobRun[]>([]);
  const [killSwitch, setKillSwitch] = useState(false);
  const [audit, setAudit] = useState<AuditEntry[]>([]);

  // Order filters
  const [orderSearch, setOrderSearch] = useState('');
  const [orderStatusFilter, setOrderStatusFilter] = useState<'all' | 'pending' | 'fulfilled' | 'cancelled'>('all');
  const [orderPlanFilter, setOrderPlanFilter] = useState<'all' | 'pro' | 'max' | 'ultra'>('all');
  const [memberSearch, setMemberSearch] = useState('');

  // Modals
  const [grantOrder, setGrantOrder] = useState<AdminOrder | null>(null);
  const [grantPlanId, setGrantPlanId] = useState('pro');
  const [grantDuration, setGrantDuration] = useState(30);
  const [grantBonusDays, setGrantBonusDays] = useState(0);
  const [grantPerk, setGrantPerk] = useState('');
  const [grantApiKey, setGrantApiKey] = useState('');
  const [grantBaseUrl, setGrantBaseUrl] = useState('');
  const [grantNotes, setGrantNotes] = useState('');
  const [grantBusy, setGrantBusy] = useState(false);

  const [proofViewOrder, setProofViewOrder] = useState<AdminOrder | null>(null);
  const [proofBlobUrl, setProofBlobUrl] = useState('');
  const [proofErr, setProofErr] = useState('');

  const [editingPlan, setEditingPlan] = useState<AdminPlan | null>(null);
  const [simCounts, setSimCounts] = useState<Record<string, number>>({ free: 500, pro: 80, max: 30, ultra: 6 });

  const [newJobOpen, setNewJobOpen] = useState(false);
  const [newJobUser, setNewJobUser] = useState('');
  const [newJobName, setNewJobName] = useState('');
  const [newJobInterval, setNewJobInterval] = useState(60);

  const showToast = useCallback((msg: string, kind: 'ok' | 'err' = 'ok') => {
    setToast({ msg, kind });
    window.setTimeout(() => setToast(null), 4000);
  }, []);

  const apiFetch = useCallback(async (path: string, init: RequestInit = {}) => {
    const base = getBackendUrl();
    const headers = new Headers(init.headers);
    if (memTokenRef.current && !headers.has('Authorization')) {
      headers.set('Authorization', `Bearer ${memTokenRef.current}`);
    }
    return fetch(`${base}${path}`, {
      ...init,
      headers,
      credentials: 'include',
    });
  }, []);

  const loadAll = useCallback(async () => {
    setBusy(true);
    try {
      const [ovR, ordR, custR, jobR, runR, audR] = await Promise.all([
        apiFetch('/api/v1/admin/overview'),
        apiFetch('/api/v1/admin/orders?limit=250'),
        apiFetch('/api/v1/admin/customers?limit=250'),
        apiFetch('/api/v1/admin/scheduler/jobs'),
        apiFetch('/api/v1/admin/scheduler/runs?limit=60'),
        apiFetch('/api/v1/admin/audit?limit=120'),
      ]);
      if (ovR.status === 401) {
        setAuthState('login');
        return;
      }
      if (ovR.ok) {
        const d = (await ovR.json()) as {
          overview: OverviewStats;
          plans: AdminPlan[];
          paymentQrs: PaymentQrConfig[];
        };
        setOverview(d.overview);
        setPlans(d.plans || []);
        setQrs(d.paymentQrs || []);
        setKillSwitch(Boolean(d.overview?.schedulerKillSwitch));
      }
      if (ordR.ok) {
        const d = (await ordR.json()) as { orders: AdminOrder[] };
        setOrders(d.orders || []);
      }
      if (custR.ok) {
        const d = (await custR.json()) as { customers: AdminCustomer[] };
        setCustomers(d.customers || []);
      }
      if (jobR.ok) {
        const d = (await jobR.json()) as { killSwitch: boolean; jobs: ScheduledJob[] };
        setKillSwitch(Boolean(d.killSwitch));
        setJobs(d.jobs || []);
      }
      if (runR.ok) {
        const d = (await runR.json()) as { runs: JobRun[] };
        setRuns(d.runs || []);
      }
      if (audR.ok) {
        const d = (await audR.json()) as { audit: AuditEntry[] };
        setAudit(d.audit || []);
      }
    } finally {
      setBusy(false);
    }
  }, [apiFetch]);

  useEffect(() => {
    // Enforce noindex/nofollow on dedicated /admin route.
    let meta = document.querySelector('meta[name="robots"]') as HTMLMetaElement | null;
    if (!meta) {
      meta = document.createElement('meta');
      meta.name = 'robots';
      document.head.appendChild(meta);
    }
    meta.content = 'noindex,nofollow';
    document.title = 'HINA Command Center — Admin';

    apiFetch('/api/v1/admin/me')
      .then(async (r) => {
        if (!r.ok) {
          setAuthState('login');
          return;
        }
        const d = (await r.json()) as { email: string; env: string; authMode: string };
        setAdminEmail(d.email);
        setAdminEnv(d.env || 'PRODUCTION');
        setAuthMode(d.authMode || 'AES-256-GCM Cookie');
        setAuthState('ready');
      })
      .catch(() => setAuthState('login'));
  }, [apiFetch]);

  useEffect(() => {
    if (authState === 'ready') void loadAll();
  }, [authState, loadAll]);

  const handleLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setLoginErr('');
    setLoginBusy(true);
    try {
      const r = await apiFetch('/api/v1/admin/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: loginEmail.trim() || 'admin@hina.local', password: loginPassword }),
      });
      if (!r.ok) {
        const d = (await r.json().catch(() => ({}))) as { detail?: string };
        setLoginErr(d.detail || 'Authentication failed.');
        return;
      }
      const d = (await r.json()) as { email: string; env: string; sessionToken?: string };
      if (d.sessionToken) memTokenRef.current = d.sessionToken;
      setAdminEmail(d.email);
      setAdminEnv(d.env || 'PRODUCTION');
      setAuthMode('AES-256-GCM Cookie');
      setLoginPassword('');
      setAuthState('ready');
    } catch {
      setLoginErr('Cannot reach HINA API backend.');
    } finally {
      setLoginBusy(false);
    }
  };

  const handleLogout = async () => {
    await apiFetch('/api/v1/admin/logout', { method: 'POST' }).catch(() => undefined);
    memTokenRef.current = '';
    setAuthState('login');
  };

  const openGrantModal = (o: AdminOrder) => {
    setGrantOrder(o);
    setGrantPlanId(o.planId || 'pro');
    setGrantDuration(o.durationDays || 30);
    setGrantBonusDays(o.bonusDays || 0);
    setGrantPerk(o.bonusPerk || '');
    setGrantApiKey('');
    setGrantBaseUrl('');
    setGrantNotes(`Approved payment & activated ${o.planId.toUpperCase()} for Order #${o.orderCode}`);
  };

  const submitGrant = async () => {
    if (!grantOrder) return;
    setGrantBusy(true);
    try {
      const r = await apiFetch(`/api/v1/admin/orders/${encodeURIComponent(grantOrder.id)}/grant`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          planId: grantPlanId,
          durationDays: grantDuration,
          bonusDays: grantBonusDays,
          bonusPerk: grantPerk.trim(),
          apiKey: grantApiKey.trim(),
          baseUrl: grantBaseUrl.trim(),
          notes: grantNotes.trim(),
        }),
      });
      if (!r.ok) {
        const d = (await r.json().catch(() => ({}))) as { detail?: string };
        showToast(d.detail || 'Failed to activate order', 'err');
        return;
      }
      showToast(`Order ${grantOrder.orderCode} fulfilled (${grantPlanId.toUpperCase()} · ${grantDuration}+${grantBonusDays}d)`);
      setGrantOrder(null);
      setGrantApiKey('');
      await loadAll();
    } finally {
      setGrantBusy(false);
    }
  };

  const quickPlanOverride = async (o: AdminOrder, targetPlan: string) => {
    const r = await apiFetch(`/api/v1/admin/orders/${encodeURIComponent(o.id)}/grant`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        planId: targetPlan,
        durationDays: o.durationDays || 30,
        notes: `1-click plan override to ${targetPlan.toUpperCase()}`,
      }),
    });
    if (r.ok) {
      showToast(`Overrode ${o.orderCode} → ${targetPlan.toUpperCase()} & activated`);
      await loadAll();
    } else {
      showToast('Failed to override plan', 'err');
    }
  };

  const rejectOrder = async (o: AdminOrder) => {
    const r = await apiFetch(`/api/v1/admin/orders/${encodeURIComponent(o.id)}/reject`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ notes: 'Rejected by admin' }),
    });
    if (r.ok) {
      showToast(`Order ${o.orderCode} cancelled`);
      await loadAll();
    }
  };

  const revokeCustomer = async (cid: string, label: string) => {
    const r = await apiFetch(`/api/v1/admin/customers/${encodeURIComponent(cid)}/revoke-key`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ notes: 'Access revoked from Admin Command Center' }),
    });
    if (r.ok) {
      showToast(`Revoked access & paused scheduled jobs for ${label}`);
      await loadAll();
    }
  };

  const restoreCustomer = async (cid: string) => {
    const r = await apiFetch(`/api/v1/admin/customers/${encodeURIComponent(cid)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ status: 'active' }),
    });
    if (r.ok) {
      showToast('Customer restored to active');
      await loadAll();
    }
  };

  const openProofViewer = async (o: AdminOrder) => {
    setProofViewOrder(o);
    setProofErr('');
    if (proofBlobUrl) URL.revokeObjectURL(proofBlobUrl);
    setProofBlobUrl('');
    try {
      const r = await apiFetch(`/api/v1/admin/proof-view?path=${encodeURIComponent(o.proofPath)}`);
      if (!r.ok) {
        setProofErr('Could not load private proof screenshot.');
        return;
      }
      const blob = await r.blob();
      setProofBlobUrl(URL.createObjectURL(blob));
    } catch {
      setProofErr('Network error loading proof.');
    }
  };

  const savePlanEdit = async () => {
    if (!editingPlan) return;
    const r = await apiFetch(`/api/v1/admin/plans/${encodeURIComponent(editingPlan.id)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        name: editingPlan.name,
        badge: editingPlan.badge,
        priceNpr: editingPlan.priceNpr,
        compareAtNpr: editingPlan.compareAtNpr,
        monthlyCredits: editingPlan.monthlyCredits,
        mp4ExportsPerMonth: editingPlan.mp4ExportsPerMonth,
        webBuildsPerMonth: editingPlan.webBuildsPerMonth,
        schedulerMaxJobs: editingPlan.schedulerMaxJobs,
        schedulerMinIntervalMin: editingPlan.schedulerMinIntervalMin,
        purchasable: editingPlan.purchasable,
        upstreamBudgetNpr: editingPlan.upstreamBudgetNpr,
        gatewayAndInfraNpr: editingPlan.gatewayAndInfraNpr,
      }),
    });
    if (r.ok) {
      showToast(`${editingPlan.name} plan updated live`);
      setEditingPlan(null);
      await loadAll();
    } else {
      showToast('Failed to update plan', 'err');
    }
  };

  const saveQrConfig = async (qr: PaymentQrConfig) => {
    const r = await apiFetch(`/api/v1/admin/payment-qrs/${encodeURIComponent(qr.id)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        label: qr.label,
        payeeName: qr.payeeName,
        accountNumber: qr.accountNumber,
        instructions: qr.instructions,
        qrImageUrl: qr.qrImageUrl,
        active: qr.active,
      }),
    });
    if (r.ok) {
      showToast(`Saved ${qr.label}`);
      await loadAll();
    } else {
      showToast('Failed to save QR settings', 'err');
    }
  };

  const uploadQrFile = async (qrId: string, file: File) => {
    const fd = new FormData();
    fd.append('qrId', qrId);
    fd.append('file', file);
    const r = await apiFetch('/api/v1/admin/payment-qr/upload', { method: 'POST', body: fd });
    if (r.ok) {
      showToast(`Uploaded new QR image for ${qrId}`);
      await loadAll();
    } else {
      const d = (await r.json().catch(() => ({}))) as { detail?: string };
      showToast(d.detail || 'Upload failed', 'err');
    }
  };

  const toggleKillSwitch = async () => {
    const next = !killSwitch;
    const r = await apiFetch('/api/v1/admin/scheduler/kill-switch', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ enabled: next }),
    });
    if (r.ok) {
      setKillSwitch(next);
      showToast(next ? 'Global Kill Switch ENABLED — all cron runs paused' : 'Global Kill Switch OFF — scheduler resumed');
      await loadAll();
    }
  };

  const setJobStatus = async (jid: string, status: string) => {
    const r = await apiFetch(`/api/v1/admin/scheduler/jobs/${encodeURIComponent(jid)}/status`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ status }),
    });
    if (r.ok) {
      showToast(`Job status → ${status}`);
      await loadAll();
    }
  };

  const runJobNow = async (jid: string) => {
    const r = await apiFetch(`/api/v1/admin/scheduler/jobs/${encodeURIComponent(jid)}/run-now`, { method: 'POST' });
    if (r.ok) {
      const d = (await r.json()) as { result: { ran: number; disabled: number } };
      showToast(d.result.ran ? 'Job executed cleanly' : `Skipped (disabled: ${d.result.disabled})`);
      await loadAll();
    }
  };

  const createJob = async () => {
    if (!newJobUser || !newJobName.trim()) {
      showToast('Select a customer and enter a job name', 'err');
      return;
    }
    const r = await apiFetch('/api/v1/admin/scheduler/jobs', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ userId: newJobUser, name: newJobName.trim(), intervalMinutes: Math.max(1, newJobInterval) }),
    });
    if (r.ok) {
      showToast('Scheduled job created');
      setNewJobOpen(false);
      setNewJobName('');
      await loadAll();
    }
  };

  const filteredOrders = useMemo(() => {
    return orders.filter((o) => {
      const st = o.status.toLowerCase();
      if (orderStatusFilter === 'pending' && !['pending_verification', 'under_review', 'pending_payment'].includes(st)) return false;
      if (orderStatusFilter === 'fulfilled' && !['fulfilled', 'verified'].includes(st)) return false;
      if (orderStatusFilter === 'cancelled' && !['cancelled', 'rejected'].includes(st)) return false;
      if (orderPlanFilter !== 'all' && o.planId.toLowerCase() !== orderPlanFilter) return false;
      if (orderSearch.trim()) {
        const q = orderSearch.trim().toLowerCase();
        const hay = `${o.orderCode} ${o.id} ${o.customerUserCode || ''} ${o.customerName || ''} ${o.customerEmail || ''} ${o.customerPhone || ''} ${o.paymentRef || ''}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [orders, orderStatusFilter, orderPlanFilter, orderSearch]);

  const filteredCustomers = useMemo(() => {
    if (!memberSearch.trim()) return customers;
    const q = memberSearch.trim().toLowerCase();
    return customers.filter((c) => `${c.name} ${c.email} ${c.phone} ${c.id} ${c.planId}`.toLowerCase().includes(q));
  }, [customers, memberSearch]);

  const sim = useMemo(() => {
    let rev = 0;
    let api = 0;
    let inf = 0;
    for (const p of plans) {
      const n = simCounts[p.id] ?? 0;
      rev += n * p.priceNpr;
      api += n * p.upstreamBudgetNpr;
      inf += n * p.gatewayAndInfraNpr;
    }
    const net = rev - api - inf;
    return { rev, api, inf, net, margin: rev > 0 ? Math.round((net / rev) * 100) : 0 };
  }, [plans, simCounts]);

  const waDispatchUrl = (o: AdminOrder) => {
    const phone = (o.customerPhone || '').replace(/\D/g, '');
    const to = phone.length >= 10 ? (phone.startsWith('977') ? phone : `977${phone}`) : WA_ADMIN;
    const msg = `Hi ${o.customerName || 'there'}! Your HINA *${o.planId.toUpperCase()}* plan (Order #${o.orderCode}) is verified and active on ${o.customerEmail || 'your Google account'}. Thank you for choosing HINA!`;
    return `https://wa.me/${to}?text=${encodeURIComponent(msg)}`;
  };

  const downloadCsv = (filename: string, headers: string[], rows: (string | number)[][]) => {
    const esc = (v: string | number) => {
      const s = String(v ?? '');
      // Defend against CSV formula injection in Excel/Sheets
      const safe = /^[=+\-@\t\r]/.test(s) ? `'${s}` : s;
      return `"${safe.replace(/"/g, '""')}"`;
    };
    const csv = [headers.map(esc).join(','), ...rows.map((r) => r.map(esc).join(','))].join('\n');
    const blob = new Blob([csv], { type: 'text/csv;charset=utf-8;' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = filename;
    a.click();
    URL.revokeObjectURL(url);
    showToast(`Exported ${filename}`);
  };

  if (authState === 'checking') {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#f4f6fb] text-slate-600">
        <Loader2 className="mr-2 animate-spin" size={18} /> Verifying admin session...
      </div>
    );
  }

  if (authState === 'login') {
    return (
      <div className="flex min-h-screen items-center justify-center bg-[#0b1020] px-4 py-12 text-slate-100">
        <div className="w-full max-w-md rounded-2xl border border-slate-800 bg-[#11182c] p-7 shadow-2xl">
          <div className="flex items-center gap-3">
            <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500 to-cyan-400 text-slate-950 shadow-lg">
              <ShieldCheck size={22} />
            </div>
            <div>
              <h1 className="text-lg font-semibold tracking-tight text-white">HINA Command Center</h1>
              <p className="text-xs text-slate-400">Encrypted Admin Portal · AES-256-GCM Session</p>
            </div>
          </div>

          <form onSubmit={(e) => void handleLogin(e)} className="mt-6 space-y-3.5">
            <div>
              <label className="mb-1 block text-[11px] font-medium uppercase tracking-wider text-slate-400">
                Admin Email
              </label>
              <input
                type="email"
                value={loginEmail}
                onChange={(e) => setLoginEmail(e.target.value)}
                placeholder="you@domain.com"
                className="w-full rounded-xl border border-slate-700 bg-slate-900/90 px-3.5 py-2.5 text-sm text-white outline-none focus:border-indigo-400"
              />
            </div>
            <div>
              <label className="mb-1 block text-[11px] font-medium uppercase tracking-wider text-slate-400">
                Admin Password / Access Token
              </label>
              <input
                required
                type="password"
                value={loginPassword}
                onChange={(e) => setLoginPassword(e.target.value)}
                placeholder="Enter ADMIN_LOGIN_PASSWORD or HINAA_ACCESS_TOKEN"
                className="w-full rounded-xl border border-slate-700 bg-slate-900/90 px-3.5 py-2.5 font-mono text-sm text-white outline-none focus:border-indigo-400"
              />
            </div>
            {loginErr && (
              <div className="flex items-center gap-2 rounded-lg border border-rose-500/40 bg-rose-500/10 px-3 py-2 text-xs text-rose-300">
                <AlertTriangle size={14} /> {loginErr}
              </div>
            )}
            <button
              type="submit"
              disabled={loginBusy}
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-indigo-500 to-blue-500 px-4 py-2.5 text-sm font-semibold text-white shadow-lg transition hover:opacity-95 disabled:opacity-60"
            >
              {loginBusy ? <Loader2 size={15} className="animate-spin" /> : <Lock size={15} />}
              Sign in to Command Center
            </button>
          </form>

          <div className="mt-5 flex items-center justify-between border-t border-slate-800 pt-4 text-[11px] text-slate-500">
            <a href="/" className="inline-flex items-center gap-1 hover:text-slate-300">
              <ArrowLeft size={12} /> Back to HINA
            </a>
            <span className="font-mono">NOINDEX · FAIL-CLOSED</span>
          </div>
        </div>
      </div>
    );
  }

  const navItems: { id: Section; label: string; icon: typeof LayoutDashboard; badge?: number }[] = [
    { id: 'dashboard', label: 'Dashboard', icon: LayoutDashboard },
    { id: 'vip', label: 'VIP Control & Members', icon: Crown, badge: overview?.pendingOrders || undefined },
    { id: 'qrs', label: 'Payment QRs (3)', icon: QrCode },
    { id: 'scheduler', label: 'AI Scheduler', icon: CalendarClock },
    { id: 'audit', label: 'Audit Log', icon: ClipboardList },
  ];

  const qrResolvedUrl = (u: string) => (u && u.startsWith('/api/') ? `${getBackendUrl()}${u}` : u);
  const awaitingCount = orders.filter((o) => o.status.toLowerCase() === 'pending_verification').length;
  const reviewCount = orders.filter((o) => o.status.toLowerCase() === 'under_review').length;
  const fulfilledCount = orders.filter((o) => ['fulfilled', 'verified'].includes(o.status.toLowerCase())).length;

  return (
    <div className="flex min-h-screen bg-[#f4f6fb] text-slate-900" style={{ colorScheme: 'light' }}>
      {/* Sidebar Desktop */}
      <aside className="hidden w-64 shrink-0 flex-col border-r border-slate-200 bg-white lg:flex">
        <div className="border-b border-slate-100 p-5">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-slate-950 font-bold text-white shadow">
              H<span className="text-indigo-400">.</span>
            </div>
            <div>
              <div className="text-sm font-bold tracking-tight text-slate-900">HINA COMMAND</div>
              <div className="text-[10px] font-medium uppercase tracking-wider text-slate-400">
                Enterprise Admin Console
              </div>
            </div>
          </div>
          <div className="mt-4 rounded-xl bg-slate-50 px-3 py-2">
            <div className="truncate text-[11px] font-medium text-slate-700">{adminEmail}</div>
            <div className="mt-0.5 flex items-center gap-1.5 text-[10px] font-semibold uppercase tracking-wide text-indigo-600">
              <Shield size={10} /> SUPER ADMIN
            </div>
          </div>
        </div>

        <nav className="flex-1 space-y-1 p-3">
          <div className="px-3 pb-1 pt-2 text-[10px] font-semibold uppercase tracking-wider text-slate-400">
            Operations
          </div>
          {navItems.map((n) => (
            <button
              key={n.id}
              onClick={() => setSection(n.id)}
              className={`flex w-full items-center gap-2.5 rounded-xl px-3 py-2.5 text-left text-xs font-medium transition ${
                section === n.id
                  ? 'bg-[#0f172a] text-white shadow-sm'
                  : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900'
              }`}
            >
              <n.icon size={15} />
              <span className="flex-1">{n.label}</span>
              {n.badge ? (
                <span className="rounded-full bg-amber-500 px-1.5 py-0.5 text-[10px] font-bold text-slate-950">
                  {n.badge}
                </span>
              ) : null}
            </button>
          ))}
        </nav>

        <div className="border-t border-slate-100 p-4 text-[11px] text-slate-500">
          <div className="mb-1 text-[10px] font-semibold uppercase tracking-wider text-slate-400">System Health</div>
          <div className="space-y-1">
            <div className="flex items-center gap-1.5"><span className="h-1.5 w-1.5 rounded-full bg-emerald-500" /> DB: Connected (WAL)</div>
            <div className="flex items-center gap-1.5"><span className="h-1.5 w-1.5 rounded-full bg-emerald-500" /> Auth: {authMode || 'AES-256-GCM'}</div>
            <div className="flex items-center gap-1.5"><span className={`h-1.5 w-1.5 rounded-full ${killSwitch ? 'bg-rose-500' : 'bg-emerald-500'}`} /> Scheduler: {killSwitch ? 'Kill Switch ON' : 'Ready'}</div>
          </div>
          <a href="/" className="mt-3 inline-flex items-center gap-1 text-slate-500 hover:text-slate-900">
            <ArrowLeft size={12} /> Customer App
          </a>
        </div>
      </aside>

      {/* Mobile Drawer */}
      {mobileMenu && (
        <div className="fixed inset-0 z-50 flex bg-black/50 lg:hidden" onClick={() => setMobileMenu(false)}>
          <div className="flex h-full w-64 flex-col bg-white p-4 shadow-2xl" onClick={(e) => e.stopPropagation()}>
            <div className="mb-4 flex items-center justify-between">
              <span className="font-bold text-slate-900">HINA Admin</span>
              <button onClick={() => setMobileMenu(false)}><X size={18} /></button>
            </div>
            <div className="space-y-1">
              {navItems.map((n) => (
                <button
                  key={n.id}
                  onClick={() => {
                    setSection(n.id);
                    setMobileMenu(false);
                  }}
                  className={`flex w-full items-center gap-2 rounded-xl px-3 py-2.5 text-left text-xs font-medium ${
                    section === n.id ? 'bg-slate-900 text-white' : 'text-slate-600'
                  }`}
                >
                  <n.icon size={15} /> {n.label}
                </button>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* Main Content */}
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center justify-between border-b border-slate-200 bg-white/95 px-4 backdrop-blur sm:px-6">
          <div className="flex items-center gap-2.5">
            <button onClick={() => setMobileMenu(true)} className="rounded-lg p-1.5 text-slate-600 hover:bg-slate-100 lg:hidden">
              <Menu size={18} />
            </button>
            <span className="inline-flex items-center gap-1.5 font-mono text-[10.5px] font-semibold uppercase tracking-wider text-slate-500">
              <span className="h-2 w-2 rounded-full bg-emerald-500" />
              {adminEnv} · DB CONNECTED
            </span>
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={() => void loadAll()}
              disabled={busy}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
            >
              <RefreshCw size={12} className={busy ? 'animate-spin' : ''} /> Refresh
            </button>
            <button
              onClick={() => void handleLogout()}
              className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2.5 py-1.5 text-xs font-medium text-slate-700 hover:bg-rose-50 hover:text-rose-600"
            >
              <LogOut size={12} /> Sign out
            </button>
          </div>
        </header>

        <main className="mx-auto w-full max-w-[1380px] flex-1 space-y-5 p-4 sm:p-6">
          {toast && (
            <div
              className={`fixed bottom-5 right-5 z-50 flex items-center gap-2 rounded-xl px-4 py-2.5 text-xs font-medium shadow-xl ${
                toast.kind === 'err' ? 'bg-rose-600 text-white' : 'bg-slate-900 text-white'
              }`}
            >
              {toast.kind === 'err' ? <AlertTriangle size={14} /> : <CheckCircle2 size={14} className="text-emerald-400" />}
              {toast.msg}
            </div>
          )}

          {/* DASHBOARD */}
          {section === 'dashboard' && (
            <>
              <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-slate-200 bg-gradient-to-r from-white via-indigo-50/40 to-cyan-50/30 p-5 shadow-sm">
                <div>
                  <span className="inline-flex items-center gap-1.5 rounded-full bg-slate-900 px-2.5 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-white">
                    <span className="h-1.5 w-1.5 rounded-full bg-emerald-400" /> Operations Console
                  </span>
                  <h1 className="mt-2 text-2xl font-bold tracking-tight text-slate-900">HINA Command Center</h1>
                  <p className="text-xs text-slate-500">
                    Real-time verified revenue, 3-QR proof queue, dedicated encrypted keys, dynamic plan pricing, and AI scheduler.
                  </p>
                </div>
                <div className="flex flex-wrap gap-2">
                  <button
                    onClick={() => {
                      setSection('vip');
                      setVipBoard('orders');
                    }}
                    className="rounded-xl bg-blue-600 px-3.5 py-2 text-xs font-semibold text-white shadow hover:bg-blue-700"
                  >
                    Payment Queue ({overview?.pendingOrders ?? 0})
                  </button>
                  <button
                    onClick={() => {
                      setSection('vip');
                      setVipBoard('plans');
                    }}
                    className="rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                  >
                    Plans &amp; Margin Math
                  </button>
                  <button
                    onClick={() => setSection('qrs')}
                    className="rounded-xl border border-slate-200 bg-white px-3.5 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-50"
                  >
                    Manage 3 QRs
                  </button>
                </div>
              </div>

              {/* Dark telemetry strip */}
              <div className="rounded-2xl bg-[#0b1120] p-4 text-slate-100 shadow-md">
                <div className="flex flex-wrap items-center justify-between gap-2 pb-3">
                  <div className="flex items-center gap-2 text-xs font-semibold tracking-wide text-emerald-400">
                    <Activity size={14} /> HINA LIVE SUBSCRIPTION, KEY VAULT &amp; SCHEDULER ENGINE
                  </div>
                  <span className="font-mono text-[10.5px] text-slate-400">
                    Last cron tick: {fmtNpt(overview?.lastCronTickAt)} NPT
                  </span>
                </div>
                <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 lg:grid-cols-5">
                  <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
                    <div className="text-[10px] font-semibold uppercase text-amber-400">Orders Queue</div>
                    <div className="mt-1 text-lg font-bold text-white">{overview?.pendingOrders ?? 0} pending</div>
                  </div>
                  <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
                    <div className="text-[10px] font-semibold uppercase text-cyan-400">Paid Plans</div>
                    <div className="mt-1 text-lg font-bold text-white">{overview?.activeSubscribers ?? 0} active</div>
                  </div>
                  <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
                    <div className="text-[10px] font-semibold uppercase text-indigo-400">Encrypted Keys</div>
                    <div className="mt-1 text-lg font-bold text-white">{overview?.assignedKeysCount ?? 0} vault</div>
                  </div>
                  <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
                    <div className="text-[10px] font-semibold uppercase text-emerald-400">Active QRs</div>
                    <div className="mt-1 text-lg font-bold text-white">{qrs.filter((q) => q.active).length} / 3</div>
                  </div>
                  <div className="rounded-xl border border-slate-800 bg-slate-900/70 p-3">
                    <div className="text-[10px] font-semibold uppercase text-rose-400">Scheduler</div>
                    <div className="mt-1 text-lg font-bold text-white">
                      {killSwitch ? 'PAUSED' : `${overview?.activeScheduledJobs ?? 0} jobs`}
                    </div>
                  </div>
                </div>
              </div>

              {/* 4-stage pipeline */}
              <div className="grid grid-cols-2 gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm lg:grid-cols-4">
                <div className="rounded-xl border border-slate-100 bg-slate-50 p-3">
                  <div className="text-[10px] font-semibold uppercase text-slate-500">1. Awaiting Payment</div>
                  <div className="mt-1 text-2xl font-bold text-slate-900">{awaitingCount}</div>
                </div>
                <div className="rounded-xl border border-amber-200 bg-amber-50/60 p-3">
                  <div className="text-[10px] font-semibold uppercase text-amber-700">2. Proof Review</div>
                  <div className="mt-1 text-2xl font-bold text-amber-800">{reviewCount}</div>
                </div>
                <div className="rounded-xl border border-blue-200 bg-blue-50/60 p-3">
                  <div className="text-[10px] font-semibold uppercase text-blue-700">3. Pending Value</div>
                  <div className="mt-1 text-xl font-bold text-blue-800">{fmtNpr(overview?.pendingRevenueNpr ?? 0)}</div>
                </div>
                <div className="rounded-xl border border-emerald-200 bg-emerald-50/60 p-3">
                  <div className="text-[10px] font-semibold uppercase text-emerald-700">4. Fulfilled &amp; Active</div>
                  <div className="mt-1 text-2xl font-bold text-emerald-800">{fulfilledCount}</div>
                </div>
              </div>

              {/* KPI grid */}
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
                  <div className="text-[10.5px] font-semibold uppercase text-slate-400">Verified Revenue</div>
                  <div className="mt-1.5 text-2xl font-bold text-emerald-600">{fmtNpr(overview?.verifiedRevenueNpr ?? 0)}</div>
                  <div className="mt-1 text-[11px] text-slate-500">{overview?.fulfilledOrders ?? 0} verified orders</div>
                </div>
                <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
                  <div className="text-[10.5px] font-semibold uppercase text-slate-400">Estimated MRR</div>
                  <div className="mt-1.5 text-2xl font-bold text-indigo-600">{fmtNpr(overview?.mrrEstimateNpr ?? 0)}</div>
                  <div className="mt-1 text-[11px] text-slate-500">From active paid members</div>
                </div>
                <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
                  <div className="text-[10.5px] font-semibold uppercase text-slate-400">Total Customers</div>
                  <div className="mt-1.5 text-2xl font-bold text-slate-900">{overview?.totalCustomers ?? 0}</div>
                  <div className="mt-1 text-[11px] text-slate-500">
                    Pro: {overview?.planBreakdown?.pro ?? 0} · Max: {overview?.planBreakdown?.max ?? 0} · Ultra: {overview?.planBreakdown?.ultra ?? 0}
                  </div>
                </div>
                <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
                  <div className="text-[10.5px] font-semibold uppercase text-slate-400">Scheduler Health</div>
                  <div className="mt-1.5 text-2xl font-bold text-slate-900">
                    {overview?.activeScheduledJobs ?? 0} / {overview?.totalScheduledJobs ?? 0}
                  </div>
                  <div className="mt-1 text-[11px] text-slate-500">
                    {overview?.failedRuns24h ?? 0} failed runs
                  </div>
                </div>
              </div>
            </>
          )}

          {/* 3-BOARD VIP CONTROL & MEMBERS */}
          {section === 'vip' && (
            <div className="space-y-4">
              <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
                <span className="inline-flex items-center gap-1.5 rounded-full bg-slate-900 px-2.5 py-0.5 text-[10px] font-semibold uppercase text-white">
                  Operations Console
                </span>
                <h1 className="mt-2 text-2xl font-bold text-slate-900">VIP Control Center &amp; Member Intelligence</h1>
                <p className="text-xs text-slate-500">
                  Manage orders, 1-click plan overrides, private payment proof screenshots, Fernet-encrypted API keys, and private margin math.
                </p>

                <div className="mt-4 flex flex-wrap gap-2">
                  <button
                    onClick={() => setVipBoard('orders')}
                    className={`inline-flex items-center gap-2 rounded-xl px-4 py-2 text-xs font-semibold transition ${
                      vipBoard === 'orders' ? 'bg-amber-500 text-slate-950 shadow' : 'border border-slate-200 bg-slate-50 text-slate-600 hover:bg-slate-100'
                    }`}
                  >
                    <Crown size={14} /> Board 1: Orders &amp; Proofs ({orders.length})
                  </button>
                  <button
                    onClick={() => setVipBoard('members')}
                    className={`inline-flex items-center gap-2 rounded-xl px-4 py-2 text-xs font-semibold transition ${
                      vipBoard === 'members' ? 'bg-indigo-600 text-white shadow' : 'border border-slate-200 bg-slate-50 text-slate-600 hover:bg-slate-100'
                    }`}
                  >
                    <Users size={14} /> Board 2: Member Roster ({customers.length})
                  </button>
                  <button
                    onClick={() => setVipBoard('plans')}
                    className={`inline-flex items-center gap-2 rounded-xl px-4 py-2 text-xs font-semibold transition ${
                      vipBoard === 'plans' ? 'bg-emerald-600 text-white shadow' : 'border border-slate-200 bg-slate-50 text-slate-600 hover:bg-slate-100'
                    }`}
                  >
                    <Calculator size={14} /> Board 3: Plans &amp; Private Margins ({plans.length})
                  </button>
                </div>
              </div>

              {/* BOARD 1: ORDERS */}
              {vipBoard === 'orders' && (
                <div className="space-y-4">
                  <div className="rounded-2xl bg-[#0b1120] p-4 text-slate-200 shadow">
                    <div className="flex flex-wrap items-center gap-2.5">
                      <div className="relative min-w-[220px] flex-1">
                        <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
                        <input
                          value={orderSearch}
                          onChange={(e) => setOrderSearch(e.target.value)}
                          placeholder="Search order #, name, email, phone, txn ref..."
                          className="w-full rounded-xl border border-slate-700 bg-slate-900 py-2 pl-9 pr-3 text-xs text-white outline-none focus:border-amber-400"
                        />
                      </div>
                      <div className="flex flex-wrap gap-1">
                        {(['all', 'pro', 'max', 'ultra'] as const).map((p) => (
                          <button
                            key={p}
                            onClick={() => setOrderPlanFilter(p)}
                            className={`rounded-lg px-2.5 py-1.5 text-[11px] font-semibold uppercase ${
                              orderPlanFilter === p ? 'bg-amber-500 text-slate-950' : 'bg-slate-800 text-slate-300 hover:bg-slate-700'
                            }`}
                          >
                            {p}
                          </button>
                        ))}
                      </div>
                    </div>
                    <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-[11px]">
                      <div className="flex flex-wrap gap-1.5">
                        {(['all', 'pending', 'fulfilled', 'cancelled'] as const).map((st) => (
                          <button
                            key={st}
                            onClick={() => setOrderStatusFilter(st)}
                            className={`rounded-full px-3 py-1 font-medium capitalize ${
                              orderStatusFilter === st ? 'bg-white text-slate-900' : 'bg-slate-800 text-slate-400 hover:text-white'
                            }`}
                          >
                            {st === 'pending' ? 'Pending / Proof Review' : st}
                          </button>
                        ))}
                      </div>
                      <button
                        onClick={() =>
                          downloadCsv(
                            `hina-orders-${new Date().toISOString().slice(0, 10)}.csv`,
                            ['Order Code', 'User ID', 'Name', 'Google Email', 'Phone', 'Plan', 'Amount NPR', 'Method', 'Ref', 'Status', 'Duration Days', 'Bonus Days', 'Created At'],
                            filteredOrders.map((o) => [
                              o.orderCode,
                              o.customerUserCode || '',
                              o.customerName || '',
                              o.customerEmail || '',
                              o.customerPhone || '',
                              o.planId,
                              o.amountNpr,
                              o.paymentMethod,
                              o.paymentRef,
                              o.status,
                              o.durationDays,
                              o.bonusDays,
                              o.createdAt,
                            ]),
                          )
                        }
                        className="inline-flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-1 text-[11px] font-medium text-slate-200 hover:bg-slate-700"
                      >
                        <Download size={12} /> Export Orders CSV
                      </button>
                    </div>
                  </div>

                  {filteredOrders.length === 0 ? (
                    <div className="rounded-2xl border border-slate-200 bg-white p-10 text-center text-xs text-slate-500">
                      No orders match your filter. Orders placed via QR checkout will appear here immediately.
                    </div>
                  ) : (
                    <div className="space-y-3">
                      {filteredOrders.map((o) => {
                        const isFulfilled = ['fulfilled', 'verified'].includes(o.status.toLowerCase());
                        const isCancelled = ['cancelled', 'rejected'].includes(o.status.toLowerCase());
                        return (
                          <div
                            key={o.id}
                            className="rounded-2xl border border-slate-800 bg-gradient-to-br from-[#0f172a] to-[#131d35] p-4 text-slate-100 shadow-lg"
                          >
                            <div className="flex flex-wrap items-start justify-between gap-4">
                              <div className="min-w-0 flex-1 space-y-2">
                                <div className="flex flex-wrap items-center gap-2">
                                  <span className="font-mono text-xs font-bold text-white">{o.orderCode}</span>
                                  <span className="rounded bg-indigo-500/20 px-2 py-0.5 font-mono text-[10px] font-bold uppercase text-indigo-300">
                                    {o.planId}
                                  </span>
                                  <span
                                    className={`rounded px-2 py-0.5 font-mono text-[10px] font-bold uppercase ${
                                      isFulfilled
                                        ? 'bg-emerald-500/20 text-emerald-300'
                                        : isCancelled
                                          ? 'bg-rose-500/20 text-rose-300'
                                          : 'bg-amber-500/20 text-amber-300'
                                    }`}
                                  >
                                    {o.status.replace(/_/g, ' ')}
                                  </span>
                                  <span className="font-mono text-[10.5px] text-slate-400">{fmtNpt(o.createdAt)}</span>
                                </div>

                                <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs">
                                  <span className="font-semibold text-white">{o.customerName || 'Customer'}</span>
                                  {o.customerUserCode && (
                                    <span className="rounded bg-amber-500/15 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-amber-300">
                                      USER ID: {o.customerUserCode}
                                    </span>
                                  )}
                                  <span className="font-mono text-cyan-300">{o.customerEmail || 'no-email'}</span>
                                  {o.customerPhone && <span className="font-mono text-slate-300">{o.customerPhone}</span>}
                                  {o.customerHasKey && (
                                    <span className="inline-flex items-center gap-1 rounded bg-emerald-500/15 px-1.5 py-0.5 font-mono text-[10px] text-emerald-300">
                                      <KeyRound size={10} /> {o.customerKeyHint}
                                    </span>
                                  )}
                                </div>

                                <div className="rounded-xl bg-slate-950/60 px-3 py-2 text-[11px] text-slate-300">
                                  Method: <strong className="uppercase text-white">{o.paymentMethod}</strong> · Ref:{' '}
                                  <strong className="font-mono text-amber-300">{o.paymentRef || '—'}</strong> · Duration:{' '}
                                  <strong>{o.durationDays}d{o.bonusDays ? ` + ${o.bonusDays}d bonus` : ''}</strong>
                                  {o.bonusPerk ? ` · Perk: ${o.bonusPerk}` : ''}
                                  {o.notes ? <div className="mt-1 italic text-slate-400">{o.notes}</div> : null}
                                </div>

                                {/* 1-click plan override strip */}
                                <div className="flex flex-wrap items-center gap-1.5 pt-1">
                                  <span className="mr-1 font-mono text-[10px] uppercase text-amber-400">1-Click Plan Override:</span>
                                  {(['pro', 'max', 'ultra'] as const).map((pid) => (
                                    <button
                                      key={pid}
                                      onClick={() => void quickPlanOverride(o, pid)}
                                      className={`rounded-lg border px-2.5 py-1 text-[10.5px] font-semibold uppercase transition ${
                                        o.planId === pid && isFulfilled
                                          ? 'border-amber-400 bg-amber-500 text-slate-950'
                                          : 'border-slate-700 bg-slate-800/80 text-slate-300 hover:border-amber-400 hover:text-white'
                                      }`}
                                    >
                                      {pid}
                                    </button>
                                  ))}
                                </div>
                              </div>

                              {/* Right controls */}
                              <div className="flex w-full flex-col gap-2 sm:w-56">
                                <div className="flex items-center justify-between gap-2">
                                  <div className="text-right">
                                    <div className="font-display text-lg font-bold text-amber-300">{fmtNpr(o.amountNpr)}</div>
                                    <div className="text-[10px] text-slate-400">{o.durationDays} days</div>
                                  </div>
                                  {o.proofPath ? (
                                    <button
                                      onClick={() => void openProofViewer(o)}
                                      className="inline-flex items-center gap-1 rounded-lg border border-cyan-500/40 bg-cyan-500/10 px-2.5 py-1.5 text-[11px] font-medium text-cyan-300 hover:bg-cyan-500/20"
                                    >
                                      <Eye size={13} /> Proof
                                    </button>
                                  ) : (
                                    <span className="rounded-lg border border-slate-700 px-2 py-1 text-[10px] text-slate-500">No proof</span>
                                  )}
                                </div>
                                <div className="grid grid-cols-2 gap-1.5">
                                  <button
                                    onClick={() => openGrantModal(o)}
                                    className="inline-flex items-center justify-center gap-1 rounded-lg bg-amber-500 px-2.5 py-1.5 text-[11px] font-bold text-slate-950 hover:bg-amber-400"
                                  >
                                    <Sliders size={12} /> Modify / Key
                                  </button>
                                  <button
                                    onClick={() => void rejectOrder(o)}
                                    className="inline-flex items-center justify-center gap-1 rounded-lg border border-rose-500/40 bg-rose-500/15 px-2.5 py-1.5 text-[11px] font-semibold text-rose-300 hover:bg-rose-500/25"
                                  >
                                    <XCircle size={12} /> Reject
                                  </button>
                                </div>
                                <a
                                  href={waDispatchUrl(o)}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-emerald-600 px-3 py-1.5 text-[11px] font-semibold text-white hover:bg-emerald-500"
                                >
                                  <MessageCircle size={12} /> Dispatch WhatsApp <ExternalLink size={10} />
                                </a>
                              </div>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>
              )}

              {/* BOARD 2: MEMBERS */}
              {vipBoard === 'members' && (
                <div className="space-y-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="relative w-full max-w-md">
                      <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" />
                      <input
                        value={memberSearch}
                        onChange={(e) => setMemberSearch(e.target.value)}
                        placeholder="Search members by name, email, phone..."
                        className="w-full rounded-xl border border-slate-300 bg-white py-2 pl-9 pr-3 text-xs text-slate-900 placeholder:text-slate-400 outline-none focus:border-indigo-500"
                      />
                    </div>
                    <button
                      onClick={() =>
                        downloadCsv(
                          `hina-members-${new Date().toISOString().slice(0, 10)}.csv`,
                          ['User ID', 'Name', 'Google Email', 'Phone', 'Plan', 'Status', 'Key Hint', 'Credits Used', 'Credit Cap', 'Expires At'],
                          filteredCustomers.map((c) => [
                            c.userCode || '',
                            c.name,
                            c.email,
                            c.phone,
                            c.planId,
                            c.status,
                            c.apiKeyHint,
                            c.creditsUsed,
                            c.monthlyCreditCap,
                            c.expiresAt || '',
                          ]),
                        )
                      }
                      className="inline-flex items-center gap-1.5 rounded-xl border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-100"
                    >
                      <Download size={13} /> Export Members CSV
                    </button>
                  </div>
                  <div className="overflow-x-auto">
                    <table className="w-full min-w-[760px] text-left text-xs">
                      <thead className="border-b border-slate-200 bg-slate-50 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                        <tr>
                          <th className="px-3 py-2.5">Customer / Google Email</th>
                          <th className="px-3 py-2.5">Plan</th>
                          <th className="px-3 py-2.5">Status</th>
                          <th className="px-3 py-2.5">Dedicated Key</th>
                          <th className="px-3 py-2.5">Usage / Cap</th>
                          <th className="px-3 py-2.5">Expires</th>
                          <th className="px-3 py-2.5 text-right">Actions</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {filteredCustomers.map((c) => (
                          <tr key={c.id} className="hover:bg-slate-50/70">
                            <td className="px-3 py-2.5">
                              <div className="font-semibold text-slate-900">{c.name}</div>
                              <div className="font-mono text-[11px] text-slate-500">{c.email || '—'}</div>
                              {c.userCode && (
                                <div className="mt-0.5 font-mono text-[10px] font-semibold text-indigo-600">{c.userCode}</div>
                              )}
                            </td>
                            <td className="px-3 py-2.5">
                              <span className="rounded bg-indigo-50 px-2 py-0.5 font-mono text-[10.5px] font-semibold uppercase text-indigo-700">
                                {c.planId}
                              </span>
                            </td>
                            <td className="px-3 py-2.5">
                              <span
                                className={`rounded-full px-2 py-0.5 font-mono text-[10px] font-semibold uppercase ${
                                  c.status === 'active'
                                    ? 'bg-emerald-50 text-emerald-700'
                                    : c.status === 'revoked' || c.status === 'suspended'
                                      ? 'bg-rose-50 text-rose-700'
                                      : 'bg-amber-50 text-amber-700'
                                }`}
                              >
                                {c.status}
                              </span>
                            </td>
                            <td className="px-3 py-2.5 font-mono text-[11px] text-slate-600">
                              {c.hasApiKey ? c.apiKeyHint : '—'}
                            </td>
                            <td className="px-3 py-2.5 font-mono text-[11px] text-slate-600">
                              {c.creditsUsed.toLocaleString()} / {c.monthlyCreditCap.toLocaleString()}
                            </td>
                            <td className="px-3 py-2.5 font-mono text-[11px] text-slate-500">
                              {c.expiresAt ? new Date(c.expiresAt).toLocaleDateString() : '—'}
                            </td>
                            <td className="px-3 py-2.5 text-right">
                              <div className="inline-flex gap-1.5">
                                {c.status === 'active' ? (
                                  <button
                                    onClick={() => void revokeCustomer(c.id, c.name)}
                                    className="rounded-lg border border-rose-200 bg-rose-50 px-2 py-1 text-[10.5px] font-semibold text-rose-700 hover:bg-rose-100"
                                  >
                                    Revoke
                                  </button>
                                ) : (
                                  <button
                                    onClick={() => void restoreCustomer(c.id)}
                                    className="rounded-lg border border-emerald-200 bg-emerald-50 px-2 py-1 text-[10.5px] font-semibold text-emerald-700 hover:bg-emerald-100"
                                  >
                                    Restore
                                  </button>
                                )}
                              </div>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}

              {/* BOARD 3: PLANS & PRIVATE MARGIN MATH */}
              {vipBoard === 'plans' && (
                <div className="space-y-4">
                  <div className="rounded-2xl border border-emerald-200 bg-emerald-50/70 p-4 text-xs text-emerald-900">
                    <div className="flex items-center gap-2 font-semibold">
                      <ShieldCheck size={15} /> Private Owner Margin Simulator (NEVER visible to customers!)
                    </div>
                    <div className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
                      <div className="rounded-xl bg-white p-3 shadow-sm">
                        <div className="text-[10px] font-semibold uppercase text-slate-400">Sim. Monthly Revenue</div>
                        <div className="mt-1 text-lg font-bold text-slate-900">{fmtNpr(sim.rev)}</div>
                      </div>
                      <div className="rounded-xl bg-white p-3 shadow-sm">
                        <div className="text-[10px] font-semibold uppercase text-slate-400">Upstream Key Cost</div>
                        <div className="mt-1 text-lg font-bold text-amber-600">{fmtNpr(sim.api)}</div>
                      </div>
                      <div className="rounded-xl bg-white p-3 shadow-sm">
                        <div className="text-[10px] font-semibold uppercase text-slate-400">Infra + Fee</div>
                        <div className="mt-1 text-lg font-bold text-slate-700">{fmtNpr(sim.inf)}</div>
                      </div>
                      <div className="rounded-xl bg-white p-3 shadow-sm">
                        <div className="text-[10px] font-semibold uppercase text-emerald-600">Net Profit</div>
                        <div className={`mt-1 text-lg font-bold ${sim.net >= 0 ? 'text-emerald-600' : 'text-rose-600'}`}>
                          {fmtNpr(sim.net)} ({sim.margin}%)
                        </div>
                      </div>
                    </div>
                  </div>

                  <div className="overflow-x-auto rounded-2xl border border-slate-200 bg-white shadow-sm">
                    <table className="w-full min-w-[820px] text-left text-xs">
                      <thead className="border-b border-slate-200 bg-slate-50 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                        <tr>
                          <th className="px-3 py-2.5">Plan</th>
                          <th className="px-3 py-2.5">Live Price</th>
                          <th className="px-3 py-2.5">Private Cost</th>
                          <th className="px-3 py-2.5">Net / User</th>
                          <th className="px-3 py-2.5">Scheduler Cap</th>
                          <th className="px-3 py-2.5">Sim Users</th>
                          <th className="px-3 py-2.5 text-right">Action</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100">
                        {plans.map((p) => (
                          <tr key={p.id} className="hover:bg-slate-50/70">
                            <td className="px-3 py-3">
                              <div className="font-bold text-slate-900">{p.name}</div>
                              <div className="text-[10.5px] text-slate-500">{p.purchasable ? 'Purchasable' : 'Hidden / Default'}</div>
                            </td>
                            <td className="px-3 py-3 font-mono">
                              <div className="font-semibold text-slate-900">{fmtNpr(p.priceNpr)}</div>
                              {p.compareAtNpr > p.priceNpr && (
                                <div className="text-[10px] text-slate-400 line-through">{fmtNpr(p.compareAtNpr)}</div>
                              )}
                            </td>
                            <td className="px-3 py-3 font-mono text-amber-700">
                              {fmtNpr(p.upstreamBudgetNpr + p.gatewayAndInfraNpr)}
                            </td>
                            <td className="px-3 py-3 font-mono">
                              <span className={`font-bold ${p.netProfitNpr >= 0 ? 'text-emerald-600' : 'text-rose-600'}`}>
                                {fmtNpr(p.netProfitNpr)} ({p.marginPct}%)
                              </span>
                              {p.belowCostWarning && (
                                <div className="mt-0.5 inline-flex items-center gap-1 rounded bg-rose-50 px-1.5 py-0.5 text-[9.5px] font-semibold text-rose-700">
                                  <AlertTriangle size={10} /> Below-cost advisory
                                </div>
                              )}
                            </td>
                            <td className="px-3 py-3 font-mono text-slate-600">
                              {p.schedulerMaxJobs} jobs / min {p.schedulerMinIntervalMin}m
                            </td>
                            <td className="px-3 py-3">
                              <input
                                type="number"
                                min={0}
                                value={simCounts[p.id] ?? 0}
                                onChange={(e) =>
                                  setSimCounts((s) => ({ ...s, [p.id]: Math.max(0, Number(e.target.value) || 0) }))
                                }
                                className="w-20 rounded-lg border border-slate-300 bg-white px-2 py-1 font-mono text-xs text-slate-900 outline-none focus:border-indigo-500"
                              />
                            </td>
                            <td className="px-3 py-3 text-right">
                              <button
                                onClick={() => setEditingPlan({ ...p })}
                                className="rounded-lg bg-slate-900 px-3 py-1.5 text-[11px] font-semibold text-white hover:bg-slate-700"
                              >
                                Edit Plan
                              </button>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </div>
          )}

          {/* 3 PAYMENT QRS MANAGER */}
          {section === 'qrs' && (
            <div className="space-y-4">
              <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
                <h1 className="text-xl font-bold text-slate-900">Nepal Payment QRs (3 Methods)</h1>
                <p className="text-xs text-slate-500">
                  Configure Fonepay/Bank QR, eSewa QR, and Khalti QR. Active methods appear immediately inside customer Checkout.
                </p>
              </div>
              <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
                {qrs.map((qr) => (
                  <div key={qr.id} className="flex flex-col gap-3 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
                    <div className="flex items-center justify-between">
                      <span className="font-bold text-slate-900">{qr.label}</span>
                      <label className="inline-flex cursor-pointer items-center gap-1.5 text-xs">
                        <input
                          type="checkbox"
                          checked={qr.active}
                          onChange={(e) =>
                            setQrs((prev) => prev.map((x) => (x.id === qr.id ? { ...x, active: e.target.checked } : x)))
                          }
                          className="accent-emerald-600"
                        />
                        <span className={qr.active ? 'font-semibold text-emerald-700' : 'text-slate-400'}>
                          {qr.active ? 'Active' : 'Hidden'}
                        </span>
                      </label>
                    </div>
                    <div className="flex h-48 items-center justify-center rounded-xl border border-dashed border-slate-300 bg-slate-50 p-2">
                      {qr.qrImageUrl ? (
                        <img
                          src={qrResolvedUrl(qr.qrImageUrl)}
                          alt={qr.label}
                          className="max-h-full max-w-full rounded-lg bg-white object-contain p-1 shadow-sm"
                        />
                      ) : (
                        <div className="text-center text-xs text-slate-400">
                          <QrCode size={36} className="mx-auto mb-1 opacity-50" /> No QR uploaded yet
                        </div>
                      )}
                    </div>
                    <label className="inline-flex cursor-pointer items-center justify-center gap-1.5 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-100">
                      <Upload size={13} /> Upload QR Image (PNG/JPG/WebP)
                      <input
                        type="file"
                        accept="image/png,image/jpeg,image/webp"
                        className="hidden"
                        onChange={(e) => {
                          const f = e.target.files?.[0];
                          if (f) void uploadQrFile(qr.id, f);
                        }}
                      />
                    </label>
                    <input
                      value={qr.payeeName}
                      onChange={(e) =>
                        setQrs((prev) => prev.map((x) => (x.id === qr.id ? { ...x, payeeName: e.target.value } : x)))
                      }
                      placeholder="Payee Name"
                      className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900 placeholder:text-slate-400 outline-none focus:border-indigo-500"
                    />
                    <input
                      value={qr.accountNumber}
                      onChange={(e) =>
                        setQrs((prev) => prev.map((x) => (x.id === qr.id ? { ...x, accountNumber: e.target.value } : x)))
                      }
                      placeholder="Phone / Account Number"
                      className="rounded-lg border border-slate-300 bg-white px-3 py-2 font-mono text-xs text-slate-900 placeholder:text-slate-400 outline-none focus:border-indigo-500"
                    />
                    <textarea
                      rows={2}
                      value={qr.instructions}
                      onChange={(e) =>
                        setQrs((prev) => prev.map((x) => (x.id === qr.id ? { ...x, instructions: e.target.value } : x)))
                      }
                      placeholder="Payment instructions"
                      className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs text-slate-900 placeholder:text-slate-400 outline-none focus:border-indigo-500"
                    />
                    <button
                      onClick={() => void saveQrConfig(qr)}
                      className="rounded-xl bg-slate-900 px-3 py-2 text-xs font-semibold text-white hover:bg-slate-800"
                    >
                      Save {qr.label}
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* AI AGENT SCHEDULER */}
          {section === 'scheduler' && (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
                <div>
                  <h1 className="text-xl font-bold text-slate-900">AI Agent Scheduler Control Center</h1>
                  <p className="text-xs text-slate-500">
                    All run times displayed in <strong className="font-mono">Asia/Kathmandu (NPT)</strong>. Live entitlement &amp; kill-switch enforced on every tick.
                  </p>
                </div>
                <div className="flex flex-wrap gap-2">
                  <button
                    onClick={() => {
                      setNewJobUser(customers[0]?.id || '');
                      setNewJobOpen(true);
                    }}
                    className="inline-flex items-center gap-1.5 rounded-xl bg-slate-900 px-3.5 py-2 text-xs font-semibold text-white hover:bg-slate-700"
                  >
                    <Plus size={14} /> New Job
                  </button>
                  <button
                    onClick={() => void toggleKillSwitch()}
                    className={`inline-flex items-center gap-1.5 rounded-xl px-3.5 py-2 text-xs font-bold shadow ${
                      killSwitch ? 'bg-emerald-600 text-white hover:bg-emerald-500' : 'bg-rose-600 text-white hover:bg-rose-500'
                    }`}
                  >
                    <ShieldAlert size={14} /> {killSwitch ? 'Resume Scheduler (Kill Switch OFF)' : 'Emergency Kill Switch'}
                  </button>
                </div>
              </div>

              <div className="overflow-x-auto rounded-2xl border border-slate-200 bg-white shadow-sm">
                <table className="w-full min-w-[740px] text-left text-xs">
                  <thead className="border-b border-slate-200 bg-slate-50 text-[10px] font-semibold uppercase text-slate-500">
                    <tr>
                      <th className="px-3 py-2.5">Job</th>
                      <th className="px-3 py-2.5">User / Plan</th>
                      <th className="px-3 py-2.5">Schedule</th>
                      <th className="px-3 py-2.5">Next Run (NPT)</th>
                      <th className="px-3 py-2.5">Status</th>
                      <th className="px-3 py-2.5 text-right">Controls</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {jobs.length === 0 ? (
                      <tr>
                        <td colSpan={6} className="px-4 py-8 text-center text-slate-400">
                          No scheduled jobs created yet.
                        </td>
                      </tr>
                    ) : (
                      jobs.map((j) => (
                        <tr key={j.id} className="hover:bg-slate-50">
                          <td className="px-3 py-2.5">
                            <div className="font-semibold text-slate-900">{j.name}</div>
                            <div className="font-mono text-[10px] text-slate-400">{j.id}</div>
                          </td>
                          <td className="px-3 py-2.5">
                            <div>{j.userName}</div>
                            <span className="font-mono text-[10px] uppercase text-indigo-600">{j.userPlan}</span>
                          </td>
                          <td className="px-3 py-2.5 font-mono">{j.cronExpression}</td>
                          <td className="px-3 py-2.5 font-mono text-slate-600">{fmtNpt(j.nextRunAt)}</td>
                          <td className="px-3 py-2.5">
                            <span
                              className={`rounded-full px-2 py-0.5 font-mono text-[10px] font-semibold ${
                                j.status === 'ACTIVE'
                                  ? 'bg-emerald-50 text-emerald-700'
                                  : j.status === 'PAUSED'
                                    ? 'bg-amber-50 text-amber-700'
                                    : 'bg-rose-50 text-rose-700'
                              }`}
                            >
                              {j.status}
                            </span>
                          </td>
                          <td className="px-3 py-2.5 text-right">
                            <div className="inline-flex gap-1">
                              <button onClick={() => void runJobNow(j.id)} className="rounded bg-indigo-50 px-2 py-1 text-[10.5px] font-semibold text-indigo-700 hover:bg-indigo-100">
                                <Play size={10} className="mr-0.5 inline" /> Run
                              </button>
                              {j.status === 'ACTIVE' ? (
                                <button onClick={() => void setJobStatus(j.id, 'PAUSED')} className="rounded bg-amber-50 px-2 py-1 text-[10.5px] font-semibold text-amber-700 hover:bg-amber-100">
                                  <Pause size={10} className="mr-0.5 inline" /> Pause
                                </button>
                              ) : (
                                <button onClick={() => void setJobStatus(j.id, 'ACTIVE')} className="rounded bg-emerald-50 px-2 py-1 text-[10.5px] font-semibold text-emerald-700 hover:bg-emerald-100">
                                  Resume
                                </button>
                              )}
                              <button onClick={() => void setJobStatus(j.id, 'DISABLED_BY_ADMIN')} className="rounded bg-rose-50 px-2 py-1 text-[10.5px] font-semibold text-rose-700 hover:bg-rose-100">
                                <Ban size={10} />
                              </button>
                            </div>
                          </td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>

              <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
                <h2 className="mb-2 text-sm font-bold text-slate-900">Recent Execution History</h2>
                <div className="space-y-1.5 text-xs">
                  {runs.length === 0 ? (
                    <div className="text-slate-400">No job runs recorded yet.</div>
                  ) : (
                    runs.slice(0, 20).map((r) => (
                      <div key={r.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg bg-slate-50 px-3 py-2">
                        <div>
                          <strong className="text-slate-900">{r.jobName}</strong>{' '}
                          <span className="font-mono text-[10px] text-slate-500">({r.triggerSource})</span>
                          <div className="text-[11px] text-slate-500">{r.outputSummary || r.errorMessage}</div>
                        </div>
                        <div className="text-right font-mono text-[10.5px]">
                          <span className={r.status === 'SUCCEEDED' ? 'font-bold text-emerald-600' : 'font-bold text-rose-600'}>{r.status}</span>
                          <div className="text-slate-400">{fmtNpt(r.startedAt)}</div>
                        </div>
                      </div>
                    ))
                  )}
                </div>
              </div>
            </div>
          )}

          {/* AUDIT LOG */}
          {section === 'audit' && (
            <div className="overflow-x-auto rounded-2xl border border-slate-200 bg-white shadow-sm">
              <div className="border-b border-slate-100 p-4">
                <h1 className="text-lg font-bold text-slate-900">Immutable Audit Log</h1>
                <p className="text-xs text-slate-500">Append-only trail of admin logins, order approvals, key grants/revokes, plan edits, and QR updates.</p>
              </div>
              <table className="w-full min-w-[700px] text-left text-xs">
                <thead className="bg-slate-50 text-[10px] font-semibold uppercase text-slate-500">
                  <tr>
                    <th className="px-3 py-2">Time (NPT)</th>
                    <th className="px-3 py-2">Actor</th>
                    <th className="px-3 py-2">Action</th>
                    <th className="px-3 py-2">Target</th>
                    <th className="px-3 py-2">Detail</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {audit.map((a) => (
                    <tr key={a.id} className="hover:bg-slate-50">
                      <td className="px-3 py-2 font-mono text-[11px] text-slate-500">{fmtNpt(a.createdAt)}</td>
                      <td className="px-3 py-2 font-medium text-slate-800">{a.actor}</td>
                      <td className="px-3 py-2 font-mono text-[11px] text-indigo-700">{a.action}</td>
                      <td className="px-3 py-2 font-mono text-[11px] text-slate-500">{a.targetType}:{a.targetId}</td>
                      <td className="px-3 py-2 text-slate-600">{a.detail}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </main>
      </div>

      {/* VIP MODIFY & ACTIVATE MODAL */}
      {grantOrder && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-3 backdrop-blur-sm">
          <div className="max-h-[92vh] w-full max-w-lg overflow-y-auto rounded-2xl border border-amber-500/40 bg-[#0f1629] p-5 text-slate-100 shadow-2xl">
            <div className="flex items-start justify-between">
              <div className="flex items-center gap-2.5">
                <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-amber-500 text-slate-950">
                  <Crown size={18} />
                </div>
                <div>
                  <h2 className="text-sm font-bold text-white">Approve &amp; Activate Subscription</h2>
                  <p className="font-mono text-[11px] text-slate-400">
                    {grantOrder.orderCode} · {grantOrder.customerName}
                  </p>
                </div>
              </div>
              <button onClick={() => setGrantOrder(null)} className="text-slate-400 hover:text-white"><X size={16} /></button>
            </div>

            <div className="mt-4 space-y-4 text-xs">
              <div className="grid grid-cols-2 gap-2 rounded-xl bg-slate-900/80 p-3">
                <div>
                  <div className="text-[10px] uppercase text-slate-400">Google Account &amp; User ID</div>
                  <div className="truncate font-mono text-cyan-300">{grantOrder.customerEmail || '—'}</div>
                  {grantOrder.customerUserCode && (
                    <div className="font-mono text-[10.5px] font-semibold text-amber-300">{grantOrder.customerUserCode}</div>
                  )}
                </div>
                <div className="text-right">
                  <div className="text-[10px] uppercase text-slate-400">Recorded Amount</div>
                  <div className="font-mono font-bold text-amber-300">{fmtNpr(grantOrder.amountNpr)}</div>
                </div>
              </div>

              <div>
                <div className="mb-1.5 text-[10.5px] font-semibold uppercase tracking-wider text-amber-400">Choose Approved Plan</div>
                <div className="grid grid-cols-3 gap-2">
                  {(['pro', 'max', 'ultra'] as const).map((pid) => (
                    <button
                      key={pid}
                      onClick={() => setGrantPlanId(pid)}
                      className={`rounded-xl border px-3 py-2 text-center font-semibold uppercase transition ${
                        grantPlanId === pid ? 'border-amber-400 bg-amber-500 text-slate-950' : 'border-slate-700 bg-slate-900 text-slate-300'
                      }`}
                    >
                      {pid}
                    </button>
                  ))}
                </div>
              </div>

              <div>
                <div className="mb-1.5 text-[10.5px] font-semibold uppercase tracking-wider text-slate-400">Duration</div>
                <div className="flex flex-wrap gap-1.5">
                  {DURATION_OPTIONS.map((d) => (
                    <button
                      key={d.days}
                      onClick={() => setGrantDuration(d.days)}
                      className={`rounded-lg border px-2.5 py-1.5 text-[11px] font-medium ${
                        grantDuration === d.days ? 'border-indigo-400 bg-indigo-500 text-white' : 'border-slate-700 bg-slate-900 text-slate-300'
                      }`}
                    >
                      {d.label}
                    </button>
                  ))}
                </div>
              </div>

              <div>
                <div className="mb-1.5 text-[10.5px] font-semibold uppercase tracking-wider text-slate-400">Bonus Days Extension</div>
                <div className="flex flex-wrap gap-1.5">
                  {BONUS_OPTIONS.map((d) => (
                    <button
                      key={d}
                      onClick={() => setGrantBonusDays(d)}
                      className={`rounded-lg border px-3 py-1 text-[11px] font-semibold ${
                        grantBonusDays === d ? 'border-purple-400 bg-purple-600 text-white' : 'border-slate-700 bg-slate-900 text-slate-300'
                      }`}
                    >
                      {d === 0 ? 'None' : `+${d}d`}
                    </button>
                  ))}
                </div>
              </div>

              <div>
                <div className="mb-1.5 text-[10.5px] font-semibold uppercase tracking-wider text-cyan-400">
                  Assign / Rotate Dedicated API Key (Encrypted at Rest)
                </div>
                <input
                  type="password"
                  value={grantApiKey}
                  onChange={(e) => setGrantApiKey(e.target.value)}
                  placeholder="Optional: paste dedicated API key (sk-...)"
                  className="w-full rounded-xl border border-slate-700 bg-slate-900 px-3 py-2 font-mono text-xs text-white outline-none focus:border-cyan-400"
                />
                <input
                  value={grantBaseUrl}
                  onChange={(e) => setGrantBaseUrl(e.target.value)}
                  placeholder="Optional custom base URL"
                  className="mt-1.5 w-full rounded-xl border border-slate-700 bg-slate-900 px-3 py-2 font-mono text-xs text-white outline-none focus:border-cyan-400"
                />
              </div>

              <div>
                <div className="mb-1.5 text-[10.5px] font-semibold uppercase tracking-wider text-slate-400">Bonus Perk</div>
                <input
                  value={grantPerk}
                  onChange={(e) => setGrantPerk(e.target.value)}
                  placeholder="Optional perk note"
                  className="w-full rounded-xl border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-white"
                />
                <div className="mt-1.5 flex flex-wrap gap-1">
                  {PERK_PRESETS.map((pk) => (
                    <button
                      key={pk}
                      onClick={() => setGrantPerk(pk)}
                      className="rounded-md bg-slate-800 px-2 py-0.5 text-[10px] text-slate-300 hover:bg-slate-700"
                    >
                      + {pk}
                    </button>
                  ))}
                </div>
              </div>

              <div>
                <div className="mb-1 text-[10.5px] font-semibold uppercase tracking-wider text-slate-400">Audit Note / Reason</div>
                <input
                  value={grantNotes}
                  onChange={(e) => setGrantNotes(e.target.value)}
                  className="w-full rounded-xl border border-slate-700 bg-slate-900 px-3 py-2 text-xs text-white"
                />
              </div>
            </div>

            <div className="mt-5 flex flex-wrap items-center justify-between gap-2 border-t border-slate-800 pt-4">
              <button
                onClick={() => {
                  void revokeCustomer(grantOrder.customerId, grantOrder.customerName || 'customer');
                  setGrantOrder(null);
                }}
                className="rounded-xl bg-rose-950/80 px-3 py-2 text-xs font-semibold text-rose-300 hover:bg-rose-900"
              >
                Remove Access
              </button>
              <div className="flex gap-2">
                <button onClick={() => setGrantOrder(null)} className="rounded-xl border border-slate-700 px-3 py-2 text-xs text-slate-300">
                  Cancel
                </button>
                <button
                  onClick={() => void submitGrant()}
                  disabled={grantBusy}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-amber-500 px-4 py-2 text-xs font-bold text-slate-950 hover:bg-amber-400 disabled:opacity-60"
                >
                  {grantBusy ? <Loader2 size={13} className="animate-spin" /> : <Check size={13} />}
                  Activate {grantPlanId.toUpperCase()}
                </button>
              </div>
            </div>
          </div>
        </div>
      )}

      {/* PRIVATE PROOF VIEWER MODAL */}
      {proofViewOrder && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/80 p-4 backdrop-blur-sm" onClick={() => setProofViewOrder(null)}>
          <div className="max-w-xl rounded-2xl border border-slate-700 bg-slate-950 p-4 text-slate-100 shadow-2xl" onClick={(e) => e.stopPropagation()}>
            <div className="mb-3 flex items-center justify-between">
              <div>
                <div className="text-sm font-bold">Private Payment Proof · {proofViewOrder.orderCode}</div>
                <div className="text-[11px] text-slate-400">Admin-gated proxy · Cache-Control: no-store</div>
              </div>
              <button onClick={() => setProofViewOrder(null)}><X size={16} /></button>
            </div>
            {proofErr ? (
              <div className="rounded-lg bg-rose-500/10 p-6 text-center text-xs text-rose-300">{proofErr}</div>
            ) : proofBlobUrl ? (
              <img src={proofBlobUrl} alt="Payment proof screenshot" className="max-h-[70vh] w-full rounded-xl bg-black object-contain" />
            ) : (
              <div className="flex h-48 items-center justify-center"><Loader2 className="animate-spin" /></div>
            )}
          </div>
        </div>
      )}

      {/* PLAN EDITOR MODAL */}
      {editingPlan && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm">
          <div className="w-full max-w-lg rounded-2xl bg-white p-5 shadow-2xl">
            <div className="flex items-center justify-between">
              <h2 className="text-base font-bold text-slate-900">Edit Plan: {editingPlan.name}</h2>
              <button onClick={() => setEditingPlan(null)}><X size={16} /></button>
            </div>
            <p className="mt-0.5 text-[11px] text-slate-500">Unrestricted owner pricing. Below-cost pricing only displays a private advisory badge.</p>
            <div className="mt-4 grid grid-cols-2 gap-3 text-xs">
              <label className="space-y-1">
                <span className="font-medium text-slate-600">Price (NPR)</span>
                <input type="number" value={editingPlan.priceNpr} onChange={(e) => setEditingPlan({ ...editingPlan, priceNpr: Number(e.target.value) || 0 })} className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 font-mono text-slate-900" />
              </label>
              <label className="space-y-1">
                <span className="font-medium text-slate-600">Compare-at Price (NPR)</span>
                <input type="number" value={editingPlan.compareAtNpr} onChange={(e) => setEditingPlan({ ...editingPlan, compareAtNpr: Number(e.target.value) || 0 })} className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 font-mono text-slate-900" />
              </label>
              <label className="space-y-1">
                <span className="font-medium text-amber-700">Private Upstream Cost (NPR)</span>
                <input type="number" value={editingPlan.upstreamBudgetNpr} onChange={(e) => setEditingPlan({ ...editingPlan, upstreamBudgetNpr: Number(e.target.value) || 0 })} className="w-full rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 font-mono text-slate-900" />
              </label>
              <label className="space-y-1">
                <span className="font-medium text-amber-700">Private Infra/Fee (NPR)</span>
                <input type="number" value={editingPlan.gatewayAndInfraNpr} onChange={(e) => setEditingPlan({ ...editingPlan, gatewayAndInfraNpr: Number(e.target.value) || 0 })} className="w-full rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 font-mono text-slate-900" />
              </label>
              <label className="space-y-1">
                <span className="font-medium text-slate-600">Scheduler Max Jobs</span>
                <input type="number" value={editingPlan.schedulerMaxJobs} onChange={(e) => setEditingPlan({ ...editingPlan, schedulerMaxJobs: Number(e.target.value) || 0 })} className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 font-mono text-slate-900" />
              </label>
              <label className="space-y-1">
                <span className="font-medium text-slate-600">Min Interval (minutes)</span>
                <input type="number" value={editingPlan.schedulerMinIntervalMin} onChange={(e) => setEditingPlan({ ...editingPlan, schedulerMinIntervalMin: Number(e.target.value) || 1 })} className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 font-mono text-slate-900" />
              </label>
            </div>
            <label className="mt-3 flex items-center gap-2 text-xs">
              <input type="checkbox" checked={editingPlan.purchasable} onChange={(e) => setEditingPlan({ ...editingPlan, purchasable: e.target.checked })} className="accent-emerald-600" />
              Purchasable on public Plans page
            </label>
            <div className="mt-4 flex justify-end gap-2">
              <button onClick={() => setEditingPlan(null)} className="rounded-lg border border-slate-200 px-3 py-2 text-xs">Cancel</button>
              <button onClick={() => void savePlanEdit()} className="rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white">Save Changes Live</button>
            </div>
          </div>
        </div>
      )}

      {/* NEW SCHEDULED JOB MODAL */}
      {newJobOpen && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm">
          <div className="w-full max-w-md rounded-2xl bg-white p-5 shadow-2xl">
            <h2 className="text-base font-bold text-slate-900">Create Scheduled Agent Job</h2>
            <div className="mt-3 space-y-3 text-xs">
              <label className="block space-y-1">
                <span className="font-medium text-slate-600">Customer</span>
                <select value={newJobUser} onChange={(e) => setNewJobUser(e.target.value)} className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-slate-900">
                  {customers.map((c) => (
                    <option key={c.id} value={c.id}>{c.name} ({c.email}) · {c.planId}</option>
                  ))}
                </select>
              </label>
              <label className="block space-y-1">
                <span className="font-medium text-slate-600">Job Name</span>
                <input value={newJobName} onChange={(e) => setNewJobName(e.target.value)} placeholder="Daily Nepal Market Briefing" className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-slate-900 placeholder:text-slate-400" />
              </label>
              <label className="block space-y-1">
                <span className="font-medium text-slate-600">Interval (minutes)</span>
                <input type="number" min={1} value={newJobInterval} onChange={(e) => setNewJobInterval(Number(e.target.value) || 60)} className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 font-mono text-slate-900" />
              </label>
            </div>
            <div className="mt-4 flex justify-end gap-2">
              <button onClick={() => setNewJobOpen(false)} className="rounded-lg border border-slate-200 px-3 py-2 text-xs">Cancel</button>
              <button onClick={() => void createJob()} className="rounded-lg bg-slate-900 px-4 py-2 text-xs font-semibold text-white">Create Job</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
