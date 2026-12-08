import React, { useEffect, useRef } from 'react';
import * as THREE from 'three';
import { CurtainEvent, CurtainState } from './curtainStateMachine';
import { ClothSimulation } from './ClothSimulation';
import { createSilkTextureSet } from './SilkTextureGenerator';

interface SilkCurtainProps {
  state: CurtainState;
  videoRef: React.RefObject<HTMLVideoElement>;
  videoReady: boolean;
  onDispatch: (event: CurtainEvent) => void;
  onWebGLUnsupported: () => void;
  reducedMotion: boolean;
}

const TARGET_SCREEN_ASPECT = 19 / 10;

/**
 * Full-screen (100vw x 100vh) Three.js Verlet white silk cloth renderer calibrated to a 19:10 screen ratio,
 * with THREE.VideoTexture ("video/index.mp4") mapped directly onto the deforming white silk geometry.
 */
export const SilkCurtain: React.FC<SilkCurtainProps> = ({
  state,
  videoRef,
  videoReady,
  onDispatch,
  onWebGLUnsupported,
  reducedMotion,
}) => {
  const containerRef = useRef<HTMLDivElement | null>(null);
  const stateRef = useRef<CurtainState>(state);
  const dispatchRef = useRef(onDispatch);
  const clothRef = useRef<ClothSimulation | null>(null);
  const reducedMotionRef = useRef(reducedMotion);
  const videoReadyRef = useRef(videoReady);
  const applyVideoCoverRef = useRef<(() => void) | null>(null);

  useEffect(() => {
    stateRef.current = state;
    clothRef.current?.setState(state);
  }, [state]);

  useEffect(() => {
    dispatchRef.current = onDispatch;
  }, [onDispatch]);

  useEffect(() => {
    reducedMotionRef.current = reducedMotion;
  }, [reducedMotion]);

  useEffect(() => {
    videoReadyRef.current = videoReady;
    if (videoReady) {
      applyVideoCoverRef.current?.();
    }
  }, [videoReady]);

  useEffect(() => {
    const container = containerRef.current;
    if (!container) return;

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({
        antialias: true,
        alpha: true,
        powerPreference: 'high-performance',
      });
    } catch {
      onWebGLUnsupported();
      return;
    }

    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    const initW = container.clientWidth || window.innerWidth;
    const initH = container.clientHeight || window.innerHeight;
    renderer.setPixelRatio(dpr);
    renderer.setSize(initW, initH);
    renderer.setClearColor(0x000000, 0);
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.05;
    renderer.domElement.style.display = 'block';
    renderer.domElement.style.width = '100%';
    renderer.domElement.style.height = '100%';

    container.appendChild(renderer.domElement);

    const handleContextLost = (e: Event) => {
      e.preventDefault();
      onWebGLUnsupported();
    };
    renderer.domElement.addEventListener('webglcontextlost', handleContextLost, false);

    // Scene & Camera Setup calibrated cleanly for 19:10 viewport proportions
    const scene = new THREE.Scene();
    const aspect = initW / Math.max(initH, 1);
    const fov = 42;
    const camZ = 10;
    const camera = new THREE.PerspectiveCamera(fov, aspect, 0.1, 100);
    camera.position.set(0, 0, camZ);

    const visibleHeight = 2 * Math.tan((fov * Math.PI) / 360) * camZ;
    const visibleWidth = visibleHeight * aspect;

    const isMobile = initW < 768;
    const cols = isMobile ? 32 : 52;
    const rows = isMobile ? 32 : 52;

    // Tight viewport-aligned silk sizing (~1.5% fold margin so 19:10 framing stays crisp without excess cropping)
    const stageWidth = visibleWidth * 1.02;
    const stageHeight = visibleHeight * 1.01;

    const cloth = new ClothSimulation({
      cols,
      rows,
      width: stageWidth,
      height: stageHeight,
      visibleHeight,
      constraintIterations: isMobile ? 3 : 4,
    });
    cloth.setState(stateRef.current);
    clothRef.current = cloth;

    const silkTextures = createSilkTextureSet();

    let videoTexture: THREE.VideoTexture | null = null;
    if (videoRef.current) {
      videoTexture = new THREE.VideoTexture(videoRef.current);
      videoTexture.colorSpace = THREE.SRGBColorSpace;
      videoTexture.minFilter = THREE.LinearFilter;
      videoTexture.magFilter = THREE.LinearFilter;
      videoTexture.generateMipmaps = false;
      videoTexture.wrapS = THREE.ClampToEdgeWrapping;
      videoTexture.wrapT = THREE.ClampToEdgeWrapping;
    }

    const geometry = new THREE.PlaneGeometry(stageWidth, stageHeight, cols, rows);

    // Luminous white silk MeshPhysicalMaterial with VideoTexture + 2x silk weave maps
    const silkMaterial = new THREE.MeshPhysicalMaterial({
      color: new THREE.Color('#ffffff'),
      map: silkTextures.fallbackColorMap,
      emissive: new THREE.Color('#ffffff'),
      emissiveIntensity: 0.3,
      roughnessMap: silkTextures.roughnessMap,
      bumpMap: silkTextures.bumpMap,
      bumpScale: 0.015,
      roughness: 0.38,
      metalness: 0.04,
      sheen: 0.9,
      sheenRoughness: 0.3,
      sheenColor: new THREE.Color('#ffffff'),
      side: THREE.DoubleSide,
    });

    let currentScaleX = 1;
    let videoBound = false;

    const updateVideoTextureBindAndUV = () => {
      const vid = videoRef.current;
      if (!vid || !videoTexture) return;

      const curW =
        (container.clientWidth || window.innerWidth) /
        Math.max(container.clientHeight || window.innerHeight, 1);
      const effectiveMeshWidth = stageWidth * 0.988 * currentScaleX;
      const meshAspect = effectiveMeshWidth / stageHeight;
      const vidAspect =
        vid.videoWidth > 0 && vid.videoHeight > 0
          ? vid.videoWidth / vid.videoHeight
          : Math.max(curW, TARGET_SCREEN_ASPECT);

      // Compute aspect-preserving "cover" UV mapping calibrated cleanly for 19:10 screen framing
      if (meshAspect > vidAspect) {
        const repeatY = vidAspect / meshAspect;
        videoTexture.repeat.set(1, repeatY);
        videoTexture.offset.set(0, (1 - repeatY) * 0.48);
      } else {
        const repeatX = meshAspect / vidAspect;
        videoTexture.repeat.set(repeatX, 1);
        videoTexture.offset.set((1 - repeatX) * 0.5, 0);
      }
      videoTexture.needsUpdate = true;

      if (!videoBound && vid.readyState >= 2) {
        videoBound = true;
        silkMaterial.map = videoTexture;
        silkMaterial.emissiveMap = videoTexture;
        silkMaterial.needsUpdate = true;
      }
    };

    applyVideoCoverRef.current = updateVideoTextureBindAndUV;

    const curtainMesh = new THREE.Mesh(geometry, silkMaterial);
    scene.add(curtainMesh);

    // Pure white studio lighting sculpting white silk folds without purple tint
    const ambientLight = new THREE.AmbientLight('#ffffff', 1.15);
    scene.add(ambientLight);

    const hemiLight = new THREE.HemisphereLight('#ffffff', '#e2e8f0', 1.1);
    scene.add(hemiLight);

    const keyLight = new THREE.DirectionalLight('#ffffff', 1.95);
    keyLight.position.set(-4.5, 6.0, 9.0);
    scene.add(keyLight);

    const rimLight = new THREE.DirectionalLight('#f8fafc', 1.15);
    rimLight.position.set(6.0, 2.0, 6.0);
    scene.add(rimLight);

    const lowerFill = new THREE.DirectionalLight('#f1f5f9', 0.75);
    lowerFill.position.set(0, -6.5, 4.5);
    scene.add(lowerFill);

    let rafId = 0;
    let lastTime = performance.now();
    let exitedEventSent = false;

    const handleResize = () => {
      if (!container) return;
      const w = container.clientWidth || window.innerWidth;
      const h = container.clientHeight || window.innerHeight;
      if (w <= 0 || h <= 0) return;

      const nextAspect = w / h;
      camera.aspect = nextAspect;
      camera.updateProjectionMatrix();
      renderer.setSize(w, h);

      const nextVisibleWidth = visibleHeight * nextAspect;
      currentScaleX = nextVisibleWidth / visibleWidth;
      curtainMesh.scale.x = currentScaleX;
      updateVideoTextureBindAndUV();
    };
    window.addEventListener('resize', handleResize);

    const animate = (now: number) => {
      rafId = window.requestAnimationFrame(animate);
      const dt = Math.min(0.033, Math.max(0.004, (now - lastTime) / 1000));
      lastTime = now;

      if (!videoBound && videoRef.current && videoRef.current.readyState >= 2) {
        updateVideoTextureBindAndUV();
      }
      if (videoTexture && videoRef.current && videoRef.current.readyState >= 2 && !videoRef.current.paused) {
        videoTexture.needsUpdate = true;
      }

      const curState = stateRef.current;
      cloth.step(dt);
      if (reducedMotionRef.current) {
        cloth.step(dt);
      }
      cloth.syncToGeometry(geometry);

      if (
        curState === 'CURTAIN_DROPPING' &&
        !exitedEventSent &&
        cloth.getDropExitProgress() >= 0.995
      ) {
        exitedEventSent = true;
        dispatchRef.current('CURTAIN_EXITED_BOTTOM');
      }

      renderer.render(scene, camera);
    };

    updateVideoTextureBindAndUV();
    cloth.step(0.016);
    cloth.syncToGeometry(geometry);
    renderer.render(scene, camera);
    rafId = window.requestAnimationFrame(animate);

    return () => {
      window.cancelAnimationFrame(rafId);
      window.removeEventListener('resize', handleResize);
      renderer.domElement.removeEventListener('webglcontextlost', handleContextLost);

      geometry.dispose();
      silkMaterial.dispose();
      silkTextures.dispose();
      videoTexture?.dispose();
      renderer.dispose();

      if (renderer.domElement.parentNode === container) {
        container.removeChild(renderer.domElement);
      }
      clothRef.current = null;
      applyVideoCoverRef.current = null;
    };
  }, [videoRef, onWebGLUnsupported]);

  return (
    <div
      ref={containerRef}
      className="fixed inset-0 z-20 pointer-events-none select-none overflow-hidden"
      aria-hidden="true"
    />
  );
};
