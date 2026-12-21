import { AbsoluteFill, Img, interpolate, random, spring, staticFile, useCurrentFrame, useVideoConfig } from "remotion";

// Emoji 3D de Fluent Emoji (Microsoft, MIT). No se copian al repo: el pipeline descarga los que pide
// el guion a la carpeta del vídeo (media/emoji, ver src/reelgen/biblioteca.py) y aquí se sirven
// con staticFile. Sirve de icono, reacción o lluvia de objetos.

export type AnimacionEmoji = "pop" | "flota" | "late" | "gira" | "lluvia";
export type EmojiProps = { emoji: string; animacion?: AnimacionEmoji | null; cantidad?: number | null };

// Mismo nombre de archivo que codigo_emoji() en Python: puntos de código en hex.
export const urlEmoji = (emoji: string) =>
  staticFile(`media/emoji/${[...emoji.replace(/\uFE0F/g, "").trim()].map((c) => c.codePointAt(0)!.toString(16)).join("-")}.png`);

const Lluvia = ({ src, cantidad }: { src: string; cantidad: number }) => {
  const f = useCurrentFrame();
  const { fps, width, height } = useVideoConfig();
  return (
    <AbsoluteFill style={{ overflow: "hidden" }}>
      {Array.from({ length: cantidad }, (_, i) => {
        const r = (k: string) => random(`lluvia-${i}-${k}`);
        const tam = (0.12 + r("t") * 0.16) * width;
        const velocidad = (0.35 + r("v") * 0.4) * height; // px por segundo
        const y = (((f / fps) * velocidad + r("y") * (height + tam * 2)) % (height + tam * 2)) - tam;
        const x = r("x") * (width - tam) + Math.sin(f / fps * (1 + r("o")) + i) * 30;
        const giro = (r("g") - 0.5) * 60 + (f / fps) * (r("s") - 0.5) * 120;
        return <Img key={i} src={src} style={{ position: "absolute", left: x, top: y, width: tam, height: tam,
          transform: `rotate(${giro}deg)`, filter: "drop-shadow(0 12px 10px #0004)" }} />;
      })}
    </AbsoluteFill>
  );
};

export const Emoji = ({ emoji, animacion = "pop", cantidad }: EmojiProps) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const src = urlEmoji(emoji);
  if (animacion === "lluvia") return <Lluvia src={src} cantidad={cantidad ?? 14} />;
  const t = f / fps;
  const entrada = spring({ frame: f, fps, config: { damping: 8, stiffness: 160, mass: 0.7 } });
  let escala = interpolate(entrada, [0, 1], [0.1, 1]);
  let giro = interpolate(entrada, [0, 1], [-25, 0]);
  let y = 0;
  if (animacion === "flota") y = Math.sin(t * 2.4) * 22;
  if (animacion === "late") escala *= 1 + Math.max(0, Math.sin(t * 7)) ** 6 * 0.14;
  if (animacion === "gira") giro += Math.sin(t * 3) * 14;
  if (animacion === "pop") giro += Math.sin(t * 2) * 4;
  return (
    <div style={{ display: "flex", justifyContent: "center" }}>
      <Img src={src} style={{ width: 520, height: 520, transform: `translateY(${y}px) rotate(${giro}deg) scale(${escala})`,
        filter: "drop-shadow(0 24px 22px #0005)" }} />
    </div>
  );
};
