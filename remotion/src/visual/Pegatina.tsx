import { Img, interpolate, spring, useCurrentFrame, useVideoConfig } from "remotion";
import { urlEmoji } from "./Emoji";

// Pegatina o cartel: texto con borde blanco grueso, un poco girado, que entra con golpe y rebota.
// Varias pegatinas en capas distintas (arriba, centro, abajo) forman los carteles tipo señal.

export type ColorPegatina = "rojo" | "azul" | "amarillo" | "verde" | "blanco";
export type PegatinaProps = {
  texto: string; color?: ColorPegatina; icono?: "check" | "cruz" | null; giro?: number; emoji?: string | null;
};

const COLORES: Record<ColorPegatina, { fondo: string; texto: string }> = {
  rojo: { fondo: "#e3262f", texto: "#ffffff" },
  azul: { fondo: "#2f3a8f", texto: "#ffffff" },
  amarillo: { fondo: "#ffc21a", texto: "#1b1b1b" },
  verde: { fondo: "#3f6b2a", texto: "#ffffff" },
  blanco: { fondo: "#ffffff", texto: "#1b1b1b" },
};

export const Pegatina = ({ texto, color = "rojo", icono, giro = -4, emoji }: PegatinaProps) => {
  const imagen = emoji ? urlEmoji(emoji) : null;
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const golpe = spring({ frame: f, fps, config: { damping: 9, stiffness: 180, mass: 0.7 } });
  const vaiven = Math.sin((f / fps) * 2.2) * 0.8;
  const c = COLORES[color];
  const largo = texto.length;
  const tamano = largo <= 6 ? 150 : largo <= 12 ? 112 : largo <= 20 ? 84 : 64;
  return (
    <div style={{ display: "flex", justifyContent: "center" }}>
      <div style={{
        transform: `rotate(${giro + vaiven}deg) scale(${interpolate(golpe, [0, 1], [0.2, 1])})`,
        opacity: Math.min(1, golpe * 3),
        background: c.fondo, color: c.texto, border: "12px solid #ffffff", borderRadius: 26,
        boxShadow: "0 14px 0 #00000033, 0 0 0 4px #00000022",
        padding: "18px 44px", fontFamily: "ReelFont, sans-serif", fontWeight: 900, fontSize: tamano, lineHeight: 1.02,
        textAlign: "center", maxWidth: 880, display: "flex", alignItems: "center", gap: 22,
      }}>
        {imagen && <Img src={imagen} style={{ width: tamano * 1.1, height: tamano * 1.1, margin: "-10px 0" }} />}
        <span>{texto}</span>
        {icono && <span style={{ fontSize: tamano * 0.8 }}>{icono === "check" ? "✓" : "✗"}</span>}
      </div>
    </div>
  );
};
