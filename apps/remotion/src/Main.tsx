import type React from "react";
import { AbsoluteFill, Audio, Sequence, staticFile, useVideoConfig } from "remotion";
import { REGISTRY } from "./fx";
import { PostFX } from "./fx/PostFX";
import { ShakeWrapper } from "./fx/ShakeWrapper";
import { FlashTransition, LightLeak, ZoomThrough } from "./fx/Transitions";
import { EnergyContext, ShotStartContext } from "./fx/energy";
import type { VideoProps } from "./schema";

const TRANSITIONS = {
  flash: FlashTransition,
  lightLeak: LightLeak,
  zoomThrough: ZoomThrough,
} as const;

function resolveMediaSrc(raw: string): string {
  if (
    raw.startsWith("http://") ||
    raw.startsWith("https://") ||
    raw.startsWith("data:") ||
    raw.startsWith("blob:")
  ) {
    return raw;
  }
  return staticFile(raw);
}

export const Main: React.FC<VideoProps> = (p) => {
  const { fps } = useVideoConfig();

  return (
    <EnergyContext.Provider value={p.energy ?? []}>
      <AbsoluteFill style={{ background: "#05070e" }}>
        {p.shots.map((s) => {
          const from = Math.max(0, Math.round(s.start * fps));
          const dur = Math.max(1, Math.round((s.end - s.start) * fps));
          const Component = REGISTRY[s.component];
          const TransitionOut =
            s.transitionOut && s.transitionOut !== "none" ? TRANSITIONS[s.transitionOut] : null;
          const shakeFrame = s.shake !== undefined ? Math.round(s.shake * fps) : undefined;
          const transDur = Math.min(16, dur);
          const transFrom = Math.max(0, dur - Math.min(8, Math.floor(dur / 2)));

          return (
            <Sequence key={s.id} from={from} durationInFrames={dur}>
              <ShotStartContext.Provider value={from}>
                <ShakeWrapper triggerAt={shakeFrame}>
                  {Component ? <Component {...(s.props ?? {})} /> : null}
                </ShakeWrapper>
                {TransitionOut ? (
                  <Sequence from={transFrom} durationInFrames={transDur}>
                    <TransitionOut />
                  </Sequence>
                ) : null}
              </ShotStartContext.Provider>
            </Sequence>
          );
        })}

        {!p.shots.every((s) => s.component === "MotionProcedural") && (
          <PostFX grade={p.grade ?? "tealOrange"} letterbox={Boolean(p.letterbox)} />
        )}

        {p.music ? <Audio src={resolveMediaSrc(p.music)} /> : null}

        {(p.sfx ?? []).map((cue, idx) => (
          <Sequence key={`sfx-${idx}`} from={Math.max(0, Math.round(cue.t * fps))}>
            <Audio src={resolveMediaSrc(cue.file)} volume={cue.gain ?? 0.8} />
          </Sequence>
        ))}
      </AbsoluteFill>
    </EnergyContext.Provider>
  );
};
