import React, { Suspense, useEffect, useMemo, useRef, useState } from "react";
import { Canvas, useFrame } from "@react-three/fiber";
import { Float, MeshDistortMaterial } from "@react-three/drei";
import * as THREE from "three";
import { HinaaOrb, type OrbState } from "../../design-system/companion/HinaaOrb";

export type HinaOrbMode = "idle" | "thinking" | "working" | "speaking" | "listening" | "error";

export interface HinaOrbProps {
  mode?: HinaOrbMode;
  audioLevel?: number | React.MutableRefObject<number>;
  className?: string;
  size?: number;
}

function mapModeToCanvasState(mode: HinaOrbMode): OrbState {
  switch (mode) {
    case "thinking":
      return "planning";
    case "working":
      return "working";
    case "speaking":
      return "speaking";
    case "listening":
      return "listening";
    case "error":
      return "error";
    default:
      return "idle";
  }
}

function isWebGLAvailable(): boolean {
  if (typeof window === "undefined" || typeof document === "undefined") return false;
  try {
    const canvas = document.createElement("canvas");
    return Boolean(
      window.WebGLRenderingContext &&
        (canvas.getContext("webgl2") || canvas.getContext("webgl") || canvas.getContext("experimental-webgl")),
    );
  } catch {
    return false;
  }
}

const MODE_PALETTE: Record<HinaOrbMode, { core: string; emissive: string; halo: string; speed: number; distort: number }> = {
  idle: { core: "#a6e3ff", emissive: "#4c1d95", halo: "#8b7bff", speed: 1.5, distort: 0.22 },
  thinking: { core: "#b8f2ff", emissive: "#6d28d9", halo: "#a78bfa", speed: 3.4, distort: 0.44 },
  working: { core: "#67e8f9", emissive: "#2563eb", halo: "#38bdf8", speed: 2.8, distort: 0.36 },
  speaking: { core: "#f9a8d4", emissive: "#7c3aed", halo: "#b8f2ff", speed: 3.0, distort: 0.34 },
  listening: { core: "#6ee7b7", emissive: "#0284c7", halo: "#34d399", speed: 2.4, distort: 0.32 },
  error: { core: "#fda4af", emissive: "#9f1239", halo: "#fb7185", speed: 1.4, distort: 0.42 },
};

function ReactiveCore({
  mode,
  audioLevel,
  reducedMotion,
}: {
  mode: HinaOrbMode;
  audioLevel?: number | React.MutableRefObject<number>;
  reducedMotion: boolean;
}) {
  const coreRef = useRef<THREE.Mesh>(null);
  const haloRef = useRef<THREE.Mesh>(null);
  const distortMatRef = useRef<any>(null);
  const scaleTarget = useMemo(() => new THREE.Vector3(1, 1, 1), []);
  const colorTarget = useMemo(() => new THREE.Color(), []);
  const emissiveTarget = useMemo(() => new THREE.Color(), []);

  useFrame((_, delta) => {
    const mesh = coreRef.current;
    const mat = distortMatRef.current;
    if (!mesh || !mat) return;

    const palette = MODE_PALETTE[mode];
    const rawLevel =
      typeof audioLevel === "number"
        ? audioLevel
        : audioLevel && typeof audioLevel === "object"
          ? audioLevel.current
          : 0;
    const level = Math.max(0, Math.min(1, Number.isFinite(rawLevel) ? rawLevel : 0));

    if (!reducedMotion) {
      const spin = mode === "thinking" ? 0.85 : mode === "working" ? 0.65 : mode === "speaking" ? 0.55 : 0.24;
      mesh.rotation.y += delta * spin;
      mesh.rotation.x += delta * spin * 0.25;
    }

    const reactiveScale = 1 + (mode === "speaking" || mode === "listening" ? level * 0.22 : 0);
    mesh.scale.lerp(scaleTarget.setScalar(reactiveScale), 0.14);

    if (haloRef.current) {
      const haloScale = 1.15 + (mode === "speaking" ? level * 0.22 : mode === "thinking" ? 0.06 : 0);
      haloRef.current.scale.setScalar(haloScale);
    }

    const targetDistort = reducedMotion
      ? 0.08
      : Math.min(0.55, palette.distort + (mode === "speaking" || mode === "listening" ? level * 0.2 : 0));
    mat.distort += (targetDistort - (mat.distort ?? 0.2)) * 0.08;
    mat.speed = reducedMotion ? 0 : palette.speed + level * 1.6;

    colorTarget.set(palette.core);
    emissiveTarget.set(palette.emissive);
    if (mat.color) mat.color.lerp(colorTarget, 0.08);
    if (mat.emissive) mat.emissive.lerp(emissiveTarget, 0.08);
  });

  const init = MODE_PALETTE[mode];
  return (
    <Float speed={reducedMotion ? 0 : 1.4} rotationIntensity={reducedMotion ? 0 : 0.35} floatIntensity={reducedMotion ? 0 : 0.4}>
      <group>
        <mesh ref={coreRef}>
          <icosahedronGeometry args={[0.68, 28]} />
          <MeshDistortMaterial
            ref={distortMatRef}
            color={init.core}
            emissive={init.emissive}
            emissiveIntensity={0.55}
            roughness={0.22}
            metalness={0.68}
            distort={reducedMotion ? 0.08 : init.distort}
            speed={reducedMotion ? 0 : init.speed}
          />
        </mesh>
        <mesh ref={haloRef} scale={1.15}>
          <sphereGeometry args={[0.78, 24, 24]} />
          <meshBasicMaterial
            color={init.halo}
            transparent
            opacity={0.14}
            depthWrite={false}
            blending={THREE.AdditiveBlending}
          />
        </mesh>
      </group>
    </Float>
  );
}

class OrbErrorBoundary extends React.Component<
  { fallback: React.ReactNode; children: React.ReactNode },
  { hasError: boolean }
> {
  state = { hasError: false };
  static getDerivedStateFromError() {
    return { hasError: true };
  }
  render() {
    return this.state.hasError ? this.props.fallback : this.props.children;
  }
}

export function HinaOrb({ mode = "idle", audioLevel = 0, className = "", size = 220 }: HinaOrbProps) {
  const [webglOk, setWebglOk] = useState<boolean>(() => isWebGLAvailable());
  const [glReady, setGlReady] = useState<boolean>(false);
  const [hidden, setHidden] = useState<boolean>(() =>
    typeof document !== "undefined" ? document.hidden : false,
  );
  const [reducedMotion, setReducedMotion] = useState<boolean>(() =>
    typeof window !== "undefined" && typeof window.matchMedia === "function"
      ? window.matchMedia("(prefers-reduced-motion: reduce)").matches
      : false,
  );

  useEffect(() => {
    const avail = isWebGLAvailable();
    setWebglOk(avail);
    const delayId = avail ? window.setTimeout(() => setGlReady(true), 80) : undefined;
    const onVis = () => setHidden(document.hidden);
    document.addEventListener("visibilitychange", onVis);
    const mq = typeof window.matchMedia === "function" ? window.matchMedia("(prefers-reduced-motion: reduce)") : null;
    const onMq = () => setReducedMotion(Boolean(mq?.matches));
    mq?.addEventListener?.("change", onMq);
    return () => {
      if (delayId !== undefined) window.clearTimeout(delayId);
      document.removeEventListener("visibilitychange", onVis);
      mq?.removeEventListener?.("change", onMq);
    };
  }, []);

  const numericLevel = typeof audioLevel === "number" ? audioLevel : audioLevel?.current ?? 0;
  const canvasFallback = (
    <div
      data-testid="hina-orb-fallback"
      className={className}
      style={{ display: "flex", alignItems: "center", justifyContent: "center", width: "100%", height: "100%" }}
    >
      <HinaaOrb state={mapModeToCanvasState(mode)} audioLevel={numericLevel} size={size} />
    </div>
  );

  if (!webglOk) {
    return canvasFallback;
  }

  return (
    <div
      data-testid="hina-orb-3d"
      data-orb-mode={mode}
      className={className}
      style={{ position: "relative", width: "100%", height: "100%", minHeight: size }}
    >
      {!glReady ? (
        canvasFallback
      ) : (
        <OrbErrorBoundary fallback={canvasFallback}>
          <Canvas
            camera={{ position: [0, 0, 5.2], fov: 42 }}
            dpr={[1, 2]}
            frameloop={hidden ? "never" : "always"}
            gl={{ alpha: true, antialias: false, powerPreference: "default" }}
            onCreated={({ gl }) => {
              gl.domElement.addEventListener("webglcontextlost", (e) => {
                e.preventDefault();
                setWebglOk(false);
              });
            }}
          >
            <ambientLight intensity={0.45} />
            <directionalLight position={[2.5, 3, 4]} intensity={1.15} color="#ffffff" />
            <pointLight position={[3, 2.5, 3]} intensity={6} color="#b8f2ff" />
            <pointLight position={[-3, -2, 2.5]} intensity={5} color="#8b7bff" />
            <Suspense fallback={null}>
              <ReactiveCore mode={mode} audioLevel={audioLevel} reducedMotion={reducedMotion} />
            </Suspense>
          </Canvas>
        </OrbErrorBoundary>
      )}
    </div>
  );
}
