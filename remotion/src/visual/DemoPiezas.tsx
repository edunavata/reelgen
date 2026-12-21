import { AbsoluteFill, Sequence, useVideoConfig } from "remotion";
import { ComposicionGrafica, DibujarGrafico, type Capa, type Grafico } from "./Grafica";
import { Dibujar3D, type Grafico3D } from "./tres/Grafico3D";

// Muestra de piezas nuevas: el juego de la pelota y el personaje 3D con varias acciones.
const tramos: { s: number; capas: Capa<Grafico | Grafico3D>[] }[] = [
  { s: 3, capas: [{ grafico: { tipo: "escenario3d", escena: "barrio", accion: "saluda" }, posicion: "fondo" }] },
  { s: 3, capas: [
    { grafico: { tipo: "pegatina", texto: "VILLAVERDE ALTO", color: "rojo", giro: -3 }, posicion: "arriba" },
    { grafico: { tipo: "personaje2d", pose: "movil", expresion: "sorpresa", habla: true, ropa: "#3c4a78" }, posicion: "abajo" },
    { grafico: { tipo: "pegatina", texto: "C4", color: "azul", giro: 4 }, posicion: "centro", desde: 0.3 },
  ] },
  { s: 2.5, capas: [
    { grafico: { tipo: "personaje2d", pose: "celebra", expresion: "feliz", pelo: "rizado", ropa: "#d24a3a" }, posicion: "abajo" },
    { grafico: { tipo: "pegatina", texto: "PIÑA", color: "verde", icono: "check", giro: -6 }, posicion: "arriba", desde: 0.25 },
  ] },
  { s: 5, capas: [{ grafico: { tipo: "pelota", senuelos: 2 }, posicion: "fondo" }] },
  { s: 2.5, capas: [{ grafico: { tipo: "personaje3d", accion: "saluda", expresion: "sorpresa", camara: "frontal" }, posicion: "fondo" },
    { grafico: { tipo: "tipografia", lineas: ["¿SABÍAS QUE…?"], estilo: "impacto" }, posicion: "arriba" }] },
  { s: 2.5, capas: [{ grafico: { tipo: "personaje3d", accion: "baila", camara: "orbita", particulas: 40 }, posicion: "fondo" },
    { grafico: { tipo: "sello", texto: "APROBADO" }, posicion: "abajo", desde: 0.4 }] },
  { s: 2.5, capas: [{ grafico: { tipo: "personaje3d", accion: "no", expresion: "enfado", camara: "detalle" }, posicion: "fondo" },
    { grafico: { tipo: "tipografia", lineas: ["NI DE BROMA"], estilo: "impacto" }, posicion: "arriba" }] },
];
export const duracionPiezas = tramos.reduce((a, t) => a + t.s, 0);

const es3D = (g: Grafico | Grafico3D): g is Grafico3D => g.tipo === "personaje3d" || g.tipo === "escenario3d";

export const DemoPiezas = () => {
  const { fps } = useVideoConfig();
  let desde = 0;
  return (
    <AbsoluteFill>
      {tramos.map(({ s, capas }, i) => {
        const n = Math.round(s * fps), from = desde;
        desde += n;
        return (
          <Sequence key={i} from={from} durationInFrames={n}>
            <ComposicionGrafica capas={capas} paleta={i % 2 ? "tinta" : "lima"} fondo duracion={n}
              dibujar={(g, d, color, completo) => es3D(g)
                ? <Dibujar3D grafico={g} duracion={d} color={color} completo={completo} />
                : <DibujarGrafico grafico={g as Grafico} duracion={d} color={color} />} />
          </Sequence>
        );
      })}
    </AbsoluteFill>
  );
};
