import { Bot, Clock, Filter, GitBranch, Globe, Play, Send, StickyNote, Flag } from 'lucide-react';
import type { NodeKind } from '@/canvas/workflow';

export const NODE_META: Record<NodeKind, { icon: typeof Bot; tone: string; ring: string }> = {
  trigger: { icon: Play, tone: 'text-ok', ring: 'bg-ok/15' },
  ai: { icon: Bot, tone: 'text-accent', ring: 'bg-accent/15' },
  http: { icon: Globe, tone: 'text-cyan', ring: 'bg-cyan/15' },
  transform: { icon: Filter, tone: 'text-warn', ring: 'bg-warn/15' },
  condition: { icon: GitBranch, tone: 'text-err', ring: 'bg-err/15' },
  delay: { icon: Clock, tone: 'text-dim', ring: 'bg-line/10' },
  handoff: { icon: Send, tone: 'text-cyan', ring: 'bg-cyan/15' },
  output: { icon: Flag, tone: 'text-ok', ring: 'bg-ok/15' },
  note: { icon: StickyNote, tone: 'text-warn', ring: 'bg-warn/15' },
};
