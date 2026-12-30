import { memo, type ReactNode } from 'react';
import CodeBlock from '@/components/chat/CodeBlock';
import Chart, { parseChart } from '@/components/chat/Chart';

type Block =
  | { t: 'code'; lang: string; body: string; open: boolean }
  | { t: 'h'; level: number; text: string }
  | { t: 'ul' | 'ol'; items: string[] }
  | { t: 'quote'; text: string }
  | { t: 'table'; head: string[]; rows: string[][] }
  | { t: 'hr' }
  | { t: 'p'; text: string };

const splitRow = (l: string) => l.trim().replace(/^\||\|$/g, '').split('|').map((c) => c.trim());

function parse(src: string): Block[] {
  const lines = src.split('\n');
  const out: Block[] = [];
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    const fence = line.match(/^```\s*([\w+-]*)/);
    if (fence) {
      const body: string[] = [];
      i++;
      while (i < lines.length && !lines[i].startsWith('```')) body.push(lines[i++]);
      const open = i >= lines.length;
      i++;
      out.push({ t: 'code', lang: fence[1].toLowerCase(), body: body.join('\n'), open });
      continue;
    }
    const h = line.match(/^(#{1,4})\s+(.*)/);
    if (h) {
      out.push({ t: 'h', level: h[1].length, text: h[2] });
      i++;
      continue;
    }
    if (/^\s*([-*_])\s*\1\s*\1\s*$/.test(line)) {
      out.push({ t: 'hr' });
      i++;
      continue;
    }
    if (line.trim().startsWith('|') && lines[i + 1]?.match(/^\s*\|?\s*:?-{2,}/)) {
      const head = splitRow(line);
      i += 2;
      const rows: string[][] = [];
      while (i < lines.length && lines[i].trim().startsWith('|')) rows.push(splitRow(lines[i++]));
      out.push({ t: 'table', head, rows });
      continue;
    }
    if (/^\s*[-*+]\s+/.test(line) || /^\s*\d+[.)]\s+/.test(line)) {
      const ordered = /^\s*\d+[.)]\s+/.test(line);
      const items: string[] = [];
      while (i < lines.length && (ordered ? /^\s*\d+[.)]\s+/ : /^\s*[-*+]\s+/).test(lines[i])) {
        items.push(lines[i++].replace(/^\s*([-*+]|\d+[.)])\s+/, ''));
      }
      out.push({ t: ordered ? 'ol' : 'ul', items });
      continue;
    }
    if (line.startsWith('>')) {
      const q: string[] = [];
      while (i < lines.length && lines[i].startsWith('>')) q.push(lines[i++].replace(/^>\s?/, ''));
      out.push({ t: 'quote', text: q.join(' ') });
      continue;
    }
    if (!line.trim()) {
      i++;
      continue;
    }
    const p: string[] = [];
    while (i < lines.length && lines[i].trim() && !/^(```|#{1,4}\s|>|\s*[-*+]\s|\s*\d+[.)]\s|\s*\|)/.test(lines[i])) p.push(lines[i++]);
    if (!p.length) p.push(lines[i++]);
    out.push({ t: 'p', text: p.join(' ') });
  }
  return out;
}

const INLINE = /(`[^`]+`)|(\*\*[^*]+\*\*)|(\*[^*\s][^*]*\*|_[^_\s][^_]*_)|(\[[^\]]+\]\([^)\s]+\))/g;

function inline(text: string): ReactNode[] {
  const out: ReactNode[] = [];
  let last = 0;
  let k = 0;
  for (const m of text.matchAll(INLINE)) {
    const idx = m.index ?? 0;
    if (idx > last) out.push(text.slice(last, idx));
    const [tok, code, bold, em, link] = m;
    if (code) out.push(<code key={k++} className="rounded bg-line/[0.07] px-1 py-px font-mono text-[0.86em] text-cyan">{code.slice(1, -1)}</code>);
    else if (bold) out.push(<strong key={k++} className="font-semibold text-ink">{bold.slice(2, -2)}</strong>);
    else if (em) out.push(<em key={k++}>{em.slice(1, -1)}</em>);
    else if (link) {
      const lm = link.match(/^\[([^\]]+)\]\(([^)]+)\)$/);
      const href = lm?.[2] ?? '';
      out.push(
        /^https?:\/\//i.test(href) ? (
          <a key={k++} href={href} target="_blank" rel="noopener noreferrer" className="text-accent underline decoration-accent/40 underline-offset-2 hover:decoration-accent">
            {lm?.[1]}
          </a>
        ) : (
          lm?.[1] ?? tok
        ),
      );
    }
    last = idx + tok.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

function sanitizeInlineSvg(raw: string): string | null {
  const s = (raw || '').trim();
  if (!/^<svg[\s>]/i.test(s) || !/<\/svg>\s*$/i.test(s)) return null;
  // Strictly strip executable/embedded tags & event handlers before rendering inline diagram.
  const cleaned = s
    .replace(/<(script|foreignObject|iframe|object|embed|style|link)[\s\S]*?<\/\1>/gi, '')
    .replace(/<(script|foreignObject|iframe|object|embed|link)[^>]*\/?>/gi, '')
    .replace(/\son[a-z]+\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)/gi, '')
    .replace(/(?:href|xlink:href)\s*=\s*(?:"\s*javascript:[^"]*"|'\s*javascript:[^']*')/gi, '');
  return cleaned;
}

function Markdown({ text }: { text: string }) {
  const blocks = parse(text);
  return (
    <div className="text-[15px] leading-[1.65] text-ink/90">
      {blocks.map((b, i) => {
        switch (b.t) {
          case 'code': {
            if (b.lang === 'chart' && !b.open) {
              const spec = parseChart(b.body);
              if (spec) return <Chart key={i} spec={spec} />;
            }
            if (b.lang === 'svg' && !b.open) {
              const safeSvg = sanitizeInlineSvg(b.body);
              if (safeSvg) {
                return (
                  <figure key={i} className="hairline my-3 overflow-x-auto rounded-xl border bg-surface/70 p-3" dangerouslySetInnerHTML={{ __html: safeSvg }} />
                );
              }
            }
            return <CodeBlock key={i} code={b.body} lang={b.lang} />;
          }
          case 'h': {
            const cls = ['', 'text-2xl mt-6', 'text-xl mt-5', 'text-base mt-4', 'text-sm mt-3 uppercase tracking-wider text-dim'][b.level];
            return <div key={i} role="heading" aria-level={b.level} className={`font-display font-medium leading-[1.2] tracking-tight text-ink mb-2 first:mt-0 ${cls}`}>{inline(b.text)}</div>;
          }
          case 'ul':
          case 'ol': {
            const Tag = b.t;
            return (
              <Tag key={i} className={`my-2 space-y-1 pl-5 ${b.t === 'ol' ? 'list-decimal marker:font-mono marker:text-xs marker:text-faint' : 'list-disc marker:text-faint'}`}>
                {b.items.map((it, j) => <li key={j}>{inline(it)}</li>)}
              </Tag>
            );
          }
          case 'quote':
            return <blockquote key={i} className="my-3 border-l-2 border-accent/60 pl-4 text-dim">{inline(b.text)}</blockquote>;
          case 'table':
            return (
              <div key={i} className="hairline scroll-thin my-3 overflow-x-auto rounded-lg border">
                <table className="w-full text-left text-sm">
                  <thead>
                    <tr className="hairline border-b">
                      {b.head.map((c, j) => <th key={j} className="px-3 py-2 font-mono text-micro uppercase text-faint">{inline(c)}</th>)}
                    </tr>
                  </thead>
                  <tbody className="divide-hairline divide-y">
                    {b.rows.map((r, j) => (
                      <tr key={j} className="transition-colors duration-[120ms] hover:bg-line/[0.03]">
                        {r.map((c, k) => <td key={k} className="px-3 py-2 align-top">{inline(c)}</td>)}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            );
          case 'hr':
            return <hr key={i} className="hairline my-5" />;
          default:
            return <p key={i} className="my-2 first:mt-0">{inline(b.text)}</p>;
        }
      })}
    </div>
  );
}

export default memo(Markdown);

export function extractCodeBlocks(text: string) {
  return parse(text).filter((b): b is Extract<Block, { t: 'code' }> => b.t === 'code' && !b.open && b.lang !== 'chart');
}
