import type { Depth } from '@/lib/types';

export interface DepthProfile {
  id: Depth;
  label: string;
  shortLabel: string;
  effort: 'low' | 'medium' | 'high';
  maxSteps: number;
  maxReviews: number;
  maxRepairs: number;
  maxRebuilds: number;
  bestOfN: number;
  directorMaxTokens: number;
  motionMaxTokens: number;
  skillBudgetChars: number;
  lessonsK: number;
  examplesK: number;
  qaTarget: number;
  transientRetries: number;
  persistent: boolean;
  highCost: boolean;
  hint: string;
}

export const DEPTH_IDS: readonly Depth[] = ['fast', 'balanced', 'deep', 'ultra', 'max', 'persistent'];

export const DEPTH_PROFILES: Record<Depth, DepthProfile> = {
  fast: {
    id: 'fast',
    label: 'Fast',
    shortLabel: 'Fast',
    effort: 'low',
    maxSteps: 6,
    maxReviews: 1,
    maxRepairs: 1,
    maxRebuilds: 0,
    bestOfN: 1,
    directorMaxTokens: 4000,
    motionMaxTokens: 10000,
    skillBudgetChars: 2500,
    lessonsK: 2,
    examplesK: 1,
    qaTarget: 7.5,
    transientRetries: 1,
    persistent: false,
    highCost: false,
    hint: 'Quick pass · 6 steps · 1 review · QA target 7.5',
  },
  balanced: {
    id: 'balanced',
    label: 'Balanced',
    shortLabel: 'Balanced',
    effort: 'medium',
    maxSteps: 12,
    maxReviews: 2,
    maxRepairs: 2,
    maxRebuilds: 1,
    bestOfN: 1,
    directorMaxTokens: 8000,
    motionMaxTokens: 16000,
    skillBudgetChars: 5000,
    lessonsK: 4,
    examplesK: 2,
    qaTarget: 8.5,
    transientRetries: 1,
    persistent: false,
    highCost: false,
    hint: 'Default · 12 steps · 2 reviews · 1 rebuild · QA target 8.5',
  },
  deep: {
    id: 'deep',
    label: 'Deep',
    shortLabel: 'Deep',
    effort: 'high',
    maxSteps: 24,
    maxReviews: 3,
    maxRepairs: 3,
    maxRebuilds: 2,
    bestOfN: 1,
    directorMaxTokens: 12000,
    motionMaxTokens: 24000,
    skillBudgetChars: 8000,
    lessonsK: 5,
    examplesK: 2,
    qaTarget: 8.5,
    transientRetries: 2,
    persistent: false,
    highCost: false,
    hint: 'High reasoning · 24 steps · 3 reviews · 2 rebuilds · QA target 8.5',
  },
  ultra: {
    id: 'ultra',
    label: 'Ultra',
    shortLabel: 'Ultra',
    effort: 'high',
    maxSteps: 48,
    maxReviews: 5,
    maxRepairs: 4,
    maxRebuilds: 4,
    bestOfN: 3,
    directorMaxTokens: 20000,
    motionMaxTokens: 32000,
    skillBudgetChars: 12000,
    lessonsK: 8,
    examplesK: 3,
    qaTarget: 9.0,
    transientRetries: 3,
    persistent: false,
    highCost: true,
    hint: '48 steps · best-of-3 rendered candidates · 5 reviews · 4 rebuilds · QA 9.0',
  },
  max: {
    id: 'max',
    label: 'Max',
    shortLabel: 'Max',
    effort: 'high',
    maxSteps: 96,
    maxReviews: 8,
    maxRepairs: 6,
    maxRebuilds: 6,
    bestOfN: 5,
    directorMaxTokens: 32000,
    motionMaxTokens: 48000,
    skillBudgetChars: 16000,
    lessonsK: 12,
    examplesK: 4,
    qaTarget: 9.3,
    transientRetries: 3,
    persistent: false,
    highCost: true,
    hint: '96 steps · best-of-5 rendered candidates · 8 reviews · 6 rebuilds · QA 9.3',
  },
  persistent: {
    id: 'persistent',
    label: 'Persistent',
    shortLabel: 'Persist',
    effort: 'high',
    maxSteps: 240,
    maxReviews: 10,
    maxRepairs: 8,
    maxRebuilds: 10,
    bestOfN: 5,
    directorMaxTokens: 32000,
    motionMaxTokens: 48000,
    skillBudgetChars: 20000,
    lessonsK: 15,
    examplesK: 5,
    qaTarget: 9.5,
    transientRetries: 4,
    persistent: true,
    highCost: true,
    hint: '240 steps · checkpoint-every-step · best-of-5 · 10 reviews · 10 rebuilds · QA 9.5 · Stop/Pause anytime',
  },
};

export const DEPTH_OPTIONS: DepthProfile[] = DEPTH_IDS.map((id) => DEPTH_PROFILES[id]);

export function getDepthProfile(depth: string | undefined | null): DepthProfile {
  if (depth && depth in DEPTH_PROFILES) {
    return DEPTH_PROFILES[depth as Depth];
  }
  return DEPTH_PROFILES.balanced;
}
