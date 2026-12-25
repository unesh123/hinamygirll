import { useState } from 'react';
import { Check, Copy, Download } from 'lucide-react';
import { highlight } from '@/lib/highlight';

const EXT: Record<string, string> = { ts: 'ts', tsx: 'tsx', js: 'js', jsx: 'jsx', html: 'html', css: 'css', python: 'py', py: 'py', json: 'json', bash: 'sh', sh: 'sh', sql: 'sql' };

export default function CodeBlock({ code, lang }: { code: string; lang: string }) {
  const [copied, setCopied] = useState(false);
  const copy = async () => {
    await navigator.clipboard.writeText(code);
    setCopied(true);
    setTimeout(() => setCopied(false), 1400);
  };
  const download = () => {
    const url = URL.createObjectURL(new Blob([code], { type: 'text/plain' }));
    const a = document.createElement('a');
    a.href = url;
    a.download = `hina-snippet.${EXT[lang] ?? 'txt'}`;
    a.click();
    URL.revokeObjectURL(url);
  };
  return (
    <div className="hairline my-3 overflow-hidden rounded-lg border bg-bg">
      <div className="hairline flex items-center justify-between border-b px-3 py-1.5">
        <span className="label-mono">{lang || 'text'}</span>
        <div className="flex items-center gap-1">
          <button onClick={download} className="btn-ghost !px-1.5 !py-1" aria-label="Download code">
            <Download size={13} />
          </button>
          <button onClick={copy} className="btn-ghost !px-1.5 !py-1 text-xs" aria-label="Copy code">
            {copied ? <Check size={13} className="text-ok" /> : <Copy size={13} />}
          </button>
        </div>
      </div>
      <pre className="scroll-thin overflow-x-auto p-3 font-mono text-[12.5px] leading-[1.6] text-ink/90">
        <code>{highlight(code, lang)}</code>
      </pre>
    </div>
  );
}
