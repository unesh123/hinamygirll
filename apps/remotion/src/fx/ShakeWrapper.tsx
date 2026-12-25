import type React from "react";
import { AbsoluteFill, useCurrentFrame } from "remotion";

export const ShakeWrapper: React.FC<{
  triggerAt?: number;
  strength?: number;
  decay?: number;
  children: React.ReactNode;
}> = ({ triggerAt, strength = 22, decay = 14, children }) => {
  const frame = useCurrentFrame();
  let x = 0;
  let y = 0;
  let r = 0;
  if (triggerAt !== undefined && frame >= triggerAt) {
    const k = Math.max(0, 1 - (frame - triggerAt) / decay);
    const amt = strength * k * k;
    x = Math.sin(frame * 2.7) * amt;
    y = Math.cos(frame * 3.3) * amt;
    r = Math.sin(frame * 1.9) * amt * 0.05;
  }
  return (
    <AbsoluteFill style={{ transform: `translate(${x.toFixed(2)}px, ${y.toFixed(2)}px) rotate(${r.toFixed(3)}deg)` }}>
      {children}
    </AbsoluteFill>
  );
};
