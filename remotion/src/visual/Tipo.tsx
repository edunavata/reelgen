import { Fragment } from "react";
import { useCurrentFrame, useVideoConfig, spring } from "remotion";
import { avance, type ContextoGrafico } from "./timing";

type Props = ContextoGrafico & {
  lineas: string[];
  etiqueta?: string;
  estilo?: "bloque" | "impacto";
};

export const Tipografia = ({ lineas, etiqueta, estilo, duracion, color }: Props) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const impacto = estilo === "impacto";
  return (
    <div style={{ color: color.texto, fontWeight: 900, fontFamily: "ReelFont, sans-serif" }}>
      {etiqueta && (
        <div style={{ fontFamily: "monospace", fontSize: 26, letterSpacing: 4, marginBottom: 26 }}>
          {etiqueta}
        </div>
      )}
      {lineas.map((linea, i) => {
        const partes = linea.split(" ");
        return (
          <div
            key={i}
            style={{
              fontSize: Math.min(impacto ? 158 : 118, 1300 / Math.max(8, linea.length)),
              letterSpacing: "-0.075em",
              lineHeight: 1.02,
              color: i === lineas.length - 1 ? color.acento : color.texto,
              paddingBottom: 8,
            }}
          >
            {partes.map((palabra, j) => {
              const demora = Math.min(duracion * 0.12, fps * 0.16) * i + j * 2;
              const p = avance(f, demora, demora + Math.min(fps * 0.32, duracion * 0.55));
              const rebote = spring({ frame: f - demora, fps, config: { damping: 16, stiffness: 190 } });
              return (
                <Fragment key={j}>
                  {j > 0 && " "}
                  <span style={{
                    display: "inline-block", transform: `translateY(${(1 - p) * 55}px) scale(${impacto ? 0.68 + 0.32 * rebote : 1})`,
                    opacity: p, filter: p < 1 ? `blur(${(1 - p) * 9}px)` : undefined,
                  }}>
                    {palabra}
                  </span>
                </Fragment>
              );
            })}
          </div>
        );
      })}
    </div>
  );
};
