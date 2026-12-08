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

interface QualityProfile {
  cols: number;
  rows: number;
  constraintIterations: number;
  maxDpr: number;
  textureSize: number;
  anisotropy: number;
  antialias: boolean;
  useSheen: boolean;
  frameIntervalMs: number;
}

const DESKTOP_TARGET_ASPECT = 19 / 10;
const MOBILE_PORTRAIT_ASPECT = 10 / 19;

function selectQualityProfile(viewportWidth: number, reducedMotion: boolean): QualityProfile {
  const nav = typeof navigator !== 'undefined' ? (navigator as Navigator & { deviceMemory?: number }) : undefined;
  const cores = nav?.hardwareConcurrency ?? 8;
  const memoryGb = nav?.deviceMemory ?? 8;
  const isConstrainedHardware = cores <= 4 || memoryGb <= 4;
  const isCoarsePointer =
    typeof window !== 'undefined' &&
    Boolean(window.matchMedia?.('(pointer: coarse)')?.matches);

  if (viewportWidth < 768 || isConstrainedHardware) {
    return {
      cols: 28,
      rows: 28,
      constraintIterations: 2,
      maxDpr: 1.25,
      textureSize: 256,
      anisotropy: 1,
      antialias: false,
      useSheen: false,
      frameIntervalMs: reducedMotion ? 33 : 20, // ~48fps mobile/low-power ceiling, 30fps reduced-motion
    };
  }

  if (viewportWidth < 1024 || isCoarsePointer) {
    return {
      cols: 36,
      rows: 36,
      constraintIterations: 3,
      maxDpr: 1.5,
      textureSize: 256,
      anisotropy: 2,
      antialias: true,
      useSheen: true,
      frameIntervalMs: reducedMotion ? 33 : 0,
    };
  }

  return {
    cols: 44,
    rows: 44,
    constraintIterations: 3,
    maxDpr: 1.75,
    textureSize: 512,
    anisotropy: 2,
    antialias: true,
    useSheen: true,
    frameIntervalMs: reducedMotion ? 33 : 0,
  };
}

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
  const onWebGLUnsupportedRef = useRef(onWebGLUnsupported);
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
    onWebGLUnsupportedRef.current = onWebGLUnsupported;
  }, [onWebGLUnsupported]);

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

    const initW = container.clientWidth || window.innerWidth;
    const initH = container.clientHeight || window.innerHeight;
    const quality = selectQualityProfile(initW, reducedMotionRef.current);

    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({
        antialias: quality.antialias,
        alpha: true,
        powerPreference: quality.maxDpr <= 1.25 ? 'default' : 'high-performance',
      });
    } catch {
      onWebGLUnsupportedRef.current();
      return;
    }

    const dpr = Math.min(window.devicePixelRatio || 1, quality.maxDpr);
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

    let rafId = 0;
    let isDisposed = false;

    const stopLoop = () => {
      if (rafId !== 0) {
        window.cancelAnimationFrame(rafId);
        rafId = 0;
      }
    };

    const handleContextLost = (e: Event) => {
      e.preventDefault();
      stopLoop();
      onWebGLUnsupportedRef.current();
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

    // Tight viewport-aligned silk sizing with balanced margin so pleats cover edges on both 19:10 desktop and 10:19 portrait
    const stageWidth = visibleWidth * 1.1;
    const stageHeight = visibleHeight * 1.02;

    const cloth = new ClothSimulation({
      cols: quality.cols,
      rows: quality.rows,
      width: stageWidth,
      height: stageHeight,
      visibleHeight,
      constraintIterations: quality.constraintIterations,
    });
    cloth.setState(stateRef.current);
    clothRef.current = cloth;

    const silkTextures = createSilkTextureSet({
      size: quality.textureSize,
      anisotropy: quality.anisotropy,
    });

    let videoTexture: THREE.VideoTexture | null = null;
    const ensureVideoTexture = (vid: HTMLVideoElement): THREE.VideoTexture => {
      if (!videoTexture) {
        videoTexture = new THREE.VideoTexture(vid);
        videoTexture.colorSpace = THREE.SRGBColorSpace;
        videoTexture.minFilter = THREE.LinearFilter;
        videoTexture.magFilter = THREE.LinearFilter;
        videoTexture.generateMipmaps = false;
        videoTexture.wrapS = THREE.ClampToEdgeWrapping;
        videoTexture.wrapT = THREE.ClampToEdgeWrapping;
      }
      return videoTexture;
    };

    const geometry = new THREE.PlaneGeometry(stageWidth, stageHeight, quality.cols, quality.rows);

    // Luminous white silk material with VideoTexture + procedural silk weave maps
    const silkMaterial = quality.useSheen
      ? new THREE.MeshPhysicalMaterial({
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
        })
      : new THREE.MeshStandardMaterial({
          color: new THREE.Color('#ffffff'),
          map: silkTextures.fallbackColorMap,
          emissive: new THREE.Color('#ffffff'),
          emissiveIntensity: 0.3,
          roughnessMap: silkTextures.roughnessMap,
          bumpMap: silkTextures.bumpMap,
          bumpScale: 0.015,
          roughness: 0.38,
          metalness: 0.04,
          side: THREE.DoubleSide,
        });

    silkMaterial.customProgramCacheKey = () => 'vidur-silk-video-mask-v2';
    silkMaterial.onBeforeCompile = (shader) => {
      shader.fragmentShader = shader.fragmentShader
        .replace(
          '#include <map_fragment>',
          `#ifdef USE_MAP
            vec4 sampledDiffuseColor = texture2D( map, vMapUv );
            #ifdef DECODE_VIDEO_TEXTURE
              sampledDiffuseColor = sRGBTransferEOTF( sampledDiffuseColor );
            #endif
            float vMaskX = smoothstep(0.0, 0.015, vMapUv.x) * (1.0 - smoothstep(0.985, 1.0, vMapUv.x));
            float vMaskY = smoothstep(0.0, 0.025, vMapUv.y) * (1.0 - smoothstep(0.975, 1.0, vMapUv.y));
            diffuseColor *= mix(vec4(1.0), sampledDiffuseColor, vMaskX * vMaskY);
          #endif`
        )
        .replace(
          '#include <emissivemap_fragment>',
          `#ifdef USE_EMISSIVEMAP
            vec4 emissiveColor = texture2D( emissiveMap, vEmissiveMapUv );
            #ifdef DECODE_VIDEO_TEXTURE_EMISSIVE
              emissiveColor = sRGBTransferEOTF( emissiveColor );
            #endif
            float eMaskX = smoothstep(0.0, 0.015, vEmissiveMapUv.x) * (1.0 - smoothstep(0.985, 1.0, vEmissiveMapUv.x));
            float eMaskY = smoothstep(0.0, 0.025, vEmissiveMapUv.y) * (1.0 - smoothstep(0.975, 1.0, vEmissiveMapUv.y));
            totalEmissiveRadiance *= mix(vec3(0.0), emissiveColor.rgb, eMaskX * eMaskY);
          #endif`
        );
    };

    let currentScaleX = 1;
    let videoBound = false;

    const updateVideoTextureBindAndUV = () => {
      const vid = videoRef.current;
      if (!vid || vid.readyState < 2) return;

      const activeVideoTexture = ensureVideoTexture(vid);

      const curW = container.clientWidth || window.innerWidth;
      const curH = Math.max(container.clientHeight || window.innerHeight, 1);
      const curAspect = curW / curH;
      const effectiveMeshWidth = stageWidth * 0.988 * currentScaleX;
      const meshAspect = effectiveMeshWidth / stageHeight;
      const fallbackTarget = curAspect < 1 ? MOBILE_PORTRAIT_ASPECT : DESKTOP_TARGET_ASPECT;
      const vidAspect =
        vid.videoWidth > 0 && vid.videoHeight > 0
          ? vid.videoWidth / vid.videoHeight
          : Math.max(curAspect, fallbackTarget);

      // On portrait viewports (target 10:19), fit full video width onto the white silk curtain without horizontal cropping;
      // on desktop/landscape viewports (target 19:10), apply proportional full-bleed cover framing.
      if (meshAspect < 1.0 && meshAspect < vidAspect) {
        const repeatY = vidAspect / meshAspect;
        activeVideoTexture.repeat.set(1, repeatY);
        activeVideoTexture.offset.set(0, (1 - repeatY) * 0.5);
      } else if (meshAspect > vidAspect) {
        const repeatY = vidAspect / meshAspect;
        activeVideoTexture.repeat.set(1, repeatY);
        activeVideoTexture.offset.set(0, (1 - repeatY) * 0.48);
      } else {
        const repeatX = meshAspect / vidAspect;
        activeVideoTexture.repeat.set(repeatX, 1);
        activeVideoTexture.offset.set((1 - repeatX) * 0.5, 0);
      }
      activeVideoTexture.needsUpdate = true;

      if (!videoBound) {
        videoBound = true;
        silkMaterial.map = activeVideoTexture;
        silkMaterial.emissiveMap = activeVideoTexture;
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

    let lastTime = performance.now();
    let lastRenderTime = lastTime;
    let lastVideoTime = -1;
    let exitedEventSent = false;
    let wasVideoPlayingOnHide = false;

    const startLoop = () => {
      if (isDisposed || document.hidden || rafId !== 0) return;
      lastTime = performance.now();
      lastRenderTime = lastTime;
      rafId = window.requestAnimationFrame(animate);
    };

    const handleVisibilityChange = () => {
      const vid = videoRef.current;
      if (document.hidden) {
        stopLoop();
        if (vid && !vid.paused) {
          wasVideoPlayingOnHide = true;
          vid.pause();
        }
      } else {
        if (wasVideoPlayingOnHide && vid && stateRef.current !== 'COMPLETED') {
          wasVideoPlayingOnHide = false;
          vid.play().catch(() => {});
        }
        startLoop();
      }
    };
    document.addEventListener('visibilitychange', handleVisibilityChange);

    const handleResize = () => {
      if (!container || isDisposed) return;
      const w = container.clientWidth || window.innerWidth;
      const h = container.clientHeight || window.innerHeight;
      if (w <= 0 || h <= 0) return;

      const nextAspect = w / h;
      camera.aspect = nextAspect;
      camera.updateProjectionMatrix();
      renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, quality.maxDpr));
      renderer.setSize(w, h);

      const nextVisibleWidth = visibleHeight * nextAspect;
      currentScaleX = nextVisibleWidth / visibleWidth;
      curtainMesh.scale.x = currentScaleX;
      updateVideoTextureBindAndUV();
    };
    window.addEventListener('resize', handleResize);
    window.visualViewport?.addEventListener('resize', handleResize);

    const animate = (now: number) => {
      rafId = 0;
      if (isDisposed || document.hidden) return;

      const targetInterval = reducedMotionRef.current
        ? Math.max(quality.frameIntervalMs, 33)
        : quality.frameIntervalMs;
      if (targetInterval > 0 && now - lastRenderTime < targetInterval - 2) {
        rafId = window.requestAnimationFrame(animate);
        return;
      }

      const dt = Math.min(0.033, Math.max(0.004, (now - lastTime) / 1000));
      lastTime = now;
      lastRenderTime = now;

      const vid = videoRef.current;
      if (!videoBound && vid && vid.readyState >= 2) {
        updateVideoTextureBindAndUV();
      }
      // THREE.VideoTexture handles frame updates natively via requestVideoFrameCallback when supported;
      // only check currentTime delta on browsers without rVFC.
      const supportsRvfc =
        typeof (vid as (HTMLVideoElement & { requestVideoFrameCallback?: unknown }) | null)
          ?.requestVideoFrameCallback === 'function';
      if (
        videoTexture &&
        vid &&
        vid.readyState >= 2 &&
        !vid.paused &&
        !supportsRvfc &&
        vid.currentTime !== lastVideoTime
      ) {
        lastVideoTime = vid.currentTime;
        videoTexture.needsUpdate = true;
      }

      const curState = stateRef.current;
      cloth.step(dt);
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

      if (curState !== 'COMPLETED') {
        rafId = window.requestAnimationFrame(animate);
      }
    };

    updateVideoTextureBindAndUV();
    cloth.step(0.016);
    cloth.syncToGeometry(geometry);
    renderer.render(scene, camera);
    startLoop();

    return () => {
      isDisposed = true;
      stopLoop();
      document.removeEventListener('visibilitychange', handleVisibilityChange);
      window.removeEventListener('resize', handleResize);
      window.visualViewport?.removeEventListener('resize', handleResize);
      renderer.domElement.removeEventListener('webglcontextlost', handleContextLost);

      applyVideoCoverRef.current = null;
      clothRef.current = null;

      scene.clear();
      geometry.dispose();
      silkMaterial.dispose();
      silkTextures.dispose();
      videoTexture?.dispose();
      renderer.renderLists?.dispose?.();
      renderer.dispose();

      if (renderer.domElement.parentNode === container) {
        container.removeChild(renderer.domElement);
      }
    };
  }, [videoRef]);

  return (
    <div
      ref={containerRef}
      className="absolute inset-0 w-full h-full z-20 pointer-events-none"
      aria-hidden="true"
    />
  );
};
