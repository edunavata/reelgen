import { useCurrentFrame } from "remotion";
import { avance, useAvance, type ContextoGrafico } from "./timing";

export const Contador = ({ valor, unidad, etiqueta, duracion, color }: ContextoGrafico & {
  valor: number; unidad?: string; etiqueta: string;
}) => {
  const p = useAvance(duracion, 0.06, 0.60);
  return (
    <div style={{ fontFamily: "ReelFont, sans-serif", color: color.texto, borderTop: `5px solid ${color.texto}`, paddingTop: 22 }}>
      <div style={{ fontFamily: "monospace", fontWeight: 700, fontSize: 27, letterSpacing: 3 }}>{etiqueta}</div>
      <div style={{ fontSize: Math.abs(valor) >= 10000 ? 156 : 238, lineHeight: 1.12, letterSpacing: "-0.08em", color: color.acento }}>
        {Math.round(valor * p).toLocaleString("es-ES")}
        {unidad && <span style={{ fontSize: 74, marginLeft: 26, letterSpacing: "-0.05em" }}>{unidad}</span>}
      </div>
    </div>
  );
};

export const Barras = ({ datos, duracion, color }: ContextoGrafico & {
  datos: { etiqueta: string; valor: number }[];
}) => {
  const f = useCurrentFrame();
  const maximo = Math.max(1, ...datos.map((d) => d.valor));
  return (
    <div style={{ color: color.texto, fontFamily: "ReelFont, sans-serif", display: "grid", gap: 29 }}>
      {datos.map((d, i) => {
        const p = avance(f, i * duracion * 0.07, duracion * (0.50 + i * 0.07));
        return (
          <div key={i}>
            <div style={{ display: "flex", justifyContent: "space-between", fontSize: 38, gap: 18, marginBottom: 10 }}>
              <span>{d.etiqueta}</span><span>{Math.round(d.valor * p)}</span>
            </div>
            <div style={{ height: 24, background: color.panel, border: `2px solid ${color.texto}`, overflow: "hidden", borderRadius: 18 }}>
              <div style={{ width: `${100 * (d.valor / maximo) * p}%`, height: "100%", background: color.acento }} />
            </div>
          </div>
        );
      })}
    </div>
  );
};

export const Progreso = ({ valor, etiqueta, duracion, color }: ContextoGrafico & { valor: number; etiqueta: string }) => {
  const p = useAvance(duracion, 0.05, 0.65);
  return (
    <div style={{ background: color.panel, color: color.texto, padding: "30px 34px", borderRadius: 24, fontFamily: "ReelFont, sans-serif" }}>
      <div style={{ display: "flex", justifyContent: "space-between", fontSize: 31, gap: 15, marginBottom: 18 }}>
        <span>{etiqueta}</span><span>{Math.round(valor * p)}%</span>
      </div>
      <div style={{ height: 17, background: color.fondo, overflow: "hidden", borderRadius: 20 }}>
        <div style={{ width: `${valor * p}%`, height: "100%", background: color.acento }} />
      </div>
    </div>
  );
};
