import { extend } from "@react-three/fiber";
import { useEffect, useMemo } from "react";
import { useCurrentFrame } from "remotion";
import { CanvasTexture, SRGBColorSpace } from "three";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";
import { avance, type ContextoGrafico } from "../timing";

const CajaRedonda = extend(RoundedBoxGeometry);
type Coord = [number, number, number];

const Caja = ({ tamano, posicion, color, brillo = 0.28 }: {
  tamano: Coord; posicion: Coord; color: string; brillo?: number;
}) => (
  <mesh position={posicion} castShadow receiveShadow>
    <CajaRedonda args={[...tamano, 2, Math.min(0.10, tamano[1] / 2)]} />
    <meshStandardMaterial color={color} roughness={brillo} metalness={0.08} />
  </mesh>
);

export const Base = ({ radio = 2.6, color = "#c87051" }: { radio?: number; color?: string }) => (
  <group>
    <mesh position={[0, 0.15, 0]} receiveShadow castShadow>
      <cylinderGeometry args={[radio, radio + 0.06, 0.30, 48]} />
      <meshStandardMaterial color={color} roughness={0.50} metalness={0.12} />
    </mesh>
    <mesh position={[0, 0.09, 0]}>
      <cylinderGeometry args={[radio + 0.035, radio + 0.04, 0.018, 48]} />
      <meshStandardMaterial color="#f4a874" roughness={0.33} metalness={0.25} />
    </mesh>
  </group>
);

const Hoja = ({ texto, encabezado }: { texto: string; encabezado: string }) => {
  const textura = useMemo(() => {
    const lienzo = document.createElement("canvas");
    lienzo.width = 512;
    lienzo.height = 448;
    const ctx = lienzo.getContext("2d");
    if (!ctx) throw new Error("No se pudo dibujar la página del calendario.");
    ctx.fillStyle = "#fff2cc"; ctx.fillRect(0, 0, 512, 448);
    ctx.fillStyle = "#bd303d"; ctx.fillRect(0, 0, 512, 105);
    ctx.fillStyle = "#fff5db";
    ctx.font = "bold 34px monospace"; ctx.textAlign = "center";
    ctx.fillText(encabezado, 256, 69, 450);
    ctx.fillStyle = "#292034"; ctx.font = "900 210px sans-serif";
    ctx.fillText(texto, 256, 352, 440);
    const tex = new CanvasTexture(lienzo);
    tex.colorSpace = SRGBColorSpace;
    return tex;
  }, [texto, encabezado]);
  useEffect(() => () => textura.dispose(), [textura]);
  return (
    <group position={[0, -1.03, 0]}>
      <mesh castShadow receiveShadow>
        <planeGeometry args={[2.65, 2.06]} />
        <meshStandardMaterial map={textura} roughness={0.78} />
      </mesh>
      <mesh position={[0, 0, -0.003]} rotation={[0, Math.PI, 0]} receiveShadow>
        <planeGeometry args={[2.65, 2.06]} />
        <meshStandardMaterial color="#eddfc2" roughness={0.83} />
      </mesh>
    </group>
  );
};

export const Calendario3D = ({ dias, etiqueta, duracion }: ContextoGrafico & {
  dias: string[]; etiqueta: string;
}) => {
  const f = useCurrentFrame();
  const tramo = duracion / dias.length;
  const i = Math.min(dias.length - 1, Math.max(0, Math.floor(f / tramo)));
  const p = avance(f - i * tramo, 0, tramo * 0.67);
  return (
    <group scale={0.84}>
      <Base radio={2.25} color="#ac4f4f" />
      <group position={[0, 0.32, 0]}>
        <Caja tamano={[3.02, 0.26, 1.33]} posicion={[0, 0.12, -0.15]} color="#59182e" />
        <Caja tamano={[2.86, 2.26, 0.16]} posicion={[0, 1.24, -0.19]} color="#772a3c" />
        <group position={[0, 2.35, -0.055]}><Hoja texto={dias[i]} encabezado={etiqueta} /></group>
        {i > 0 && p < 1 && <group position={[0, 2.35, 0.015]} rotation={[Math.PI * 1.12 * p, 0, 0]}>
          <Hoja texto={dias[i - 1]} encabezado={etiqueta} />
        </group>}
        {[-0.88, 0.88].map((x) => (
          <mesh key={x} position={[x, 2.35, 0.05]} rotation={[0, Math.PI / 2, 0]} castShadow>
            <torusGeometry args={[0.19, 0.045, 8, 22]} />
            <meshStandardMaterial color="#ffae6a" metalness={0.65} roughness={0.26} />
          </mesh>
        ))}
      </group>
    </group>
  );
};

// Caída por tramos balísticos y rebotes amortiguados. Cada altura depende solo del tiempo.
export const alturaApilado = (t: number): number => {
  const gravedad = 22;
  const inicial = 1.48;
  const impacto = Math.sqrt(2 * inicial / gravedad);
  if (t <= 0) return inicial;
  if (t < impacto) return inicial - 0.5 * gravedad * t * t;
  let restante = t - impacto;
  let velocidad = gravedad * impacto * 0.25;
  for (let rebote = 0; rebote < 3; rebote++) {
    const vuelo = 2 * velocidad / gravedad;
    if (restante < vuelo) return velocidad * restante - 0.5 * gravedad * restante * restante;
    restante -= vuelo;
    velocidad *= 0.25;
  }
  return 0;
};

export const Apilado3D = ({ cantidad, duracion }: ContextoGrafico & { cantidad: number }) => {
  const f = useCurrentFrame();
  const intervalo = duracion * 0.80 / cantidad;
  const colores = ["#ff7952", "#f0ad3b", "#97c9a6", "#d16487"];
  const escala = Math.min(1, 6 / cantidad);
  return (
    <group>
      <Base radio={2.43} color="#513a87" />
      <group scale={escala} position={[0, 0.3, 0]}>
        {Array.from({ length: cantidad }, (_, i) => {
          const t = (f - i * intervalo) / intervalo;
          if (t < 0) return null;
          const altura = alturaApilado(t);
          return (
            <group key={i} position={[0, 0.20 + i * 0.34 + altura, 0]} rotation={[0, i % 2 ? 0.12 : -0.12, altura * 0.06]}>
              <Caja tamano={[2.60, 0.25, 1.59]} posicion={[0, 0, 0]} color={colores[i % colores.length]} />
              <Caja tamano={[2.71, 0.10, 1.71]} posicion={[0, 0.155, 0]} color="#f9deac" />
              <Caja tamano={[0.51, 0.16, 0.10]} posicion={[0, 0.11, 0.85]} color="#843853" />
            </group>
          );
        })}
      </group>
    </group>
  );
};

const Pizza = () => (
  <group>
    <mesh castShadow receiveShadow position={[0, -0.15, 0]}>
      <cylinderGeometry args={[1.58, 1.59, 0.28, 48]} />
      <meshStandardMaterial color="#b65324" roughness={0.87} />
    </mesh>
    <mesh receiveShadow position={[0, 0.02, 0]}>
      <cylinderGeometry args={[1.46, 1.46, 0.075, 48]} />
      <meshStandardMaterial color="#f4bd44" roughness={0.65} />
    </mesh>
    <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -0.02, 0]} castShadow>
      <torusGeometry args={[1.49, 0.115, 10, 48]} />
      <meshStandardMaterial color="#dd813b" roughness={0.85} />
    </mesh>
    {Array.from({ length: 12 }, (_, i) => {
      const radio = 0.27 + 0.84 * Math.sqrt(i / 12), angulo = i * 2.399963;
      return (
        <mesh key={i} position={[radio * Math.cos(angulo), 0.09, radio * Math.sin(angulo)]} rotation={[0, 0, 0.06 * (i % 3)]} castShadow>
          <cylinderGeometry args={[0.15 + i % 3 * 0.012, 0.17, 0.045, 16]} />
          <meshStandardMaterial color={i % 3 === 0 ? "#9d3a2a" : "#c33e37"} roughness={0.68} />
        </mesh>
      );
    })}
  </group>
);

const Mancuerna = () => (
  <group rotation={[0, 0, 0.27]}>
    <mesh rotation={[0, 0, Math.PI / 2]} castShadow>
      <cylinderGeometry args={[0.13, 0.13, 2.6, 20]} />
      <meshStandardMaterial color="#d3dae2" metalness={0.63} roughness={0.32} />
    </mesh>
    {[-1.28, -0.93, 0.93, 1.28].map((x, i) => (
      <mesh key={x} position={[x, 0, 0]} rotation={[0, 0, Math.PI / 2]} castShadow receiveShadow>
        <cylinderGeometry args={[i % 3 ? 0.66 : 0.75, i % 3 ? 0.66 : 0.75, 0.29, 8]} />
        <meshStandardMaterial color={i % 3 ? "#253457" : "#a454bb"} roughness={0.4} metalness={0.26} />
      </mesh>
    ))}
  </group>
);

const Croqueta = () => (
  <group rotation={[0, 0, 0.42]}>
    <mesh castShadow>
      <capsuleGeometry args={[0.62, 1.08, 12, 24]} />
      <meshStandardMaterial color="#b76722" roughness={0.94} />
    </mesh>
    {Array.from({ length: 38 }, (_, i) => {
      const y = (i / 37 - 0.5) * 2.1, a = i * 2.399963;
      const r = Math.sqrt(Math.max(0, 0.63 ** 2 - Math.max(0, Math.abs(y) - 0.54) ** 2));
      return (
        <mesh key={i} position={[r * Math.cos(a), y, r * Math.sin(a)]} rotation={[i, a, 0]}>
          <dodecahedronGeometry args={[0.046 + (i % 5) * 0.009, 0]} />
          <meshStandardMaterial color={i % 2 === 0 ? "#e5a944" : "#87351c"} roughness={0.97} />
        </mesh>
      );
    })}
  </group>
);

export type Objeto = "pizza" | "mancuerna" | "croqueta";

export const Objeto3D = ({ objeto, duracion }: ContextoGrafico & { objeto: Objeto }) => {
  const f = useCurrentFrame();
  const t = f / duracion;
  return (
    <group>
      <Base radio={2.2} color={objeto === "pizza" ? "#8b2542" : "#396365"} />
      <group position={[0, 1.34 + Math.sin(t * Math.PI * 2) * 0.15, 0]} rotation={[objeto === "pizza" ? 0.39 : 0.12, t * 5 - 0.5, 0.10]}>
        {objeto === "pizza" ? <Pizza /> : objeto === "mancuerna" ? <Mancuerna /> : <Croqueta />}
      </group>
    </group>
  );
};
