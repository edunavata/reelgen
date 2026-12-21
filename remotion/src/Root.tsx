import { Composition } from "remotion";
import { Reel, EscenaVisual, type EscenaProps, type ReelProps } from "./Reel";
import { Demo2D, muestras2D } from "./visual/Demo2D";
import { Demo3D, muestras3D } from "./visual/Demo3D";
import { DemoTorre, pasosDemo } from "./visual/DemoTorre";
import { DemoBiblioteca, DemoPiezas, duracionBiblioteca, duracionPiezas } from "./visual/DemoPiezas";

const vacio: ReelProps = {
  fps: 30, duracion: 90, voz: "", musica: null, volMusica: 0.11, titular: "", titularY: 0.1,
  planos: [], frases: [], palabras: [], golpes: [], pop: null, volSfx: 0.35,
  cambios: [], whoosh: null, volWhoosh: 0.15,
  subtitulos: { tamano: 84, color: "#FFD60A", mayusculas: true, combinarMs: 700 },
};

const escenaVacia: EscenaProps = {
  plano: { img: "", video: null, desde: 0, hasta: 3, cerca: false },
  fps: 30, duracion: 90,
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
  <Composition
    id="EscenaVisual"
    component={EscenaVisual}
    width={1080} height={1920} fps={30} durationInFrames={90}
    defaultProps={escenaVacia}
    calculateMetadata={({ props }) => ({ durationInFrames: props.duracion, fps: props.fps })}
  />
  <Composition id="Demo2D" component={Demo2D} width={1080} height={1920} fps={30} durationInFrames={90 * muestras2D.length} />
  <Composition id="Demo3D" component={Demo3D} width={1080} height={1920} fps={30} durationInFrames={105 * muestras3D.length} />
  <Composition id="DemoTorre" component={DemoTorre} width={1080} height={1920} fps={30} durationInFrames={75 * pasosDemo.length} />
  <Composition id="DemoPiezas" component={DemoPiezas} width={1080} height={1920} fps={30} durationInFrames={Math.round(30 * duracionPiezas)} />
  <Composition id="DemoBiblioteca" component={DemoBiblioteca} width={1080} height={1920} fps={30} durationInFrames={Math.round(30 * duracionBiblioteca)} />
  </>
);
