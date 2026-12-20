import { AbsoluteFill, Composition, registerRoot } from "remotion";
import { Personalizada } from "./Personalizada";
import pedido from "./pedido.json";
import { ComposicionGrafica, DibujarGrafico, type Capa, type Grafico } from "../src/visual/Grafica";
import { Dibujar3D, type Grafico3D } from "../src/visual/tres/Grafico3D";

const pedir = pedido.capas as Capa<Grafico>[];
const hibrida: Capa<Grafico | Grafico3D>[] = [
  { grafico: { tipo: "objeto3d", objeto: "pizza", particulas: 34 }, posicion: "fondo" },
  pedir[0],
  pedir[2],
];

const Parametrizada = () => (
  <ComposicionGrafica capas={pedir} paleta="tomate" fondo duracion={90}
    dibujar={(grafico, duracion, color) => <DibujarGrafico grafico={grafico} duracion={duracion} color={color} />} />
);

const Hibrida = () => (
  <ComposicionGrafica capas={hibrida} paleta="tomate" fondo duracion={90}
    dibujar={(grafico, duracion, color, completo) => grafico.tipo === "objeto3d"
      ? <Dibujar3D grafico={grafico} duracion={duracion} color={color} completo={completo} />
      : <DibujarGrafico grafico={grafico as Grafico} duracion={duracion} color={color} />} />
);

const Root = () => (
  <>
    {[Personalizada, Parametrizada, Hibrida].map((Componente) => (
      <Composition key={Componente.name} id={Componente.name} width={540} height={960} fps={30} durationInFrames={90}
        component={() => <AbsoluteFill style={{ containerType: "inline-size" }}><Componente /></AbsoluteFill>} />
    ))}
  </>
);

registerRoot(Root);
