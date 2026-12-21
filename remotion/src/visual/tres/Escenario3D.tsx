import { ThreeCanvas } from "@remotion/three";
import { useThree } from "@react-three/fiber";
import { useLayoutEffect, useMemo } from "react";
import { Easing, interpolate, random, useCurrentFrame, useVideoConfig } from "remotion";
import { Color, Mesh, type Group } from "three";
import { Figura, ROBOT, useModelos, type Accion, type Modelo } from "./Personaje3D";
import garaje from "./modelos/kenney/building-garage.glb";
import edificioA from "./modelos/kenney/building-small-a.glb";
import edificioB from "./modelos/kenney/building-small-b.glb";
import edificioC from "./modelos/kenney/building-small-c.glb";
import edificioD from "./modelos/kenney/building-small-d.glb";
import cesped from "./modelos/kenney/grass.glb";
import arboles from "./modelos/kenney/grass-trees.glb";
import arbolesAltos from "./modelos/kenney/grass-trees-tall.glb";
import fuente from "./modelos/kenney/pavement-fountain.glb";
import acera from "./modelos/kenney/pavement.glb";
import cruce from "./modelos/kenney/road-intersection.glb";
import calle from "./modelos/kenney/road-straight.glb";
import farolas from "./modelos/kenney/road-straight-lightposts.glb";
import camionRojo from "./modelos/kenney/vehicle-truck-red.glb";
import camionAmarillo from "./modelos/kenney/vehicle-truck-yellow.glb";

// Escenario 3D a pantalla completa: un barrio en maqueta con piezas de Kenney (CC0). Sirve para
// situar un lugar. La cámara se acerca despacio y, si se pide, el robot actúa en la plaza.

export type Escenario3DProps = { escena: "barrio" | "barrio_noche"; accion?: Accion | null };

const URLS = [edificioA, edificioB, edificioC, edificioD, garaje, arboles, arbolesAltos, cesped, fuente,
  acera, calle, farolas, cruce, camionRojo, camionAmarillo, ROBOT];
const [EA, EB, EC, ED, GA, AR, AT, CE, FU, AC, CA, FA, CR, TR, TY, RO] = URLS.map((_, i) => i);
const N = 4; // la maqueta va de -N a N casillas

// Qué hay en cada casilla: calles en cruz, plaza con fuente y manzanas alrededor.
const casilla = (x: number, z: number): { m: number; giro: number } => {
  if (x === 0 && z === 0) return { m: CR, giro: 0 };
  if (z === 0) return { m: Math.abs(x) % 3 === 2 ? FA : CA, giro: Math.PI / 2 };
  if (x === 0) return { m: Math.abs(z) % 3 === 2 ? FA : CA, giro: 0 };
  if (x === 1 && z === 1) return { m: FU, giro: 0 };
  if (Math.abs(x) + Math.abs(z) <= 3 && x > 0 && z > 0) return { m: AC, giro: 0 };
  const r = random(`casilla-${x}-${z}`);
  // Delante de la cámara solo hay parque, para que nada tape la plaza.
  if (x > 0 && z > 0) return { m: r < 0.4 ? AR : r < 0.55 ? AT : CE, giro: 0 };
  const m = r < 0.18 ? AR : r < 0.3 ? AT : r < 0.36 ? CE : r < 0.42 ? GA : [EA, EB, EC, ED][Math.floor(r * 40) % 4];
  // Los edificios miran a la calle más cercana.
  const giro = Math.abs(x) < Math.abs(z) ? (x > 0 ? -Math.PI / 2 : Math.PI / 2) : z > 0 ? Math.PI : 0;
  return { m, giro };
};

const Pieza = ({ modelo, x, z, giro, escala = 1 }: { modelo: Modelo; x: number; z: number; giro: number; escala?: number }) => {
  const obj = useMemo(() => {
    const o = modelo.escena.clone(true) as Group;
    o.traverse((m) => { if (m instanceof Mesh) { m.castShadow = true; m.receiveShadow = true; } });
    return o;
  }, [modelo]);
  return <primitive object={obj} position={[x, 0, z]} rotation={[0, giro, 0]} scale={escala} />;
};

const Camara = ({ p }: { p: number }) => {
  const { camera } = useThree();
  useLayoutEffect(() => {
    const giro = 0.55 + 0.35 * p;
    const radio = 9.8 - 2.2 * p;
    camera.position.set(Math.sin(giro) * radio, 6.4 - 1.6 * p, Math.cos(giro) * radio);
    camera.lookAt(0.6, 0.4, 0.6);
    camera.updateMatrixWorld();
  }, [camera, p]);
  return null;
};

const Cielo = ({ noche }: { noche: boolean }) => {
  const { scene } = useThree();
  useLayoutEffect(() => {
    scene.background = new Color(noche ? "#1b1d4a" : "#9fd6ff");
    return () => { scene.background = null; };
  }, [scene, noche]);
  return <fog attach="fog" args={[noche ? "#1b1d4a" : "#cfeaff", 10, 26]} />;
};

const Maqueta = ({ escena, accion, duracion }: Escenario3DProps & { duracion: number }) => {
  const f = useCurrentFrame();
  const modelos = useModelos(URLS);
  const noche = escena === "barrio_noche";
  const p = interpolate(f, [0, duracion], [0, 1], { easing: Easing.inOut(Easing.sin), extrapolateRight: "clamp" });
  const celdas = useMemo(() => {
    const c: { x: number; z: number; m: number; giro: number }[] = [];
    for (let x = -N; x <= N; x++) for (let z = -N; z <= N; z++) c.push({ x, z, ...casilla(x, z) });
    return c;
  }, []);
  // Camiones por la calle principal, en bucle.
  const t = f / 30;
  const camiones = [
    { m: TR, x: ((t * 1.4) % (2 * N + 2)) - N - 1, z: -0.22, giro: Math.PI / 2 },
    { m: TY, x: N + 1 - ((t * 1.1 + 4) % (2 * N + 2)), z: 0.22, giro: -Math.PI / 2 },
  ];
  return (
    <>
      <Cielo noche={noche} />
      <Camara p={p} />
      <hemisphereLight color={noche ? "#8a8cff" : "#ffffff"} groundColor="#6b7a5a" intensity={noche ? 0.6 : 1.3} />
      <directionalLight position={[5, 9, 4]} intensity={noche ? 0.5 : 2.4} color={noche ? "#b9c4ff" : "#fff3dc"} castShadow
        shadow-mapSize={[1024, 1024]} shadow-camera-left={-6} shadow-camera-right={6} shadow-camera-top={6}
        shadow-camera-bottom={-6} shadow-normalBias={0.03} />
      {noche && <pointLight position={[1, 1.5, 1]} intensity={6} distance={6} color="#ffc86a" />}
      <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -0.02, 0]} receiveShadow>
        <planeGeometry args={[60, 60]} />
        <meshStandardMaterial color={noche ? "#2a3550" : "#8fcf7a"} />
      </mesh>
      {modelos && (
        <>
          {celdas.map((c) => <Pieza key={`${c.x}-${c.z}`} modelo={modelos[c.m]} x={c.x} z={c.z} giro={c.giro} />)}
          {camiones.map((c, i) => <Pieza key={i} modelo={modelos[c.m]} x={c.x} z={c.z} giro={c.giro} escala={0.28} />)}
          {accion && (
            <group position={[1, 0.06, 1.75]} rotation={[0, 0.5, 0]}>
              <Figura modelo={modelos[RO]} accion={accion} duracion={duracion} alto={0.75} />
            </group>
          )}
        </>
      )}
    </>
  );
};

export const Escenario3D = ({ escena, accion, duracion }: Escenario3DProps & { duracion: number }) => {
  const { width, height } = useVideoConfig();
  return (
    <div style={{ position: "absolute", inset: 0 }}>
      <ThreeCanvas width={width} height={height} camera={{ fov: 40, near: 0.1, far: 80 }} dpr={1} shadows>
        <Maqueta escena={escena} accion={accion} duracion={duracion} />
      </ThreeCanvas>
    </div>
  );
};
