import { ThreeCanvas } from "@remotion/three";
import { useThree } from "@react-three/fiber";
import { Bloom, EffectComposer } from "@react-three/postprocessing";
import { useEffect, useLayoutEffect, useMemo, useRef } from "react";
import { Easing, interpolate, random, useCurrentFrame, useVideoConfig } from "remotion";
import {
  AdditiveBlending, CanvasTexture, Color, InstancedMesh, Object3D, RepeatWrapping, SRGBColorSpace,
  type Texture,
} from "three";

// Torre por pasos sobre una ciudad nocturna de neón. Cada frase dibuja la torre con `actual`
// plantas: las anteriores ya en pie y la nueva cayendo desde la grúa. La cámara depende solo de
// (actual, avance), así que dos frases seguidas encadenan sin salto aunque se rendericen aparte.

export type Torre3DProps = { pisos: number; actual: number; llegada?: number };

const ALTO = 1.0; // altura de una planta
const ANCHO = 2.2;
const NEON = ["#ff4f8b", "#ffa53a", "#ffd84a", "#3fd8ff", "#7dff9a", "#c07bff"];
const CIELO = ["#12061f", "#3b0f52", "#8a2f86"]; // arriba, medio, horizonte

const suave = (x: number) => interpolate(x, [0, 1], [0, 1], {
  extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.inOut(Easing.cubic),
});

const lienzo = (w: number, h: number, dibujar: (c: CanvasRenderingContext2D) => void) => {
  const c = document.createElement("canvas");
  c.width = w; c.height = h;
  const ctx = c.getContext("2d");
  if (!ctx) throw new Error("No se pudo crear la textura.");
  dibujar(ctx);
  const t = new CanvasTexture(c);
  t.colorSpace = SRGBColorSpace;
  return t;
};

const useTextura = <T extends Texture | Texture[]>(crear: () => T, deps: unknown[]): T => {
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const t = useMemo(crear, deps);
  useEffect(() => () => [t].flat().forEach((x) => x.dispose()), [t]);
  return t;
};

// Ventanas: rejilla oscura con un porcentaje encendido en colores cálidos y fríos.
const ventanas = (semilla: string, cols: number, filas: number, encendidas: number, tonos: string[]) =>
  lienzo(cols * 32, filas * 32, (c) => {
    c.fillStyle = "#0b0a24"; c.fillRect(0, 0, cols * 32, filas * 32);
    for (let y = 0; y < filas; y++) for (let x = 0; x < cols; x++) {
      const r = random(`${semilla}-${x}-${y}`);
      c.fillStyle = r < encendidas ? tonos[Math.floor(random(`${semilla}-t-${x}-${y}`) * tonos.length)] : "#1d1d4a";
      c.fillRect(x * 32 + 6, y * 32 + 5, 20, 22);
    }
  });

const Cielo = () => {
  const { scene } = useThree();
  const tex = useTextura(() => lienzo(4, 256, (c) => {
    const g = c.createLinearGradient(0, 0, 0, 256);
    g.addColorStop(0, CIELO[0]); g.addColorStop(0.55, CIELO[1]); g.addColorStop(1, CIELO[2]);
    c.fillStyle = g; c.fillRect(0, 0, 4, 256);
  }), []);
  useLayoutEffect(() => {
    scene.background = tex;
    return () => { scene.background = null; };
  }, [scene, tex]);
  return <fog attach="fog" args={[CIELO[1], 14, 42]} />;
};

// Ciudad instanciada: tres alturas tipo, cada una con su textura para no estirar ventanas.
const TIPOS = [{ alto: 4, filas: 6 }, { alto: 7, filas: 10 }, { alto: 11, filas: 16 }];
const Ciudad = () => {
  const refs = useRef<(InstancedMesh | null)[]>([]);
  const edificios = useMemo(() => {
    const lista: { tipo: number; x: number; z: number; escala: number }[] = [];
    for (let i = 0; lista.length < 150 && i < 600; i++) {
      const a = random(`a-${i}`) * Math.PI * 2;
      const r = 4.2 + random(`r-${i}`) ** 0.7 * 26;
      const x = Math.cos(a) * r, z = Math.sin(a) * r;
      // Pasillo libre hacia la cámara (acimut 0,3-2,0 rad desde +z): nada tapa la torre.
      const acimut = Math.atan2(x, z);
      if (acimut > 0.15 && acimut < 2.1 && r < 18) continue;
      if (lista.some((e) => Math.hypot(e.x - x, e.z - z) < 2.7)) continue;
      lista.push({ tipo: r < 12 ? 0 : Math.floor(random(`t-${i}`) * 3), x, z, escala: 0.8 + random(`e-${i}`) * 0.5 });
    }
    return lista;
  }, []);
  const texturas = useTextura(() => TIPOS.map((t, i) => ventanas(`ciudad-${i}`, 5, t.filas, 0.22,
    ["#ffd27a", "#ffb35c", "#7fe3ff", "#ff8fc4"])), []);
  useLayoutEffect(() => {
    const o = new Object3D();
    TIPOS.forEach((t, k) => {
      const malla = refs.current[k];
      if (!malla) return;
      edificios.filter((e) => e.tipo === k).forEach((e, j) => {
        o.position.set(e.x, (t.alto * e.escala) / 2, e.z);
        o.scale.set(e.escala, e.escala, e.escala);
        o.rotation.set(0, Math.round(random(`g-${j}`) * 4) * (Math.PI / 2), 0);
        o.updateMatrix();
        malla.setMatrixAt(j, o.matrix);
      });
      malla.instanceMatrix.needsUpdate = true;
    });
  }, [edificios]);
  return (
    <>
      {TIPOS.map((t, k) => (
        <instancedMesh key={k} ref={(m) => { refs.current[k] = m; }}
          args={[undefined, undefined, edificios.filter((e) => e.tipo === k).length]} frustumCulled={false}>
          <boxGeometry args={[2.2, t.alto, 2.2]} />
          <meshStandardMaterial map={texturas[k]} emissiveMap={texturas[k]} emissive="#ffffff"
            emissiveIntensity={0.75} roughness={0.8} color="#4a4688" />
        </instancedMesh>
      ))}
    </>
  );
};

const Suelo = () => (
  <group>
    <mesh rotation={[-Math.PI / 2, 0, 0]}>
      <planeGeometry args={[140, 140]} />
      <meshStandardMaterial color="#140a26" roughness={0.6} metalness={0.3} />
    </mesh>
    <gridHelper args={[120, 40, "#b04dff", "#6a2a9e"]} position={[0, 0.01, 0]} />
  </group>
);

const Planta = ({ i, y, luz, anillo }: { i: number; y: number; luz: number; anillo: number }) => {
  const neon = NEON[i % NEON.length];
  const tex = useTextura(() => {
    const t = ventanas(`planta-${i}`, 7, 3, 0.62, [neon, "#ffe6a8", neon]);
    t.wrapS = t.wrapT = RepeatWrapping;
    return t;
  }, [i, neon]);
  const brillo = new Color(neon).multiplyScalar(2.2 * luz);
  return (
    <group position={[0, y, 0]}>
      <mesh>
        <boxGeometry args={[ANCHO, ALTO * 0.96, ANCHO]} />
        <meshStandardMaterial map={tex} emissiveMap={tex} emissive="#ffffff" emissiveIntensity={0.25 + 1.1 * luz}
          color="#5a5aa0" roughness={0.45} metalness={0.2} />
      </mesh>
      {/* Bandas de neón arriba y abajo: lo que hace brillar al bloom */}
      {[ALTO * 0.49, -ALTO * 0.49].flatMap((by) => [0, 1, 2, 3].map((lado) => {
        const a = (lado * Math.PI) / 2;
        return (
          <mesh key={`${by}-${lado}`} position={[Math.sin(a) * (ANCHO / 2 + 0.02), by, Math.cos(a) * (ANCHO / 2 + 0.02)]}
            rotation={[0, a, 0]}>
            <boxGeometry args={[ANCHO + 0.08, 0.045, 0.045]} />
            <meshBasicMaterial color={brillo} toneMapped={false} />
          </mesh>
        );
      }))}
      {anillo > 0 && anillo < 1 && (
        <mesh rotation={[Math.PI / 2, 0, 0]} scale={1.9 - 0.6 * anillo}>
          <torusGeometry args={[1.9, 0.03, 8, 96]} />
          <meshBasicMaterial color={new Color(neon).multiplyScalar(3)} toneMapped={false} transparent
            opacity={1 - anillo} blending={AdditiveBlending} depthWrite={false} />
        </mesh>
      )}
    </group>
  );
};

const Insignia = ({ n, y, escala }: { n: number; y: number; escala: number }) => {
  const neon = NEON[(n - 1) % NEON.length];
  const tex = useTextura(() => lienzo(128, 128, (c) => {
    c.fillStyle = neon; c.beginPath(); c.arc(64, 64, 58, 0, Math.PI * 2); c.fill();
    c.strokeStyle = "#ffffff"; c.lineWidth = 6; c.stroke();
    c.fillStyle = "#1a1030"; c.font = "900 76px sans-serif"; c.textAlign = "center"; c.textBaseline = "middle";
    c.fillText(String(n), 64, 70);
  }), [n, neon]);
  if (escala <= 0) return null;
  return (
    <sprite position={[ANCHO / 2 + 0.25, y, ANCHO / 2 + 0.25]} scale={0.62 * escala}>
      <spriteMaterial map={tex} toneMapped={false} depthTest={false} />
    </sprite>
  );
};

const Grua = ({ cima }: { cima: number }) => {
  const amarillo = new Color("#ffc23a").multiplyScalar(1.6);
  const alto = cima + 4;
  return (
    <group position={[-ANCHO / 2 - 1.6, 0, -ANCHO / 2 - 1.2]}>
      <mesh position={[0, alto / 2, 0]}>
        <boxGeometry args={[0.22, alto, 0.22]} />
        <meshBasicMaterial color={amarillo} toneMapped={false} wireframe />
      </mesh>
      <mesh position={[1.6, alto, 0]}>
        <boxGeometry args={[5.2, 0.2, 0.2]} />
        <meshBasicMaterial color={amarillo} toneMapped={false} wireframe />
      </mesh>
      <mesh position={[2.0, alto - 1.1, 0.3]}>
        <boxGeometry args={[0.012, 2.2, 0.012]} />
        <meshBasicMaterial color="#ffe7a0" />
      </mesh>
    </group>
  );
};

const Chispas = ({ y, p, color }: { y: number; p: number; color: string }) => {
  const posiciones = useMemo(() => new Float32Array(60 * 3), []);
  for (let i = 0; i < 60; i++) {
    const a = random(`c-${i}`) * Math.PI * 2 + p * 1.5;
    const r = 1.6 + random(`cr-${i}`) * 1.2 + p * 0.8;
    posiciones.set([Math.cos(a) * r, y + (random(`cy-${i}`) - 0.5) * 0.9 + p * 0.4, Math.sin(a) * r], i * 3);
  }
  return (
    <points key={p} frustumCulled={false}>
      <bufferGeometry><bufferAttribute attach="attributes-position" args={[posiciones, 3]} /></bufferGeometry>
      <pointsMaterial color={new Color(color).multiplyScalar(2.5)} size={0.07} transparent opacity={1 - p}
        toneMapped={false} blending={AdditiveBlending} depthWrite={false} />
    </points>
  );
};

const Camara = ({ actual, p }: { actual: number; p: number }) => {
  const { camera } = useThree();
  useLayoutEffect(() => {
    const k = actual - 1 + p; // continuo entre frases: el final de una es el inicio de la siguiente
    const mira = Math.max(0.5, k * ALTO - 0.1);
    const radio = 11.5 + 0.45 * k;
    const giro = 0.62 + 0.09 * k;
    camera.position.set(Math.sin(giro) * radio, mira + 3.6, Math.cos(giro) * radio);
    camera.lookAt(0, mira - 0.5, 0); // la planta activa queda en la mitad alta: abajo van los subtítulos
    camera.updateMatrixWorld();
  }, [camera, actual, p]);
  return null;
};

const Escena = ({ pisos, actual, llegada, duracion }: Required<Torre3DProps> & { duracion: number }) => {
  const f = useCurrentFrame();
  const { fps } = useVideoConfig();
  const inicio = llegada * duracion;
  const caida = Math.min(fps * 0.7, duracion * 0.4);
  const t = (f - inicio) / caida; // 0..1 mientras cae la planta nueva
  const cae = interpolate(t, [0, 1], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.bounce });
  const tras = Math.max(0, (f - inicio - caida) / fps); // segundos desde que encaja
  const pCam = suave(f / Math.max(1, duracion * 0.85));
  const yNueva = (actual - 0.5) * ALTO;
  return (
    <>
      <Cielo />
      <Camara actual={actual} p={pCam} />
      <hemisphereLight color="#b9a6ff" groundColor="#2a0f3a" intensity={0.9} />
      <directionalLight position={[6, 12, 8]} intensity={1.2} color="#ffd9f0" />
      <pointLight position={[0, yNueva + 2, 3]} intensity={18} distance={9} color={NEON[(actual - 1) % NEON.length]} />
      <mesh position={[-24, 10 + actual * ALTO, -21]}>
        <sphereGeometry args={[1.8, 32, 16]} />
        <meshBasicMaterial color={new Color("#e8e0ff").multiplyScalar(0.8)} toneMapped={false} fog={false} />
      </mesh>
      <Suelo />
      <Ciudad />
      <Grua cima={Math.max(actual, pisos * 0.6) * ALTO} />
      {Array.from({ length: actual - 1 }, (_, i) => (
        <group key={i}>
          <Planta i={i} y={(i + 0.5) * ALTO} luz={1} anillo={0} />
          <Insignia n={i + 1} y={(i + 0.5) * ALTO} escala={1} />
        </group>
      ))}
      {f >= inicio && (
        <>
          <Planta i={actual - 1} y={yNueva + (1 - cae) * 3.2 * ALTO} luz={0.3 + 0.7 * Math.min(1, tras * 2)}
            anillo={t >= 1 ? Math.min(1, tras / 0.9) : 0} />
          <Insignia n={actual} y={yNueva} escala={interpolate(tras, [0, 0.25, 0.4], [0, 1.25, 1], {
            extrapolateLeft: "clamp", extrapolateRight: "clamp" })} />
          {t >= 1 && tras < 1.2 && <Chispas y={yNueva} p={tras / 1.2} color={NEON[(actual - 1) % NEON.length]} />}
        </>
      )}
      <EffectComposer multisampling={0}>
        <Bloom intensity={1.1} luminanceThreshold={0.55} luminanceSmoothing={0.2} mipmapBlur radius={0.7} />
      </EffectComposer>
    </>
  );
};

export const Torre3D = ({ pisos, actual, llegada = 0.12, duracion }: Torre3DProps & { duracion: number }) => {
  const { width, height } = useVideoConfig();
  const n = Math.max(1, Math.min(pisos, actual));
  return (
    <div style={{ position: "absolute", inset: 0 }}>
      <ThreeCanvas width={width} height={height} camera={{ fov: 42, near: 0.1, far: 120 }} dpr={1}
        gl={{ antialias: false, powerPreference: "high-performance" }}>
        <Escena pisos={pisos} actual={n} llegada={llegada} duracion={duracion} />
      </ThreeCanvas>
    </div>
  );
};
