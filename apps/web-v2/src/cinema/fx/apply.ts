import type { Shot, ShotFx } from '@/cinema/model';
import { newTitle, type AnimId, type TitleCard } from '@/cinema/fx/titles';
import type { EffectId, EffectInstance } from '@/cinema/fx/looks';

export type LibraryPick =
  | { kind: 'transition'; id: string; name: string }
  | { kind: 'title'; font: string; treatment: string; anim: AnimId; name: string }
  | { kind: 'title-preset'; data: TitleCard; name: string }
  | { kind: 'look'; id: string; name: string }
  | { kind: 'stack'; look: string; lookAmount: number; effects: EffectInstance[]; name: string }
  | { kind: 'effect'; id: EffectId; name: string }
  | { kind: 'stock'; id: string; name: string };
export type PickScope = 'shot' | 'all';

export const DEFAULT_TRANSITION_DUR = 0.6;

/** Returns the shot's effects after applying a library pick to it. */
export function applyPick(shot: Shot, pick: LibraryPick): ShotFx {
  const fx = shot.fx ?? {};
  switch (pick.kind) {
    case 'transition':
      return { ...fx, transition: pick.id, transitionDur: fx.transitionDur ?? DEFAULT_TRANSITION_DUR };
    case 'title':
      return { ...fx, title: { ...(fx.title ?? newTitle({ text: shot.title })), font: pick.font, treatment: pick.treatment, anim: pick.anim } };
    case 'title-preset':
      return { ...fx, title: newTitle({ ...pick.data, text: fx.title?.text || pick.data.text || shot.title }) };
    case 'look':
      return { ...fx, look: pick.id, lookAmount: fx.lookAmount ?? 1 };
    case 'stack':
      return { ...fx, look: pick.look || undefined, lookAmount: pick.lookAmount, effects: pick.effects.map((e) => ({ ...e })) };
    case 'effect':
      return fx.effects?.some((e) => e.id === pick.id) ? fx : { ...fx, effects: [...(fx.effects ?? []), { id: pick.id, amount: 0.65 }] };
    case 'stock':
      return { ...fx, plate: pick.id };
  }
}
