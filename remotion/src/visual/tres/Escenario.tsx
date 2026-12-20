import { ThreeCanvas } from "@remotion/three";
import { useThree } from "@react-three/fiber";
import { useLayoutEffect } from "react";
import type { ReactNode } from "react";
import { useVideoConfig } from "remotion";
import { PCFShadowMap } from "three";
import { useAvance, type Colores } from "../timing";

export type Vista = "orbita" | "frontal" | "detalle";

const Camara = ({ duracion, vista }: { duracion: number; vista: Vista }) => {
  const { camera } = useThree();
  const p = useAvance(duracion, 0, 0.9);
  useLayoutEffect(() => {
    const giro = vista === "frontal" ? 0.01 : vista === "detalle" ? 0.26 - 0.35 * p : 0.44 - 0.60 * p;
    const radio = vista === "detalle" ? 7.5 - p * 0.55 : 9.8 - p * 0.8;
    camera.position.set(Math.sin(giro) * radio, vista === "frontal" ? 2.45 : 3.65, Math.cos(giro) * radio);
    camera.lookAt(0, 1.08, 0);
    camera.updateMatrixWorld();
  }, [camera, vista, p]);
  return null;
};

export const Escenario = ({ hijos, duracion, vista, color, completo }: {
  hijos: ReactNode; duracion: number; vista: Vista; color: Colores; completo: boolean;
}) => {
  const { width, height } = useVideoConfig();
  const alto = Math.round(height * (completo ? 0.62 : 0.40));
  return (
    <div style={{ position: "absolute", inset: completo ? "11% 0 auto" : "50% 0 auto", transform: completo ? undefined : "translateY(-50%)" }}>
      <ThreeCanvas width={width} height={alto} camera={{ fov: 36, near: 0.1, far: 70 }} dpr={0.75} shadows={{ type: PCFShadowMap }}>
        <Camara duracion={duracion} vista={vista} />
        <hemisphereLight color="#f0f3ff" groundColor="#a66150" intensity={1.6} />
        <directionalLight position={[-3.8, 6, 4.5]} color="#fff4e2" intensity={3.1} castShadow
          shadow-mapSize={[512, 512]} shadow-camera-left={-4} shadow-camera-right={4}
          shadow-camera-top={4} shadow-camera-bottom={-4} shadow-normalBias={0.035} />
        <directionalLight position={[4.5, 2.3, -5]} intensity={3.9} color={color.acento} />
        <pointLight position={[2, 1.6, 4]} intensity={15} distance={10} color="#c0d0ff" />
        <mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, -0.02, 0]} receiveShadow>
          <planeGeometry args={[45, 45]} />
          <shadowMaterial transparent opacity={0.27} depthWrite={false} />
        </mesh>
        {hijos}
      </ThreeCanvas>
    </div>
  );
};
