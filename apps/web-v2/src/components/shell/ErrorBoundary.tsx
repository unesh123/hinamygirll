import { Component, type ReactNode } from 'react';
import { AlertTriangle, RotateCcw } from 'lucide-react';

interface Props {
  children: ReactNode;
  label: string;
  storagePrefix?: string;
}

export default class ErrorBoundary extends Component<Props, { error: Error | null }> {
  state = { error: null as Error | null };

  static getDerivedStateFromError(error: Error) {
    return { error };
  }

  componentDidCatch(error: Error) {
    console.error(`[HINA] ${this.props.label} crashed:`, error);
  }

  private resetData = () => {
    const prefix = this.props.storagePrefix;
    if (prefix) Object.keys(localStorage).filter((k) => k.startsWith(prefix)).forEach((k) => localStorage.removeItem(k));
    this.setState({ error: null });
  };

  render() {
    if (!this.state.error) return this.props.children;
    return (
      <div className="flex h-full min-h-[320px] items-center justify-center bg-bg p-6 text-ink">
        <div className="hairline w-full max-w-md animate-rise rounded-2xl border bg-surface p-6 shadow-2xl">
          <div className="mb-3 flex h-9 w-9 items-center justify-center rounded-lg bg-err/10 text-err">
            <AlertTriangle size={17} />
          </div>
          <h2 className="font-display text-lg font-medium tracking-tight">{this.props.label} hit a problem</h2>
          <p className="mt-1 text-sm leading-relaxed text-dim">Something went wrong while showing this screen. Your other workspaces are unaffected.</p>
          <p className="hairline mt-3 break-words rounded-md border bg-bg px-3 py-2 font-mono text-[11px] text-faint">{this.state.error.message || 'Unknown error'}</p>
          <div className="mt-4 flex flex-wrap gap-2">
            <button className="btn-primary" onClick={() => this.setState({ error: null })}>
              <RotateCcw size={14} /> Try again
            </button>
            {this.props.storagePrefix && (
              <button className="btn-ghost hairline border text-sm" onClick={this.resetData}>
                Reset saved data for {this.props.label}
              </button>
            )}
          </div>
        </div>
      </div>
    );
  }
}
