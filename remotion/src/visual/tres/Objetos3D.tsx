import { Bloom, EffectComposer } from "@react-three/postprocessing";
import { ThreeCanvas } from "@remotion/three";
import { useThree } from "@react-three/fiber";
import { useLayoutEffect, useMemo } from "react";
import { Easing, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { AnimationMixer, Box3, Color, Group, LoopRepeat, Mesh, Vector3 } from "three";
import { clone } from "three/addons/utils/SkeletonUtils.js";
import { BIBLIOTECA } from "./biblioteca/catalogo";
import { buscarClip, useModelos, type Modelo } from "./Personaje3D";
import type { ContextoGrafico } from "../timing";

// Composición 3D con modelos de la biblioteca (CC0): un objeto protagonista y hasta cuatro
// secundarios, que entran uno a uno sobre un fondo. Sirve para bodegones, objeto protagonista,
// "esto contra esto" o una escena pequeña (maniquí en el sofá, perro junto a la puerta).

export type Tamano = "grande" | "mediano" | "pequeno";
export type ObjetoEscena = { modelo: string; accion?: string | null; tamano?: Tamano | null };
export type Fondo3D = "estudio" | "noche" | "exterior" | "neon";
export type Camara3D = "orbita" | "acercar" | "cenital";
export type Objetos3DProps = {
  objetos: ObjetoEscena[];
  fondo?: Fondo3D | null;
  movimiento?: Camara3D | null;
  entrada?: "pop" | "caer" | null;
  // igual: cada objeto a su tamaño (protagonista grande). real: proporciones reales entre ellos.
  escala?: "igual" | "real" | null;
};

const MEDIDA: Record<Tamano, number> = { grande: 2.2, mediano: 1.3, pequeno: 0.75 };
const HUECO = 0.35;

type Preparado = { obj: Group; mixer: AnimationMixer | null; ancho: number; alto: number };

// `real` fija un solo factor para todos (el más alto mide como un objeto grande).
const preparar = (modelo: Modelo, o: ObjetoEscena, i: number, real: number | null): Preparado => {
  const metros = BIBLIOTECA[o.modelo]?.metros ?? 1;
  const obj = clone(modelo.escena) as Group;
  obj.updateMatrixWorld(true);
  const caja = new Box3().setFromObject(obj, true);
  const tam = caja.getSize(new Vector3());
  // Se normaliza por la dimensión mayor: un móvil y una nevera pueden compartir plano.
  const medida = MEDIDA[o.tamano ?? (i === 0 ? "grande" : "mediano")];
  const mayor = Math.max(tam.x, tam.y, tam.z, 1e-6);
  // En escala real se usa el alto, salvo objetos planos (alfombra): ahí manda la dimensión mayor.
  const escala = real !== null
    ? (real * metros) / (tam.y > mayor * 0.15 ? tam.y : mayor)
    : medida / mayor;
  obj.scale.setScalar(escala);
  const centro = caja.getCenter(new Vector3());
  obj.position.set(-centro.x * escala, -caja.min.y * escala, -centro.z * escala);
  obj.traverse((m) => {
    if (m instanceof Mesh) {
      m.castShadow = true;
      m.receiveShadow = true;
    }
  });
  let mixer: AnimationMixer | null = null;
  const clip = o.accion ? buscarClip(modelo.clips, o.accion) : buscarClip(modelo.clips, "Idle") ?? buscarClip(modelo.clips, "Idle_Loop");
  if (clip) {
    mixer = new AnimationMixer(obj);
    mixer.clipAction(clip).setLoop(LoopRepeat, Infinity).play();
  }
  const envoltura = new Group();
  envoltura.add(obj);
  return { obj: envoltura, mixer, ancho: tam.x * escala, alto: tam.y * escala };
};

// Protagonista delante y en el centro; el resto alterna derecha e izquierda en filas cada vez
// más atrás, solapándose un poco con él: en vertical, la profundidad cabe mejor que una fila ancha.
const colocar = (piezas: Preparado[]) => {
  const prota = piezas[0]?.ancho ?? 1;
  return piezas.map((p, i) => {
    if (i === 0) return { x: 0, z: 0 };
    const fila = Math.floor((i - 1) / 2);
    const lado = i % 2 === 1 ? 1 : -1;
    const x = lado * (prota * 0.42 + p.ancho * 0.45 + fila * 0.35);
    return { x, z: -(0.45 + p.ancho * 0.3 + fila * (0.6 + p.ancho * 0.4)) };
  });
};

const AMBIENTE: Record<Fondo3D, { cielo: string; suelo: string; luz: string; relleno: string; bloom: boolean }> = {
  estudio: { cielo: "", suelo: "", luz: "#fff4e6", relleno: "#ffffff", bloom: false },
  noche: { cielo: "#141833", suelo: "#1d2346", luz: "#c9d3ff", relleno: "#7d86ff", bloom: false },
  exterior: { cielo: "#a8dcff", suelo: "#8fcf7a", luz: "#fff3dc", relleno: "#ffffff", bloom: false },
  neon: { cielo: "#120a24", suelo: "#1a1030", luz: "#ff4fd8", relleno: "#3ee8ff", bloom: true },
};

const Camara = ({ p, tipo, ancho, alto }: { p: number; tipo: Camara3D; ancho: number; alto: number }) => {
  const { camera } = useThree();
  useLayoutEffect(() => {
    const base = distancia(ancho, alto);
    let giro = 0;
    let radio = base;
    let y = alto * 0.55 + 1.1;
    if (tipo === "orbita") {
      giro = interpolate(p, [0, 1], [-0.32, 0.32]);
      radio = base * 1.02;
    } else if (tipo === "acercar") {
      giro = 0.12;
      radio = interpolate(p, [0, 1], [base * 1.22, base * 0.86]);
    } else {
      giro = interpolate(p, [0, 1], [0.15, 0.4]);
      y = base * 0.85;
      radio = base * 0.7;
    }
    camera.position.set(Math.sin(giro) * radio, y, Math.cos(giro) * radio);
    // Se mira por debajo del centro del grupo: los objetos quedan en la mitad alta y el
    // tercio de abajo queda libre para los subtítulos.
    camera.lookAt(0, alto * 0.18 - 0.35, 0);
    camera.updateMatrixWorld();
  }, [camera, p, tipo, ancho, alto]);
  return null;
};

// Distancia de cámara para que quepa todo el grupo a lo ancho (vertical 9:16, fov 35).
// En vertical se deja que los secundarios se corten un poco por los lados antes que empequeñecer el foco.
const distancia = (ancho: number, alto: number) => Math.max(ancho * 2.4, alto * 3.3, 5);

const Fondo = ({ cielo, lejos }: { cielo: string; lejos: number }) => {
  const { scene } = useThree();
  useLayoutEffect(() => {
    scene.background = new Color(cielo);
    return () => {
      scene.background = null;
    };
  }, [scene, cielo]);
  // La niebla empieza detrás del grupo: funde el suelo con el fondo sin tapar los objetos.
  return <fog attach="fog" args={[cielo, lejos * 1.3, lejos * 3]} />;
};

const Composicion = ({ objetos, fondo = "estudio", movimiento = "orbita", entrada = "pop", escala, duracion, color }:
  Objetos3DProps & ContextoGrafico) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const validos = objetos.filter((o) => o.modelo in BIBLIOTECA).slice(0, 5);
  const lista = validos.length ? validos : [{ modelo: "estrella" }];
  const urls = lista.map((o) => BIBLIOTECA[o.modelo].url);
  const modelos = useModelos(urls);
  const piezas = useMemo(
    () => {
      if (!modelos) return [];
      // Escala real: el objeto más alto mide como uno grande y el resto en proporción a sus metros.
      const real = escala === "real" ? MEDIDA.grande / Math.max(...lista.map((o) => BIBLIOTECA[o.modelo]?.metros ?? 1)) : null;
      return lista.map((o, i) => preparar(modelos[i], o, i, real));
    },
    [modelos, JSON.stringify(lista), escala],
  );
  const sitios = useMemo(() => colocar(piezas), [piezas]);
  const ancho = sitios.reduce((m, s, i) => Math.max(m, Math.abs(s.x) + piezas[i].ancho / 2), 1) * 2;
  const alto = piezas.reduce((m, p) => Math.max(m, p.alto), 1);
  useLayoutEffect(() => {
    for (const p of piezas) p.mixer?.setTime(f / fps);
  }, [piezas, f, fps]);

  const amb = AMBIENTE[fondo ?? "estudio"];
  const cielo = amb.cielo || color.fondo;
  const suelo = amb.suelo || color.fondo;
  const p = interpolate(f, [0, duracion], [0, 1], { easing: Easing.inOut(Easing.sin), extrapolateRight: "clamp" });
  // Entradas escalonadas en el primer 40 % del plano.
  const paso = Math.min(0.4 * duracion / Math.max(1, piezas.length), fps * 0.45);

  return (
    <>
      <Fondo cielo={cielo} lejos={distancia(ancho, alto)} />
      <Camara p={p} tipo={movimiento ?? "orbita"} ancho={ancho} alto={alto} />
      <hemisphereLight color="#ffffff" groundColor={suelo} intensity={fondo === "neon" ? 0.8 : 1.1} />
      <directionalLight position={[3.5, 7, 5]} intensity={fondo === "neon" ? 0.6 : 2.2} color={amb.luz} castShadow
        shadow-mapSize={[1024, 1024]} shadow-camera-left={-6} shadow-camera-right={6} shadow-camera-top={6}
        shadow-camera-bottom={-6} shadow-normalBias={0.03} />
      <directionalLight position={[-4, 3, -4]} intensity={fondo === "neon" ? 3 : 0.9} color={amb.relleno} />
      {fondo === "neon" && <pointLight position={[2.5, 1.5, 2]} intensity={12} distance={9} color={amb.luz} />}
      <mesh rotation={[-Math.PI / 2, 0, 0]} receiveShadow>
        <circleGeometry args={[200, 64]} />
        <meshStandardMaterial color={suelo} roughness={0.95} />
      </mesh>
      {fondo === "neon" && (
        <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0.01, 0]}>
          <ringGeometry args={[ancho * 0.55 + 0.4, ancho * 0.55 + 0.5, 96]} />
          <meshBasicMaterial color={amb.relleno} toneMapped={false} />
        </mesh>
      )}
      {piezas.map((pz, i) => {
        const inicio = i * paso;
        const s = spring({ frame: f - inicio, fps, config: { damping: 11, stiffness: 140, mass: 0.8 } });
        const caida = entrada === "caer"
          ? interpolate(spring({ frame: f - inicio, fps, config: { damping: 9, stiffness: 120 } }), [0, 1], [3.5, 0])
          : 0;
        const escala = entrada === "caer" ? (f >= inicio ? 1 : 0) : s;
        return (
          <group key={i} position={[sitios[i].x, caida, sitios[i].z]} rotation={[0, -sitios[i].x * 0.12, 0]}
            scale={Math.max(0.0001, escala)}>
            <primitive object={pz.obj} />
          </group>
        );
      })}
      {amb.bloom && (
        <EffectComposer multisampling={0}>
          <Bloom intensity={0.9} luminanceThreshold={0.6} luminanceSmoothing={0.2} mipmapBlur radius={0.6} />
        </EffectComposer>
      )}
    </>
  );
};

export const Objetos3D = (props: Objetos3DProps & ContextoGrafico) => {
  const { width, height } = useVideoConfig();
  return (
    <div style={{ position: "absolute", inset: 0 }}>
      <ThreeCanvas width={width} height={height} camera={{ fov: 35, near: 0.1, far: 400 }} dpr={1} shadows>
        <Composicion {...props} />
      </ThreeCanvas>
    </div>
  );
};
