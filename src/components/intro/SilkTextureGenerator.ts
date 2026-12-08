import * as THREE from 'three';

export interface SilkTextureSet {
  /** Fallback luminous pearl-white silk albedo used while VideoTexture initializes */
  fallbackColorMap: THREE.CanvasTexture;
  roughnessMap: THREE.CanvasTexture;
  bumpMap: THREE.CanvasTexture;
  dispose: () => void;
}

/**
 * Generates 2x resolution (1024x1024) procedural white silk weave textures (roughnessMap,
 * bumpMap, and pearl-white silk fallback map) so lighting creates authentic white silk sheen
 * across the VideoTexture-mapped cloth folds without color-tinting the video.
 */
export function createSilkTextureSet(): SilkTextureSet {
  const size = 1024;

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

  if (cCtx && rCtx && bCtx) {
    const baseGrad = cCtx.createLinearGradient(0, 0, size, size);
    baseGrad.addColorStop(0, '#ffffff');
    baseGrad.addColorStop(0.5, '#f8fafc');
    baseGrad.addColorStop(1, '#f1f5f9');
    cCtx.fillStyle = baseGrad;
    cCtx.fillRect(0, 0, size, size);

    for (let x = 0; x < size; x += 4) {
      const wave = Math.sin((x / size) * Math.PI * 20) * 0.5 + 0.5;
      cCtx.fillStyle = wave > 0.5 ? 'rgba(255,255,255,0.45)' : 'rgba(226,232,240,0.22)';
      cCtx.fillRect(x, 0, 2, size);
    }

    // Silk roughness map: smooth satin micro-variation for bright white silk highlights
    rCtx.fillStyle = 'rgb(104, 104, 104)';
    rCtx.fillRect(0, 0, size, size);
    for (let x = 0; x < size; x += 2) {
      const sheen = Math.round(80 + (Math.sin(x * 0.16) * 0.5 + 0.5) * 44);
      rCtx.fillStyle = `rgb(${sheen}, ${sheen}, ${sheen})`;
      rCtx.fillRect(x, 0, 2, size);
    }
    for (let y = 0; y < size; y += 3) {
      rCtx.fillStyle = 'rgba(255,255,255,0.08)';
      rCtx.fillRect(0, y, size, 1);
    }

    // Fine silk twill weave bump map
    bCtx.fillStyle = 'rgb(128, 128, 128)';
    bCtx.fillRect(0, 0, size, size);
    for (let y = 0; y < size; y += 4) {
      for (let x = 0; x < size; x += 4) {
        const twill = (x + y) % 8 === 0 ? 158 : 108;
        bCtx.fillStyle = `rgb(${twill},${twill},${twill})`;
        bCtx.fillRect(x, y, 2, 2);
      }
    }
  }

  const fallbackColorMap = new THREE.CanvasTexture(colorCanvas);
  fallbackColorMap.colorSpace = THREE.SRGBColorSpace;
  fallbackColorMap.anisotropy = 4;

  const roughnessMap = new THREE.CanvasTexture(roughCanvas);
  roughnessMap.wrapS = THREE.RepeatWrapping;
  roughnessMap.wrapT = THREE.RepeatWrapping;
  roughnessMap.repeat.set(3, 3);

  const bumpMap = new THREE.CanvasTexture(bumpCanvas);
  bumpMap.wrapS = THREE.RepeatWrapping;
  bumpMap.wrapT = THREE.RepeatWrapping;
  bumpMap.repeat.set(4, 4);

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
