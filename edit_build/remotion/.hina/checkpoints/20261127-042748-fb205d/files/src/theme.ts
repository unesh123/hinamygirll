import {Easing, interpolate} from "remotion";

export const FPS = 60;
export const WIDTH = 1080;
export const HEIGHT = 1080;
export const BPM = 133.333;
export const BEAT = 60 / BPM; // 0.45s
export const TOTAL_FRAMES = 1853; // 30.88s

/** seconds -> frames */
export const sec = (s: number) => Math.round(s * FPS);
/** beats -> frames */
export const beatF = (n: number) => Math.round(n * BEAT * FPS);

/** framerate-independent spring-ish ease used across the edit */
export const punch = (
  frame: number,
  start: number,
  dur: number,
  from: number,
  to: number,
  ease: (n: number) => number = Easing.out(Easing.cubic),
) => interpolate(frame, [start, start + dur], [from, to], {
  extrapolateLeft: "clamp",
  extrapolateRight: "clamp",
  easing: ease,
});

export const clamp = {extrapolateLeft: "clamp" as const, extrapolateRight: "clamp" as const};

export const ORANGE = "#ff7a18";
export const EMBER = "#ff4d00";
export const CREAM = "#fff6e8";
