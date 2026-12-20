import { Composition } from "remotion";
import { Reel, type ReelProps } from "./Reel";
import { Demo2D, muestras2D } from "./visual/Demo2D";
import { Demo3D, muestras3D } from "./visual/Demo3D";

const vacio: ReelProps = {
  fps: 30, duracion: 90, voz: "", musica: null, volMusica: 0.11, titular: "", titularY: 0.1,
  planos: [], frases: [], palabras: [], golpes: [], pop: null, volSfx: 0.35,
  cambios: [], whoosh: null, volWhoosh: 0.15,
  subtitulos: { tamano: 84, color: "#FFD60A", mayusculas: true, combinarMs: 700 },
};

export const Root = () => (
  <>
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
  <Composition id="Demo2D" component={Demo2D} width={1080} height={1920} fps={30} durationInFrames={90 * muestras2D.length} />
  <Composition id="Demo3D" component={Demo3D} width={1080} height={1920} fps={30} durationInFrames={105 * muestras3D.length} />
  </>
);
