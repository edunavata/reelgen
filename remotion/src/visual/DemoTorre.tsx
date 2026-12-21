import { AbsoluteFill, Sequence, useVideoConfig } from "remotion";
import { Torre3D } from "./tres/Torre";

// Cuatro frases seguidas de un reel "en 8 pasos": cada una añade una planta.
export const pasosDemo = [1, 2, 3, 4];

export const DemoTorre = () => {
  const { fps } = useVideoConfig();
  const n = Math.round(2.5 * fps);
  return (
    <AbsoluteFill style={{ background: "#12061f" }}>
      {pasosDemo.map((actual, i) => (
        <Sequence key={i} from={i * n} durationInFrames={n}>
          <Torre3D pisos={8} actual={actual} duracion={n} />
        </Sequence>
      ))}
    </AbsoluteFill>
  );
};
