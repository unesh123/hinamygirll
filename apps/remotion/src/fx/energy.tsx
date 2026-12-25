import { createContext, useContext } from "react";
import { useCurrentFrame } from "remotion";

export const EnergyContext = createContext<number[]>([]);
export const ShotStartContext = createContext<number>(0);

/**
 * Returns music energy (0..1) for the current absolute composition frame.
 * Uses explicit ShotStartContext instead of internal Remotion APIs so it remains stable across versions.
 */
export function useEnergy(): number {
  const energy = useContext(EnergyContext);
  const shotStartFrame = useContext(ShotStartContext);
  const frame = useCurrentFrame();
  if (!energy || energy.length === 0) {
    return 0.35;
  }
  const absFrame = Math.max(0, shotStartFrame + frame);
  const val = energy[Math.min(absFrame, energy.length - 1)];
  return Number.isFinite(val) ? Math.max(0, Math.min(1, val)) : 0.35;
}
