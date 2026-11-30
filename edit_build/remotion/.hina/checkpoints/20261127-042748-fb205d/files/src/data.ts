/**
 * THE EDIT — everything below is editable in one place.
 * Change COPY to retitle the video; change SHOTS to recut it.
 *
 * SAFE RANGES (both clips fade to black at the tail):
 *   A.mp4  usable 0.00 – 12.95
 *   B.mp4  usable 0.00 – 15.35
 */

export const COPY = {
  titleJp: "オレンジ", // big katakana title card
  titleSub: "O R A N G E", // small tracked line above the title
  bigWords: ["ORIHIME", "NAMI"], // display slam, section 2
  names: ["Orihime", "Nami"], // split-screen name plates, section 3
  punches: ["STAY", "ORANGE", "FOREVER"], // single-word beat hits in the montage
  endJp: "オレンジ",
  endSub: "stay orange",
};

export type Grade = "warm" | "hot" | "cool" | "neutral";
export type Cut = "hard" | "flash" | "leak" | "glitch";
export type ClipId = "A" | "B";

export type Shot = {
  at: number; // absolute start in the finished video (s)
  dur: number; // s
  clip: ClipId;
  from: number; // in-point in the source clip (s)
  grade: Grade;
  zoom?: [number, number]; // scale at start -> end
  cut: Cut;
};

/** S1 — title · S2 — display words · S4 — montage built below · S5 — outro */
export const SHOTS: Shot[] = [
  // ---------- S1  title card  0.00 - 7.34 ----------
  {at: 0.0, dur: 2.34, clip: "A", from: 2.16, grade: "warm", zoom: [1.0, 1.06], cut: "hard"},
  {at: 2.34, dur: 1.51, clip: "A", from: 8.55, grade: "warm", zoom: [1.07, 1.0], cut: "flash"},
  {at: 3.85, dur: 3.49, clip: "B", from: 4.28, grade: "warm", zoom: [1.0, 1.08], cut: "leak"},

  // ---------- S2  big display  7.34 - 11.33 ----------
  {at: 7.34, dur: 1.35, clip: "A", from: 10.1, grade: "hot", zoom: [1.0, 1.05], cut: "flash"},
  {at: 8.69, dur: 1.32, clip: "B", from: 9.85, grade: "hot", zoom: [1.06, 1.0], cut: "flash"},
  {at: 10.01, dur: 1.32, clip: "A", from: 6.41, grade: "hot", zoom: [1.0, 1.06], cut: "flash"},

  // ---------- S4  montage  13.00 - 21.00 ----------
  ...buildMontage(),

  // ---------- S5  outro  21.00 - 30.88 ----------
  {at: 21.0, dur: 1.35, clip: "B", from: 4.95, grade: "cool", zoom: [1.06, 1.0], cut: "flash"},
  {at: 22.35, dur: 1.35, clip: "A", from: 9.92, grade: "cool", zoom: [1.0, 1.06], cut: "glitch"},
  {at: 23.7, dur: 1.35, clip: "B", from: 9.85, grade: "cool", zoom: [1.06, 1.0], cut: "glitch"},
  {at: 25.05, dur: 1.35, clip: "A", from: 8.55, grade: "cool", zoom: [1.0, 1.05], cut: "flash"},
  {at: 26.4, dur: 1.35, clip: "B", from: 14.0, grade: "warm", zoom: [1.05, 1.0], cut: "leak"},
  {at: 27.75, dur: 3.13, clip: "A", from: 2.16, grade: "warm", zoom: [1.0, 1.05], cut: "leak"},
];

function buildMontage(): Shot[] {
  const cuts: Array<[ClipId, number, Grade]> = [
    ["A", 0.0, "warm"],
    ["B", 5.63, "hot"],
    ["A", 9.57, "warm"],
    ["B", 9.85, "hot"],
    ["A", 4.49, "warm"],
    ["B", 7.05, "hot"],
    ["A", 12.24, "warm"],
    ["B", 14.0, "warm"],
    ["A", 8.55, "warm"],
    ["B", 0.9, "hot"],
    ["A", 11.7, "warm"],
    ["B", 11.17, "warm"],
    ["A", 6.41, "warm"],
    ["B", 4.28, "cool"],
    ["A", 6.96, "warm"],
    ["B", 13.18, "cool"],
    ["A", 2.16, "warm"],
    ["B", 11.93, "hot"],
  ];
  const start = 13.0;
  return cuts.map(([clip, from, grade], i) => {
    const last = i === cuts.length - 1;
    return {
      at: start + i * 0.45,
      dur: last ? 0.35 : 0.45,
      clip,
      from,
      grade,
      zoom: i % 2 === 0 ? ([1.0, 1.05] as [number, number]) : ([1.07, 1.0] as [number, number]),
      cut: (i % 4 === 0 ? "flash" : i % 5 === 0 ? "glitch" : "hard") as Cut,
    };
  });
}

/**
 * split-screen section 11.33 - 13.00
 * `off` shifts the source horizontally inside the half-frame so the named
 * character is actually in the visible slice:  0 = show left edge, -270 = centre.
 */
export const SPLIT = {
  at: 11.33,
  dur: 1.67,
  left: {clip: "A" as ClipId, from: 0.0, grade: "warm" as Grade, off: -270},
  right: {clip: "B" as ClipId, from: 11.93, grade: "warm" as Grade, off: -330},
};
