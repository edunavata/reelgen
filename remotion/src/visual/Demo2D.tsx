import { AbsoluteFill, Sequence, useVideoConfig } from "remotion";
import { ComposicionGrafica, DibujarGrafico, type Capa } from "./Grafica";
import type { Paleta } from "./timing";

export const muestras2D: { paleta: Paleta; capas: Capa[] }[] = [
  { paleta: "tinta", capas: [
    { grafico: { tipo: "tipografia", lineas: ["EMPIEZO", "EL LUNES."], etiqueta: "UNA COMEDIA DE HÁBITOS", estilo: "impacto" } },
    { grafico: { tipo: "progreso", valor: 12, etiqueta: "PROPÓSITO CUMPLIDO" }, posicion: "abajo", desde: 0.29 },
  ] },
  { paleta: "crema", capas: [
    { grafico: { tipo: "tipografia", lineas: ["Otra semana."], etiqueta: "EL CALENDARIO" }, posicion: "arriba" },
    { grafico: { tipo: "calendario", dias: ["08", "15", "22", "29"], etiqueta: "LUNES" } },
  ] },
  { paleta: "lima", capas: [
    { grafico: { tipo: "tipografia", lineas: ["Plan de ataque"], etiqueta: "ANTES DEL GIMNASIO" }, posicion: "arriba" },
    { grafico: { tipo: "lista", etiqueta: "PENDIENTES", items: ["Comprar táperes", "Hacer la compra", "Ir al gimnasio"] } },
    { grafico: { tipo: "sello", texto: "Mañana" }, posicion: "abajo", desde: 0.52 },
  ] },
  { paleta: "tinta", capas: [
    { grafico: { tipo: "tipografia", lineas: ["La letra pequeña"], etiqueta: "BALANCE DE LA SEMANA" }, posicion: "arriba" },
    { grafico: { tipo: "barras", datos: [{ etiqueta: "Táperes", valor: 7 }, { etiqueta: "Croquetas", valor: 4 }, { etiqueta: "Visitas al gym", valor: 0 }] } },
  ] },
  { paleta: "tomate", capas: [
    { grafico: { tipo: "recibo", etiqueta: "PEDIDO", items: ["01  pizza familiar", "01  extra de queso", "00  ensaladas"], total: "TOTAL  /  LUNES" } },
    { grafico: { tipo: "sello", texto: "Pagado" }, posicion: "abajo", desde: 0.52 },
  ] },
  { paleta: "crema", capas: [
    { grafico: { tipo: "contador", etiqueta: "MAÑANA SERÁ EL", valor: 1095, unidad: "día" } },
    { grafico: { tipo: "tipografia", lineas: ["Otra vez."], estilo: "impacto" }, posicion: "abajo", desde: 0.67 },
  ] },
];

export const Demo2D = () => {
  const { fps } = useVideoConfig();
  const n = fps * 3;
  return (
    <AbsoluteFill>
      {muestras2D.map((muestra, i) => (
        <Sequence key={i} from={i * n} durationInFrames={n}>
          <ComposicionGrafica {...muestra} fondo duracion={n} transicion={i ? "barrido" : undefined}
            dibujar={(grafico, duracion, color) => <DibujarGrafico grafico={grafico} duracion={duracion} color={color} />} />
        </Sequence>
      ))}
    </AbsoluteFill>
  );
};
