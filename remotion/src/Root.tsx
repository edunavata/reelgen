import { Composition } from "remotion";
import { Reel, type ReelProps } from "./Reel";

const vacio: ReelProps = {
  fps: 30, duracion: 90, voz: "", musica: null, titular: "", planos: [], frases: [],
  palabras: [], golpes: [],
};

export const Root = () => (
  <Composition
    id="Reel"
    component={Reel}
    width={1080}
    height={1920}
    fps={30}
    durationInFrames={90}
    defaultProps={vacio}
    calculateMetadata={({ props }) => ({ durationInFrames: props.duracion, fps: props.fps })}
  />
);
