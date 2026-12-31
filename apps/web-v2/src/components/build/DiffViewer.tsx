import { useMemo, useState } from 'react';
import { FileDiff, RotateCcw } from 'lucide-react';
import type { BuildFile } from '@/build/model';

interface DiffLine {
  kind: 'same' | 'add' | 'del';
  text: string;
  oldNo?: number;
  newNo?: number;
}

function computeLineDiff(before: string, after: string): DiffLine[] {
  const a = before === '' ? [] : before.split('\n');
  const b = after === '' ? [] : after.split('\n');
  const n = a.length;
  const m = b.length;
  // Cap DP table size so huge generated files never freeze the browser.
  if (n * m > 250_000) {
    return [
      ...a.slice(0, 120).map((t, i) => ({ kind: 'del' as const, text: t, oldNo: i + 1 })),
      ...b.slice(0, 120).map((t, i) => ({ kind: 'add' as const, text: t, newNo: i + 1 })),
    ];
  }
  const dp: Uint16Array[] = Array.from({ length: n + 1 }, () => new Uint16Array(m + 1));
  for (let i = n - 1; i >= 0; i--) {
    for (let j = m - 1; j >= 0; j--) {
      dp[i][j] = a[i] === b[j] ? dp[i + 1][j + 1] + 1 : Math.max(dp[i + 1][j], dp[i][j + 1]);
    }
  }
  const out: DiffLine[] = [];
  let i = 0;
  let j = 0;
  while (i < n && j < m) {
    if (a[i] === b[j]) {
      out.push({ kind: 'same', text: a[i], oldNo: i + 1, newNo: j + 1 });
      i++;
      j++;
    } else if (dp[i + 1][j] >= dp[i][j + 1]) {
      out.push({ kind: 'del', text: a[i], oldNo: i + 1 });
      i++;
    } else {
      out.push({ kind: 'add', text: b[j], newNo: j + 1 });
      j++;
    }
  }
  while (i < n) out.push({ kind: 'del', text: a[i], oldNo: ++i });
  while (j < m) out.push({ kind: 'add', text: b[j], newNo: ++j });
  return out;
}

interface Props {
  baseline: BuildFile[];
  current: BuildFile[];
  activePath: string;
  onSelectFile: (path: string) => void;
  onResetBaseline: () => void;
}

export default function DiffViewer({ baseline, current, activePath, onSelectFile, onResetBaseline }: Props) {
  const [onlyChanged, setOnlyChanged] = useState(true);

  const summary = useMemo(() => {
    const baseMap = new Map(baseline.map((f) => [f.path, f.content]));
    const curMap = new Map(current.map((f) => [f.path, f.content]));
    const allPaths = Array.from(new Set([...baseMap.keys(), ...curMap.keys()])).sort();
    return allPaths.map((path) => {
      const before = baseMap.get(path) ?? '';
      const after = curMap.get(path) ?? '';
      const changed = before !== after || baseMap.has(path) !== curMap.has(path);
      const status: 'added' | 'deleted' | 'modified' | 'clean' = !baseMap.has(path)
        ? 'added'
        : !curMap.has(path)
          ? 'deleted'
          : changed
            ? 'modified'
            : 'clean';
      const lines = changed ? computeLineDiff(before, after) : [];
      const adds = lines.filter((l) => l.kind === 'add').length;
      const dels = lines.filter((l) => l.kind === 'del').length;
      return { path, status, changed, adds, dels, lines };
    });
  }, [baseline, current]);

  const changedItems = summary.filter((s) => s.changed);
  const selected = summary.find((s) => s.path === activePath) ?? changedItems[0] ?? summary[0];

  return (
    <div className="flex min-h-0 flex-1 flex-col bg-bg">
      <div className="hairline flex flex-wrap items-center gap-2 border-b bg-surface px-3 py-1.5 text-xs">
        <FileDiff size={13} className="text-accent" />
        <span className="font-medium text-ink">
          {changedItems.length === 0 ? 'No uncommitted edits' : `${changedItems.length} changed file${changedItems.length === 1 ? '' : 's'}`}
        </span>
        <label className="ml-2 flex cursor-pointer items-center gap-1.5 text-[11px] text-faint">
          <input type="checkbox" checked={onlyChanged} onChange={(e) => setOnlyChanged(e.target.checked)} className="accent-accent" />
          Changed only
        </label>
        <button onClick={onResetBaseline} className="btn-ghost ml-auto !px-2 !py-1 text-[11px]" title="Accept current files as the new diff baseline">
          <RotateCcw size={12} /> Mark baseline
        </button>
      </div>
      <div className="flex min-h-0 flex-1 flex-col sm:flex-row">
        <div className="hairline scroll-thin max-h-32 shrink-0 overflow-y-auto border-b bg-surface/60 sm:max-h-none sm:w-52 sm:border-b-0 sm:border-r">
          {(onlyChanged ? changedItems : summary).length === 0 ? (
            <div className="p-3 text-[11px] text-faint">All files match the baseline snapshot.</div>
          ) : (
            (onlyChanged ? changedItems : summary).map((item) => (
              <button
                key={item.path}
                onClick={() => onSelectFile(item.path)}
                className={`flex w-full items-center gap-2 px-2.5 py-1.5 text-left font-mono text-[11px] transition-colors ${
                  selected?.path === item.path ? 'bg-line/[0.08] text-ink' : 'text-dim hover:bg-line/[0.04]'
                }`}
              >
                <span className="min-w-0 flex-1 truncate">{item.path}</span>
                {item.changed ? (
                  <span className="shrink-0 text-[10px]">
                    <span className="text-ok">+{item.adds}</span> <span className="text-err">-{item.dels}</span>
                  </span>
                ) : (
                  <span className="shrink-0 text-[10px] text-faint">clean</span>
                )}
              </button>
            ))
          )}
        </div>
        <div className="scroll-thin min-h-0 flex-1 overflow-auto font-mono text-[11.5px] leading-5">
          {!selected ? (
            <div className="p-4 text-xs text-faint">No files to compare.</div>
          ) : !selected.changed ? (
            <div className="p-4 text-xs text-faint">
              <span className="font-mono text-ink">{selected.path}</span> has no changes since the last baseline.
            </div>
          ) : (
            <table className="w-full border-collapse">
              <tbody>
                {selected.lines.map((ln, idx) => (
                  <tr
                    key={idx}
                    className={
                      ln.kind === 'add'
                        ? 'bg-ok/[0.11] text-ink'
                        : ln.kind === 'del'
                          ? 'bg-err/[0.11] text-err'
                          : 'text-dim'
                    }
                  >
                    <td className="w-9 select-none px-1.5 text-right text-[10px] text-faint">{ln.oldNo ?? ''}</td>
                    <td className="w-9 select-none px-1.5 text-right text-[10px] text-faint">{ln.newNo ?? ''}</td>
                    <td className="w-5 select-none text-center font-bold">{ln.kind === 'add' ? '+' : ln.kind === 'del' ? '-' : ' '}</td>
                    <td className="whitespace-pre pr-3">{ln.text || ' '}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </div>
  );
}
