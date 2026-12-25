import { AbsoluteFill, interpolate, useCurrentFrame } from "remotion";

export const FlashTransition: React.FC = () => {
  const f = useCurrentFrame();
  const o = interpolate(f, [0, 6, 8, 12], [0, 0.25, 1, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  return <AbsoluteFill style={{ background: "#ffffff", opacity: o, pointerEvents: "none" }} />;
};

export const LightLeak: React.FC = () => {
  const f = useCurrentFrame();
  const p = interpolate(f, [0, 16], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  return (
    <AbsoluteFill
      style={{
        mixBlendMode: "screen",
        pointerEvents: "none",
        opacity: Math.sin(p * Math.PI),
        background: `radial-gradient(ellipse at ${20 + p * 60}% 40%, #ffb36b 0%, #ff4f6d55 32%, transparent 68%)`,
      }}
    />
  );
};

export const ZoomThrough: React.FC = () => {
  const f = useCurrentFrame();
  const s = interpolate(f, [0, 8, 16], [1, 3, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  const o = interpolate(f, [0, 4, 8, 12], [0, 0, 1, 0], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
  });
  return (
    <AbsoluteFill
      style={{
        background: "#000000",
        opacity: o,
        transform: `scale(${s})`,
        pointerEvents: "none",
      }}
    />
  );
};
