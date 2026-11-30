import React, { memo, useEffect, useRef, useState, useDeferredValue, type ReactNode } from "react";
import Markdown, { type Components, defaultUrlTransform } from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import rehypeHighlight from "rehype-highlight";
import "katex/dist/katex.min.css";
import { MermaidDiagram } from "./MermaidDiagram";
import { LiveArtifactPreview } from "./LiveArtifactPreview";
import "./ResponseMarkdown.css";

/** No raw HTML or executable URL protocols may enter a conversation surface. */
export function responseUrlTransform(url: string): string {
  const safe = defaultUrlTransform(url);
  if (!safe || /[\u0000-\u0020\u007f]/.test(safe) || /^(?:\/\/|\\)/.test(safe)) return "";
  return /^(?:https?:|mailto:|#|\/)/i.test(safe) || !/^[a-z][a-z\d+.-]*:/i.test(safe) ? safe : "";
}

function extractPlainText(node: ReactNode): string {
  if (typeof node === "string" || typeof node === "number") return String(node);
  if (Array.isArray(node)) return node.map(extractPlainText).join("");
  if (React.isValidElement(node)) {
    return extractPlainText((node.props as { children?: ReactNode })?.children);
  }
  return "";
}

function CodeBlock({ children }: { children?: ReactNode }) {
  const block = useRef<HTMLPreElement>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const [copyState, setCopyState] = useState<"idle" | "copied" | "failed">("idle");

  let detectedLang = "Code";
  if (React.isValidElement(children)) {
    const childClass = (children.props as any)?.className || "";
    const match = /language-([\w-]+)/.exec(childClass);
    if (match) detectedLang = match[1].toUpperCase();
  }

  const rawText = extractPlainText(children).replace(/\n$/, "");
  const lineCount = Math.max(1, rawText ? rawText.split("\n").length : 1);

  useEffect(() => () => { if (timer.current) clearTimeout(timer.current); }, []);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(block.current?.textContent ?? "");
      setCopyState("copied");
    } catch {
      setCopyState("failed");
    }
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => setCopyState("idle"), 2000);
  };
  return (
    <div className="response-code-block">
      <div className="response-code-toolbar">
        <span className="font-mono text-[11px] font-semibold tracking-wider text-pink-400">{detectedLang}</span>
        <button type="button" onClick={() => void copy()} aria-label="Copy code">
          {copyState === "copied" ? "Copied!" : copyState === "failed" ? "Copy failed — retry" : "Copy code"}
        </button>
        <span className="response-sr-only" role="status">{copyState === "copied" ? "Code copied" : copyState === "failed" ? "Unable to copy code" : ""}</span>
      </div>
      <div className="response-code-body">
        <div className="response-code-gutter" aria-hidden="true">
          {Array.from({ length: lineCount }, (_, idx) => (
            <span key={idx}>{idx + 1}</span>
          ))}
        </div>
        <pre ref={block} tabIndex={0} aria-label="Code block">{children}</pre>
      </div>
    </div>
  );
}

const components: Components = {
  pre: ({ children }) => {
    if (React.isValidElement(children)) {
      const childProps = children.props as any;
      const childClass = childProps?.className || "";
      if (
        childClass.includes("language-mermaid") ||
        childClass.includes("language-html") ||
        childClass.includes("language-svg") ||
        childClass.includes("language-hina-diagnostics")
      ) {
        return <>{children}</>;
      }
    }
    return <CodeBlock>{children}</CodeBlock>;
  },
  code: ({ className, children, ...props }) => {
    const match = /language-([\w-]+)/.exec(className || "");
    const lang = match ? match[1].toLowerCase() : "";

    // These languages are excluded from highlighting, so children is still a plain string.
    if (lang === "hina-diagnostics") {
      const body = extractPlainText(children).replace(/\n$/, "");
      const stepsMatch = /Executed Steps \((\d+)\)/i.exec(body);
      const summaryLabel = stepsMatch
        ? `Worked · ${stepsMatch[1]} step${stepsMatch[1] === "1" ? "" : "s"} & verification trace`
        : "Execution diagnostics & verification trace";
      return (
        <details className="hinaa-diagnostics" data-testid="hina-diagnostics-drawer">
          <summary>{summaryLabel}</summary>
          <pre className="hinaa-diagnostics__body">{body}</pre>
        </details>
      );
    }
    if (lang === "mermaid") {
      return <MermaidDiagram code={String(children).replace(/\n$/, "")} />;
    }
    if (lang === "html" || lang === "svg") {
      return <LiveArtifactPreview code={String(children).replace(/\n$/, "")} language={lang} />;
    }
    return <code className={className} {...props}>{children}</code>;
  },
  table: ({ children }) => <div className="response-table-scroll" role="region" aria-label="Response table" tabIndex={0}><table>{children}</table></div>,
  a: ({ href, children }) => {
    if (!href) return <span>{children}</span>;
    const labelText = Array.isArray(children)
      ? children.map((c) => (typeof c === "string" ? c : "")).join("")
      : typeof children === "string"
        ? children
        : "";
    const isVideoAsset =
      /^\/(?:api\/)?v1\/creative\/assets\/[^/\s]+\/download/.test(href) &&
      (/mp4|video|animation|play/i.test(labelText) || /\bmp4\b/i.test(href));
    if (isVideoAsset) {
      return (
        <span className="my-2 block overflow-hidden rounded-xl border border-black/10 bg-black/90 p-2 dark:border-white/15">
          <video
            src={href}
            controls
            playsInline
            preload="metadata"
            className="block max-h-96 w-full rounded-lg bg-black"
          />
          <span className="mt-1.5 flex items-center justify-between px-1 text-xs">
            <a href={href} target="_blank" rel="noopener noreferrer">
              {children}
            </a>
          </span>
        </span>
      );
    }
    const isLocalPreviewable =
      /^\/(?:api\/)?v1\/workspace\/preview\//.test(href) ||
      /^\/(?:api\/)?v1\/generated-docs\/[^/\s]+(?:\?inline=1|\/preview)/.test(href);
    if (isLocalPreviewable) {
      return (
        <span className="inline-flex flex-wrap items-center gap-1.5">
          <a href={href} target="_blank" rel="noopener noreferrer">
            {children}
          </a>
          <button
            type="button"
            onClick={() => {
              window.dispatchEvent(
                new CustomEvent("hinaa:open-side-preview", {
                  detail: {
                    url: href,
                    title: labelText || "Live Preview",
                  },
                }),
              );
            }}
            className="hidden md:inline-flex items-center rounded-md border border-cyan-500/40 bg-cyan-500/10 px-2 py-0.5 text-[11px] font-semibold text-cyan-400 hover:bg-cyan-500/20"
          >
            Side Preview ↗
          </button>
        </span>
      );
    }
    return (
      <a href={href} target={href.startsWith("#") ? undefined : "_blank"} rel="noopener noreferrer">
        {children}
      </a>
    );
  },
  // Model-authored image URLs remain explicit links; artifacts use the protected artifact UI.
  img: ({ src, alt }) => typeof src === "string" && src ? <a href={src} target="_blank" rel="noopener noreferrer">{alt || "View image"}</a> : <span>{alt}</span>,
};

/**
 * Progressive streaming render: while a document is mid-generation, an open
 * code fence would otherwise dump the entire remaining tail as raw text until
 * the fence closes. Closing unclosed fences at DISPLAY time keeps long
 * documents rendering as real Markdown live, byte-for-byte identical once the
 * stream completes (final render never uses this).
 */
function closeStreamingFences(text: string): string {
  const fenceMatches = text.match(/^(```|~~~)/gm);
  if (!fenceMatches || fenceMatches.length % 2 === 0) return text;
  return `${text}\n\`\`\``;
}

/**
 * Single-dollar inline math stays enabled (`$x^2$` is how models write math), but
 * remark-math has no Pandoc-style rule, so "costs $5 and $10" would become math.
 * Escape a `$` that opens a bare number token (outside code) so currency stays text.
 */
const CODE_SPANS = /(^(?:```|~~~)[^\n]*\n[\s\S]*?(?:^(?:```|~~~)[^\n]*$|(?![\s\S]))|`[^`\n]*`)/gm;
const CURRENCY_DOLLAR = /(?<![\\$\w])\$(?=\d[\d,]*(?:\.\d+)?(?:[\s.,;:!?)]|$))/g;
export function protectCurrencyDollars(text: string): string {
  if (!text.includes("$")) return text;
  return text.split(CODE_SPANS).map((part, i) => (i % 2 ? part : part.replace(CURRENCY_DOLLAR, "\\$"))).join("");
}

/**
 * Many models write LaTeX as \( … \) and \[ … \], which Markdown would render as
 * literal parentheses. Convert them (outside code) to the $ / $$ forms remark-math reads.
 * Display math must sit on its own lines so escaped brackets in prose (a\[0\]) are untouched.
 */
const DISPLAY_MATH = /^[ \t]*\\\[([\s\S]+?)\\\][ \t]*$/gm;
const INLINE_MATH = /\\\((.+?)\\\)/g;
export function normalizeMathDelimiters(text: string): string {
  if (!text.includes("\\(") && !text.includes("\\[")) return text;
  return text
    .split(CODE_SPANS)
    .map((part, i) =>
      i % 2 ? part : part.replace(DISPLAY_MATH, (_m, body: string) => `$$\n${body.trim()}\n$$`).replace(INLINE_MATH, (_m, body: string) => `$${body.trim()}$`),
    )
    .join("");
}

const REMARK_PLUGINS = [remarkGfm, remarkMath];
// Math runs first so ```math fences are rendered by KaTeX, not highlighted. KaTeX never throws
// (errors render inline in errorColor), which keeps partial `$$` blocks safe while streaming.
// highlight.js: common subset only; diagram/artifact fences stay plain for their dedicated renderers.
const REHYPE_PLUGINS: NonNullable<React.ComponentProps<typeof Markdown>["rehypePlugins"]> = [
  [rehypeKatex, { errorColor: "#e11d74" }],
  [rehypeHighlight, { plainText: ["mermaid", "html", "svg", "hina-diagnostics"] }],
];

/** CommonMark parses unfinished fences without dropping the final streamed line. */
export const ResponseMarkdown = memo(function ResponseMarkdown({ text, streaming }: { text: string; streaming?: boolean }) {
  // Defer markdown re-parsing during rapid streaming so scroll/input stay responsive
  const deferredText = useDeferredValue(text);
  const prevStreaming = useRef(Boolean(streaming));
  const [justFinished, setJustFinished] = useState(false);

  useEffect(() => {
    if (prevStreaming.current && !streaming) {
      setJustFinished(true);
      const t = setTimeout(() => setJustFinished(false), 420);
      prevStreaming.current = false;
      return () => clearTimeout(t);
    }
    prevStreaming.current = Boolean(streaming);
    return undefined;
  }, [streaming]);

  // Currency is protected first so converted \( … \) math is never mistaken for a price.
  const display = normalizeMathDelimiters(protectCurrencyDollars(streaming ? closeStreamingFences(deferredText) : deferredText));
  return (
    <div
      className="response-markdown"
      data-streaming={streaming ? "true" : undefined}
      data-just-finished={!streaming && justFinished ? "true" : undefined}
    >
      <Markdown remarkPlugins={REMARK_PLUGINS} rehypePlugins={REHYPE_PLUGINS} skipHtml urlTransform={responseUrlTransform} components={components}>{display}</Markdown>
    </div>
  );
});
