import { AbsoluteFill, Easing, interpolate, useCurrentFrame } from "remotion";

export const Personalizada = () => {
  const f = useCurrentFrame();
  const giro = interpolate(f, [0, 29, 89], [-0.35, 0.06, 0.13], { easing: Easing.out(Easing.cubic) });
  const entrada = Math.max(0, 26 - f);
  return (
    <AbsoluteFill style={{
      background: "radial-gradient(circle at 54% 37%, #c34a3b, #741c37 80%)", color: "#ffeed0",
      fontFamily: "sans-serif", textAlign: "center",
    }}>
      <div style={{ position: "absolute", top: "15%", width: "100%", fontSize: "11cqw", fontWeight: 900, letterSpacing: "-0.090em", transform: `translateY(${entrada * 4}px)` }}>Pizza familiar</div>
      <svg viewBox="0 0 600 395" style={{ width: "81%", position: "absolute", top: "30%", left: "9.5%" }}>
        <g transform={`translate(300 188) rotate(${giro * 180 / Math.PI})`}>
          <ellipse rx="255" ry="152" cy="24" fill="#401a33" opacity=".39" />
          <ellipse rx="238" ry="144" fill="#c56c32" />
          <ellipse rx="220" ry="124" fill="#ffc34e" />
          {Array.from({ length: 10 }, (_, i) => <ellipse key={i} cx={Math.sin(i * 2.4) * i * 19} cy={Math.cos(i * 2.4) * i * 11} rx="24" ry="17" fill="#ba3839" />)}
          <path d="M75-32l145-83-24 114z" fill="#db8536" />
        </g>
      </svg>
      <div style={{
        position: "absolute", top: "56%", width: "100%", fontFamily: "monospace", fontSize: "5cqw",
        letterSpacing: ".13em", color: "#ffcb6a", opacity: Math.min(1, Math.max(0, (f - 43) / 8)),
      }}>PEDIDO CONFIRMADO</div>
    </AbsoluteFill>
  );
};
