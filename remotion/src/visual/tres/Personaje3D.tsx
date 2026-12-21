import { useEffect, useLayoutEffect, useMemo, useState } from "react";
import { cancelRender, useCurrentFrame, useDelayRender, useVideoConfig } from "remotion";
import { AnimationMixer, Box3, LoopRepeat, Mesh, Vector3, type AnimationClip, type Group } from "three";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
import { clone } from "three/addons/utils/SkeletonUtils.js";
import robot from "./modelos/robot.glb";
import { Base } from "./Modelos";
import { avance, type ContextoGrafico } from "../timing";

// Personaje 3D animado. El modelo trae sus animaciones; aquí solo se elige cuál y se coloca
// en el tiempo del fotograma (mixer.setTime), así que el render es reproducible fuera de orden.

export type Accion = "espera" | "saluda" | "baila" | "si" | "no" | "pulgar" | "salta" | "anda" | "corre" | "golpe" | "cae";
export type Expresion = "sorpresa" | "enfado" | "tristeza";

const CLIPS: Record<Accion, string> = {
  espera: "Idle", saluda: "Wave", baila: "Dance", si: "Yes", no: "No", pulgar: "ThumbsUp",
  salta: "Jump", anda: "Walking", corre: "Running", golpe: "Punch", cae: "Death",
};
const MORFOS: Record<Expresion, string> = { sorpresa: "Surprised", enfado: "Angry", tristeza: "Sad" };

type Modelo = { escena: Group; clips: AnimationClip[] };
let carga: Promise<Modelo> | null = null;
const cargar = () => (carga ??= new GLTFLoader().loadAsync(robot).then((g) => ({ escena: g.scene, clips: g.animations })));

// La espera se libera cuando la figura ya está montada en la escena, no al terminar la descarga:
// si no, el fotograma se captura antes de que React la dibuje.
const useModelo = () => {
  const { delayRender, continueRender } = useDelayRender();
  const [modelo, setModelo] = useState<Modelo | null>(null);
  const [h] = useState(() => delayRender("modelo 3D"));
  useLayoutEffect(() => {
    cargar().then(setModelo).catch((e) => cancelRender(e));
  }, []);
  useEffect(() => {
    if (modelo) continueRender(h);
  }, [modelo, h, continueRender]);
  return modelo;
};

const Figura = ({ modelo, accion, expresion, duracion }: {
  modelo: Modelo; accion: Accion; expresion?: Expresion | null; duracion: number;
}) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const { escena, mixer, caras } = useMemo(() => {
    const escena = clone(modelo.escena) as Group;
    // Altura normalizada a 2,9 unidades, pies en el suelo.
    escena.updateMatrixWorld(true);
    const caja = new Box3().setFromObject(escena, true);
    const alto = caja.getSize(new Vector3()).y || 1;
    escena.scale.setScalar(2.9 / alto);
    escena.position.y = -caja.min.y * (2.9 / alto);
    const caras: Mesh[] = [];
    escena.traverse((o) => {
      if (o instanceof Mesh) {
        o.castShadow = true;
        if (o.morphTargetDictionary && "Surprised" in o.morphTargetDictionary) caras.push(o);
      }
    });
    const mixer = new AnimationMixer(escena);
    const clip = modelo.clips.find((c) => c.name === CLIPS[accion]) ?? modelo.clips[0];
    mixer.clipAction(clip).setLoop(LoopRepeat, Infinity).play();
    return { escena, mixer, caras };
  }, [modelo, accion]);
  const gesto = avance(f, duracion * 0.15, duracion * 0.35);
  useLayoutEffect(() => {
    mixer.setTime(f / fps);
    for (const cara of caras) {
      const dic = cara.morphTargetDictionary ?? {};
      const pesos = cara.morphTargetInfluences ?? [];
      for (const [nombre, i] of Object.entries(dic)) pesos[i] = expresion && nombre === MORFOS[expresion] ? gesto : 0;
    }
  }, [mixer, caras, f, fps, expresion, gesto]);
  return <primitive object={escena} position={[0, 0.3, 0]} />;
};

export const Personaje3D = ({ accion, expresion, duracion }: ContextoGrafico & {
  accion: Accion; expresion?: Expresion | null;
}) => {
  const modelo = useModelo();
  return (
    <group>
      <Base radio={2.0} color="#3b6fb0" />
      {modelo && <Figura modelo={modelo} accion={accion} expresion={expresion} duracion={duracion} />}
    </group>
  );
};
