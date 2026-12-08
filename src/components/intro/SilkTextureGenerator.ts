import * as THREE from 'three';

export interface SilkTextureSet {
  /** Fallback luminous pearl-white silk albedo used while VideoTexture initializes */
  fallbackColorMap: THREE.CanvasTexture;
  roughnessMap: THREE.CanvasTexture;
  bumpMap: THREE.CanvasTexture;
  dispose: () => void;
}

export interface SilkTextureOptions {
  /** Texture edge dimension in pixels (e.g. 256 for mobile/low-power, 512 for desktop) */
  size?: number;
  /** Texture anisotropy cap */
  anisotropy?: number;
}

interface CachedPixelCanvases {
  size: number;
  colorCanvas: HTMLCanvasElement;
  roughCanvas: HTMLCanvasElement;
  bumpCanvas: HTMLCanvasElement;
}

const IS_LITTLE_ENDIAN =
  new Uint8Array(new Uint32Array([0x01020304]).buffer)[0] === 4;

// Reuse generated 2D pixel canvases per resolution within session so remounts avoid re-computing
// pixel buffers, while each mount still owns & disposes its own Three.js GPU textures.
const cachedCanvasesBySize = new Map<number, CachedPixelCanvases>();

function packRGBA(r: number, g: number, b: number, a = 255): number {
  return IS_LITTLE_ENDIAN
    ? ((a & 0xff) << 24) | ((b & 0xff) << 16) | ((g & 0xff) << 8) | (r & 0xff)
    : ((r & 0xff) << 24) | ((g & 0xff) << 16) | ((b & 0xff) << 8) | (a & 0xff);
}

function buildSilkPixelCanvases(size: number): CachedPixelCanvases | null {
  const existing = cachedCanvasesBySize.get(size);
  if (existing) {
    return existing;
  }

  const colorCanvas = document.createElement('canvas');
  colorCanvas.width = size;
  colorCanvas.height = size;
  const cCtx = colorCanvas.getContext('2d');

  const roughCanvas = document.createElement('canvas');
  roughCanvas.width = size;
  roughCanvas.height = size;
  const rCtx = roughCanvas.getContext('2d');

  const bumpCanvas = document.createElement('canvas');
  bumpCanvas.width = size;
  bumpCanvas.height = size;
  const bCtx = bumpCanvas.getContext('2d');

  if (!cCtx || !rCtx || !bCtx) {
    return null;
  }

  // 1. Luminous pearl-white silk fallback albedo using direct ImageData write
  const colorImg = cCtx.createImageData(size, size);
  const cBuf = new Uint32Array(colorImg.data.buffer);
  const colColors = new Uint32Array(size);

  for (let x = 0; x < size; x++) {
    const wave = Math.sin((x / size) * Math.PI * 20) * 0.5 + 0.5;
    const stripe = (x & 3) < 2;
    const u = x / size;
    let r = 255 - u * 14;
    let g = 255 - u * 10;
    let b = 255 - u * 6;
    if (stripe) {
      if (wave > 0.5) {
        r = r + (255 - r) * 0.45;
        g = g + (255 - g) * 0.45;
        b = b + (255 - b) * 0.45;
      } else {
        r = r * 0.78 + 226 * 0.22;
        g = g * 0.78 + 232 * 0.22;
        b = b * 0.78 + 240 * 0.22;
      }
    }
    colColors[x] = packRGBA(Math.round(r), Math.round(g), Math.round(b), 255);
  }

  for (let y = 0; y < size; y++) {
    cBuf.set(colColors, y * size);
  }
  cCtx.putImageData(colorImg, 0, 0);

  // 2. Smooth satin roughness map via seamless tile-periodic ImageData
  const roughImg = rCtx.createImageData(size, size);
  const rBuf = new Uint32Array(roughImg.data.buffer);
  const roughCols = new Uint8Array(size);
  const cyclesPerTile = 26; // Matches ~1024 * 0.16 / (2 * PI) integer seamless period
  for (let x = 0; x < size; x++) {
    const u = (x & ~1) / size;
    roughCols[x] = Math.round(80 + (Math.sin(u * Math.PI * 2 * cyclesPerTile) * 0.5 + 0.5) * 44);
  }

  for (let y = 0; y < size; y++) {
    const rowOffset = y * size;
    const isWarpHighlight = (y & 3) === 0; // Even power-of-2 period avoids seam on 256/512 tiles
    for (let x = 0; x < size; x++) {
      const base = roughCols[x];
      const v = isWarpHighlight ? Math.min(255, Math.round(base * 0.92 + 255 * 0.08)) : base;
      rBuf[rowOffset + x] = packRGBA(v, v, v, 255);
    }
  }
  rCtx.putImageData(roughImg, 0, 0);

  // 3. Silk twill weave bump map via single ImageData upload
  const bumpImg = bCtx.createImageData(size, size);
  const bBuf = new Uint32Array(bumpImg.data.buffer);
  const neutral = packRGBA(128, 128, 128, 255);
  const hiTwill = packRGBA(158, 158, 158, 255);
  const loTwill = packRGBA(108, 108, 108, 255);

  for (let y = 0; y < size; y++) {
    const rowOffset = y * size;
    const yBlock = y & ~3;
    const inYMark = (y & 3) < 2;
    for (let x = 0; x < size; x++) {
      if (inYMark && (x & 3) < 2) {
        const xBlock = x & ~3;
        bBuf[rowOffset + x] = ((xBlock + yBlock) & 7) === 0 ? hiTwill : loTwill;
      } else {
        bBuf[rowOffset + x] = neutral;
      }
    }
  }
  bCtx.putImageData(bumpImg, 0, 0);

  const cached: CachedPixelCanvases = { size, colorCanvas, roughCanvas, bumpCanvas };
  cachedCanvasesBySize.set(size, cached);
  return cached;
}

/**
 * Generates device-calibrated procedural white silk weave textures using typed-array ImageData
 * buffers with cached 2D source canvases for rapid instantiation and deterministic GPU cleanup.
 */
export function createSilkTextureSet(options: SilkTextureOptions = {}): SilkTextureSet {
  const size = options.size ?? 512;
  const anisotropy = options.anisotropy ?? 2;

  const built = buildSilkPixelCanvases(size);
  const fallbackCanvas = document.createElement('canvas');
  fallbackCanvas.width = 4;
  fallbackCanvas.height = 4;

  const colorSource = built?.colorCanvas ?? fallbackCanvas;
  const roughSource = built?.roughCanvas ?? fallbackCanvas;
  const bumpSource = built?.bumpCanvas ?? fallbackCanvas;

  // Match the visual weave density regardless of texture resolution
  const twillRepeat = Math.max(4, Math.round((1024 / size) * 4));

  const fallbackColorMap = new THREE.CanvasTexture(colorSource);
  fallbackColorMap.colorSpace = THREE.SRGBColorSpace;
  fallbackColorMap.anisotropy = anisotropy;

  const roughnessMap = new THREE.CanvasTexture(roughSource);
  roughnessMap.wrapS = THREE.RepeatWrapping;
  roughnessMap.wrapT = THREE.RepeatWrapping;
  roughnessMap.repeat.set(3, 3);

  const bumpMap = new THREE.CanvasTexture(bumpSource);
  bumpMap.wrapS = THREE.RepeatWrapping;
  bumpMap.wrapT = THREE.RepeatWrapping;
  bumpMap.repeat.set(twillRepeat, twillRepeat);

  return {
    fallbackColorMap,
    roughnessMap,
    bumpMap,
    dispose: () => {
      fallbackColorMap.dispose();
      roughnessMap.dispose();
      bumpMap.dispose();
    },
  };
}
