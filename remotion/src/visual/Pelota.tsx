import { AbsoluteFill, Easing, interpolate, random, useCurrentFrame, useVideoConfig } from "remotion";

// Juego "sigue la pelota": silueta de neón y pelotas que se cruzan. La roja se marca al
// principio, se mezcla con las verdes y se revela al final. Todo depende solo del fotograma.

export type PelotaProps = { senuelos: number; silueta?: "persona" | "ninguna"; rotulo?: string };

const ROJO = "#ff2d4f";
const VERDE = "#2dff8a";
const NEON = "#8fa8ff";

// Silueta frontal de una persona en un lienzo de 1080 x 1920 (cabeza, hombros, brazos y piernas).
const PERSONA = [
  "M540 435 a105 105 0 1 1 0.1 0 Z",
  "M470 650 Q540 680 610 650 L760 700 Q820 720 830 800 L870 1140 Q875 1180 840 1185 L810 1185",
  "Q790 1180 785 1150 L745 880 L735 1080 L740 1600 Q740 1640 700 1640 L640 1640 Q600 1640 600 1600",
  "L585 1250 L540 1250 L495 1250 L480 1600 Q480 1640 440 1640 L380 1640 Q340 1640 340 1600",
  "L345 1080 L335 880 L295 1150 Q290 1180 270 1185 L240 1185 Q205 1180 210 1140 L250 800",
  "Q260 720 320 700 Z",
].join(" ");

// Trayectoria de cada pelota: suma de senos con semilla, dentro del torso y las caderas.
const posicion = (i: number, t: number) => {
  const r = (k: string) => random(`pelota-${i}-${k}`);
  const x = 540 + 210 * Math.sin(t * (1.1 + r("fx") * 1.3) + r("px") * 6.28)
    + 60 * Math.sin(t * (2.7 + r("gx")) + r("qx") * 6.28);
  const y = 1000 + 250 * Math.sin(t * (0.9 + r("fy") * 1.1) + r("py") * 6.28)
    + 70 * Math.cos(t * (2.1 + r("gy")) + r("qy") * 6.28);
  return [x, y] as const;
};

const Bola = ({ x, y, color, marca }: { x: number; y: number; color: string; marca: number }) => (
  <g transform={`translate(${x} ${y})`}>
    <circle r={52} fill={color} opacity={0.25} filter="url(#halo)" />
    <circle r={30} fill={color} />
    <circle r={11} cx={-9} cy={-10} fill="#ffffff" opacity={0.55} />
    {marca > 0 && (
      <g opacity={marca}>
        <circle r={58 + 10 * (1 - marca)} fill="none" stroke="#ffffff" strokeWidth={5} />
        <path d="M-16 -96 L16 -96 L0 -74 Z" fill="#ffffff" />
      </g>
    )}
  </g>
);

export const Pelota = ({ senuelos, silueta = "persona", rotulo = "SIGUE LA PELOTA ROJA", duracion }:
  PelotaProps & { duracion: number }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  // Marcada 1 s, mezcla hasta el 85 %, frenada y revelación al final.
  const t = 9 * interpolate(f, [fps, duracion * 0.85], [0, 1], {
    extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.inOut(Easing.sin),
  });
  const marca = f < fps ? 1 : interpolate(f, [duracion * 0.88, duracion * 0.95], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" });
  const brillo = 0.75 + 0.25 * Math.sin(f / fps * 3);
  const rotuloP = interpolate(f, [0, fps * 0.4], [0, 1], { extrapolateRight: "clamp" });
  const n = Math.max(1, Math.min(5, senuelos));
  return (
    <AbsoluteFill style={{ background: "radial-gradient(ellipse at 50% 55%, #2a2f7a 0%, #10123a 55%, #07081c 100%)" }}>
      <svg viewBox="0 0 1080 1920" width="100%" height="100%">
        <defs>
          <filter id="neon" x="-20%" y="-20%" width="140%" height="140%">
            <feGaussianBlur stdDeviation="14" result="b1" />
            <feGaussianBlur in="SourceGraphic" stdDeviation="4" result="b2" />
            <feMerge><feMergeNode in="b1" /><feMergeNode in="b2" /><feMergeNode in="SourceGraphic" /></feMerge>
          </filter>
          <filter id="halo" x="-100%" y="-100%" width="300%" height="300%"><feGaussianBlur stdDeviation="16" /></filter>
        </defs>
        {silueta === "persona" && (
          <path d={PERSONA} fill="#3a46b0" fillOpacity={0.16} stroke={NEON} strokeWidth={7}
            strokeLinejoin="round" filter="url(#neon)" opacity={brillo} />
        )}
        {Array.from({ length: n }, (_, i) => {
          const [x, y] = posicion(i + 1, t);
          return <Bola key={i} x={x} y={y} color={VERDE} marca={0} />;
        })}
        {(() => { const [x, y] = posicion(0, t); return <Bola x={x} y={y} color={ROJO} marca={marca} />; })()}
      </svg>
      <div style={{
        position: "absolute", top: "13%", left: "50%", transform: `translateX(-50%) scale(${0.8 + 0.2 * rotuloP})`,
        opacity: rotuloP, padding: "18px 40px", borderRadius: 60, border: "2px solid #ffffff33",
        background: "#0b0d2acc", color: "#fff", fontFamily: "ReelFont, sans-serif", fontSize: 44,
        letterSpacing: 2, whiteSpace: "nowrap", boxShadow: "0 0 40px #5060ff55",
      }}>
        {rotulo.split(" ").map((p, i, a) => (
          <span key={i} style={{ color: i === a.length - 1 ? ROJO : undefined }}>{p}{i < a.length - 1 ? " " : ""}</span>
        ))}
      </div>
    </AbsoluteFill>
  );
};
