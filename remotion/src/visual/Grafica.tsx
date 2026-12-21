import { AbsoluteFill, Sequence, useCurrentFrame, useVideoConfig } from "remotion";
import type { ReactNode } from "react";
import { Barras, Contador, Progreso } from "./Datos";
import { Calendario, ListaEscrita, Recibo, Sello } from "./Papel";
import { Pelota } from "./Pelota";
import { Pegatina, type ColorPegatina } from "./Pegatina";
import { Emoji, type AnimacionEmoji } from "./Emoji";
import { Personaje2D, type Expresion2D, type Pose } from "./Personaje2D";
import { Tipografia } from "./Tipo";
import { avance, paletas, type Colores, type Paleta } from "./timing";

export type Grafico =
  | { tipo: "tipografia"; lineas: string[]; etiqueta?: string; estilo?: "bloque" | "impacto" }
  | { tipo: "contador"; valor: number; etiqueta: string; unidad?: string }
  | { tipo: "barras"; datos: { etiqueta: string; valor: number }[] }
  | { tipo: "progreso"; valor: number; etiqueta: string }
  | { tipo: "calendario"; dias: string[]; etiqueta: string }
  | { tipo: "lista"; items: string[]; etiqueta?: string; marcadas?: number }
  | { tipo: "sello"; texto: string }
  | { tipo: "recibo"; etiqueta: string; items: string[]; total: string }
  | { tipo: "pelota"; senuelos: number; silueta?: "persona" | "ninguna"; rotulo?: string }
  | { tipo: "pegatina"; texto: string; color?: ColorPegatina; icono?: "check" | "cruz" | null; giro?: number; emoji?: string | null }
  | { tipo: "emoji"; emoji: string; animacion?: AnimacionEmoji | null; cantidad?: number | null }
  | { tipo: "personaje2d"; pose?: Pose; expresion?: Expresion2D; habla?: boolean;
      pelo?: "corto" | "largo" | "rizado" | "calvo"; ropa?: string };

export type Capa<T = Grafico> = {
  grafico: T;
  posicion?: "arriba" | "centro" | "abajo" | "fondo";
  desde?: number;
  hasta?: number;
};

export const DibujarGrafico = ({ grafico, duracion, color }: { grafico: Grafico; duracion: number; color: Colores }) => {
  const props = { duracion, color };
  switch (grafico.tipo) {
    case "tipografia": return <Tipografia {...props} {...grafico} />;
    case "contador": return <Contador {...props} {...grafico} />;
    case "barras": return <Barras {...props} {...grafico} />;
    case "progreso": return <Progreso {...props} {...grafico} />;
    case "calendario": return <Calendario {...props} {...grafico} />;
    case "lista": return <ListaEscrita {...props} {...grafico} />;
    case "sello": return <Sello {...props} {...grafico} />;
    case "recibo": return <Recibo {...props} {...grafico} />;
    case "pelota": return <Pelota {...grafico} duracion={duracion} />;
    case "pegatina": return <Pegatina {...grafico} />;
    case "emoji": return <Emoji {...grafico} />;
    case "personaje2d": return <Personaje2D {...grafico} />;
  }
};

const centroY = { arriba: 222, centro: 750, abajo: 1070 } as const;

export const Fondo = ({ color, transparente }: { color: Colores; transparente: boolean }) => (
  <AbsoluteFill style={{
    backgroundColor: transparente ? undefined : color.fondo,
    backgroundImage: transparente
      ? "linear-gradient(180deg, #120e26a8, transparent 38%, transparent 57%, #120e26a0)"
      : `radial-gradient(circle at 54% 26%, ${color.panel}, transparent 67%), radial-gradient(${color.texto}30 1px, transparent 1px)`,
    backgroundSize: transparente ? undefined : "100% 100%, 12px 12px",
  }} />
);

export const Transicion = ({ color, tipo }: { color: Colores; tipo: "barrido" | "destello" }) => {
  const f = useCurrentFrame(), { fps } = useVideoConfig();
  const p = avance(f, 0, fps * 0.30);
  return (
    <AbsoluteFill style={{
      pointerEvents: "none", background: color.acento,
      opacity: tipo === "destello" ? (1 - p) * 0.46 : p < 1 ? 1 : 0,
      transform: tipo === "barrido" ? `translateX(${-106 * p}%) skewX(-7deg)` : undefined,
    }} />
  );
};

export const ComposicionGrafica = <T,>({ capas, duracion, paleta, fondo, transicion, dibujar }: {
  capas: Capa<T>[]; duracion: number; paleta: Paleta; fondo: boolean;
  transicion?: "barrido" | "destello";
  dibujar: (grafico: T, duracion: number, color: Colores, fondo: boolean) => ReactNode;
}) => {
  const { width, height } = useVideoConfig();
  const escala = Math.min(width / 1080, height / 1920);
  const color = paletas[paleta];
  return (
    <AbsoluteFill style={{ overflow: "hidden" }}>
      <Fondo color={color} transparente={!fondo} />
      {capas.map((capa, i) => {
        const inicio = Math.min(duracion - 1, Math.round((capa.desde ?? 0) * duracion));
        const fin = Math.round((capa.hasta ?? 1) * duracion);
        const n = Math.max(1, fin - inicio);
        const posicion = capa.posicion ?? "centro";
        return (
          <Sequence key={i} from={inicio} durationInFrames={n} name={posicion}>
            {posicion === "fondo" ? dibujar(capa.grafico, n, color, true) : (
              <div style={{
                position: "absolute", left: "50%", top: `${100 * centroY[posicion] / 1920}%`, width: 900,
                transform: `translate(-50%, -50%) scale(${escala})`, transformOrigin: "center center",
              }}>
                {dibujar(capa.grafico, n, color, false)}
              </div>
            )}
          </Sequence>
        );
      })}
      {transicion && <Transicion color={color} tipo={transicion} />}
    </AbsoluteFill>
  );
};
