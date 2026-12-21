import { random, spring, useCurrentFrame, useVideoConfig } from "remotion";

// Personaje plano 2D en SVG (estilo ilustración de reel): cabeza grande, ojos redondos, cuerpo
// simple. Pose y expresión por parámetro; parpadea, respira y mueve la boca si habla.

export type Pose = "quieto" | "saluda" | "celebra" | "piensa" | "movil";
export type Expresion2D = "neutra" | "feliz" | "sorpresa" | "triste" | "enfado";
export type Personaje2DProps = {
  pose?: Pose; expresion?: Expresion2D; habla?: boolean;
  pelo?: "corto" | "largo" | "rizado" | "calvo"; ropa?: string; piel?: string;
};

const TRAZO = "#1b1b24";

const Brazo = ({ hombro, angulo, codo, ropa, piel, mano }: {
  hombro: [number, number]; angulo: number; codo: number; ropa: string; piel: string; mano?: React.ReactNode;
}) => (
  <g transform={`translate(${hombro[0]} ${hombro[1]}) rotate(${angulo})`}>
    <rect x={-26} y={0} width={52} height={130} rx={26} fill={ropa} stroke={TRAZO} strokeWidth={7} />
    <g transform={`translate(0 118) rotate(${codo})`}>
      <rect x={-24} y={0} width={48} height={110} rx={24} fill={ropa} stroke={TRAZO} strokeWidth={7} />
      <circle cx={0} cy={118} r={30} fill={piel} stroke={TRAZO} strokeWidth={7} />
      {mano}
    </g>
  </g>
);

export const Personaje2D = ({
  pose = "quieto", expresion = "neutra", habla = false, pelo = "corto", ropa = "#41507e", piel = "#f2c9a0",
}: Personaje2DProps) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const t = f / fps;
  const entrada = spring({ frame: f, fps, config: { damping: 12 } });
  const respira = Math.sin(t * 2.4) * 4;
  // Parpadeo cada ~3 s con fase pseudoaleatoria.
  const ciclo = (t + random("parpadeo") * 3) % 3.1;
  const ojo = ciclo < 0.12 ? 0.12 : 1;
  const boca = habla ? 0.35 + 0.65 * Math.abs(Math.sin(t * 11) * Math.sin(t * 4.3)) : 0;
  const ola = Math.sin(t * 9) * 18;
  const cejas = { neutra: [0, 0], feliz: [-6, 0], sorpresa: [-18, 0], triste: [4, -14], enfado: [6, 16] }[expresion];
  const brazos: Record<Pose, [number, number, number, number]> = {
    quieto: [12, -6, -12, 6],
    saluda: [12, -6, 150 + ola * 0.4, 40 + ola],
    celebra: [160 + ola * 0.3, -25, -160 - ola * 0.3, 25],
    piensa: [12, -6, -40, -125],
    movil: [-30, -110, 30, 110],
  };
  const [ai, ci, ad, cd] = brazos[pose];
  const movil = (
    <g transform="translate(0 100) rotate(0)">
      <rect x={-28} y={-30} width={56} height={96} rx={10} fill="#e9eef7" stroke={TRAZO} strokeWidth={6} />
      <rect x={-20} y={-20} width={40} height={70} rx={4} fill="#9cc3ff" />
    </g>
  );
  const ojoBase = expresion === "sorpresa" ? 34 : 28;
  return (
    <div style={{ display: "flex", justifyContent: "center" }}>
      <svg viewBox="0 0 600 1000" width={760} height={1267}
        style={{ transform: `translateY(${(1 - entrada) * 120}px)`, opacity: entrada, overflow: "visible" }}>
        <g transform={`translate(0 ${respira})`}>
          {/* Piernas y zapatos */}
          {[250, 350].map((x) => (
            <g key={x}>
              <rect x={x - 32} y={700} width={64} height={230} rx={12} fill="#2b2f45" stroke={TRAZO} strokeWidth={7} />
              <rect x={x - 46} y={915} width={92} height={42} rx={20} fill="#ffffff" stroke={TRAZO} strokeWidth={7} />
            </g>
          ))}
          {/* Brazo detrás, tronco y brazo delante */}
          <Brazo hombro={[205, 470]} angulo={ai} codo={ci} ropa={ropa} piel={piel} />
          <rect x={190} y={440} width={220} height={300} rx={60} fill={ropa} stroke={TRAZO} strokeWidth={8} />
          <rect x={250} y={430} width={100} height={40} rx={18} fill="#f08a3c" stroke={TRAZO} strokeWidth={7} />
          <Brazo hombro={[395, 470]} angulo={-ad} codo={-cd} ropa={ropa} piel={piel} mano={pose === "movil" ? movil : null} />
          {/* Cabeza */}
          <g transform={`translate(300 280) rotate(${pose === "piensa" ? -6 : Math.sin(t * 1.3) * 2})`}>
            <rect x={-30} y={110} width={60} height={50} fill={piel} stroke={TRAZO} strokeWidth={7} />
            <ellipse cx={0} cy={0} rx={150} ry={145} fill={piel} stroke={TRAZO} strokeWidth={8} />
            {pelo !== "calvo" && (
              <path d={pelo === "largo"
                ? "M-158 40 Q-170 -150 0 -158 Q170 -150 158 40 L150 150 Q130 60 120 -40 Q0 -70 -120 -40 Q-130 60 -150 150 Z"
                : pelo === "rizado"
                  ? "M-150 -10 Q-170 -80 -110 -120 Q-90 -170 -30 -150 Q0 -185 40 -150 Q100 -170 120 -115 Q175 -80 150 -10 Q120 -60 60 -70 Q0 -60 -60 -70 Q-120 -60 -150 -10 Z"
                  : "M-150 -10 Q-160 -150 0 -152 Q160 -150 150 -10 Q130 -80 60 -85 Q0 -70 -60 -85 Q-130 -80 -150 -10 Z"}
                fill="#2a1d17" stroke={TRAZO} strokeWidth={7} />
            )}
            {/* Ojos */}
            {[-52, 52].map((x) => (
              <g key={x} transform={`translate(${x} 0) scale(1 ${ojo})`}>
                <circle r={ojoBase + 10} fill="#ffffff" stroke={TRAZO} strokeWidth={7} />
                <circle r={ojoBase * 0.55} fill={TRAZO} />
                <circle r={6} cx={-5} cy={-6} fill="#ffffff" />
              </g>
            ))}
            {/* Cejas */}
            {[-1, 1].map((s) => (
              <rect key={s} x={s * 52 - 30} y={-72 + cejas[0]} width={60} height={13} rx={6} fill={TRAZO}
                transform={`rotate(${s * cejas[1]} ${s * 52} ${-66 + cejas[0]})`} />
            ))}
            {/* Boca */}
            {expresion === "sorpresa" || boca > 0
              ? <ellipse cx={0} cy={78} rx={22} ry={8 + 22 * Math.max(boca, expresion === "sorpresa" ? 0.9 : 0)} fill="#7a2230" stroke={TRAZO} strokeWidth={6} />
              : <path d={{ neutra: "M-30 80 L30 80", feliz: "M-38 66 Q0 112 38 66", triste: "M-34 96 Q0 60 34 96",
                  enfado: "M-34 92 Q0 74 34 92", sorpresa: "" }[expresion]}
                  fill="none" stroke={TRAZO} strokeWidth={9} strokeLinecap="round" />}
            {expresion === "feliz" && [-1, 1].map((s) => <ellipse key={s} cx={s * 100} cy={50} rx={22} ry={13} fill="#ff8f8f" opacity={0.6} />)}
          </g>
        </g>
        <ellipse cx={300} cy={965} rx={170} ry={18} fill="#00000033" />
      </svg>
    </div>
  );
};
