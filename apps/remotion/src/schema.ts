import { z } from "zod";

export const ShotComponentEnum = z.enum([
  "KatanaSlice",
  "KineticWords",
  "AuraTitle",
  "SpeedLinesHit",
  "ImageKenBurns",
  "VideoLayer",
  "BlenderSequence",
  "MotionProcedural",
]);

export const TransitionOutEnum = z.enum([
  "none",
  "flash",
  "lightLeak",
  "zoomThrough",
]);

export const GradeEnum = z.enum([
  "none",
  "tealOrange",
  "noir",
  "neon",
  "warmFilm",
]);

export const shotSchema = z.object({
  id: z.string().min(1),
  start: z.number().nonnegative(),
  end: z.number().positive(),
  component: ShotComponentEnum,
  props: z.record(z.string(), z.any()).default({}),
  shake: z.number().nonnegative().optional(),
  transitionOut: TransitionOutEnum.optional().default("none"),
});

export const sfxCueSchema = z.object({
  t: z.number().nonnegative(),
  file: z.string().min(1),
  gain: z.number().min(0).max(2).default(0.8),
});

export const videoSchema = z.object({
  fps: z.number().int().min(12).max(60).default(30),
  width: z.number().int().min(128).max(3840).default(1080),
  height: z.number().int().min(128).max(3840).default(1920),
  duration: z.number().positive().max(120),
  music: z.string().optional(),
  energy: z.array(z.number()).default([]),
  sfx: z.array(sfxCueSchema).default([]),
  grade: GradeEnum.default("tealOrange"),
  letterbox: z.boolean().optional().default(false),
  shots: z.array(shotSchema).min(1),
});

export type VideoProps = z.infer<typeof videoSchema>;
export type Shot = z.infer<typeof shotSchema>;
export type SfxCue = z.infer<typeof sfxCueSchema>;
