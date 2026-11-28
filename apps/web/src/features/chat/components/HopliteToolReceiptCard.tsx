import React, { useState } from 'react';
import {
  Terminal,
  FileCode,
  FileText,
  Folder,
  Search,
  Monitor,
  Globe,
  CheckCircle2,
  AlertCircle,
  Copy,
  Check,
  ChevronDown,
  ChevronUp,
  Cpu,
  ShieldCheck,
  Clock,
} from 'lucide-react';

export interface HopliteToolReceiptCardProps {
  toolName: string;
  result: any;
}

export const HopliteToolReceiptCard: React.FC<HopliteToolReceiptCardProps> = ({ toolName, result }) => {
  const [expanded, setExpanded] = useState<boolean>(false);
  const [copied, setCopied] = useState<boolean>(false);

  // Normalize data payload
  const envelope = result?.data !== undefined ? result.data : result;
  const payload = envelope?.toolId && envelope.data !== undefined ? envelope.data : envelope;
  const data = payload && typeof payload === 'object' ? payload : {};

  // Status and error extraction
  const isError = Boolean(
    data.error ||
    data.exit_code === 1 ||
    data.exit_code === -1 ||
    data.status === 'failed' ||
    data.status === 'error'
  );
  const exitCode = typeof data.exit_code === 'number' ? data.exit_code : (isError ? 1 : 0);
  const durationMs = data.duration_ms || data.latency_ms;

  const handleCopy = (text: string) => {
    navigator.clipboard.writeText(text);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  // Tool Specific Rendering
  const renderToolHeader = () => {
    switch (toolName) {
      case 'terminal_execute':
      case 'terminal_hands':
        return {
          icon: <Terminal size={14} className="text-cyan-400" />,
          title: data.command ? `$ ${data.command}` : 'Terminal Execution',
          subtitle: data.runtime ? `Runtime: ${data.runtime}` : 'PowerShell',
          badge: exitCode === 0 ? 'exit 0' : `exit ${exitCode}`,
        };
      case 'read_file':
        return {
          icon: <FileCode size={14} className="text-purple-400" />,
          title: data.file_path ? `Read ${data.file_path}` : 'File Inspection',
          subtitle: data.line_count ? `${data.line_count} lines (${data.offset_line || 1}..)` : 'Workspace File',
          badge: 'read',
        };
      case 'write_file':
        return {
          icon: <FileText size={14} className="text-emerald-400" />,
          title: data.file_path ? `Write ${data.file_path}` : 'File Generation',
          subtitle: data.bytes_written ? `${data.bytes_written} bytes written` : 'Atomic write',
          badge: 'written',
        };
      case 'edit_file':
        return {
          icon: <FileCode size={14} className="text-amber-400" />,
          title: data.file_path ? `Patch ${data.file_path}` : 'Surgical Patch',
          subtitle: data.occurrences_replaced ? `${data.occurrences_replaced} replacement(s)` : 'AST match',
          badge: 'patched',
        };
      case 'list_directory':
        return {
          icon: <Folder size={14} className="text-blue-400" />,
          title: data.directory ? `ls ${data.directory}` : 'Directory Index',
          subtitle: `${data.count || (data.entries || []).length} entries`,
          badge: 'indexed',
        };
      case 'search_codebase':
        return {
          icon: <Search size={14} className="text-pink-400" />,
          title: data.query ? `grep "${data.query}"` : 'Codebase Search',
          subtitle: `${data.count || (data.matches || []).length} matches`,
          badge: 'search',
        };
      case 'desktop_action':
      case 'computer_operator':
        return {
          icon: <Monitor size={14} className="text-emerald-400" />,
          title: data.action ? `Desktop: ${data.action}` : 'OS Computer Operator',
          subtitle: data.target || data.active_window || 'Win32 System Active',
          badge: 'actuated',
        };
      case 'browser_action':
        return {
          icon: <Globe size={14} className="text-sky-400" />,
          title: data.url ? `Browser: ${data.action || 'inspect'} ${data.url}` : 'Browser CDP Automation',
          subtitle: data.title || 'Playwright Headless Chrome',
          badge: 'verified',
        };
      default:
        return {
          icon: <Cpu size={14} className="text-indigo-400" />,
          title: toolName.replace(/_/g, ' '),
          subtitle: 'Autonomous System Tool',
          badge: isError ? 'failed' : 'completed',
        };
    }
  };

  const header = renderToolHeader();

  // Extract content for collapsible viewer
  let viewerContent = '';
  if (data.stdout || data.stderr) {
    viewerContent = [data.stdout, data.stderr ? `[stderr]\n${data.stderr}` : ''].filter(Boolean).join('\n\n');
  } else if (data.diff) {
    viewerContent = data.diff;
  } else if (data.content) {
    viewerContent = data.content;
  } else if (data.entries && Array.isArray(data.entries)) {
    viewerContent = data.entries.map((e: any) => `${e.type === 'directory' ? '📁' : '📄'} ${e.name} ${e.size_bytes ? `(${e.size_bytes}B)` : ''}`).join('\n');
  } else if (data.matches && Array.isArray(data.matches)) {
    viewerContent = data.matches.map((m: any) => `${m.file}:${m.line}  ${m.content}`).join('\n');
  } else if (data.error) {
    viewerContent = String(data.error);
  } else {
    viewerContent = JSON.stringify(data, null, 2);
  }

  const isDiff = Boolean(data.diff);

  return (
    <div
      style={{
        marginTop: 10,
        marginBottom: 8,
        borderRadius: 12,
        overflow: 'hidden',
        border: isError ? '1px solid rgba(244, 63, 94, 0.4)' : '1px solid rgba(99, 102, 241, 0.28)',
        background: 'linear-gradient(135deg, rgba(13, 17, 28, 0.96) 0%, rgba(8, 10, 18, 0.98) 100%)',
        boxShadow: '0 4px 20px rgba(0, 0, 0, 0.4)',
        fontFamily: 'Inter, system-ui, sans-serif',
      }}
    >
      {/* ── Top Bar ────────────────────────────────────────── */}
      <div
        onClick={() => setExpanded(!expanded)}
        style={{
          padding: '9px 14px',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          cursor: 'pointer',
          background: 'rgba(255, 255, 255, 0.02)',
          userSelect: 'none',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 9, minWidth: 0, flex: 1 }}>
          <div
            style={{
              padding: 5,
              borderRadius: 6,
              background: 'rgba(255, 255, 255, 0.05)',
              display: 'flex',
              alignItems: 'center',
              justifyContent: 'center',
            }}
          >
            {header.icon}
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', minWidth: 0, overflow: 'hidden' }}>
            <span
              style={{
                fontSize: 12,
                fontWeight: 700,
                color: '#f8fafc',
                whiteSpace: 'nowrap',
                overflow: 'hidden',
                textOverflow: 'ellipsis',
                fontFamily: 'monospace',
              }}
            >
              {header.title}
            </span>
            <span style={{ fontSize: 10.5, color: '#94a3b8' }}>
              {header.subtitle}
            </span>
          </div>
        </div>

        <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginLeft: 12 }}>
          {durationMs !== undefined && (
            <span
              style={{
                fontSize: 10,
                color: '#64748b',
                display: 'inline-flex',
                alignItems: 'center',
                gap: 3,
                fontFamily: 'monospace',
              }}
            >
              <Clock size={10} />
              {durationMs}ms
            </span>
          )}

          <span
            style={{
              fontSize: 10,
              padding: '2px 7px',
              borderRadius: 6,
              background: isError ? 'rgba(244, 63, 94, 0.15)' : 'rgba(16, 185, 129, 0.15)',
              color: isError ? '#f43f5e' : '#34d399',
              fontWeight: 650,
              display: 'flex',
              alignItems: 'center',
              gap: 4,
              fontFamily: 'monospace',
              border: isError ? '1px solid rgba(244, 63, 94, 0.3)' : '1px solid rgba(16, 185, 129, 0.25)',
            }}
          >
            {isError ? <AlertCircle size={10} /> : <CheckCircle2 size={10} />}
            {header.badge}
          </span>

          <span style={{ color: '#64748b', display: 'flex', alignItems: 'center' }}>
            {expanded ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
          </span>
        </div>
      </div>

      {/* ── Expandable Body ──────────────────────────────────── */}
      {expanded && (
        <div
          style={{
            borderTop: '1px solid rgba(255, 255, 255, 0.06)',
            background: 'rgba(4, 6, 12, 0.85)',
            padding: '10px 14px',
            position: 'relative',
          }}
        >
          <div style={{ display: 'flex', justifyContent: 'flex-end', marginBottom: 6 }}>
            <button
              type="button"
              onClick={(e) => {
                e.stopPropagation();
                handleCopy(viewerContent);
              }}
              style={{
                background: 'rgba(255, 255, 255, 0.05)',
                border: '1px solid rgba(255, 255, 255, 0.1)',
                borderRadius: 5,
                color: '#cbd5e1',
                padding: '3px 8px',
                fontSize: 10,
                cursor: 'pointer',
                display: 'inline-flex',
                alignItems: 'center',
                gap: 4,
              }}
            >
              {copied ? <Check size={11} color="#34d399" /> : <Copy size={11} />}
              <span>{copied ? 'Copied' : 'Copy output'}</span>
            </button>
          </div>

          <div
            style={{
              maxHeight: 260,
              overflowY: 'auto',
              fontFamily: 'Consolas, "Fira Code", monospace',
              fontSize: 11,
              lineHeight: 1.5,
              color: isError ? '#fda4af' : '#cbd5e1',
              whiteSpace: 'pre-wrap',
              wordBreak: 'break-all',
              padding: '6px 8px',
              borderRadius: 6,
              background: 'rgba(0, 0, 0, 0.4)',
            }}
          >
            {isDiff ? (
              viewerContent.split('\n').map((line, i) => {
                const isAdd = line.startsWith('+') && !line.startsWith('+++');
                const isDel = line.startsWith('-') && !line.startsWith('---');
                return (
                  <div
                    key={i}
                    style={{
                      color: isAdd ? '#34d399' : isDel ? '#f43f5e' : '#94a3b8',
                      background: isAdd ? 'rgba(52, 211, 153, 0.1)' : isDel ? 'rgba(244, 63, 94, 0.1)' : 'transparent',
                    }}
                  >
                    {line}
                  </div>
                );
              })
            ) : (
              viewerContent
            )}
          </div>
        </div>
      )}
    </div>
  );
};
