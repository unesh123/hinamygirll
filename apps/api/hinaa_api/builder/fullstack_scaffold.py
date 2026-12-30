"""Multi-file full-stack project scaffolder writing directly into HINA Persistent Computer.

Generates a real, modular React + Vite + TypeScript + Design-Tokens frontend
paired with a FastAPI + SQLite backend, SQL schema, pytest suite, Dockerfile,
and deployment manifests tailored to the user's app specification.
"""

from __future__ import annotations

import re
from typing import Any

from ..computer.service import PersistentComputerService, _safe_slug, get_computer_service


def _escape_html(text: str) -> str:
    return (
        str(text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace('"', "&quot;")
    )


def _escape_ts(text: str) -> str:
    return str(text or "").replace("\\", "\\\\").replace("'", "\\'").replace("\n", " ").strip()


def _safe_hex(raw: str | None, fallback: str = "#38bdf8") -> str:
    val = (raw or "").strip()
    return val if re.fullmatch(r"#[0-9a-fA-F]{3,8}", val) else fallback


def scaffold_fullstack_project(
    *,
    tenant_id: str,
    user_id: str,
    project_id: str,
    app_name: str,
    tagline: str = "Modern full-stack web application built with HINA.",
    accent: str = "#38bdf8",
    pages: list[str] | None = None,
    entities: list[str] | None = None,
    conversation_id: str | None = None,
    computer: PersistentComputerService | None = None,
) -> dict[str, Any]:
    """Generate a complete multi-file React/Vite/TS + FastAPI/SQLite workspace inside Persistent Computer."""
    svc = computer or get_computer_service()
    pid = _safe_slug(project_id or app_name or "fullstack-app")
    title = (app_name or "HINA App").strip()[:80]
    tag = (tagline or "Modern full-stack web application built with HINA.").strip()[:200]
    acc = _safe_hex(accent, "#38bdf8")
    page_list = [p.strip()[:32] for p in (pages or ["Home", "Catalog", "About", "Contact"]) if str(p).strip()][:8]
    if not page_list:
        page_list = ["Home", "Catalog", "Contact"]
    entity_list = [re.sub(r"[^a-z0-9_]", "_", e.strip().lower()).strip("_") for e in (entities or ["items", "inquiries"]) if str(e).strip()][:6]
    if not entity_list:
        entity_list = ["items", "inquiries"]

    ts_title = _escape_ts(title)
    ts_tag = _escape_ts(tag)
    html_title = _escape_html(title)
    nav_items_json = ", ".join(
        f"{{ id: '{re.sub(r'[^a-z0-9]+', '-', p.lower()).strip('-') or 'page'}', label: '{_escape_ts(p)}' }}"
        for p in page_list
    )

    files: dict[str, str] = {
        "README.md": f"""# {title}

{tag}

Generated as a multi-file full-stack project by HINA (`Persistent Computer` workspace `{pid}`).

## Stack
- **Frontend:** React 19 + TypeScript + Vite (`src/styles/tokens.css`, `src/components/`, `src/pages/`)
- **Backend:** FastAPI + SQLite (`backend/main.py`, `backend/schema.sql`) — ready to swap to Postgres via `DATABASE_URL`
- **Tests:** `pytest tests/test_api.py`
- **Container:** `Dockerfile` (multi-stage build)

## Local Run
```bash
# Backend
python -m pip install -r backend/requirements.txt
uvicorn backend.main:app --reload --port 8080

# Frontend
npm install
npm run dev
```
""",
        ".env.example": f"""# Copy to .env (never commit real secrets)
APP_NAME={title}
VITE_API_BASE_URL=http://localhost:8080
DATABASE_URL=sqlite:///./backend/app.db
CORS_ORIGINS=http://localhost:5173
""",
        "package.json": f"""{{
  "name": "{pid}",
  "private": true,
  "version": "1.0.0",
  "type": "module",
  "scripts": {{
    "dev": "vite",
    "build": "tsc --noEmit && vite build",
    "preview": "vite preview"
  }},
  "dependencies": {{
    "react": "^19.0.0",
    "react-dom": "^19.0.0"
  }},
  "devDependencies": {{
    "@types/react": "^19.0.0",
    "@types/react-dom": "^19.0.0",
    "@vitejs/plugin-react": "^4.3.4",
    "typescript": "^5.7.3",
    "vite": "^6.2.0"
  }}
}}
""",
        "tsconfig.json": """{
  "compilerOptions": {
    "target": "ES2022",
    "lib": ["ES2022", "DOM", "DOM.Iterable"],
    "module": "ESNext",
    "skipLibCheck": true,
    "moduleResolution": "bundler",
    "isolatedModules": true,
    "noEmit": true,
    "jsx": "react-jsx",
    "strict": true
  },
  "include": ["src"]
}
""",
        "vite.config.ts": """import { defineConfig } from 'vite';
import react from '@vitejs/plugin-react';

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      '/api': 'http://localhost:8080',
    },
  },
});
""",
        "index.html": f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>{html_title}</title>
  </head>
  <body>
    <div id="root"></div>
    <script type="module" src="/src/main.tsx"></script>
  </body>
</html>
""",
        "src/styles/tokens.css": f"""/* Design System Tokens — obsidian dark-mode ready with >= 4.5:1 text contrast */
:root {{
  --bg-0: #090b12;
  --bg-1: #111524;
  --bg-2: #191f34;
  --text-0: #f4f7fb;
  --text-1: #a8b3c7;
  --accent: {acc};
  --accent-soft: color-mix(in srgb, {acc} 16%, transparent);
  --border: rgba(255, 255, 255, 0.11);
  --radius-md: 12px;
  --radius-lg: 18px;
  --space-2: 8px;
  --space-4: 16px;
  --space-6: 24px;
  --space-10: 40px;
  --font-sans: system-ui, -apple-system, 'Segoe UI', Inter, Roboto, sans-serif;
}}

*, *::before, *::after {{ box-sizing: border-box; }}
html, body {{
  margin: 0;
  padding: 0;
  background: var(--bg-0);
  color: var(--text-0);
  font-family: var(--font-sans);
  line-height: 1.55;
  overflow-x: hidden;
}}
a {{ color: inherit; text-decoration: none; }}
button, input, textarea, select {{ font: inherit; }}
:focus-visible {{ outline: 2px solid var(--accent); outline-offset: 2px; }}
.container {{ width: min(1140px, 100% - 32px); margin: 0 auto; }}
.card {{
  background: var(--bg-1);
  border: 1px solid var(--border);
  border-radius: var(--radius-lg);
  padding: var(--space-6);
}}
.btn {{
  display: inline-flex;
  align-items: center;
  gap: 8px;
  padding: 12px 20px;
  border-radius: var(--radius-md);
  border: 1px solid var(--border);
  font-weight: 600;
  cursor: pointer;
  transition: transform 0.15s ease, opacity 0.15s ease;
}}
.btn-primary {{ background: var(--accent); color: #061018; border-color: transparent; }}
.btn-ghost {{ background: transparent; color: var(--text-0); }}
.btn:hover {{ transform: translateY(-1px); opacity: 0.94; }}
@media (prefers-reduced-motion: reduce) {{
  *, *::before, *::after {{ transition: none !important; animation: none !important; }}
}}
""",
        "src/data/site.ts": f"""export interface NavItem {{
  id: string;
  label: string;
}}

export interface CatalogItem {{
  id: string;
  title: string;
  category: string;
  summary: string;
  priceCents: number;
}}

export const SITE_META = {{
  name: '{ts_title}',
  tagline: '{ts_tag}',
  nav: [{nav_items_json}] as NavItem[],
}};

export const INITIAL_ITEMS: CatalogItem[] = [
  {{ id: 'item-1', title: 'Core Offering One', category: 'Featured', summary: 'Editable placeholder record persisted via the FastAPI backend.', priceCents: 2900 }},
  {{ id: 'item-2', title: 'Core Offering Two', category: 'Popular', summary: 'Replace with live data loaded from GET /api/items.', priceCents: 4900 }},
  {{ id: 'item-3', title: 'Enterprise Plan', category: 'Scale', summary: 'Includes multi-tenant auth, storage, and SLA monitoring.', priceCents: 9900 }},
];

export const formatMoney = (cents: number) => `$${{(cents / 100).toFixed(2)}}`;
""",
        "src/components/Navbar.tsx": """import { useState } from 'react';
import { SITE_META } from '../data/site';

interface Props {
  active: string;
  onNavigate: (id: string) => void;
}

export default function Navbar({ active, onNavigate }: Props) {
  const [menuOpen, setMenuOpen] = useState(false);
  return (
    <header style={{ position: 'sticky', top: 0, zIndex: 20, background: 'rgba(9,11,18,0.88)', backdropFilter: 'blur(12px)', borderBottom: '1px solid var(--border)' }}>
      <div className="container" style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', minHeight: 68, gap: 16 }}>
        <button className="btn btn-ghost" style={{ border: 0, padding: 0, fontWeight: 800, fontSize: 18 }} onClick={() => onNavigate(SITE_META.nav[0]?.id ?? 'home')}>
          <span style={{ width: 10, height: 10, borderRadius: 99, background: 'var(--accent)', display: 'inline-block' }} />
          {SITE_META.name}
        </button>
        <nav aria-label="Main navigation" style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          {SITE_META.nav.map((item) => (
            <button
              key={item.id}
              className="btn"
              aria-current={active === item.id ? 'page' : undefined}
              onClick={() => { onNavigate(item.id); setMenuOpen(false); }}
              style={{
                padding: '8px 14px',
                fontSize: 14,
                background: active === item.id ? 'var(--accent-soft)' : 'transparent',
                borderColor: active === item.id ? 'var(--accent)' : 'transparent',
                color: active === item.id ? 'var(--accent)' : 'var(--text-1)',
              }}
            >
              {item.label}
            </button>
          ))}
        </nav>
        {menuOpen ? null : null}
      </div>
    </header>
  );
}
""",
        "src/components/Footer.tsx": """import { SITE_META } from '../data/site';

export default function Footer() {
  return (
    <footer style={{ borderTop: '1px solid var(--border)', padding: '32px 0', marginTop: 64, color: 'var(--text-1)', fontSize: 14 }}>
      <div className="container" style={{ display: 'flex', justifyContent: 'space-between', flexWrap: 'wrap', gap: 12 }}>
        <span>© {new Date().getFullYear()} {SITE_META.name} — generated prototype (replace placeholder copy before launch).</span>
        <span>React + Vite + FastAPI</span>
      </div>
    </footer>
  );
}
""",
        "src/pages/Home.tsx": """import { SITE_META } from '../data/site';

export default function Home({ onNavigate }: { onNavigate: (id: string) => void }) {
  return (
    <section className="container" style={{ padding: '72px 0 40px' }}>
      <p style={{ color: 'var(--accent)', fontWeight: 700, fontSize: 13, letterSpacing: '0.08em', textTransform: 'uppercase', marginBottom: 14 }}>
        Full-Stack Starter · Verified Architecture
      </p>
      <h1 style={{ fontSize: 'clamp(2.2rem, 5vw, 4rem)', lineHeight: 1.08, margin: '0 0 18px', maxWidth: '18ch' }}>
        {SITE_META.name}
      </h1>
      <p style={{ color: 'var(--text-1)', fontSize: 18, maxWidth: '58ch', margin: '0 0 28px' }}>
        {SITE_META.tagline}
      </p>
      <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
        <button className="btn btn-primary" onClick={() => onNavigate(SITE_META.nav[1]?.id ?? 'catalog')}>
          Explore Offerings
        </button>
        <button className="btn btn-ghost" onClick={() => onNavigate(SITE_META.nav[SITE_META.nav.length - 1]?.id ?? 'contact')}>
          Contact Team
        </button>
      </div>
    </section>
  );
}
""",
        "src/pages/Catalog.tsx": """import { useEffect, useState } from 'react';
import { formatMoney, INITIAL_ITEMS, type CatalogItem } from '../data/site';

export default function Catalog() {
  const [items, setItems] = useState<CatalogItem[]>(INITIAL_ITEMS);
  const [query, setQuery] = useState('');
  const [source, setSource] = useState<'local' | 'api'>('local');

  useEffect(() => {
    fetch('/api/items')
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error('offline'))))
      .then((data) => {
        if (Array.isArray(data.items) && data.items.length) {
          setItems(data.items);
          setSource('api');
        }
      })
      .catch(() => setSource('local'));
  }, []);

  const filtered = items.filter((i) =>
    `${i.title} ${i.category} ${i.summary}`.toLowerCase().includes(query.trim().toLowerCase()),
  );

  return (
    <section className="container" style={{ padding: '40px 0' }}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', flexWrap: 'wrap', gap: 12, marginBottom: 24 }}>
        <h2 style={{ margin: 0 }}>Catalog <span style={{ fontSize: 13, color: 'var(--text-1)', fontWeight: 500 }}>({source === 'api' ? 'Live API' : 'Demo placeholder data'})</span></h2>
        <input
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search offerings..."
          aria-label="Search offerings"
          style={{ padding: '10px 14px', borderRadius: 10, background: 'var(--bg-1)', border: '1px solid var(--border)', color: 'var(--text-0)', minWidth: 240 }}
        />
      </div>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(260px, 1fr))', gap: 16 }}>
        {filtered.map((item) => (
          <article key={item.id} className="card">
            <div style={{ fontSize: 12, color: 'var(--accent)', fontWeight: 600, marginBottom: 6 }}>{item.category}</div>
            <h3 style={{ margin: '0 0 8px' }}>{item.title}</h3>
            <p style={{ color: 'var(--text-1)', fontSize: 14, margin: '0 0 16px' }}>{item.summary}</p>
            <strong>{formatMoney(item.priceCents)}</strong>
          </article>
        ))}
      </div>
    </section>
  );
}
""",
        "src/pages/Contact.tsx": """import { useState, type FormEvent } from 'react';

export default function Contact() {
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [message, setMessage] = useState('');
  const [status, setStatus] = useState('');

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!name.trim() || !email.includes('@') || message.trim().length < 5) {
      setStatus('Please enter a valid name, email, and message.');
      return;
    }
    try {
      const r = await fetch('/api/inquiries', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name, email, message }),
      });
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      setStatus('Inquiry saved to backend database.');
      setName(''); setEmail(''); setMessage('');
    } catch {
      localStorage.setItem('last_inquiry', JSON.stringify({ name, email, message, at: new Date().toISOString() }));
      setStatus('Backend offline — saved locally in browser storage.');
    }
  };

  return (
    <section className="container" style={{ padding: '40px 0', maxWidth: 640 }}>
      <h2 style={{ marginTop: 0 }}>Contact</h2>
      <form className="card" onSubmit={submit} style={{ display: 'grid', gap: 14 }}>
        <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Full name" required style={{ padding: 12, borderRadius: 10, background: 'var(--bg-0)', border: '1px solid var(--border)', color: 'var(--text-0)' }} />
        <input type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="Email address" required style={{ padding: 12, borderRadius: 10, background: 'var(--bg-0)', border: '1px solid var(--border)', color: 'var(--text-0)' }} />
        <textarea value={message} onChange={(e) => setMessage(e.target.value)} placeholder="How can we help?" rows={4} required style={{ padding: 12, borderRadius: 10, background: 'var(--bg-0)', border: '1px solid var(--border)', color: 'var(--text-0)' }} />
        <button className="btn btn-primary" type="submit">Send Inquiry</button>
        {status && <p role="status" style={{ margin: 0, fontSize: 14, color: 'var(--accent)' }}>{status}</p>}
      </form>
    </section>
  );
}
""",
        "src/App.tsx": """import { useEffect, useState } from 'react';
import Navbar from './components/Navbar';
import Footer from './components/Footer';
import Home from './pages/Home';
import Catalog from './pages/Catalog';
import Contact from './pages/Contact';
import { SITE_META } from './data/site';

export default function App() {
  const initial = window.location.hash.replace('#', '') || (SITE_META.nav[0]?.id ?? 'home');
  const [route, setRoute] = useState(initial);

  useEffect(() => {
    const onHash = () => setRoute(window.location.hash.replace('#', '') || (SITE_META.nav[0]?.id ?? 'home'));
    window.addEventListener('hashchange', onHash);
    return () => window.removeEventListener('hashchange', onHash);
  }, []);

  const navigate = (id: string) => {
    window.location.hash = id;
    setRoute(id);
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  return (
    <div style={{ minHeight: '100vh', display: 'flex', flexDirection: 'column' }}>
      <Navbar active={route} onNavigate={navigate} />
      <main style={{ flex: 1 }}>
        {route === 'contact' ? <Contact /> : route === 'catalog' || route === 'programmes' ? <Catalog /> : <Home onNavigate={navigate} />}
      </main>
      <Footer />
    </div>
  );
}
""",
        "src/main.tsx": """import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import './styles/tokens.css';
import App from './App';

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
""",
        "backend/requirements.txt": """fastapi>=0.115.0
uvicorn>=0.32.0
pydantic>=2.9.0
pytest>=8.0.0
httpx>=0.27.0
""",
        "backend/schema.sql": """-- Portable schema (SQLite locally; migrate directly to Managed Postgres in production)
CREATE TABLE IF NOT EXISTS items (
  id TEXT PRIMARY KEY,
  title TEXT NOT NULL,
  category TEXT NOT NULL,
  summary TEXT NOT NULL DEFAULT '',
  price_cents INTEGER NOT NULL CHECK (price_cents >= 0),
  created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS inquiries (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  email TEXT NOT NULL,
  message TEXT NOT NULL,
  created_at TEXT NOT NULL
);
""",
        "backend/main.py": f"""\"\"\"Generated FastAPI + SQLite backend for {title}.\"\"\"

from __future__ import annotations

import os
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

DB_PATH = Path(os.getenv("SQLITE_DB_PATH", str(Path(__file__).resolve().parent / "app.db")))
SCHEMA_PATH = Path(__file__).resolve().parent / "schema.sql"

app = FastAPI(title="{ts_title} API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in os.getenv("CORS_ORIGINS", "http://localhost:5173").split(",") if o.strip()],
    allow_methods=["*"],
    allow_headers=["*"],
)


def _conn() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(DB_PATH))
    con.row_factory = sqlite3.Row
    return con


def init_db() -> None:
    with _conn() as con:
        con.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))
        count = con.execute("SELECT COUNT(*) FROM items").fetchone()[0]
        if count == 0:
            now = datetime.now(timezone.utc).isoformat()
            con.executemany(
                "INSERT INTO items (id, title, category, summary, price_cents, created_at) VALUES (?, ?, ?, ?, ?, ?)",
                [
                    ("item-1", "Core Offering One", "Featured", "Backed by SQLite (upgradeable to Postgres).", 2900, now),
                    ("item-2", "Core Offering Two", "Popular", "Live CRUD via FastAPI REST endpoints.", 4900, now),
                ],
            )


init_db()


class ItemCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=120)
    category: str = Field(default="General", max_length=60)
    summary: str = Field(default="", max_length=500)
    priceCents: int = Field(..., ge=0)


class InquiryCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    email: str = Field(..., min_length=3, max_length=160)
    message: str = Field(..., min_length=5, max_length=2000)


@app.get("/health")
def health() -> dict[str, str]:
    return {{"status": "ok"}}


@app.get("/api/items")
def list_items() -> dict[str, list[dict]]:
    with _conn() as con:
        rows = con.execute("SELECT id, title, category, summary, price_cents FROM items ORDER BY created_at DESC").fetchall()
    return {{
        "items": [
            {{"id": r["id"], "title": r["title"], "category": r["category"], "summary": r["summary"], "priceCents": r["price_cents"]}}
            for r in rows
        ]
    }}


@app.post("/api/items", status_code=201)
def create_item(body: ItemCreate) -> dict:
    item_id = f"item-{{uuid.uuid4().hex[:8]}}"
    now = datetime.now(timezone.utc).isoformat()
    with _conn() as con:
        con.execute(
            "INSERT INTO items (id, title, category, summary, price_cents, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (item_id, body.title.strip(), body.category.strip(), body.summary.strip(), body.priceCents, now),
        )
    return {{"id": item_id, "title": body.title, "category": body.category, "summary": body.summary, "priceCents": body.priceCents}}


@app.post("/api/inquiries", status_code=201)
def create_inquiry(body: InquiryCreate) -> dict:
    if "@" not in body.email:
        raise HTTPException(status_code=422, detail="Valid email required.")
    inq_id = f"inq-{{uuid.uuid4().hex[:8]}}"
    now = datetime.now(timezone.utc).isoformat()
    with _conn() as con:
        con.execute(
            "INSERT INTO inquiries (id, name, email, message, created_at) VALUES (?, ?, ?, ?, ?)",
            (inq_id, body.name.strip(), body.email.strip(), body.message.strip(), now),
        )
    return {{"id": inq_id, "status": "saved"}}
""",
        "tests/test_api.py": """from fastapi.testclient import TestClient
from backend.main import app


def test_health_and_crud() -> None:
    client = TestClient(app)
    assert client.get("/health").status_code == 200
    items = client.get("/api/items")
    assert items.status_code == 200
    assert len(items.json()["items"]) >= 2

    created = client.post("/api/items", json={"title": "Smoke Item", "category": "QA", "priceCents": 1500})
    assert created.status_code == 201
    assert created.json()["priceCents"] == 1500

    inq = client.post("/api/inquiries", json={"name": "Test User", "email": "test@example.com", "message": "Hello world!"})
    assert inq.status_code == 201
    assert inq.json()["status"] == "saved"
""",
        "Dockerfile": """FROM node:22-slim AS web-build
WORKDIR /web
COPY package.json ./
RUN npm install --no-audit --no-fund
COPY index.html tsconfig.json vite.config.ts ./
COPY src ./src
RUN npm run build

FROM python:3.11-slim
WORKDIR /app
COPY backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY backend ./backend
COPY --from=web-build /web/dist ./static
EXPOSE 8080
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8080"]
""",
    }

    written: list[dict[str, Any]] = []
    for rel_path, content in files.items():
        saved = svc.write_file(
            tenant_id=tenant_id,
            user_id=user_id,
            project_id=pid,
            rel_path=rel_path,
            content=content,
            conversation_id=conversation_id,
        )
        written.append(saved)

    return {
        "projectId": pid,
        "appName": title,
        "pages": page_list,
        "entities": entity_list,
        "fileCount": len(written),
        "files": [w["path"] for w in written],
        "exportZipUrl": f"/v1/computer/projects/{pid}/export.zip",
    }
