import { useCurrentFrame, useVideoConfig, spring } from "remotion";
import { avance, useAvance, type ContextoGrafico } from "./timing";

export const Calendario = ({ dias, etiqueta, duracion, color }: ContextoGrafico & {
  dias: string[]; etiqueta: string;
}) => {
  const f = useCurrentFrame(), tramo = Math.max(1, duracion * 0.85 / dias.length);
  const pagina = Math.min(dias.length - 1, Math.max(0, Math.floor(f / tramo)));
  const p = avance(f - pagina * tramo, 0, tramo * 0.47);
  return (
    <div style={{ perspective: 1300, margin: "8px auto", width: "85%", fontFamily: "ReelFont, sans-serif", textAlign: "center" }}>
      <div style={{ position: "relative", background: color.panel, border: `4px solid ${color.texto}`, borderRadius: 30, boxShadow: `13px 15px 0 ${color.texto}`, overflow: "hidden" }}>
        <div style={{ background: color.acento, color: color.fondo, fontFamily: "monospace", fontSize: 32, fontWeight: 900, padding: 21, letterSpacing: 4 }}>{etiqueta}</div>
        <div style={{ color: color.texto, padding: "33px 8px 36px", fontSize: Math.min(212, 870 / dias[pagina].length), letterSpacing: "-0.09em" }}>{dias[pagina]}</div>
        {pagina > 0 && p < 1 && <div style={{
          position: "absolute", inset: "77px 0 0", background: color.fondo, color: color.texto, display: "grid", placeItems: "center",
          fontSize: 110, transformOrigin: "top", transform: `rotateX(${-100 * p}deg)`, opacity: 1 - p,
        }}>{dias[pagina - 1]}</div>}
      </div>
    </div>
  );
};

export const ListaEscrita = ({ items, etiqueta, marcadas = items.length, duracion, color }: ContextoGrafico & {
  items: string[]; etiqueta?: string; marcadas?: number;
}) => {
  const f = useCurrentFrame();
  return (
    <div style={{
      color: color.texto, background: color.panel, transform: "rotate(-3deg)", padding: "32px 38px",
      border: `3px solid ${color.texto}`, boxShadow: `11px 12px 0 ${color.texto}`,
      backgroundImage: "repeating-linear-gradient(0deg, transparent 0 46px, #81697b22 47px 48px)",
    }}>
      {etiqueta && <div style={{ font: "700 29px monospace", letterSpacing: 3, marginBottom: 22 }}>{etiqueta}</div>}
      {items.map((item, i) => {
        const p = avance(f, duracion * i * 0.14, duracion * (i * 0.14 + 0.30));
        return (
          <div key={i} style={{ display: "flex", alignItems: "center", gap: 24, padding: "10px 0", font: "italic 700 46px Georgia, serif" }}>
            <svg width="48" height="48" viewBox="0 0 48 48" style={{ flexShrink: 0 }}>
              <rect x="4" y="6" width="36" height="36" fill="none" stroke={color.texto} strokeWidth="2" rx="4" />
              <path d="M7 25l12 12L45 8" fill="none" stroke={color.acento} strokeWidth="5" strokeLinecap="round" strokeLinejoin="round" pathLength={1} strokeDasharray={1} strokeDashoffset={i < marcadas ? 1 - p : 1} />
            </svg>
            <span style={{ clipPath: `inset(0 ${100 * (1 - p)}% 0 0)` }}>{item}</span>
          </div>
        );
      })}
    </div>
  );
};

export const Sello = ({ texto, duracion, color }: ContextoGrafico & { texto: string }) => {
  const f = useCurrentFrame(), { fps } = useVideoConfig();
  const s = spring({ frame: f, fps, config: { stiffness: 235, damping: 14 }, durationInFrames: Math.max(2, Math.min(duracion, 18)) });
  return (
    <div style={{
      opacity: Math.min(1, s * 3), transform: `rotate(-9deg) scale(${2.5 - 1.5 * s})`,
      color: color.acento, background: color.fondo, fontFamily: "ReelFont, sans-serif", fontSize: 72,
      display: "table", margin: "auto", padding: "10px 28px", border: `12px double ${color.acento}`, borderRadius: 15,
      textAlign: "center",
    }}>{texto}</div>
  );
};

export const Recibo = ({ etiqueta, items, total, duracion, color }: ContextoGrafico & {
  etiqueta: string; items: string[]; total: string;
}) => {
  const p = useAvance(duracion, 0, 0.45);
  return (
    <div style={{
      fontFamily: "monospace", fontSize: 33, color: "#241e28", padding: "28px 34px 46px",
      background: "#fff5dd", width: "80%", margin: "auto", transform: `translateY(${90 * (1 - p)}px) rotate(4deg)`,
      clipPath: `inset(0 0 ${100 * (1 - p)}% 0)`, borderTop: `10px solid ${color.acento}`,
    }}>
      <b style={{ display: "block", fontSize: 48, marginBottom: 23 }}>{etiqueta}</b>
      {items.map((item, index) => <div key={index} style={{ padding: "8px 0" }}>{item}</div>)}
      <div style={{ borderTop: "3px dashed", marginTop: 17, paddingTop: 18, fontWeight: 900 }}>{total}</div>
    </div>
  );
};
