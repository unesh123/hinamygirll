import type { ReactNode } from 'react';

const KW =
  /\b(const|let|var|function|return|if|else|for|while|import|from|export|default|class|extends|new|async|await|try|catch|throw|type|interface|def|lambda|in|of|true|false|null|undefined|None|True|False|self|this|public|private|static|void|int|string|bool|select|from|where|insert|update|create|table)\b/;

const TOKEN =
  /(\/\*[\s\S]*?\*\/|\/\/[^\n]*|<!--[\s\S]*?-->|#[^\n]*)|("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|`(?:\\.|[^`\\])*`)|(\b\d+(?:\.\d+)?\b)|(<\/?[A-Za-z][\w-]*|\/?>)|(\b[A-Za-z_$][\w$]*\b)/g;

const CSS_TOKEN = /(\/\*[\s\S]*?\*\/)|("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')|(#[0-9a-fA-F]{3,8}\b|-?\b\d+(?:\.\d+)?(?:px|rem|em|%|vh|vw|s|ms|deg|fr)?)|(@[\w-]+|[.#]?[A-Za-z_-][\w-]*(?=\s*[{,:]\s*[^;]*\{)|[.#][A-Za-z_-][\w-]*)|([A-Za-z-]+)(?=\s*:)/g;

function highlightCss(code: string): ReactNode[] {
  const out: ReactNode[] = [];
  let last = 0;
  let i = 0;
  for (const m of code.matchAll(CSS_TOKEN)) {
    const idx = m.index ?? 0;
    if (idx > last) out.push(code.slice(last, idx));
    const [tok, comment, str, num, sel, prop] = m;
    const cls = comment ? 'text-faint italic' : str ? 'text-ok' : num ? 'text-warn' : sel ? 'text-cyan' : prop ? 'text-accent' : '';
    out.push(cls ? <span key={i++} className={cls}>{tok}</span> : tok);
    last = idx + tok.length;
  }
  if (last < code.length) out.push(code.slice(last));
  return out;
}

export function highlight(code: string, lang: string): ReactNode[] {
  if (lang === 'css') return highlightCss(code);
  const hashComments = ['py', 'python', 'sh', 'bash', 'shell', 'yaml', 'yml', 'toml', 'rb'].includes(lang);
  const out: ReactNode[] = [];
  let last = 0;
  let i = 0;
  for (const m of code.matchAll(TOKEN)) {
    const idx = m.index ?? 0;
    if (idx > last) out.push(code.slice(last, idx));
    const [tok, comment, str, num, tag, word] = m;
    if (comment?.startsWith('#') && !hashComments) {
      // '#' is not a comment here (CSS colours, JS private fields): emit '#' and rescan the rest
      out.push('#');
      out.push(...highlight(comment.slice(1), lang).map((n, j) => (typeof n === 'string' ? n : <span key={`h${i}-${j}`}>{n}</span>)));
      i++;
      last = idx + tok.length;
      continue;
    }
    let cls = '';
    if (comment) cls = 'text-faint italic';
    else if (str) cls = 'text-ok';
    else if (num) cls = 'text-warn';
    else if (tag) cls = 'text-cyan';
    else if (word && KW.test(word)) cls = 'text-accent';
    else if (word && code[idx + word.length] === '(') cls = 'text-violet';
    out.push(cls ? <span key={i++} className={cls}>{tok}</span> : tok);
    last = idx + tok.length;
  }
  if (last < code.length) out.push(code.slice(last));
  return out;
}
