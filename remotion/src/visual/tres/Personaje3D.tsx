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

export type Modelo = { escena: Group; clips: AnimationClip[] };
const cargas = new Map<string, Promise<Modelo>>();
const cargar = (url: string) => {
  let p = cargas.get(url);
  if (!p) {
    p = new GLTFLoader().loadAsync(url).then((g) => ({ escena: g.scene, clips: g.animations }));
    cargas.set(url, p);
  }
  return p;
};

// Carga varios .glb empaquetados. La espera se libera cuando ya están montados en la escena, no
// al terminar la descarga: si no, el fotograma se captura antes de que React los dibuje.
export const useModelos = (urls: string[]) => {
  const { delayRender, continueRender } = useDelayRender();
  const [modelos, setModelos] = useState<Modelo[] | null>(null);
  const [h] = useState(() => delayRender("modelos 3D"));
  const clave = urls.join("|");
  useLayoutEffect(() => {
    Promise.all(clave.split("|").map(cargar)).then(setModelos).catch((e) => cancelRender(e));
  }, [clave]);
  useEffect(() => {
    if (modelos) continueRender(h);
  }, [modelos, h, continueRender]);
  return modelos;
};

// Busca un clip por nombre exacto o por la última parte ("AnimalArmature|Idle" -> "Idle").
export const buscarClip = (clips: AnimationClip[], nombre: string) =>
  clips.find((c) => c.name === nombre) ?? clips.find((c) => c.name.split("|").pop() === nombre);

export const Figura = ({ modelo, accion, expresion, duracion, alto = 2.9 }: {
  // Una acción del robot o el nombre de un clip del modelo.
  modelo: Modelo; accion: Accion | string; expresion?: Expresion | null; duracion: number; alto?: number;
}) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const { escena, mixer, caras } = useMemo(() => {
    const escena = clone(modelo.escena) as Group;
    // Altura normalizada (`alto` unidades), pies en el suelo.
    escena.updateMatrixWorld(true);
    const caja = new Box3().setFromObject(escena, true);
    const escala = alto / (caja.getSize(new Vector3()).y || 1);
    escena.scale.setScalar(escala);
    escena.position.y = -caja.min.y * escala;
    const caras: Mesh[] = [];
    escena.traverse((o) => {
      if (o instanceof Mesh) {
        o.castShadow = true;
        if (o.morphTargetDictionary && "Surprised" in o.morphTargetDictionary) caras.push(o);
      }
    });
    const mixer = new AnimationMixer(escena);
    const clip = buscarClip(modelo.clips, CLIPS[accion as Accion] ?? accion) ?? modelo.clips[0];
    if (clip) mixer.clipAction(clip).setLoop(LoopRepeat, Infinity).play();
    return { escena, mixer, caras };
  }, [modelo, accion, alto]);
  const gesto = avance(f, duracion * 0.15, duracion * 0.35);
  useLayoutEffect(() => {
    mixer.setTime(f / fps);
    for (const cara of caras) {
      const dic = cara.morphTargetDictionary ?? {};
      const pesos = cara.morphTargetInfluences ?? [];
      for (const [nombre, i] of Object.entries(dic)) pesos[i] = expresion && nombre === MORFOS[expresion] ? gesto : 0;
    }
  }, [mixer, caras, f, fps, expresion, gesto]);
  return <primitive object={escena} />;
};

export const ROBOT = robot;

export const Personaje3D = ({ accion, expresion, duracion }: ContextoGrafico & {
  accion: Accion; expresion?: Expresion | null;
}) => {
  const modelos = useModelos([robot]);
  return (
    <group>
      <Base radio={2.0} color="#3b6fb0" />
      <group position={[0, 0.3, 0]}>
        {modelos && <Figura modelo={modelos[0]} accion={accion} expresion={expresion} duracion={duracion} />}
      </group>
    </group>
  );
};
