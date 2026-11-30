import React from "react";
import {
  AbsoluteFill,
  Audio,
  OffthreadVideo,
  Sequence,
  interpolate,
  staticFile,
  useCurrentFrame,
} from "remotion";
import {COPY, SHOTS, SPLIT, type Shot} from "./data";
import {Flash, Flicker, Glitch, GradeOverlay, Grain, Leak, Vignette, gradeFilter} from "./fx";
import {BigWords, EndCard, NamePlates, TitleCard, WordPunch} from "./text";
import {HEIGHT, TOTAL_FRAMES, WIDTH, clamp, sec} from "./theme";
import "./fonts";

/* ------------------------------------------------------------------ *
 *  ONE SHOT
 * ------------------------------------------------------------------ */

const ShotBody: React.FC<{shot: Shot; durFrames: number}> = ({shot, durFrames}) => {
  const frame = useCurrentFrame();
  const [z0, z1] = shot.zoom ?? [1, 1];
  const t = durFrames <= 1 ? 0 : frame / (durFrames - 1);
  const scale = z0 + (z1 - z0) * t;
  const kick = interpolate(frame, [0, 2, 9], [0.026, 0.016, 0], clamp);

  return (
    <AbsoluteFill style={{overflow: "hidden", backgroundColor: "#000"}}>
      <OffthreadVideo
        src={staticFile(`${shot.clip}.mp4`)}
        startFrom={sec(shot.from)}
        muted
        style={{
          width: "100%",
          height: "100%",
          objectFit: "cover",
          filter: gradeFilter(shot.grade),
          transform: `scale(${scale + kick})`,
        }}
      />
      <GradeOverlay grade={shot.grade} />
      {shot.cut === "flash" && <Flash framesAgo={frame} />}
      {shot.cut === "leak" && <Leak framesAgo={frame} />}
      {shot.cut === "glitch" && <Glitch framesAgo={frame} />}
    </AbsoluteFill>
  );
};

const ShotLayer: React.FC<{shot: Shot; index: number}> = ({shot, index}) => {
  const durFrames = Math.max(2, sec(shot.dur));
  return (
    <Sequence from={sec(shot.at)} durationInFrames={durFrames} name={`${index + 1}. ${shot.clip} @${shot.from}s`}>
      <ShotBody shot={shot} durFrames={durFrames} />
    </Sequence>
  );
};

/* ------------------------------------------------------------------ *
 *  SPLIT SCREEN
 * ------------------------------------------------------------------ */

const Half: React.FC<{side: "left" | "right"}> = ({side}) => {
  const frame = useCurrentFrame();
  const cfg = side === "left" ? SPLIT.left : SPLIT.right;
  const scale = interpolate(frame, [0, sec(SPLIT.dur) - 1], [1.0, 1.04], clamp);

  return (
    <div
      style={{
        position: "absolute",
        top: 0,
        left: side === "left" ? 0 : WIDTH / 2,
        width: WIDTH / 2,
        height: HEIGHT,
        overflow: "hidden",
      }}
    >
      <OffthreadVideo
        src={staticFile(`${cfg.clip}.mp4`)}
        startFrom={sec(cfg.from)}
        muted
        style={{
          position: "absolute",
          top: 0,
          left: cfg.off,
          width: WIDTH,
          height: HEIGHT,
          objectFit: "cover",
          filter: gradeFilter(cfg.grade),
          transform: `scale(${scale})`,
        }}
      />
      <GradeOverlay grade={cfg.grade} />
    </div>
  );
};

const SplitSection: React.FC = () => {
  const frame = useCurrentFrame();
  return (
    <AbsoluteFill style={{backgroundColor: "#000"}}>
      <Half side="left" />
      <Half side="right" />
      <NamePlates />
      <Flash framesAgo={frame} strength={0.75} />
    </AbsoluteFill>
  );
};

/* ------------------------------------------------------------------ *
 *  MAIN
 * ------------------------------------------------------------------ */

const PUNCH_TIMES = [14.35, 17.95, 20.65];

export const Edit: React.FC = () => {
  const frame = useCurrentFrame();
  const fadeOut = interpolate(frame, [TOTAL_FRAMES - 34, TOTAL_FRAMES - 3], [0, 1], clamp);

  return (
    <AbsoluteFill style={{backgroundColor: "#000"}}>
      {SHOTS.map((s, i) => (
        <ShotLayer key={`${s.at}-${i}`} shot={s} index={i} />
      ))}

      <Sequence from={sec(SPLIT.at)} durationInFrames={sec(SPLIT.dur)} name="Split · name plates">
        <SplitSection />
      </Sequence>

      <Sequence from={0} durationInFrames={sec(7.34)} name="S1 · title">
        <TitleCard />
      </Sequence>

      <Sequence from={sec(7.34)} durationInFrames={sec(3.99)} name="S2 · display words">
        <BigWords />
      </Sequence>

      {PUNCH_TIMES.map((t, i) => (
        <Sequence key={t} from={sec(t)} durationInFrames={34} name={`Punch · ${COPY.punches[i]}`}>
          <WordPunch text={COPY.punches[i]} />
        </Sequence>
      ))}

      <Sequence from={sec(27.75)} durationInFrames={sec(3.13)} name="End card">
        <EndCard />
      </Sequence>

      <Vignette />
      <Grain />
      <Flicker />

      <Audio
        src={staticFile("song.wav")}
        volume={(f) => interpolate(f, [0, 10, TOTAL_FRAMES - 55, TOTAL_FRAMES - 2], [0, 1, 1, 0], clamp)}
      />

      <AbsoluteFill style={{backgroundColor: "#000", opacity: fadeOut}} />
    </AbsoluteFill>
  );
};
