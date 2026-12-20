import { AbsoluteFill, Sequence, useVideoConfig } from "remotion";
import { ComposicionGrafica, DibujarGrafico, type Capa, type Grafico } from "./Grafica";
import { Dibujar3D, type Grafico3D } from "./tres/Grafico3D";
import type { Paleta } from "./timing";

export const muestras3D: { paleta: Paleta; titulo: string; grafico: Grafico3D }[] = [
  { paleta: "crema", titulo: "LUNES, OTRA VEZ", grafico: { tipo: "calendario3d", etiqueta: "LUNES", dias: ["08", "15", "22", "29"] } },
  { paleta: "tinta", titulo: "SIETE TÁPERES", grafico: { tipo: "apilado3d", cantidad: 7, particulas: 34 } },
  { paleta: "lima", titulo: "SUSCRIPCIÓN AL GYM", grafico: { tipo: "objeto3d", objeto: "mancuerna", camara: "detalle" } },
  { paleta: "tomate", titulo: "PIZZA FAMILIAR", grafico: { tipo: "objeto3d", objeto: "pizza", particulas: 65, camara: "detalle" } },
];

export const Demo3D = () => {
  const { fps } = useVideoConfig();
  const n = Math.round(3.5 * fps);
  return (
    <AbsoluteFill>
      {muestras3D.map(({ paleta, titulo, grafico }, i) => {
        const capas: Capa<Grafico | Grafico3D>[] = [
          { grafico, posicion: "fondo" },
          { grafico: { tipo: "tipografia", lineas: [titulo], estilo: "impacto" }, posicion: "arriba" },
        ];
        return (
          <Sequence key={i} from={i * n} durationInFrames={n}>
            <ComposicionGrafica capas={capas} paleta={paleta} fondo duracion={n}
              dibujar={(capa, duracion, color, completo) => capa.tipo === "tipografia"
                ? <DibujarGrafico grafico={capa} duracion={duracion} color={color} />
                : <Dibujar3D grafico={capa as Grafico3D} duracion={duracion} color={color} completo={completo} />} />
          </Sequence>
        );
      })}
    </AbsoluteFill>
  );
};
