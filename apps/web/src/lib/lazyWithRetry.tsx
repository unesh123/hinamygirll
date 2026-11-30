import { Component, lazy, Suspense, type ComponentType, type ErrorInfo, type ReactNode } from "react";

/**
 * Retries transient dynamic ES module import failures (e.g., Vite dev dep
 * re-optimization on cold boot or brief proxy interruption) before surfacing.
 */
export function lazyWithRetry<T extends ComponentType<any>>(
  loader: () => Promise<{ default: T }>,
) {
  return lazy(async () => {
    const delays = [300, 700, 1400, 2500];
    let lastError: unknown;
    for (let attempt = 0; attempt <= delays.length; attempt += 1) {
      try {
        return await loader();
      } catch (err) {
        lastError = err;
        if (attempt < delays.length) {
          await new Promise((resolve) => window.setTimeout(resolve, delays[attempt]));
        }
      }
    }
    throw lastError;
  });
}

interface BoundaryProps {
  label?: string;
  children: ReactNode;
}

interface BoundaryState {
  error: Error | null;
  retryCount: number;
}

/**
 * Isolates optional panel/3D module failures so a failed lazy chunk never
 * crashes the surrounding chat workspace or shell route.
 */
export class LazyPanelBoundary extends Component<BoundaryProps, BoundaryState> {
  state: BoundaryState = { error: null, retryCount: 0 };

  static getDerivedStateFromError(error: Error): Partial<BoundaryState> {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo): void {
    console.warn(`[HINAA] Isolated lazy panel failure (${this.props.label || "panel"}):`, error.message, info.componentStack);
  }

  render(): ReactNode {
    if (this.state.error) {
      return (
        <div
          role="alert"
          style={{
            padding: "16px",
            margin: "12px",
            borderRadius: "12px",
            border: "1px solid var(--ds-border, rgba(148,163,184,0.25))",
            background: "var(--ds-surface-2, rgba(15,23,42,0.5))",
            color: "var(--ds-text, #e2e8f0)",
            fontSize: "13px",
            display: "flex",
            flexDirection: "column",
            gap: "8px",
            alignItems: "flex-start",
          }}
        >
          <span>{this.props.label || "This panel"} could not load ({this.state.error.message}).</span>
          <button
            type="button"
            onClick={() => this.setState((s) => ({ error: null, retryCount: s.retryCount + 1 }))}
            style={{
              padding: "6px 12px",
              borderRadius: "8px",
              border: "1px solid var(--ds-border-strong, rgba(56,189,248,0.4))",
              background: "var(--ds-accent-soft, rgba(56,189,248,0.12))",
              color: "var(--ds-text, #f8fafc)",
              cursor: "pointer",
              fontSize: "12px",
              fontWeight: 600,
            }}
          >
            Retry {this.props.label || "panel"}
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}

export function SafeLazyPanel({
  label,
  fallback,
  children,
}: {
  label?: string;
  fallback: ReactNode;
  children: ReactNode;
}) {
  return (
    <LazyPanelBoundary label={label}>
      <Suspense fallback={fallback}>{children}</Suspense>
    </LazyPanelBoundary>
  );
}
