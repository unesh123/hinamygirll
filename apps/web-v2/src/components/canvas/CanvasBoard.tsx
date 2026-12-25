import { useCallback, useEffect, useRef, useState, type PointerEvent as RPointerEvent } from 'react';
import { History, Loader2, Maximize2, Minus, Play, Plus, RotateCcw, Square } from 'lucide-react';
import NodeInspector from '@/components/canvas/NodeInspector';
import RunPanel from '@/components/canvas/RunPanel';
import { NODE_META } from '@/components/canvas/nodeMeta';
import { hasInput, hasOutput, isWorkflow, makeNode, newId, NODE_DEFS, NODE_KINDS, starterWorkflow, summary, type Branch, type NodeKind, type StepStatus, type WfNode, type Workflow } from '@/canvas/workflow';
import { WORKFLOW_KEY, type WorkflowRunner } from '@/hooks/useWorkflowRunner';
import { load, save } from '@/lib/storage';

type Drag =
  | { type: 'pan'; sx: number; sy: number; ox: number; oy: number }
  | { type: 'node'; id: string; sx: number; sy: number; nx: number; ny: number }
  | { type: 'link'; from: string; branch?: Branch; x: number; y: number };

const NW = 220, NH = 92;
const portY = (n: WfNode, branch?: Branch) => n.y + (n.kind === 'condition' && branch ? (branch === 'true' ? NH * 0.34 : NH * 0.72) : NH / 2);

const curve = (x1: number, y1: number, x2: number, y2: number) => {
  const dx = Math.max(60, Math.abs(x2 - x1) * 0.5);
  return `M${x1},${y1} C${x1 + dx},${y1} ${x2 - dx},${y2} ${x2},${y2}`;
};

const STATUS_RING: Record<StepStatus, string> = {
  running: 'border-accent ring-4 ring-accent/20',
  success: 'border-ok/70',
  error: 'border-err ring-4 ring-err/15',
  skipped: 'opacity-50',
};

export default function CanvasBoard({ runner, onHandoff }: { runner: WorkflowRunner; onHandoff: (target: string, text: string) => void }) {
  const [wf, setWf] = useState<Workflow>(() => {
    const w = load<unknown>(WORKFLOW_KEY, null);
    return isWorkflow(w) ? w : starterWorkflow();
  });
  const [sel, setSel] = useState<string | null>(null);
  const [drag, setDrag] = useState<Drag | null>(null);
  const [runsOpen, setRunsOpen] = useState(false);
  const [addOpen, setAddOpen] = useState(false);
  const surface = useRef<HTMLDivElement>(null);
  const { nodes, edges, view } = wf;

  useEffect(() => {
    const id = setTimeout(() => save(WORKFLOW_KEY, wf), 300);
    return () => clearTimeout(id);
  }, [wf]);

  const toWorld = useCallback(
    (cx: number, cy: number) => {
      const r = surface.current!.getBoundingClientRect();
      return { x: (cx - r.left - view.x) / view.k, y: (cy - r.top - view.y) / view.k };
    },
    [view],
  );

  const zoomAt = useCallback((factor: number, cx?: number, cy?: number) => {
    setWf((b) => {
      const r = surface.current!.getBoundingClientRect();
      const px = (cx ?? r.left + r.width / 2) - r.left, py = (cy ?? r.top + r.height / 2) - r.top;
      const k = Math.min(2, Math.max(0.3, b.view.k * factor));
      const f = k / b.view.k;
      return { ...b, view: { k, x: px - (px - b.view.x) * f, y: py - (py - b.view.y) * f } };
    });
  }, []);

  useEffect(() => {
    const el = surface.current!;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      if (e.ctrlKey || e.metaKey) zoomAt(Math.exp(-e.deltaY * 0.01), e.clientX, e.clientY);
      else setWf((b) => ({ ...b, view: { ...b.view, x: b.view.x - e.deltaX, y: b.view.y - e.deltaY } }));
    };
    el.addEventListener('wheel', onWheel, { passive: false });
    return () => el.removeEventListener('wheel', onWheel);
  }, [zoomAt]);

  const remove = useCallback((id: string) => {
    setWf((b) => ({ ...b, nodes: b.nodes.filter((n) => n.id !== id), edges: b.edges.filter((e) => e.id !== id && e.from !== id && e.to !== id) }));
    setSel(null);
  }, []);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.tagName === 'SELECT') return;
      if ((e.key === 'Delete' || e.key === 'Backspace') && sel) remove(sel);
      if (e.key === 'Escape') {
        setSel(null);
        setAddOpen(false);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [sel, remove]);

  const patchNode = (id: string, patch: Partial<WfNode>) => setWf((b) => ({ ...b, nodes: b.nodes.map((n) => (n.id === id ? { ...n, ...patch } : n)) }));

  const addNode = (kind: NodeKind) => {
    const r = surface.current!.getBoundingClientRect();
    const c = toWorld(r.left + r.width / 2, r.top + r.height / 2);
    const off = (nodes.length % 5) * 24;
    const node = makeNode(kind, c.x - NW / 2 + off, c.y - NH / 2 + off);
    setWf((b) => ({ ...b, nodes: [...b.nodes, node] }));
    setSel(node.id);
    setAddOpen(false);
  };

  const fit = () => {
    if (!nodes.length) return setWf((b) => ({ ...b, view: { x: 40, y: 60, k: 1 } }));
    const r = surface.current!.getBoundingClientRect();
    const minX = Math.min(...nodes.map((n) => n.x)), minY = Math.min(...nodes.map((n) => n.y));
    const maxX = Math.max(...nodes.map((n) => n.x + NW)), maxY = Math.max(...nodes.map((n) => n.y + NH));
    const k = Math.min(1.2, Math.max(0.3, Math.min((r.width - 80) / (maxX - minX), (r.height - 160) / (maxY - minY))));
    setWf((b) => ({ ...b, view: { k, x: (r.width - (maxX - minX) * k) / 2 - minX * k, y: (r.height - (maxY - minY) * k) / 2 - minY * k + 20 } }));
  };

  const onDown = (e: RPointerEvent) => {
    if (e.button !== 0) return;
    const target = (e.target as HTMLElement).closest('[data-role]') as HTMLElement | null;
    const role = target?.dataset.role;
    const id = target?.dataset.id ?? '';
    if (role === 'ui') return;
    surface.current!.setPointerCapture(e.pointerId);
    if (role === 'port') {
      const w = toWorld(e.clientX, e.clientY);
      setDrag({ type: 'link', from: id, branch: (target?.dataset.branch as Branch) || undefined, x: w.x, y: w.y });
    } else if (role === 'node') {
      const n = nodes.find((x) => x.id === id)!;
      setSel(id);
      setRunsOpen(false);
      setDrag({ type: 'node', id, sx: e.clientX, sy: e.clientY, nx: n.x, ny: n.y });
    } else if (role === 'edge') setSel(id);
    else {
      setSel(null);
      setAddOpen(false);
      setDrag({ type: 'pan', sx: e.clientX, sy: e.clientY, ox: view.x, oy: view.y });
    }
  };

  const onMove = (e: RPointerEvent) => {
    if (!drag) return;
    if (drag.type === 'pan') setWf((b) => ({ ...b, view: { ...b.view, x: drag.ox + e.clientX - drag.sx, y: drag.oy + e.clientY - drag.sy } }));
    else if (drag.type === 'node') patchNode(drag.id, { x: drag.nx + (e.clientX - drag.sx) / view.k, y: drag.ny + (e.clientY - drag.sy) / view.k });
    else setDrag({ ...drag, ...toWorld(e.clientX, e.clientY) });
  };

  const onUp = (e: RPointerEvent) => {
    if (drag?.type === 'link') {
      const el = document.elementFromPoint(e.clientX, e.clientY)?.closest('[data-node]') as HTMLElement | null;
      const to = el?.dataset.node;
      const toNode = nodes.find((n) => n.id === to);
      if (to && toNode && hasInput(toNode.kind) && to !== drag.from && !edges.some((x) => x.from === drag.from && x.to === to && x.branch === drag.branch))
        setWf((b) => ({ ...b, edges: [...b.edges, { id: newId(), from: drag.from, to, branch: drag.branch }] }));
    }
    setDrag(null);
  };

  const run = () => {
    setSel(null);
    setRunsOpen(true);
    runner.start(wf, 'manual');
  };

  const byId = new Map(nodes.map((n) => [n.id, n]));
  const grid = 24 * view.k;
  const linkFrom = drag?.type === 'link' ? byId.get(drag.from) : undefined;
  const statuses = new Map(runner.run && runner.run.workflow === wf.name ? runner.run.steps.map((s) => [s.id, s.status]) : []);
  const selNode = sel ? byId.get(sel) : undefined;
  const scheduled = nodes.find((n) => n.kind === 'trigger' && n.config.mode === 'schedule');

  return (
    <div className="relative flex h-full min-h-0 overflow-hidden">
      <div className="relative min-w-0 flex-1">
        <div
          ref={surface}
          onPointerDown={onDown}
          onPointerMove={onMove}
          onPointerUp={onUp}
          className={`absolute inset-0 touch-none select-none ${drag?.type === 'pan' ? 'cursor-grabbing' : 'cursor-grab'}`}
          style={{
            backgroundImage: 'radial-gradient(circle, rgb(var(--line) / 0.14) 1px, transparent 1px)',
            backgroundSize: `${grid}px ${grid}px`,
            backgroundPosition: `${view.x}px ${view.y}px`,
          }}
          aria-label="Workflow canvas"
        >
          <div className="absolute left-0 top-0 origin-top-left" style={{ transform: `translate(${view.x}px, ${view.y}px) scale(${view.k})` }}>
            <svg className="pointer-events-none absolute left-0 top-0 overflow-visible" width="1" height="1" aria-hidden>
              {edges.map((e) => {
                const a = byId.get(e.from), b = byId.get(e.to);
                if (!a || !b) return null;
                const d = curve(a.x + NW, portY(a, e.branch), b.x, b.y + NH / 2);
                const flowing = statuses.get(e.from) === 'success' && statuses.has(e.to) && statuses.get(e.to) !== 'skipped';
                const tone = sel === e.id ? 'stroke-accent' : flowing ? 'stroke-ok' : e.branch === 'true' ? 'stroke-ok/50' : e.branch === 'false' ? 'stroke-err/50' : 'stroke-line/30';
                return (
                  <g key={e.id}>
                    <path d={d} data-role="edge" data-id={e.id} className="pointer-events-auto cursor-pointer" stroke="transparent" strokeWidth={16} fill="none" />
                    <path d={d} fill="none" strokeWidth={sel === e.id || flowing ? 2.5 : 1.5} className={`transition-[stroke] duration-200 ${tone}`} strokeDasharray={sel === e.id ? '6 4' : undefined} />
                    {statuses.get(e.to) === 'running' && <path d={d} fill="none" strokeWidth={2.5} className="stroke-accent" strokeDasharray="4 10" style={{ animation: 'dash 0.6s linear infinite' }} />}
                  </g>
                );
              })}
              {linkFrom && drag?.type === 'link' && <path d={curve(linkFrom.x + NW, portY(linkFrom, drag.branch), drag.x, drag.y)} fill="none" strokeWidth={2} className="stroke-accent" strokeDasharray="5 4" />}
            </svg>

            {nodes.map((n) => {
              const M = NODE_META[n.kind];
              const st = statuses.get(n.id);
              const active = sel === n.id;
              const isNote = n.kind === 'note';
              return (
                <div
                  key={n.id}
                  data-node={n.id}
                  data-role="node"
                  data-id={n.id}
                  className={`absolute flex cursor-move animate-pop flex-col rounded-xl border shadow-[0_8px_30px_-12px_rgb(0_0_0/0.5)] transition-[border-color,box-shadow,opacity] duration-200 ${isNote ? 'border-dashed border-warn/40 bg-warn/[0.06]' : 'bg-surface'} ${st ? STATUS_RING[st] : active ? 'border-accent/70 ring-2 ring-accent/20' : isNote ? '' : 'hairline hover:border-line/30'}`}
                  style={{ left: n.x, top: n.y, width: NW, height: NH }}
                >
                  <div className="flex items-center gap-2 px-3 pt-2.5">
                    <span className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-md ${M.ring}`}>
                      {st === 'running' ? <Loader2 size={12} className="animate-spin text-accent" /> : <M.icon size={12} className={M.tone} />}
                    </span>
                    <span className="min-w-0 flex-1 truncate font-display text-[13px] font-medium tracking-tight text-ink">{n.title}</span>
                    <span className="label-mono !text-[9px]">{NODE_DEFS[n.kind].label}</span>
                  </div>
                  <p className="mx-3 mt-1.5 line-clamp-2 text-[11px] leading-[1.45] text-dim">{summary(n) || <span className="text-faint">Click to configure</span>}</p>
                  {hasInput(n.kind) && <span className="pointer-events-none absolute -left-[6px] top-1/2 h-3 w-3 -translate-y-1/2 rounded-full border-2 border-bg bg-line/40" />}
                  {hasOutput(n.kind) &&
                    (n.kind === 'condition' ? (
                      (['true', 'false'] as Branch[]).map((b) => (
                        <span
                          key={b}
                          data-role="port"
                          data-id={n.id}
                          data-branch={b}
                          title={b === 'true' ? 'Yes path' : 'No path'}
                          className={`absolute -right-[7px] h-3.5 w-3.5 -translate-y-1/2 cursor-crosshair rounded-full border-2 border-bg transition-transform duration-150 hover:scale-125 ${b === 'true' ? 'bg-ok' : 'bg-err'}`}
                          style={{ top: b === 'true' ? '34%' : '72%' }}
                        />
                      ))
                    ) : (
                      <span data-role="port" data-id={n.id} title="Drag to connect" className="absolute -right-[7px] top-1/2 h-3.5 w-3.5 -translate-y-1/2 cursor-crosshair rounded-full border-2 border-bg bg-accent transition-transform duration-150 hover:scale-125" />
                    ))}
                </div>
              );
            })}
          </div>
        </div>

        <div className="pointer-events-none absolute inset-x-3 top-3 flex flex-wrap items-start justify-between gap-2">
          <div data-role="ui" className="hairline pointer-events-auto flex items-center gap-1 rounded-lg border bg-raised/90 p-1 shadow-lg backdrop-blur">
            <input value={wf.name} maxLength={60} onChange={(e) => setWf((b) => ({ ...b, name: e.target.value }))} className="w-40 bg-transparent px-2 font-display text-[13px] font-medium tracking-tight text-ink outline-none sm:w-52" aria-label="Workflow name" />
            <div className="relative">
              <button onClick={() => setAddOpen((v) => !v)} aria-expanded={addOpen} className="btn-ghost !px-2 !py-1 text-xs">
                <Plus size={13} /> Add step
              </button>
              {addOpen && (
                <div className="hairline absolute left-0 top-full z-20 mt-1 w-64 animate-pop rounded-lg border bg-raised p-1 shadow-xl">
                  {NODE_KINDS.map((k) => {
                    const M = NODE_META[k];
                    return (
                      <button key={k} onClick={() => addNode(k)} className="flex w-full items-start gap-2.5 rounded-md px-2 py-1.5 text-left transition-colors duration-[120ms] hover:bg-line/[0.06]">
                        <span className={`mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-md ${M.ring}`}>
                          <M.icon size={12} className={M.tone} />
                        </span>
                        <span className="min-w-0">
                          <span className="block text-xs text-ink">{NODE_DEFS[k].label}</span>
                          <span className="block text-[11px] leading-snug text-faint">{NODE_DEFS[k].desc}</span>
                        </span>
                      </button>
                    );
                  })}
                </div>
              )}
            </div>
            {runner.running ? (
              <button onClick={runner.cancel} className="btn-ghost !py-1 text-xs hover:!text-err">
                <Square size={12} /> Stop
              </button>
            ) : (
              <button onClick={run} className="btn-primary !py-1 text-xs">
                <Play size={12} /> Run
              </button>
            )}
            <button onClick={() => (setRunsOpen((v) => !v), setSel(null))} aria-pressed={runsOpen} className={`btn-ghost !p-1.5 ${runsOpen ? '!text-ink' : ''}`} aria-label="Run history" title="Runs and history">
              <History size={14} />
            </button>
          </div>

          <div data-role="ui" className="hairline pointer-events-auto flex items-center gap-0.5 rounded-lg border bg-raised/90 p-1 shadow-lg backdrop-blur">
            <button className="btn-ghost !p-1.5" onClick={() => zoomAt(1 / 1.2)} aria-label="Zoom out">
              <Minus size={13} />
            </button>
            <span className="w-11 text-center font-mono text-[11px] text-dim">{Math.round(view.k * 100)}%</span>
            <button className="btn-ghost !p-1.5" onClick={() => zoomAt(1.2)} aria-label="Zoom in">
              <Plus size={13} />
            </button>
            <button className="btn-ghost !p-1.5" onClick={fit} aria-label="Fit to screen" title="Fit to screen">
              <Maximize2 size={13} />
            </button>
            <button
              className="btn-ghost !p-1.5"
              onClick={() => {
                if (confirm('Replace this workflow with the starter pipeline?')) setWf(starterWorkflow());
              }}
              aria-label="Reset workflow"
              title="Reset to starter workflow"
            >
              <RotateCcw size={13} />
            </button>
          </div>
        </div>

        {!nodes.length && (
          <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
            <div className="animate-fade text-center">
              <p className="font-display text-lg tracking-tight text-ink">An empty workflow</p>
              <p className="mt-1 text-xs text-dim">Add a Trigger step, then chain AI, web request and transform steps after it.</p>
            </div>
          </div>
        )}

        <p className="pointer-events-none absolute bottom-3 left-3 right-3 text-[11px] text-faint">
          Drag a dot to connect steps. Drag empty space to pan, ⌘/Ctrl + scroll to zoom. Runs keep going while you switch workspaces.
          {scheduled && ` Scheduled every ${scheduled.config.every} min while HINA is open.`}
        </p>
      </div>

      {(selNode || runsOpen) && (
        <div className="hairline absolute inset-y-0 right-0 z-10 w-full max-w-[340px] animate-rise border-l shadow-2xl lg:static lg:shadow-none">
          {selNode ? (
            <NodeInspector key={selNode.id} node={selNode} onChange={(p) => patchNode(selNode.id, p)} onDelete={() => remove(selNode.id)} onClose={() => setSel(null)} />
          ) : (
            <RunPanel runner={runner} onHandoff={onHandoff} onClose={() => setRunsOpen(false)} />
          )}
        </div>
      )}
    </div>
  );
}
