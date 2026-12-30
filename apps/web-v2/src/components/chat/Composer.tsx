import { useEffect, useRef, useState, type KeyboardEvent } from 'react';
import { ArrowUp, Bot, Mic, MicOff, Paperclip, Pause, Play, Square } from 'lucide-react';
import { AttachmentChip, getPendingFile, pendingAttachment, processAttachment, startEagerUpload } from '@/components/chat/attachments';
import ModelPicker from '@/components/chat/ModelPicker';
import type { ProviderStatus } from '@/lib/agent';
import { DEPTH_OPTIONS, getDepthProfile } from '@/lib/depth';
import type { Attachment, Depth } from '@/lib/types';

export interface SlashCommand {
  id: string;
  label: string;
  hint: string;
  takesArg?: boolean;
}

export const SLASH: SlashCommand[] = [
  { id: 'build', label: '/build', hint: 'Build an interactive website or prototype live in Chat', takesArg: true },
  { id: 'forge', label: '/forge', hint: 'Build an interactive multi-page prototype live in Chat', takesArg: true },
  { id: 'site', label: '/site', hint: 'Build and preview a web site directly in Chat', takesArg: true },
  { id: 'motion', label: '/motion', hint: 'Open text as a motion composition', takesArg: true },
  { id: 'cinema', label: '/cinema', hint: 'Open a film brief in HINA Cinema', takesArg: true },
  { id: 'memory', label: '/memory', hint: 'Open Long-Term Memory & Autopilot Hub' },
  { id: 'autopilot', label: '/autopilot', hint: 'Schedule recurring background work' },
  { id: 'persistent', label: '/persistent', hint: '240 steps · checkpointed · best-of-5 · QA 9.5 (high token use)' },
  { id: 'max', label: '/max', hint: '96 steps · best-of-5 · 8 reviews · QA 9.3 (high token use)' },
  { id: 'ultra', label: '/ultra', hint: '48 steps · best-of-3 · 5 reviews · QA 9.0 (high token use)' },
  { id: 'deep', label: '/deep', hint: 'High reasoning · 24 steps · 3 reviews · QA 8.5' },
  { id: 'balanced', label: '/balanced', hint: 'Default · 12 steps · 2 reviews' },
  { id: 'fast', label: '/fast', hint: 'Quick pass · 6 steps · 1 review' },
  { id: 'new', label: '/new', hint: 'Start a new session' },
  { id: 'theme', label: '/theme', hint: 'Toggle light and dark' },
];

const DEPTHS = DEPTH_OPTIONS;

type SpeechCtor = new () => {
  continuous: boolean;
  interimResults: boolean;
  onresult: (e: { results: ArrayLike<ArrayLike<{ transcript: string }> & { isFinal: boolean }> }) => void;
  onend: () => void;
  start: () => void;
  stop: () => void;
};
const Speech: SpeechCtor | undefined =
  typeof window !== 'undefined' ? ((window as unknown as Record<string, SpeechCtor>).SpeechRecognition ?? (window as unknown as Record<string, SpeechCtor>).webkitSpeechRecognition) : undefined;

interface Props {
  streaming: boolean;
  paused?: boolean;
  provider: ProviderStatus;
  model: string;
  setModel: (m: string) => void;
  depth: Depth;
  setDepth: (d: Depth) => void;
  agent: boolean;
  setAgent: (v: boolean) => void;
  onSend: (text: string, attachments: Attachment[]) => void;
  onCommand: (id: string, arg: string) => void;
  onStop: () => void;
  onPause?: () => void;
  onResume?: () => void;
  onSteer?: (text: string) => void;
  seed?: { text: string; n: number };
  large?: boolean;
}

export default function Composer(p: Props) {
  const film = p.provider.provider === 'offline-film';
  const [text, setText] = useState('');
  const [files, setFiles] = useState<Attachment[]>([]);
  const [slashIdx, setSlashIdx] = useState(0);
  const [listening, setListening] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [fileError, setFileError] = useState('');
  const [steerAck, setSteerAck] = useState('');
  const steerTimer = useRef<number | null>(null);
  const ta = useRef<HTMLTextAreaElement>(null);
  const fileInput = useRef<HTMLInputElement>(null);
  const rec = useRef<InstanceType<SpeechCtor> | null>(null);

  useEffect(() => {
    if (p.seed) {
      setText(p.seed.text);
      ta.current?.focus();
    }
  }, [p.seed]);

  useEffect(() => {
    const el = ta.current;
    if (!el) return;
    el.style.height = '0px';
    el.style.height = Math.min(el.scrollHeight, 260) + 'px';
  }, [text]);

  const slashQuery = text.startsWith('/') && !text.includes('\n') ? text.slice(1).split(' ')[0].toLowerCase() : null;
  const slashMatches = slashQuery != null && !text.includes(' ') ? SLASH.filter((c) => c.id.startsWith(slashQuery)) : [];

  const addFiles = async (list: FileList | File[]) => {
    setFileError('');
    const all = Array.from(list);
    if (film && (files.length || all.length !== 1 || !/\.mp4$/i.test(all[0].name) || all[0].size > 200*1024*1024)) {
      setFileError('Choose one MP4 under 200 MiB for local style analysis.');
      return;
    }
    const room = Math.max(0, 8 - files.length);
    if (all.length > room) {
      setFileError(`Only 8 files fit in one message; ${all.slice(room).map((f) => f.name).join(', ')} ${all.length - room > 1 ? 'were' : 'was'} left out.`);
    }
    const picked = all.slice(0, room).map((file) => ({ file, a: pendingAttachment(file) }));
    if (film) picked.forEach(({a}) => { a.role = 'reference'; a.roleGuessed = false; });
    setFiles((f) => [...f, ...picked.map((x) => x.a)]);
    await Promise.all(
      picked.map(({ file, a }) => processAttachment(file, a, (patch) => setFiles((fs) => fs.map((y) => (y.id === a.id ? { ...y, ...patch } : y))))),
    );
  };
  const uploading = files.some((f) => f.progress != null);

  const submit = () => {
    const t = text.trim();
    if (p.streaming) {
      if (t && p.onSteer) {
        p.onSteer(t);
        setText('');
        setSteerAck('Queued for next step');
        if (steerTimer.current) window.clearTimeout(steerTimer.current);
        steerTimer.current = window.setTimeout(() => setSteerAck(''), 4000);
      }
      return;
    }
    const cmd = t.match(/^\/(\w+)\s*(.*)$/s);
    if (cmd && SLASH.some((c) => c.id === cmd[1])) {
      p.onCommand(cmd[1], cmd[2]);
      setText('');
      return;
    }
    if ((!t && !files.length) || uploading) return;
    p.onSend(t, files);
    setText('');
    setFiles([]);
  };

  const onKey = (e: KeyboardEvent<HTMLTextAreaElement>) => {
    if (slashMatches.length) {
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        setSlashIdx((i) => (i + (e.key === 'ArrowDown' ? 1 : -1) + slashMatches.length) % slashMatches.length);
        return;
      }
      if (e.key === 'Tab' || (e.key === 'Enter' && !e.shiftKey)) {
        e.preventDefault();
        const c = slashMatches[slashIdx % slashMatches.length];
        if (c.takesArg) setText(`/${c.id} `);
        else {
          p.onCommand(c.id, '');
          setText('');
        }
        return;
      }
    }
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      submit();
    }
  };

  const toggleVoice = () => {
    if (!Speech) return;
    if (listening) {
      rec.current?.stop();
      return;
    }
    const r = new Speech();
    r.continuous = true;
    r.interimResults = false;
    const start = text;
    let said = '';
    r.onresult = (e) => {
      said = Array.from(e.results).map((res) => res[0].transcript).join(' ');
      setText((start ? start + ' ' : '') + said.trim());
    };
    r.onend = () => setListening(false);
    rec.current = r;
    r.start();
    setListening(true);
  };

  const disabled = p.provider.state === 'unreachable' || p.provider.state === 'not_configured';

  return (
    <div
      className={`hairline relative rounded-2xl border bg-surface shadow-[0_1px_0_rgb(var(--line)/0.04),0_20px_60px_-30px_rgb(0_0_0/0.6)] transition-[border-color,box-shadow] duration-[180ms] focus-within:border-accent/50 ${
        dragging ? '!border-accent' : ''
      }`}
      onDragOver={(e) => {
        e.preventDefault();
        setDragging(true);
      }}
      onDragLeave={() => setDragging(false)}
      onDrop={(e) => {
        e.preventDefault();
        setDragging(false);
        if (e.dataTransfer.files.length) void addFiles(e.dataTransfer.files);
      }}
    >
      {slashMatches.length > 0 && (
        <div role="listbox" className="hairline absolute bottom-full left-0 mb-2 w-80 animate-pop overflow-hidden rounded-xl border bg-raised p-1 shadow-2xl">
          {slashMatches.map((c, i) => (
            <button
              key={c.id}
              role="option"
              aria-selected={i === slashIdx % slashMatches.length}
              onMouseEnter={() => setSlashIdx(i)}
              onClick={() => (c.takesArg ? setText(`/${c.id} `) : (p.onCommand(c.id, ''), setText('')))}
              className={`flex w-full items-baseline gap-3 rounded-lg px-3 py-2 text-left transition-colors duration-[100ms] ${i === slashIdx % slashMatches.length ? 'bg-line/[0.07]' : ''}`}
            >
              <span className="font-mono text-xs text-accent">{c.label}</span>
              <span className="text-xs text-dim">{c.hint}</span>
            </button>
          ))}
        </div>
      )}

      {files.length > 0 && (
        <div className="scroll-thin flex gap-2 overflow-x-auto px-3 pt-3">
          {files.map((f) => (
            <AttachmentChip
              key={f.id}
              a={f}
              onRemove={() => setFiles((x) => x.filter((y) => y.id !== f.id))}
              onRole={film ? undefined : (role) => setFiles((x) => x.map((y) => (y.id === f.id ? { ...y, role, roleGuessed: false } : y)))}
              onRetryUpload={() => {
                const raw = getPendingFile(f.id);
                if (!raw) return;
                void startEagerUpload(f.id, raw, f.kind).catch(() => undefined);
              }}
            />
          ))}
        </div>
      )}

      {film && <div className="px-4 pt-3 text-xs text-dim">Offline · Vertical 2D · 3–15 seconds · Optional MP4 for color and pacing</div>}
      <textarea
        disabled={film && p.streaming}
        ref={ta}
        value={text}
        onChange={(e) => {
          setText(e.target.value);
          setSlashIdx(0);
        }}
        onKeyDown={onKey}
        onPaste={(e) => {
          if (e.clipboardData.files.length) {
            e.preventDefault();
            void addFiles(e.clipboardData.files);
          }
        }}
        rows={1}
        placeholder={
          film ? (p.streaming ? 'Rendering locally…' : 'Try a sunrise, sunset, sea, city, meadow, rain, space or paper collage…')
          : p.streaming
            ? (p.paused ? 'Paused — type to steer or click Resume…' : 'Steer HINA mid-run… (Enter to steer)')
            : p.large
              ? 'Describe an idea, a motion, a film, or a piece of software…'
              : 'Message HINA — type / for commands'
        }
        aria-label="Message HINA"
        className={`scroll-thin block w-full resize-none bg-transparent px-4 pt-4 text-ink outline-none placeholder:text-faint ${p.large ? 'min-h-[72px] text-[16px]' : 'min-h-[52px] text-[15px]'}`}
      />

      {fileError && <div className="px-4 text-xs text-err">{fileError}</div>}
      {steerAck && p.streaming && <div className="px-4 pt-1 text-[11.5px] font-medium text-accent">{steerAck} — HINA will apply it on the next step.</div>}
      {!film && getDepthProfile(p.depth).highCost && (
        <div className="px-4 pt-1 text-[11px] text-amber-400/90">
          {getDepthProfile(p.depth).label}: {getDepthProfile(p.depth).maxSteps} steps · best-of-{getDepthProfile(p.depth).bestOfN} · QA target {getDepthProfile(p.depth).qaTarget}/10 · high token/API usage (Pause/Stop anytime).
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1.5 px-2 pb-2 pt-1">
        <div className="flex min-w-0 flex-1 flex-wrap items-center gap-0.5">
          <input ref={fileInput} type="file" multiple hidden accept="image/*,video/*,audio/*,application/pdf,text/*,.md,.json,.csv,.ts,.tsx,.js,.py,.html,.css" onChange={(e) => e.target.files && void addFiles(e.target.files)} />
          <button className="btn-ghost shrink-0" onClick={() => fileInput.current?.click()} aria-label="Attach files" title="Attach files">
            <Paperclip size={16} />
          </button>
          <button
            className={`btn-ghost shrink-0 ${listening ? '!text-err' : ''}`}
            onClick={toggleVoice}
            disabled={!Speech}
            aria-label={listening ? 'Stop dictation' : 'Start dictation'}
            title={Speech ? 'Voice dictation' : 'Voice dictation is not supported in this browser'}
          >
            {listening ? <MicOff size={16} /> : <Mic size={16} />}
            {listening && <span className="h-1.5 w-1.5 animate-pulseDot rounded-full bg-err" />}
          </button>

          <div className="hairline mx-1 h-4 shrink-0 border-l" />

          {film ? <span className="px-2 text-xs font-medium text-dim">Local film · Spark 1.7B</span> : <>
          <ModelPicker provider={p.provider} model={p.model} setModel={p.setModel} />

          <button
            onClick={() => p.setAgent(!p.agent)}
            aria-pressed={p.agent}
            title={p.agent ? 'Studio Director mode: HINA plans, runs motion/cinema/build tools in parallel, reviews and refines' : 'Turn on Studio Director Agent mode'}
            className={`flex shrink-0 items-center gap-1 rounded-md px-2 py-1 text-xs font-medium transition-colors duration-[120ms] ${p.agent ? 'bg-accent/15 text-accent' : 'text-faint hover:bg-line/[0.05] hover:text-dim'}`}
          >
            <Bot size={13} />
            Agent
          </button>

          <div className="flex flex-wrap items-center gap-0.5 rounded-md bg-line/[0.05] p-0.5" role="radiogroup" aria-label="Response depth">
            {DEPTHS.map((d) => {
              const active = p.depth === d.id;
              const tierCls = active
                ? d.persistent
                  ? 'bg-amber-500/20 text-amber-300 shadow-sm'
                  : d.highCost
                    ? 'bg-accent/20 text-accent shadow-sm'
                    : 'bg-surface text-ink shadow-sm'
                : 'text-faint hover:text-dim';
              return (
                <button
                  key={d.id}
                  role="radio"
                  aria-checked={active}
                  title={d.hint}
                  onClick={() => p.setDepth(d.id)}
                  className={`shrink-0 rounded px-1.5 py-0.5 text-[11px] font-medium transition-colors duration-[120ms] ${tierCls}`}
                >
                  {d.shortLabel}
                </button>
              );
            })}
          </div>
          </>}
        </div>

        {p.streaming ? (
          <div className="flex shrink-0 items-center gap-1.5">
            {p.onSteer && (
              <button
                onClick={submit}
                disabled={!text.trim()}
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-accent/40 bg-accent/15 text-accent transition-[transform,opacity] duration-150 active:scale-90 disabled:opacity-35"
                aria-label="Send steering instruction"
                title="Steer run (Enter)"
              >
                <ArrowUp size={15} strokeWidth={2.25} />
              </button>
            )}
            {(p.onPause || p.onResume) && (
              <button
                onClick={p.paused ? p.onResume : p.onPause}
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full border border-line/20 bg-surface text-ink transition-transform duration-150 hover:border-accent/50 active:scale-90"
                aria-label={p.paused ? 'Resume run' : 'Pause run'}
                title={p.paused ? 'Resume run' : 'Pause run'}
              >
                {p.paused ? <Play size={12} fill="currentColor" /> : <Pause size={12} fill="currentColor" />}
              </button>
            )}
            <button onClick={p.onStop} className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-ink text-bg transition-transform duration-150 active:scale-90" aria-label="Stop generating" title="Stop">
              <Square size={12} fill="currentColor" />
            </button>
          </div>
        ) : (
          <button
            onClick={submit}
            disabled={(disabled && !text.startsWith('/')) || uploading}
            title={uploading ? 'Waiting for files to finish saving' : disabled ? 'No AI provider connected' : 'Send (Enter)'}
            className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-ink text-bg transition-[transform,opacity] duration-150 hover:opacity-90 active:scale-90 disabled:opacity-30"
            aria-label="Send message"
          >
            <ArrowUp size={16} strokeWidth={2.25} />
          </button>
        )}
      </div>
    </div>
  );
}
