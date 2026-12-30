import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Check,
  Copy,
  CreditCard,
  Download,
  ExternalLink,
  ImagePlus,
  Loader2,
  Lock,
  LogOut,
  MessageCircle,
  QrCode,
  Search,
  ShieldCheck,
  Sparkles,
  Upload,
  UserCheck,
  X,
} from 'lucide-react';
import { getBackendUrl } from '@/lib/backend';

declare global {
  interface Window {
    google?: {
      accounts?: {
        id?: {
          initialize: (opts: { client_id: string; callback: (r: { credential: string }) => void }) => void;
          renderButton: (el: HTMLElement, opts: Record<string, unknown>) => void;
        };
      };
    };
  }
}

interface PublicPlan {
  id: string;
  name: string;
  badge: string;
  priceNpr: number;
  compareAtNpr?: number;
  monthlyCredits: number;
  dailyRefillCredits: number;
  maxDepth: string;
  bestOfN: number;
  mp4ExportsPerMonth: number;
  webBuildsPerMonth: number;
  schedulerMaxJobs?: number;
  purchasable?: boolean;
  modelTier: string;
  allowanceHeadline?: string;
  features: string[];
  limitsNote: string;
}

interface PaymentMethod {
  id: string;
  label: string;
  providerType: string;
  payeeName: string;
  accountNumber: string;
  instructions: string;
  qrImageUrl: string;
  active: boolean;
}

export interface SignedInCustomer {
  id: string;
  userCode: string;
  name: string;
  email: string;
  phone?: string;
  avatarUrl?: string;
  planId: string;
  status: string;
  hasDedicatedKey?: boolean;
  expiresAt?: string | null;
}

interface CustomerOrder {
  id?: string;
  orderCode: string;
  userCode?: string;
  planId: string;
  durationDays: number;
  amountNpr: number;
  paymentMethod: string;
  paymentRef: string;
  status: string;
  accessStatus?: string;
  expiresAt?: string | null;
  createdAt: string;
  verifiedAt?: string | null;
}

interface AuthConfig {
  googleClientId: string;
  googleEnabled: boolean;
  localDevFallback: boolean;
}

const FALLBACK_PLANS: PublicPlan[] = [
  {
    id: 'free',
    name: 'Free',
    badge: 'Always free',
    priceNpr: 0,
    compareAtNpr: 0,
    monthlyCredits: 150_000,
    dailyRefillCredits: 10_000,
    maxDepth: 'balanced',
    bestOfN: 1,
    mp4ExportsPerMonth: 3,
    webBuildsPerMonth: 5,
    schedulerMaxJobs: 1,
    purchasable: false,
    modelTier: 'HINA Core Pool (42 fast models + daily refill)',
    allowanceHeadline: 'Daily refill · never hard-locked',
    features: [
      'Daily credit refill so chat never feels stuck',
      '42 fast core models for chat & learning',
      '3 MP4 previews & 5 live web builds / month',
      '1 daily scheduled agent job',
    ],
    limitsNote: 'Shared pool. Dedicated frontier keys start on Pro.',
  },
  {
    id: 'pro',
    name: 'Pro',
    badge: 'Starter',
    priceNpr: 999,
    compareAtNpr: 1_499,
    monthlyCredits: 50_000_000,
    dailyRefillCredits: 0,
    maxDepth: 'deep',
    bestOfN: 1,
    mp4ExportsPerMonth: 30,
    webBuildsPerMonth: 60,
    schedulerMaxJobs: 10,
    purchasable: true,
    modelTier: 'Dedicated Key · Opus 5, GPT-6.2 Sol, DeepSeek V4.1',
    allowanceHeadline: 'Up to $75 Claude/GPT value · 50M free tokens/mo',
    features: [
      'Dedicated API key linked to your Google account',
      'Up to $75 shared Claude/GPT allowance + 50M free tokens/mo',
      '25 images/day · 100 web searches/day · 10 scheduled jobs',
      '30 beat-synced MP4 exports with real song muxing',
    ],
    limitsNote: 'Activated on your registered Google account after QR verification.',
  },
  {
    id: 'max',
    name: 'Max',
    badge: 'Recommended',
    priceNpr: 3_499,
    compareAtNpr: 4_999,
    monthlyCredits: 200_000_000,
    dailyRefillCredits: 0,
    maxDepth: 'ultra',
    bestOfN: 3,
    mp4ExportsPerMonth: 120,
    webBuildsPerMonth: 250,
    schedulerMaxJobs: 50,
    purchasable: true,
    modelTier: 'Dedicated Key · Unlocks Opus 5.5 + 5 more',
    allowanceHeadline: 'Up to $300 Claude/GPT value · 200M free tokens/mo',
    features: [
      'Everything in Pro + unlocks Opus 5.5 & 5 extra frontier models',
      'Up to $300 shared Claude/GPT allowance + 200M free tokens/mo',
      'Ultra mode (48 steps · best-of-3 QA selection · target 9/10)',
      '100 images/day · 300 searches/day · 50 scheduled jobs',
    ],
    limitsNote: 'Activated on your registered Google account after QR verification.',
  },
  {
    id: 'ultra',
    name: 'Ultra',
    badge: 'All-day agents',
    priceNpr: 15_999,
    compareAtNpr: 19_999,
    monthlyCredits: 1_000_000_000,
    dailyRefillCredits: 0,
    maxDepth: 'persistent',
    bestOfN: 5,
    mp4ExportsPerMonth: 500,
    webBuildsPerMonth: 1000,
    schedulerMaxJobs: 250,
    purchasable: true,
    modelTier: 'Dedicated Priority Key · GPT-6.3 Astra + 11 more',
    allowanceHeadline: 'Up to $1,500 Claude/GPT value · 1B free tokens/mo',
    features: [
      'Everything in Max + unlocks GPT-6.3 Astra & 11 extra models',
      'Up to $1,500 shared Claude/GPT allowance + 1B free tokens/mo',
      'Max (96 steps · Bo5) & Persistent (240 steps) autonomous agents',
      '300 images/day · 1,500 searches/day · 250 scheduled jobs',
    ],
    limitsNote: 'Activated on your registered Google account after QR verification.',
  },
];

const FALLBACK_METHODS: PaymentMethod[] = [
  {
    id: 'fonepay_bank',
    label: 'Fonepay / Bank QR',
    providerType: 'fonepay',
    payeeName: 'HINA AI Nepal',
    accountNumber: '9702910130',
    instructions: 'Scan with any Nepali mobile banking app, pay exact NPR amount, and attach payment screenshot.',
    qrImageUrl: '/bank-qr.png',
    active: true,
  },
];

const fmtNpr = (n: number) => `NPR ${n.toLocaleString('en-NP')}`;
const LOCAL_PHONE = '9702910130';
const DEFAULT_WA = String(import.meta.env.VITE_ADMIN_WHATSAPP ?? '9779702910130').replace(/\D/g, '') || '9779702910130';

export default function PricingModal({
  onClose,
  initialTab = 'plans',
  onUserChange,
}: {
  onClose: () => void;
  initialTab?: 'plans' | 'orders';
  onUserChange?: (u: SignedInCustomer | null) => void;
}) {
  const [plans, setPlans] = useState<PublicPlan[]>(FALLBACK_PLANS);
  const [methods, setMethods] = useState<PaymentMethod[]>(FALLBACK_METHODS);
  const [waNumber, setWaNumber] = useState(DEFAULT_WA);
  const [tab, setTab] = useState<'plans' | 'orders'>(initialTab);
  const [checkoutPlan, setCheckoutPlan] = useState<PublicPlan | null>(null);
  const [selectedQrId, setSelectedQrId] = useState<string>('fonepay_bank');
  const [qrImgFailed, setQrImgFailed] = useState<Record<string, boolean>>({});

  // Mandatory Google Auth state
  const [authCfg, setAuthCfg] = useState<AuthConfig>({ googleClientId: '', googleEnabled: false, localDevFallback: false });
  const [user, setUser] = useState<SignedInCustomer | null>(null);
  const [myOrders, setMyOrders] = useState<CustomerOrder[]>([]);
  const [authLoading, setAuthLoading] = useState(true);
  const [authErr, setAuthErr] = useState('');
  const [devEmail, setDevEmail] = useState('');
  const [devName, setDevName] = useState('');
  const [devBusy, setDevBusy] = useState(false);
  const gsiRef = useRef<HTMLDivElement>(null);
  const userTokRef = useRef<string>('');

  const [phone, setPhone] = useState('');
  const [txnRef, setTxnRef] = useState('');
  const [proofFile, setProofFile] = useState<File | null>(null);
  const [proofPreview, setProofPreview] = useState<string>('');
  const proofInputRef = useRef<HTMLInputElement>(null);
  const [copiedPhone, setCopiedPhone] = useState(false);
  const [copiedUid, setCopiedUid] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [submitErr, setSubmitErr] = useState('');
  const [createdOrder, setCreatedOrder] = useState<{
    orderId: string;
    orderCode: string;
    userCode: string;
    planName: string;
    amountNpr: number;
    proofUploaded: boolean;
  } | null>(null);

  const [trackCode, setTrackCode] = useState('');
  const [trackContact, setTrackContact] = useState('');
  const [trackBusy, setTrackBusy] = useState(false);
  const [trackErr, setTrackErr] = useState('');
  const [tracked, setTracked] = useState<CustomerOrder | null>(null);

  const authFetch = useCallback((path: string, init: RequestInit = {}) => {
    const base = getBackendUrl();
    const headers = new Headers(init.headers);
    if (userTokRef.current && !headers.has('Authorization')) {
      headers.set('Authorization', `Bearer ${userTokRef.current}`);
    }
    return fetch(`${base}${path}`, { ...init, headers, credentials: 'include' });
  }, []);

  const refreshMe = useCallback(async () => {
    try {
      const r = await authFetch('/api/v1/auth/me');
      if (r.ok) {
        const d = (await r.json()) as { user: SignedInCustomer; orders: CustomerOrder[] };
        setUser(d.user);
        setMyOrders(d.orders || []);
        setPhone((p) => p || d.user.phone || '');
        onUserChange?.(d.user);
      } else {
        setUser(null);
        setMyOrders([]);
        onUserChange?.(null);
      }
    } catch {
      /* ignore */
    } finally {
      setAuthLoading(false);
    }
  }, [authFetch, onUserChange]);

  useEffect(() => {
    const base = getBackendUrl();
    fetch(`${base}/api/v1/billing/plans`)
      .then((r) => (r.ok ? r.json() : null))
      .then((data: { plans?: PublicPlan[] } | null) => {
        if (data?.plans?.length) setPlans(data.plans);
      })
      .catch(() => undefined);

    fetch(`${base}/api/v1/payment-methods`)
      .then((r) => (r.ok ? r.json() : null))
      .then((data: { whatsappNumber?: string; methods?: PaymentMethod[] } | null) => {
        if (data?.whatsappNumber) setWaNumber(data.whatsappNumber.replace(/\D/g, '') || DEFAULT_WA);
        if (data?.methods?.length) {
          setMethods(data.methods);
          setSelectedQrId(data.methods[0].id);
        }
      })
      .catch(() => undefined);

    fetch(`${base}/api/v1/auth/config`, { credentials: 'include' })
      .then((r) => (r.ok ? r.json() : null))
      .then((data: AuthConfig | null) => {
        if (data) setAuthCfg(data);
      })
      .catch(() => undefined);

    void refreshMe();
  }, [refreshMe]);

  const handleGoogleCredential = useCallback(
    async (credential: string) => {
      setAuthErr('');
      try {
        const r = await authFetch('/api/v1/auth/google', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ credential }),
        });
        if (!r.ok) {
          const d = (await r.json().catch(() => ({}))) as { detail?: string };
          setAuthErr(d.detail || 'Google sign-in failed.');
          return;
        }
        const d = (await r.json()) as { user: SignedInCustomer; userSessionToken?: string };
        if (d.userSessionToken) userTokRef.current = d.userSessionToken;
        setUser(d.user);
        onUserChange?.(d.user);
        await refreshMe();
      } catch {
        setAuthErr('Network error verifying Google sign-in.');
      }
    },
    [authFetch, onUserChange, refreshMe],
  );

  // Load real Google Identity Services button whenever unauthenticated & GOOGLE_CLIENT_ID is configured
  useEffect(() => {
    if (user || !authCfg.googleEnabled || !authCfg.googleClientId || !gsiRef.current) return;
    const renderBtn = () => {
      if (!gsiRef.current || !window.google?.accounts?.id) return;
      gsiRef.current.innerHTML = '';
      window.google.accounts.id.initialize({
        client_id: authCfg.googleClientId,
        callback: (res) => {
          if (res?.credential) void handleGoogleCredential(res.credential);
        },
      });
      window.google.accounts.id.renderButton(gsiRef.current, {
        theme: 'filled_blue',
        size: 'large',
        shape: 'pill',
        text: 'continue_with',
        width: 280,
      });
    };
    if (window.google?.accounts?.id) {
      renderBtn();
      return;
    }
    const s = document.createElement('script');
    s.src = 'https://accounts.google.com/gsi/client';
    s.async = true;
    s.defer = true;
    s.onload = renderBtn;
    document.head.appendChild(s);
  }, [user, authCfg.googleEnabled, authCfg.googleClientId, checkoutPlan, tab, handleGoogleCredential]);

  const handleDevLogin = async (e: React.FormEvent) => {
    e.preventDefault();
    setAuthErr('');
    if (!devEmail.trim().includes('@')) {
      setAuthErr('Enter a valid email address for local testing.');
      return;
    }
    setDevBusy(true);
    try {
      const r = await authFetch('/api/v1/auth/dev-login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ email: devEmail.trim(), name: devName.trim() }),
      });
      if (!r.ok) {
        const d = (await r.json().catch(() => ({}))) as { detail?: string };
        setAuthErr(d.detail || 'Dev sign-in failed.');
        return;
      }
      const d = (await r.json()) as { user: SignedInCustomer; userSessionToken?: string };
      if (d.userSessionToken) userTokRef.current = d.userSessionToken;
      setUser(d.user);
      onUserChange?.(d.user);
      await refreshMe();
    } finally {
      setDevBusy(false);
    }
  };

  const handleSignOut = async () => {
    await authFetch('/api/v1/auth/logout', { method: 'POST' }).catch(() => undefined);
    userTokRef.current = '';
    setUser(null);
    setMyOrders([]);
    onUserChange?.(null);
  };

  useEffect(() => {
    if (!proofFile) {
      setProofPreview('');
      return;
    }
    const url = URL.createObjectURL(proofFile);
    setProofPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [proofFile]);

  const activeQr = useMemo(
    () => methods.find((m) => m.id === selectedQrId) ?? methods[0] ?? FALLBACK_METHODS[0],
    [methods, selectedQrId],
  );
  const qrSrc = useMemo(() => {
    const raw = activeQr?.qrImageUrl || '/bank-qr.png';
    return raw.startsWith('/api/') ? `${getBackendUrl()}${raw}` : raw;
  }, [activeQr]);

  const buildWaHref = (orderCode?: string) => {
    const planLabel = checkoutPlan?.name ?? '';
    const amount = checkoutPlan ? fmtNpr(checkoutPlan.priceNpr) : '';
    const msg = [
      `Hi HINA Support! I paid ${amount} for the *${planLabel}* plan via ${activeQr.label}.`,
      orderCode ? `Order Code: ${orderCode}` : '',
      user ? `Personal User ID: ${user.userCode}` : '',
      user ? `Google Account: ${user.email}` : '',
      phone ? `Phone: ${phone}` : '',
      `Txn / Ref ID: ${txnRef || '(screenshot attached)'}`,
      'Please verify payment and activate this plan on my registered Google account.',
    ]
      .filter(Boolean)
      .join('\n');
    return `https://wa.me/${waNumber}?text=${encodeURIComponent(msg)}`;
  };

  const handleCheckoutSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!checkoutPlan || !user) return;
    setSubmitErr('');
    setSubmitting(true);
    try {
      const res = await authFetch('/api/v1/orders/submit', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          planId: checkoutPlan.id,
          durationDays: 30,
          phone: phone.trim(),
          paymentRef: txnRef.trim(),
          paymentMethod: activeQr.id,
        }),
      });
      if (!res.ok) {
        const err = (await res.json().catch(() => ({}))) as { detail?: string };
        setSubmitErr(err.detail || 'Could not place order. Please sign in and retry.');
        return;
      }
      const data = (await res.json()) as {
        orderId: string;
        orderCode: string;
        userCode: string;
        planName: string;
        amountNpr: number;
      };
      let proofUploaded = false;
      if (proofFile) {
        const fd = new FormData();
        fd.append('orderCode', data.orderCode);
        fd.append('paymentRef', txnRef.trim());
        fd.append('file', proofFile);
        const up = await authFetch('/api/v1/orders/proof', { method: 'POST', body: fd });
        if (up.ok) proofUploaded = true;
      }
      setCreatedOrder({ ...data, proofUploaded });
      setProofFile(null);
      await refreshMe();
    } catch {
      setSubmitErr('Network error — please try again.');
    } finally {
      setSubmitting(false);
    }
  };

  const handleTrackSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setTrackErr('');
    setTracked(null);
    if (!trackCode.trim() || !trackContact.trim()) {
      setTrackErr('Enter your Order Code and Google email or phone number.');
      return;
    }
    setTrackBusy(true);
    try {
      const base = getBackendUrl();
      const res = await fetch(
        `${base}/api/v1/orders/track?orderCode=${encodeURIComponent(trackCode.trim())}&contact=${encodeURIComponent(trackContact.trim())}`,
      );
      if (!res.ok) {
        const err = (await res.json().catch(() => ({}))) as { detail?: string };
        setTrackErr(err.detail || 'No matching order found.');
        return;
      }
      const data = (await res.json()) as { order: CustomerOrder };
      setTracked(data.order);
    } catch {
      setTrackErr('Unable to reach server right now.');
    } finally {
      setTrackBusy(false);
    }
  };

  const statusStyle = (st: string) => {
    const s = st.toUpperCase();
    if (s === 'FULFILLED' || s === 'VERIFIED' || s === 'ACTIVE') return 'bg-ok/15 text-ok border-ok/30';
    if (s === 'CANCELLED' || s === 'REJECTED' || s === 'REVOKED') return 'bg-err/15 text-err border-err/30';
    return 'bg-warn/15 text-warn border-warn/30';
  };

  const renderGoogleSignInBox = (reason: string) => (
    <div className="flex flex-col items-center gap-3 rounded-2xl border border-accent/35 bg-surface/90 p-5 text-center">
      <div className="flex h-11 w-11 items-center justify-center rounded-full bg-accent/15 text-accent">
        <Lock size={20} />
      </div>
      <div>
        <h3 className="font-display text-sm font-semibold text-ink">Sign in with Google to continue</h3>
        <p className="mt-1 max-w-md text-xs text-dim">{reason}</p>
      </div>
      {authCfg.googleEnabled ? (
        <div ref={gsiRef} className="min-h-[44px]" />
      ) : authCfg.localDevFallback ? (
        <form onSubmit={(e) => void handleDevLogin(e)} className="w-full max-w-sm space-y-2 rounded-xl border border-warn/30 bg-warn/[0.06] p-3 text-left">
          <div className="text-[10.5px] font-medium text-warn">
            Local Dev Mode: `GOOGLE_CLIENT_ID` not set yet. Sign in below to test permanent User ID &amp; order binding (disabled in production):
          </div>
          <input
            required
            type="email"
            value={devEmail}
            onChange={(e) => setDevEmail(e.target.value)}
            placeholder="your-google@gmail.com"
            className="w-full rounded-lg border border-line/15 bg-bg px-3 py-2 text-xs text-ink outline-none focus:border-accent"
          />
          <input
            value={devName}
            onChange={(e) => setDevName(e.target.value)}
            placeholder="Full Name (optional)"
            className="w-full rounded-lg border border-line/15 bg-bg px-3 py-2 text-xs text-ink outline-none focus:border-accent"
          />
          <button
            type="submit"
            disabled={devBusy}
            className="flex w-full items-center justify-center gap-1.5 rounded-lg bg-accent px-3 py-2 text-xs font-semibold text-white hover:opacity-90 disabled:opacity-60"
          >
            {devBusy ? <Loader2 size={13} className="animate-spin" /> : <UserCheck size={13} />}
            Create / Sign In Test Account
          </button>
        </form>
      ) : (
        <div className="max-w-md rounded-xl border border-warn/30 bg-warn/10 px-3 py-2 text-[11.5px] text-warn">
          Google Sign-In is awaiting `GOOGLE_CLIENT_ID` configuration on the server.
        </div>
      )}
      {authErr && <p className="text-xs text-err">{authErr}</p>}
    </div>
  );

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-2 backdrop-blur-sm sm:p-4"
      role="dialog"
      aria-modal="true"
      aria-label="HINA Plans and Checkout"
    >
      <div className="hairline flex max-h-[94vh] w-full max-w-5xl flex-col overflow-hidden rounded-2xl border bg-bg shadow-2xl">
        <div className="flex flex-wrap items-center gap-3 border-b border-line/10 px-4 py-3 sm:px-6">
          <div className="flex items-center gap-2">
            <Sparkles size={16} className="text-accent" />
            <h2 className="font-display text-base font-medium text-ink sm:text-lg">
              HINA Plans · QR Checkout &amp; Activation
            </h2>
          </div>
          <div className="ml-auto flex items-center gap-1 rounded-lg bg-line/[0.06] p-0.5 text-xs">
            <button
              onClick={() => setTab('plans')}
              className={`rounded-md px-2.5 py-1 font-medium transition-colors ${tab === 'plans' ? 'bg-surface text-ink shadow-sm' : 'text-faint hover:text-ink'}`}
            >
              <CreditCard size={12} className="mr-1 inline" /> Plans
            </button>
            <button
              onClick={() => setTab('orders')}
              className={`rounded-md px-2.5 py-1 font-medium transition-colors ${tab === 'orders' ? 'bg-surface text-ink shadow-sm' : 'text-faint hover:text-ink'}`}
            >
              <UserCheck size={12} className="mr-1 inline" /> My Orders{myOrders.length ? ` (${myOrders.length})` : ''}
            </button>
          </div>
          <button onClick={onClose} className="btn-ghost !p-1.5" aria-label="Close pricing">
            <X size={16} />
          </button>
        </div>

        {/* Account identity strip */}
        {user && (
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line/10 bg-surface/60 px-4 py-2 text-xs sm:px-6">
            <div className="flex flex-wrap items-center gap-2">
              <span className="inline-flex h-6 w-6 items-center justify-center rounded-full bg-accent/20 text-[11px] font-bold text-accent">
                {(user.name || user.email || 'U').charAt(0).toUpperCase()}
              </span>
              <span className="font-medium text-ink">{user.name}</span>
              <span className="font-mono text-[11px] text-dim">{user.email}</span>
              <button
                type="button"
                onClick={() => {
                  void navigator.clipboard?.writeText(user.userCode);
                  setCopiedUid(true);
                  window.setTimeout(() => setCopiedUid(false), 1800);
                }}
                className="inline-flex items-center gap-1 rounded-md border border-accent/40 bg-accent/10 px-2 py-0.5 font-mono text-[10.5px] font-semibold text-accent hover:bg-accent/20"
                title="Your permanent personal User ID"
              >
                ID: {user.userCode} <Copy size={10} /> {copiedUid ? 'Copied' : ''}
              </button>
              <span className="rounded bg-ok/15 px-1.5 py-0.5 font-mono text-[10px] font-semibold uppercase text-ok">
                {user.planId}
              </span>
            </div>
            <button onClick={() => void handleSignOut()} className="inline-flex items-center gap-1 text-[11px] text-faint hover:text-ink">
              <LogOut size={12} /> Sign out
            </button>
          </div>
        )}

        <div className="scroll-thin flex-1 overflow-y-auto p-4 sm:p-6">
          {tab === 'plans' ? (
            <>
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 lg:grid-cols-4">
                {plans.map((pl) => {
                  const highlight = pl.id === 'max';
                  const starter = pl.id === 'pro';
                  const canBuy = pl.priceNpr > 0 && pl.purchasable !== false;
                  return (
                    <div
                      key={pl.id}
                      className={`hairline flex flex-col rounded-xl border p-4 ${highlight ? 'border-ok/60 bg-ok/[0.04]' : starter ? 'border-accent/50 bg-accent/[0.04]' : 'bg-surface/70'}`}
                    >
                      <div className="flex items-center justify-between gap-1">
                        <span className="font-display text-base font-medium text-ink">{pl.name}</span>
                        <span
                          className={`rounded px-1.5 py-0.5 font-mono text-[9.5px] ${highlight ? 'bg-ok/15 text-ok' : starter ? 'bg-accent/15 text-accent' : 'bg-line/[0.08] text-faint'}`}
                        >
                          {pl.badge}
                        </span>
                      </div>
                      <div className="mt-2.5">
                        {pl.compareAtNpr && pl.compareAtNpr > pl.priceNpr ? (
                          <div className="font-mono text-[10.5px] leading-none text-faint line-through">
                            {fmtNpr(pl.compareAtNpr)}
                          </div>
                        ) : (
                          <div className="h-[11px]" />
                        )}
                        <div className="mt-0.5 flex items-baseline gap-1 whitespace-nowrap">
                          <span className="font-display text-2xl font-semibold text-ink">{fmtNpr(pl.priceNpr)}</span>
                          <span className="text-xs text-faint">/mo</span>
                        </div>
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
                        onClick={() => {
                          if (!canBuy) return;
                          setCheckoutPlan(pl);
                          setCreatedOrder(null);
                          setSubmitErr('');
                        }}
                        disabled={!canBuy}
                        className={`mt-4 w-full rounded-lg px-3 py-2 text-xs font-medium transition-colors disabled:opacity-60 ${highlight ? 'bg-ok text-black hover:opacity-90' : starter ? 'bg-accent text-white hover:opacity-90' : 'hairline border text-ink hover:border-accent/60'}`}
                      >
                        {pl.priceNpr === 0
                          ? 'Current Default'
                          : pl.purchasable === false
                            ? 'Temporarily Unavailable'
                            : `Choose ${pl.name} · ${fmtNpr(pl.priceNpr)}`}
                      </button>
                    </div>
                  );
                })}
              </div>

              {checkoutPlan && (
                <div className="mt-4">
                  {authLoading ? (
                    <div className="flex items-center justify-center rounded-2xl border border-line/15 bg-surface p-8 text-xs text-dim">
                      <Loader2 size={15} className="mr-2 animate-spin" /> Checking Google account…
                    </div>
                  ) : !user ? (
                    renderGoogleSignInBox(
                      `Before paying for ${checkoutPlan.name} (${fmtNpr(checkoutPlan.priceNpr)}), sign in with Google to receive your permanent User ID (HNA-USR-...) and link your subscription & order tracking directly to that account.`,
                    )
                  ) : (
                    <form
                      onSubmit={(e) => void handleCheckoutSubmit(e)}
                      className="grid gap-4 rounded-2xl border border-accent/40 bg-surface p-4 sm:grid-cols-[248px_1fr]"
                    >
                      <div className="flex flex-col items-center rounded-xl border border-line/15 bg-bg p-3 text-center">
                        {methods.length > 1 && (
                          <div className="mb-2.5 flex w-full flex-wrap justify-center gap-1 rounded-lg bg-line/[0.06] p-1">
                            {methods.map((m) => (
                              <button
                                type="button"
                                key={m.id}
                                onClick={() => setSelectedQrId(m.id)}
                                className={`rounded-md px-2 py-1 text-[10px] font-medium transition-colors ${activeQr.id === m.id ? 'bg-accent text-white' : 'text-dim hover:text-ink'}`}
                              >
                                {m.label.replace(' / Wallet', '').replace(' / Bank QR', '')}
                              </button>
                            ))}
                          </div>
                        )}
                        {!qrImgFailed[activeQr.id] && qrSrc ? (
                          <img
                            src={qrSrc}
                            alt={`${activeQr.label} payment QR`}
                            onError={() => setQrImgFailed((p) => ({ ...p, [activeQr.id]: true }))}
                            className="h-44 w-44 rounded-lg bg-white object-contain p-1.5 shadow-sm"
                          />
                        ) : (
                          <div className="flex h-44 w-44 flex-col items-center justify-center gap-1.5 rounded-lg border border-dashed border-line/25 text-faint">
                            <QrCode size={42} className="text-accent" />
                            <span className="px-2 text-[10.5px] leading-tight">QR image pending upload</span>
                          </div>
                        )}
                        <div className="mt-2 font-mono text-[11px] font-semibold text-ink">
                          {activeQr.label} · {fmtNpr(checkoutPlan.priceNpr)}
                        </div>
                        {activeQr.payeeName && <div className="text-[10.5px] text-faint">{activeQr.payeeName}</div>}
                        <div className="mt-2 flex w-full gap-1.5">
                          <a
                            href={qrSrc}
                            download={`${activeQr.id}-qr.png`}
                            className="hairline inline-flex flex-1 items-center justify-center gap-1 rounded-md border px-2 py-1 text-[10.5px] text-dim hover:border-accent/60 hover:text-ink"
                          >
                            <Download size={11} /> Save QR
                          </a>
                          <button
                            type="button"
                            onClick={() => {
                              const num = activeQr.accountNumber || LOCAL_PHONE;
                              void navigator.clipboard?.writeText(num);
                              setCopiedPhone(true);
                              window.setTimeout(() => setCopiedPhone(false), 2000);
                            }}
                            className="hairline inline-flex flex-1 items-center justify-center gap-1 rounded-md border px-2 py-1 font-mono text-[10.5px] text-dim hover:border-accent/60 hover:text-ink"
                          >
                            <Copy size={11} /> {copiedPhone ? 'Copied' : activeQr.accountNumber || LOCAL_PHONE}
                          </button>
                        </div>
                      </div>

                      <div className="flex flex-col justify-between gap-3">
                        <div>
                          <div className="flex items-center justify-between">
                            <h3 className="font-display text-sm font-medium text-ink">
                              Checkout · {checkoutPlan.name} ({fmtNpr(checkoutPlan.priceNpr)}/mo)
                            </h3>
                            <button
                              type="button"
                              onClick={() => {
                                setCheckoutPlan(null);
                                setCreatedOrder(null);
                                setSubmitErr('');
                              }}
                              className="text-faint hover:text-ink"
                              aria-label="Close checkout"
                            >
                              <X size={14} />
                            </button>
                          </div>
                          <div className="mt-2 rounded-lg border border-ok/30 bg-ok/[0.06] px-3 py-2 text-[11px] text-ok">
                            Order bound to <strong>{user.email}</strong> · Personal User ID:{' '}
                            <strong className="font-mono">{user.userCode}</strong>
                          </div>

                          <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-2">
                            <input
                              value={phone}
                              onChange={(e) => setPhone(e.target.value)}
                              placeholder="WhatsApp / Phone (e.g. 98XXXXXXXX)"
                              className="rounded-lg border border-line/15 bg-bg px-3 py-2 font-mono text-xs text-ink outline-none focus:border-accent"
                            />
                            <input
                              value={txnRef}
                              onChange={(e) => setTxnRef(e.target.value)}
                              placeholder="Txn / Reference ID (optional)"
                              className="rounded-lg border border-line/15 bg-bg px-3 py-2 font-mono text-xs text-ink outline-none focus:border-accent"
                            />
                          </div>

                          <div className="mt-2.5 flex flex-wrap items-center gap-2 rounded-xl border border-dashed border-line/20 bg-bg/60 p-2.5">
                            <input
                              ref={proofInputRef}
                              type="file"
                              accept="image/png,image/jpeg,image/webp,image/gif"
                              className="hidden"
                              onChange={(e) => setProofFile(e.target.files?.[0] ?? null)}
                            />
                            {proofPreview ? (
                              <img src={proofPreview} alt="Payment proof preview" className="h-12 w-12 rounded-md border border-line/15 object-cover" />
                            ) : (
                              <div className="flex h-12 w-12 items-center justify-center rounded-md bg-line/[0.06] text-faint">
                                <ImagePlus size={18} />
                              </div>
                            )}
                            <div className="min-w-0 flex-1">
                              <div className="truncate text-xs font-medium text-ink">
                                {proofFile ? proofFile.name : 'Upload Payment Screenshot (Recommended)'}
                              </div>
                              <div className="text-[10.5px] text-faint">Stored privately · PNG / JPG / WebP · max 4 MB</div>
                            </div>
                            <button
                              type="button"
                              onClick={() => proofInputRef.current?.click()}
                              className="hairline inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-[11px] font-medium text-ink hover:border-accent/60"
                            >
                              <Upload size={12} /> {proofFile ? 'Change' : 'Choose Image'}
                            </button>
                          </div>

                          {submitErr && <p className="mt-2 text-xs text-err">{submitErr}</p>}
                          {createdOrder && (
                            <div className="mt-2.5 space-y-2 rounded-xl border border-ok/35 bg-ok/10 p-3 text-xs text-ok">
                              <div className="flex items-start gap-2">
                                <Check size={14} className="mt-0.5 shrink-0" />
                                <span>
                                  Order <strong className="font-mono">{createdOrder.orderCode}</strong> linked to{' '}
                                  <strong className="font-mono">{createdOrder.userCode}</strong>.{' '}
                                  {createdOrder.proofUploaded ? 'Screenshot uploaded securely!' : 'Send receipt on WhatsApp to speed up verification.'}
                                </span>
                              </div>
                              <div className="flex flex-wrap gap-2 pl-5">
                                <a
                                  href={buildWaHref(createdOrder.orderCode)}
                                  target="_blank"
                                  rel="noopener noreferrer"
                                  className="inline-flex items-center gap-1.5 rounded-lg bg-[#25D366] px-3 py-1.5 text-[11px] font-semibold text-black hover:opacity-90"
                                >
                                  <MessageCircle size={12} /> Confirm on WhatsApp <ExternalLink size={11} />
                                </a>
                                <button
                                  type="button"
                                  onClick={() => setTab('orders')}
                                  className="hairline rounded-lg border border-ok/40 bg-bg/60 px-3 py-1.5 text-[11px] font-medium text-ink hover:bg-bg"
                                >
                                  View My Orders
                                </button>
                              </div>
                            </div>
                          )}
                        </div>

                        <div className="flex flex-wrap items-center gap-2">
                          <button
                            type="submit"
                            disabled={submitting}
                            className="inline-flex items-center gap-2 rounded-lg bg-accent px-4 py-2 text-xs font-semibold text-white hover:opacity-90 disabled:opacity-60"
                          >
                            {submitting ? <Loader2 size={14} className="animate-spin" /> : <Check size={14} />}
                            Place Order{proofFile ? ' & Upload Proof' : ''}
                          </button>
                          <a
                            href={buildWaHref(createdOrder?.orderCode)}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="inline-flex items-center gap-1.5 rounded-lg border border-[#25D366]/40 bg-[#25D366]/10 px-3 py-2 text-xs font-medium text-[#25D366] hover:bg-[#25D366]/20"
                          >
                            <MessageCircle size={13} /> WhatsApp +{waNumber}
                          </a>
                        </div>
                      </div>
                    </form>
                  )}
                </div>
              )}

              <div className="mt-4 flex items-start gap-2 rounded-xl border border-accent/25 bg-accent/[0.04] px-3.5 py-2.5 text-[11.5px] text-dim">
                <ShieldCheck size={14} className="mt-0.5 shrink-0 text-accent" />
                <span>
                  <strong className="text-ink">Google-account protected activation:</strong> Sign in with Google → get your permanent User ID → pay via Fonepay, eSewa, or Khalti QR → Admin verifies and unlocks your plan directly on that registered Google account.
                </span>
              </div>
            </>
          ) : (
            <div className="space-y-5">
              {!user ? (
                renderGoogleSignInBox(
                  'Sign in with Google to view all orders, active plan status, and expiry dates bound to your personal User ID.',
                )
              ) : (
                <div className="space-y-3">
                  <div className="flex items-center justify-between">
                    <h3 className="font-display text-base font-medium text-ink">
                      Orders for {user.email} <span className="font-mono text-xs text-accent">({user.userCode})</span>
                    </h3>
                    <button onClick={() => void refreshMe()} className="text-xs text-accent hover:underline">
                      Refresh
                    </button>
                  </div>
                  {myOrders.length === 0 ? (
                    <div className="rounded-xl border border-dashed border-line/20 bg-surface/60 p-6 text-center text-xs text-faint">
                      No orders on this Google account yet. Choose a plan to get started.
                    </div>
                  ) : (
                    <div className="space-y-2.5">
                      {myOrders.map((o) => (
                        <div key={o.orderCode} className="hairline flex flex-wrap items-center justify-between gap-3 rounded-xl border bg-surface p-3.5 text-xs">
                          <div>
                            <div className="flex items-center gap-2">
                              <span className="font-mono font-semibold text-ink">{o.orderCode}</span>
                              <span className="rounded bg-accent/15 px-1.5 py-0.5 font-mono text-[10px] font-semibold uppercase text-accent">
                                {o.planId}
                              </span>
                            </div>
                            <div className="mt-0.5 text-[11px] text-faint">
                              {fmtNpr(o.amountNpr)} · {o.durationDays}d · {o.paymentMethod} · {new Date(o.createdAt).toLocaleDateString()}
                            </div>
                          </div>
                          <span className={`rounded-full border px-2.5 py-0.5 font-mono text-[10px] font-semibold uppercase ${statusStyle(o.status)}`}>
                            {o.status.replace(/_/g, ' ')}
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}

              <div className="border-t border-line/10 pt-4">
                <h4 className="mb-2 text-xs font-medium text-dim">Quick lookup by Order Code</h4>
                <form onSubmit={(e) => void handleTrackSubmit(e)} className="grid gap-2 sm:grid-cols-[1fr_1fr_auto]">
                  <input
                    value={trackCode}
                    onChange={(e) => setTrackCode(e.target.value)}
                    placeholder="Order Code (HNA-...)"
                    className="rounded-lg border border-line/15 bg-surface px-3 py-2 font-mono text-xs text-ink outline-none focus:border-accent"
                  />
                  <input
                    value={trackContact}
                    onChange={(e) => setTrackContact(e.target.value)}
                    placeholder="Google Email or Phone"
                    className="rounded-lg border border-line/15 bg-surface px-3 py-2 text-xs text-ink outline-none focus:border-accent"
                  />
                  <button
                    type="submit"
                    disabled={trackBusy}
                    className="inline-flex items-center justify-center gap-1.5 rounded-lg bg-accent px-4 py-2 text-xs font-semibold text-white hover:opacity-90 disabled:opacity-60"
                  >
                    {trackBusy ? <Loader2 size={13} className="animate-spin" /> : <Search size={13} />} Check
                  </button>
                </form>
                {trackErr && <div className="mt-2 rounded-lg border border-err/30 bg-err/10 px-3 py-2 text-xs text-err">{trackErr}</div>}
                {tracked && (
                  <div className="hairline mt-2.5 flex flex-wrap items-center justify-between gap-2 rounded-xl border bg-surface p-3 text-xs">
                    <div>
                      <span className="font-mono font-semibold text-ink">{tracked.orderCode}</span>
                      {tracked.userCode && <span className="ml-2 font-mono text-[10.5px] text-accent">ID: {tracked.userCode}</span>}
                      <span className="ml-2 text-dim">{tracked.planId.toUpperCase()} · {fmtNpr(tracked.amountNpr)}</span>
                    </div>
                    <span className={`rounded-full border px-2.5 py-0.5 font-mono text-[10px] font-semibold uppercase ${statusStyle(tracked.status)}`}>
                      {tracked.status.replace(/_/g, ' ')}
                    </span>
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
