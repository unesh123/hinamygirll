import { useLayoutEffect, useMemo, useRef } from 'react';
import { highlight } from '@/lib/highlight';
import type { Lang } from '@/build/model';

interface Props {
  value: string;
  lang: Lang;
  onChange: (value: string) => void;
  onRun: () => void;
  onUndo: () => void;
  onRedo: () => void;
  onCursor: (line: number, col: number) => void;
}

const INDENT = '  ';
const COMMENT: Record<Lang, [string, string]> = { js: ['// ', ''], css: ['/* ', ' */'], html: ['<!-- ', ' -->'] };

export default function CodeEditor({ value, lang, onChange, onRun, onUndo, onRedo, onCursor }: Props) {
  const ta = useRef<HTMLTextAreaElement>(null);
  const pre = useRef<HTMLPreElement>(null);
  const gutter = useRef<HTMLDivElement>(null);
  const pending = useRef<[number, number] | null>(null);

  const lineCount = useMemo(() => value.split('\n').length, [value]);
  const tokens = useMemo(() => highlight(`${value}\n`, lang), [value, lang]);

  useLayoutEffect(() => {
    if (pending.current && ta.current) {
      ta.current.setSelectionRange(...pending.current);
      pending.current = null;
    }
  });

  const sync = () => {
    const t = ta.current;
    if (!t) return;
    if (pre.current) {
      pre.current.scrollTop = t.scrollTop;
      pre.current.scrollLeft = t.scrollLeft;
    }
    if (gutter.current) gutter.current.scrollTop = t.scrollTop;
  };

  const report = () => {
    const t = ta.current;
    if (!t) return;
    const before = t.value.slice(0, t.selectionStart);
    const line = before.split('\n').length;
    onCursor(line, t.selectionStart - before.lastIndexOf('\n'));
  };

  const edit = (next: string, selStart: number, selEnd = selStart) => {
    pending.current = [selStart, selEnd];
    onChange(next);
  };

  const transformLines = (fn: (lines: string[]) => string[]) => {
    const t = ta.current!;
    const { selectionStart: s, selectionEnd: e } = t;
    const start = value.lastIndexOf('\n', s - 1) + 1;
    const endNl = value.indexOf('\n', e - (e > s && value[e - 1] === '\n' ? 1 : 0));
    const end = endNl < 0 ? value.length : endNl;
    const block = fn(value.slice(start, end).split('\n')).join('\n');
    edit(value.slice(0, start) + block + value.slice(end), start, start + block.length);
  };

  const onKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    const t = e.currentTarget;
    const { selectionStart: s, selectionEnd: en } = t;
    const mod = e.metaKey || e.ctrlKey;
    const k = e.key.toLowerCase();

    if (mod && (k === 's' || k === 'enter')) {
      e.preventDefault();
      onRun();
    } else if (mod && k === 'z') {
      e.preventDefault();
      if (e.shiftKey) onRedo();
      else onUndo();
    } else if (mod && k === 'y') {
      e.preventDefault();
      onRedo();
    } else if (mod && k === '/') {
      e.preventDefault();
      const [open, close] = COMMENT[lang];
      transformLines((lines) => {
        const all = lines.filter((l) => l.trim()).every((l) => l.trimStart().startsWith(open.trim()));
        return lines.map((l) => {
          if (!l.trim()) return l;
          const pad = l.match(/^\s*/)![0];
          const body = l.slice(pad.length);
          if (all) return pad + body.replace(open.trim(), '').replace(/^ /, '').replace(close.trim() ? new RegExp(`\\s?${close.trim().replace(/[*/]/g, '\\$&')}$`) : /$^/, '');
          return pad + open + body + close;
        });
      });
    } else if (e.key === 'Tab') {
      e.preventDefault();
      if (s === en && !e.shiftKey) edit(value.slice(0, s) + INDENT + value.slice(en), s + INDENT.length);
      else transformLines((lines) => lines.map((l) => (e.shiftKey ? l.replace(/^ {1,2}/, '') : INDENT + l)));
    } else if (e.key === 'Enter' && !mod) {
      e.preventDefault();
      const lineStart = value.lastIndexOf('\n', s - 1) + 1;
      const pad = value.slice(lineStart, s).match(/^\s*/)![0];
      const prev = value[s - 1];
      const nextCh = value[en];
      const opens = prev === '{' || prev === '[' || prev === '(' || (lang === 'html' && prev === '>' && !/<\/[^>]*>$|\/>$/.test(value.slice(lineStart, s)));
      const pairs = (prev === '{' && nextCh === '}') || (prev === '[' && nextCh === ']') || (prev === '(' && nextCh === ')') || (prev === '>' && value.slice(en, en + 2) === '</');
      const ins = opens ? `\n${pad}${INDENT}` : `\n${pad}`;
      const tail = opens && pairs ? `\n${pad}` : '';
      edit(value.slice(0, s) + ins + tail + value.slice(en), s + ins.length);
    }
  };

  return (
    <div className="relative flex min-h-0 flex-1 overflow-hidden bg-bg font-mono text-[13px] leading-5">
      <div ref={gutter} aria-hidden className="hairline w-12 shrink-0 select-none overflow-hidden border-r py-3 pr-3 text-right text-faint/70">
        {Array.from({ length: lineCount }, (_, i) => (
          <div key={i}>{i + 1}</div>
        ))}
        <div className="h-24" />
      </div>
      <div className="relative min-w-0 flex-1">
        <pre ref={pre} aria-hidden className="pointer-events-none absolute inset-0 m-0 overflow-hidden whitespace-pre p-3 pb-24 text-ink/90">
          <code>{tokens}</code>
        </pre>
        <textarea
          ref={ta}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          onKeyDown={onKeyDown}
          onScroll={sync}
          onSelect={report}
          onKeyUp={report}
          onClick={report}
          wrap="off"
          spellCheck={false}
          autoCapitalize="off"
          autoCorrect="off"
          aria-label="Code editor"
          className="scroll-thin absolute inset-0 h-full w-full resize-none overflow-auto whitespace-pre bg-transparent p-3 pb-24 text-transparent caret-accent outline-none selection:bg-accent/25"
        />
      </div>
    </div>
  );
}
