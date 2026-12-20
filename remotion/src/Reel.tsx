import { createTikTokStyleCaptions, type Caption, type TikTokPage } from "@remotion/captions";
import { useEffect, useMemo, useState } from "react";
import {
  AbsoluteFill, Audio, Easing, Img, interpolate, OffthreadVideo, Sequence, spring, staticFile,
  useCurrentFrame, useDelayRender, useVideoConfig,
} from "remotion";

export type ReelProps = {
  fps: number;
  duracion: number;
  voz: string;
  musica: string | null;
  volMusica: number;
  titular: string;
  titularY: number; // top del titular, fraccion del alto: la franja que no tapa caras
  // cerca: corte mas cerrado de la misma imagen (un plano fijo largo se parte en varios)
  planos: { img: string; video: string | null; desde: number; hasta: number; cerca: boolean }[];
  frases: number[]; // palabras por frase: los subtitulos no cruzan de una frase a otra
  palabras: Caption[];
  golpes: number[]; // segundos con golpe de zoom y pop
  pop: string | null;
  volSfx: number;
  cambios: number[]; // segundos de cada cambio de frase (whoosh)
  whoosh: string | null;
  volWhoosh: number;
  subtitulos: { tamano: number; color: string; mayusculas: boolean; combinarMs: number };
};

const FUENTE = "ReelFont";

const useFuente = () => {
  const { delayRender, continueRender } = useDelayRender();
  const [h] = useState(() => delayRender("fuente"));
  useEffect(() => {
    const f = new FontFace(FUENTE, `url(${staticFile("media/fuente.otf")})`);
    f.load().then((x) => { document.fonts.add(x); continueRender(h); });
  }, [h, continueRender]);
};

// movimientos suaves que alternan; al cortar, el plano entra un poco mas cerca y se asienta
const MOVS = [
  { s: [1.0, 1.1], x: [0, 0] },
  { s: [1.1, 1.1], x: [30, -30] },
  { s: [1.12, 1.02], x: [0, 0] },
  { s: [1.1, 1.1], x: [-30, 30] },
];

const Plano: React.FC<{ img: string; video: string | null; n: number; i: number; cerca: boolean }> = ({ img, video, n, i, cerca }) => {
  const f = useCurrentFrame();
  const m = MOVS[i % MOVS.length];
  const base = cerca ? 0.35 : 0; // el corte cerrado: misma imagen, mas cerca del centro
  const p = interpolate(f, [0, n], [0, 1], { extrapolateRight: "clamp", easing: Easing.inOut(Easing.sin) });
  const entrada = i === 0 ? 0 : interpolate(f, [0, 7], [0.05, 0], { extrapolateRight: "clamp", easing: Easing.out(Easing.cubic) });
  const s = m.s[0] + (m.s[1] - m.s[0]) * p + entrada + base;
  const x = m.x[0] + (m.x[1] - m.x[0]) * p;
  return (
    <AbsoluteFill>
      {video ? (
        // el video ya se mueve: solo la entrada del corte y un acercamiento muy leve
        <OffthreadVideo src={staticFile(video)} muted style={{ width: "100%", height: "100%", objectFit: "cover", transform: `scale(${1 + 0.04 * p + entrada})` }} />
      ) : (
        <Img src={staticFile(img)} style={{ width: "100%", height: "100%", objectFit: "cover", transformOrigin: "50% 40%", transform: `translateX(${x}px) scale(${s})` }} />
      )}
    </AbsoluteFill>
  );
};

type Estilo = ReelProps["subtitulos"];

const Pagina: React.FC<{ page: TikTokPage; e: Estilo }> = ({ page, e }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = page.startMs + (f / fps) * 1000;
  const pop = spring({ frame: f, fps, config: { damping: 14, stiffness: 220 }, durationInFrames: 8 });
  return (
    <AbsoluteFill style={{ justifyContent: "flex-start", alignItems: "center", top: "64%" }}>
      <div style={{
        fontFamily: FUENTE, fontSize: e.tamano, lineHeight: 1.1, textAlign: "center", width: 940,
        textTransform: e.mayusculas ? "uppercase" : "none", color: "white", transform: `scale(${0.85 + 0.15 * pop})`,
        WebkitTextStroke: "14px black", paintOrder: "stroke", textShadow: "0 8px 24px rgba(0,0,0,0.55)",
      }}>
        {page.tokens.map((tk) => {
          const activa = t >= tk.fromMs && t < tk.toMs;
          return (
            <span key={tk.fromMs} style={{ color: activa ? e.color : "white" }}>
              {tk.text}
            </span>
          );
        })}
      </div>
    </AbsoluteFill>
  );
};

const Subtitulos: React.FC<{ palabras: Caption[]; frases: number[]; e: Estilo }> = ({ palabras, frases, e }) => {
  const { fps } = useVideoConfig();
  const paginas = useMemo(() => {
    const out: TikTokPage[] = [];
    let k = 0;
    for (const n of frases) {
      const trozo = palabras.slice(k, k + n).map((w, j) => ({ ...w, text: (j ? " " : "") + w.text }));
      k += n;
      out.push(...createTikTokStyleCaptions({ captions: trozo, combineTokensWithinMilliseconds: e.combinarMs }).pages);
    }
    return out;
  }, [palabras, frases, e]);
  return (
    <>
      {paginas.map((p, i) => {
        const fin = Math.min(i + 1 < paginas.length ? paginas[i + 1].startMs : Infinity, p.startMs + p.durationMs + 300);
        const desde = Math.round((p.startMs / 1000) * fps);
        const n = Math.max(1, Math.round((fin / 1000) * fps) - desde);
        return <Sequence key={i} from={desde} durationInFrames={n} layout="none"><Pagina page={p} e={e} /></Sequence>;
      })}
    </>
  );
};

const Titular: React.FC<{ texto: string; y: number }> = ({ texto, y }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const s = spring({ frame: f, fps, config: { damping: 12 } });
  const salida = interpolate(f, [45, 55], [1, 0], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  return (
    <AbsoluteFill style={{ alignItems: "center", top: `${y * 100}%` }}>
      <div style={{
        fontFamily: FUENTE, fontSize: 112, lineHeight: 1.0, textAlign: "center", width: 960,
        textTransform: "uppercase", color: "white", background: "#E63946", padding: "18px 30px",
        borderRadius: 24, transform: `scale(${s}) rotate(-2deg)`, opacity: salida,
      }}>{texto}</div>
    </AbsoluteFill>
  );
};

export const Reel: React.FC<ReelProps> = (p) => {
  useFuente();
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const golpe = p.golpes.reduce((acc, g) => {
    const d = f - Math.round(g * fps);
    return d < 0 || d > 12 ? acc : acc + 0.07 * Math.sin((Math.PI * d) / 12);
  }, 0);
  const fin = p.duracion;
  return (
    <AbsoluteFill style={{ backgroundColor: "black" }}>
      <AbsoluteFill style={{ transform: `scale(${1 + golpe})` }}>
        {p.planos.map((pl, i) => {
          const desde = Math.round(pl.desde * fps);
          const n = Math.max(1, Math.round(pl.hasta * fps) - desde);
          return <Sequence key={i} from={desde} durationInFrames={n}><Plano img={pl.img} video={pl.video} n={n} i={i} cerca={pl.cerca} /></Sequence>;
        })}
      </AbsoluteFill>
      {p.titular && <Sequence durationInFrames={55}><Titular texto={p.titular} y={p.titularY} /></Sequence>}
      <Subtitulos palabras={p.palabras} frases={p.frases} e={p.subtitulos} />
      {p.voz && <Audio src={staticFile(p.voz)} />}
      {p.musica && (
        <Audio src={staticFile(p.musica)} loop volume={(t) =>
          interpolate(t, [0, 15, fin - 45, fin], [0, p.volMusica, p.volMusica, 0], { extrapolateRight: "clamp" })} />
      )}
      {p.pop && p.golpes.map((g, i) => (
        <Sequence key={i} from={Math.round(g * fps)} durationInFrames={30}>
          <Audio src={staticFile(p.pop!)} volume={p.volSfx} />
        </Sequence>
      ))}
      {p.whoosh && p.cambios.map((c, i) => (
        <Sequence key={i} from={Math.round(c * fps)} durationInFrames={Math.ceil(fps)}>
          <Audio src={staticFile(p.whoosh!)} volume={p.volWhoosh} />
        </Sequence>
      ))}
    </AbsoluteFill>
  );
};
