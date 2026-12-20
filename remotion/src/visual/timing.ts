import { Easing, interpolate, useCurrentFrame } from "remotion";

export const avance = (fotograma: number, inicio: number, fin: number) =>
  interpolate(fotograma, [inicio, Math.max(inicio + 1, fin)], [0, 1], {
    extrapolateLeft: "clamp",
    extrapolateRight: "clamp",
    easing: Easing.out(Easing.cubic),
  });

// Sequence da a cada capa un reloj local, incluso al renderizar los fotogramas fuera de orden.
export const useAvance = (duracion: number, inicio = 0, tramo = 0.35) =>
  avance(useCurrentFrame(), duracion * inicio, duracion * (inicio + tramo));

export const paletas = {
  crema: { fondo: "#f7e8cd", texto: "#211b27", acento: "#c7362b", panel: "#fffaec" },
  tinta: { fondo: "#242036", texto: "#fff2df", acento: "#d8f56a", panel: "#332c4b" },
  tomate: { fondo: "#a92432", texto: "#fff3de", acento: "#ffc864", panel: "#7f1a28" },
  lima: { fondo: "#cee771", texto: "#20242b", acento: "#753086", panel: "#eaf7ac" },
} as const;

export type Paleta = keyof typeof paletas;
export type Colores = (typeof paletas)[Paleta];
export type ContextoGrafico = { duracion: number; color: Colores };
