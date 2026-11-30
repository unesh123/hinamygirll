import React from "react";
import {Composition} from "remotion";
import {Edit} from "./Edit";
import {FPS, HEIGHT, TOTAL_FRAMES, WIDTH} from "./theme";

export const RemotionRoot: React.FC = () => (
  <Composition
    id="OrangeEdit"
    component={Edit}
    durationInFrames={TOTAL_FRAMES}
    fps={FPS}
    width={WIDTH}
    height={HEIGHT}
  />
);
