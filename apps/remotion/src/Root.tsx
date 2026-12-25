import { Composition } from "remotion";
import { Main } from "./Main";
import { type VideoProps, videoSchema } from "./schema";

const defaults: VideoProps = {
  fps: 30,
  width: 1080,
  height: 1920,
  duration: 6,
  energy: [],
  sfx: [],
  grade: "tealOrange",
  letterbox: false,
  shots: [
    {
      id: "s1",
      start: 0,
      end: 6,
      component: "KatanaSlice",
      props: { text: "HINA STUDIO", subtext: "REMOTION PIPELINE", slashAt: 16, accent: "#38bdf8" },
      transitionOut: "none",
    },
  ],
};

export const Root = () => (
  <Composition
    id="Main"
    component={Main}
    schema={videoSchema}
    defaultProps={defaults}
    fps={30}
    width={1080}
    height={1920}
    durationInFrames={180}
    calculateMetadata={({ props }) => {
      const fps = Math.max(12, Math.min(60, Math.round(props.fps || 30)));
      const width = Math.max(128, Math.min(3840, Math.round(props.width || 1080)));
      const height = Math.max(128, Math.min(3840, Math.round(props.height || 1920)));
      const durationInFrames = Math.max(1, Math.ceil((props.duration || 6) * fps));
      return {
        fps,
        width: width - (width % 2),
        height: height - (height % 2),
        durationInFrames,
      };
    }}
  />
);
