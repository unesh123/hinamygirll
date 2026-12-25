import type React from "react";
import { AuraTitle } from "./AuraTitle";
import { BlenderSequence } from "./BlenderSequence";
import { ImageKenBurns } from "./ImageKenBurns";
import { KatanaSlice } from "./KatanaSlice";
import { KineticWords } from "./KineticWords";
import { MotionProcedural } from "./MotionProcedural";
import { SpeedLinesHit } from "./SpeedLinesHit";
import { VideoLayer } from "./VideoLayer";

export const REGISTRY: Record<string, React.FC<any>> = {
  KatanaSlice,
  KineticWords,
  MotionProcedural,
  AuraTitle,
  SpeedLinesHit,
  ImageKenBurns,
  VideoLayer,
  BlenderSequence,
};
