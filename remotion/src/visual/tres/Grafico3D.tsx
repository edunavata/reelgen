import { useMemo } from "react";
import { random, useCurrentFrame } from "remotion";
import { Escenario, type Vista } from "./Escenario";
import { Apilado3D, Calendario3D, Objeto3D, type Objeto } from "./Modelos";
import { Torre3D } from "./Torre";
import { Personaje3D, type Accion, type Expresion } from "./Personaje3D";
import { Escenario3D } from "./Escenario3D";
import { Objetos3D, type Objetos3DProps } from "./Objetos3D";
import type { ContextoGrafico } from "../timing";

export type Grafico3D = (
  | { tipo: "calendario3d"; dias: string[]; etiqueta: string }
  | { tipo: "apilado3d"; cantidad: number }
  | { tipo: "objeto3d"; objeto: Objeto }
  | { tipo: "particulas3d"; cantidad: number }
  | { tipo: "torre3d"; pisos: number; actual: number; llegada?: number }
  | { tipo: "personaje3d"; accion: Accion; expresion?: Expresion | null }
  | { tipo: "escenario3d"; escena: "barrio" | "barrio_noche"; accion?: Accion | null }
  | ({ tipo: "objetos3d" } & Objetos3DProps)
) & { camara?: Vista; particulas?: number };

const Particulas = ({ cantidad, duracion, color }: ContextoGrafico & { cantidad: number }) => {
  const f = useCurrentFrame();
  const semillas = useMemo(() => Array.from({ length: cantidad }, (_, i) => ({
    altura: random(`altura-${i}`),
    radio: random(`radio-${i}`),
    giro: random(`giro-${i}`),
  })), [cantidad]);
  const posiciones = new Float32Array(cantidad * 3);
  const t = f / duracion;
  semillas.forEach(({ altura, radio, giro }, i) => {
    const r = 1.20 + radio * 2.3 + Math.sin(t * 3 + giro * 7) * 0.42;
    const a = giro * Math.PI * 2 + t * (2.3 + radio);
    posiciones.set([Math.cos(a) * r, 0.4 + (altura + t * (0.25 + radio * 0.43)) % 1 * 3.5, Math.sin(a) * r], i * 3);
  });
  return (
    <points frustumCulled={false}>
      <bufferGeometry>
        <bufferAttribute attach="attributes-position" args={[posiciones, 3]} />
      </bufferGeometry>
      <pointsMaterial color={color.acento} size={0.074} sizeAttenuation transparent opacity={0.75} depthWrite={false} />
    </points>
  );
};

export const Dibujar3D = ({ grafico, duracion, color, completo }: ContextoGrafico & {
  grafico: Grafico3D; completo: boolean;
}) => {
  const props = { duracion, color };
  // La torre trae su propio cielo, ciudad y bloom, y ocupa toda la pantalla.
  if (grafico.tipo === "torre3d") return <Torre3D {...grafico} duracion={duracion} />;
  if (grafico.tipo === "escenario3d") return <Escenario3D {...grafico} duracion={duracion} />;
  if (grafico.tipo === "objetos3d") return <Objetos3D {...grafico} {...props} />;
  return (
    <Escenario {...props} vista={grafico.camara ?? "orbita"} completo={completo} hijos={
      <>
        {grafico.tipo === "calendario3d" && <Calendario3D {...props} {...grafico} />}
        {grafico.tipo === "apilado3d" && <Apilado3D {...props} {...grafico} />}
        {grafico.tipo === "objeto3d" && <Objeto3D {...props} {...grafico} />}
        {grafico.tipo === "personaje3d" && <Personaje3D {...props} accion={grafico.accion} expresion={grafico.expresion} />}
        {grafico.tipo === "particulas3d" && <Particulas {...props} cantidad={grafico.cantidad} />}
        {!!grafico.particulas && <Particulas {...props} cantidad={grafico.particulas} />}
      </>
    } />
  );
};
