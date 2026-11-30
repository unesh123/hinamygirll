import { useEffect, useRef, useState } from "react";
import { NavLink, useLocation, useNavigate } from "react-router-dom";
import { ChevronDown, Moon, PanelRight, Search, Sparkles, Sun, Briefcase } from "lucide-react";
import { Button, Kbd } from "../design-system/hud";
import { PAGE_ROUTES } from "./commands";
import { MODE_PATHS, resolveIsDark, shell, useShell, type ShellMode } from "./store";

const PRIMARY_NAV_COUNT = 7;
const PRIMARY_NAV_ROUTES = PAGE_ROUTES.slice(0, PRIMARY_NAV_COUNT);
const OVERFLOW_NAV_ROUTES = PAGE_ROUTES.slice(PRIMARY_NAV_COUNT);

const MODES: { id: ShellMode; label: string; icon: typeof Briefcase }[] = [
  { id: "workspace", label: "Workspace", icon: Briefcase },
  { id: "companion", label: "Companion", icon: Sparkles },
];

export function ModeSwitch() {
  const mode = useShell((s) => s.mode);
  const navigate = useNavigate();
  return (
    <div className="shell-mode" role="radiogroup" aria-label="Interface mode">
      {MODES.map(({ id, label, icon: Icon }) => (
        <button
          key={id}
          type="button"
          role="radio"
          aria-checked={mode === id}
          aria-label={label}
          className="shell-mode__opt ds-focusable"
          data-active={mode === id}
          onClick={() => { shell.setMode(id); navigate(MODE_PATHS[id]); }}
        >
          <Icon size={14} aria-hidden="true" />
          <span className="shell-mode__label">{label}</span>
        </button>
      ))}
    </div>
  );
}

export function ShellBar() {
  const theme = useShell((s) => s.theme);
  const inspectorOpen = useShell((s) => s.inspectorOpen);
  const mode = useShell((s) => s.mode);
  const dark = resolveIsDark(theme);
  const { pathname } = useLocation();
  const [moreOpen, setMoreOpen] = useState(false);
  const moreRef = useRef<HTMLDivElement | null>(null);
  const overflowActive = OVERFLOW_NAV_ROUTES.some((r) => r.path === pathname);

  useEffect(() => {
    setMoreOpen(false);
  }, [pathname]);

  useEffect(() => {
    if (!moreOpen) return;
    const handleDown = (event: MouseEvent) => {
      if (moreRef.current && !moreRef.current.contains(event.target as Node)) {
        setMoreOpen(false);
      }
    };
    const handleKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setMoreOpen(false);
    };
    document.addEventListener("mousedown", handleDown);
    document.addEventListener("keydown", handleKey);
    return () => {
      document.removeEventListener("mousedown", handleDown);
      document.removeEventListener("keydown", handleKey);
    };
  }, [moreOpen]);

  return (
    <header className="shell-bar">
      <NavLink to={MODE_PATHS[mode]} className="shell-bar__brand ds-focusable" aria-label="Hina home">Hina</NavLink>
      <ModeSwitch />
      <nav className="shell-bar__nav" aria-label="Pages">
        {PRIMARY_NAV_ROUTES.map((r) => (
          <NavLink key={r.path} to={r.path} className={({ isActive }) => `shell-bar__link ds-focusable${isActive ? " is-active" : ""}`}>
            {r.label}
          </NavLink>
        ))}
        <div className="shell-bar__more" ref={moreRef}>
          <button
            type="button"
            className={`shell-bar__link shell-bar__more-btn ds-focusable${overflowActive || moreOpen ? " is-active" : ""}`}
            aria-haspopup="menu"
            aria-expanded={moreOpen}
            data-testid="shell-bar-more-btn"
            onClick={() => setMoreOpen((prev) => !prev)}
          >
            <span>More</span>
            <ChevronDown size={12} aria-hidden="true" />
          </button>
          {moreOpen && (
            <div className="shell-bar__more-menu" role="menu" aria-label="More pages">
              {OVERFLOW_NAV_ROUTES.map((r) => (
                <NavLink
                  key={r.path}
                  to={r.path}
                  role="menuitem"
                  onClick={() => setMoreOpen(false)}
                  className={({ isActive }) => `shell-bar__more-item ds-focusable${isActive ? " is-active" : ""}`}
                >
                  {r.label}
                </NavLink>
              ))}
            </div>
          )}
        </div>
      </nav>
      <div className="shell-bar__tools">
        <Button variant="secondary" onClick={() => shell.setPalette(true)} aria-label="Open command palette" aria-keyshortcuts="Control+K Meta+K">
          <Search size={14} aria-hidden="true" /> <span className="shell-bar__hide-sm">Search</span> <Kbd className="shell-bar__hide-sm">Ctrl K</Kbd>
        </Button>
        {mode === "workspace" && (
          <Button variant="ghost" icon aria-label="Toggle inspector" aria-pressed={inspectorOpen} onClick={() => shell.setInspector(!inspectorOpen)}>
            <PanelRight size={16} aria-hidden="true" />
          </Button>
        )}
        <Button variant="ghost" icon aria-label={dark ? "Switch to light theme" : "Switch to dark theme"} onClick={() => shell.toggleTheme()}>
          {dark ? <Sun size={16} aria-hidden="true" /> : <Moon size={16} aria-hidden="true" />}
        </Button>
      </div>
    </header>
  );
}
