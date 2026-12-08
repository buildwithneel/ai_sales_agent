import * as THREE from 'three';
import { CurtainState } from './curtainStateMachine';

interface Constraint {
  a: number;
  b: number;
  rest: number;
  stiffness: number;
}

export interface ClothSimulationConfig {
  cols: number;
  rows: number;
  width: number;
  height: number;
  visibleHeight: number;
  constraintIterations?: number;
}

/**
 * Full-screen Verlet particle-based white silk cloth simulation sized cleanly to the viewport (19:10 calibrated).
 * - RAISED: Covers 100vw x 100vh hanging from the top viewport edge with gentle silk ripples.
 * - CURTAIN_DROPPING: Entire silk curtain descends vertically DOWNWARD under gravity & inertia,
 *   progressively revealing the real Vidur landing page from top to bottom as it exits the bottom edge.
 */
export class ClothSimulation {
  readonly cols: number;
  readonly rows: number;
  readonly width: number;
  readonly height: number;
  readonly visibleHeight: number;
  readonly particleCount: number;
  readonly constraintIterations: number;

  private pos: Float32Array;
  private prevPos: Float32Array;
  private restX: Float32Array;
  private topPinned: Uint8Array;
  private constraints: Constraint[] = [];

  private elapsed = 0;
  private stateTime = 0;
  private currentState: CurtainState = 'RAISED';

  // Vertical drop driver
  private railY: number;
  private railVelocityY = 0;

  constructor(cfg: ClothSimulationConfig) {
    this.cols = cfg.cols;
    this.rows = cfg.rows;
    this.width = cfg.width;
    this.height = cfg.height;
    this.visibleHeight = cfg.visibleHeight;
    this.constraintIterations = cfg.constraintIterations ?? 4;
    this.particleCount = (this.cols + 1) * (this.rows + 1);
    this.railY = this.height * 0.5;

    this.pos = new Float32Array(this.particleCount * 3);
    this.prevPos = new Float32Array(this.particleCount * 3);
    this.restX = new Float32Array(this.particleCount);
    this.topPinned = new Uint8Array(this.particleCount);

    this.initParticlesAndConstraints();
  }

  private index(c: number, r: number): number {
    return r * (this.cols + 1) + c;
  }

  private initParticlesAndConstraints(): void {
    const dx = this.width / this.cols;
    const dy = this.height / this.rows;
    const pleatCompression = 0.988;

    for (let r = 0; r <= this.rows; r++) {
      const vNorm = r / this.rows;
      for (let c = 0; c <= this.cols; c++) {
        const uNorm = c / this.cols;
        const idx = this.index(c, r);

        const x = (uNorm - 0.5) * this.width * pleatCompression;
        const y = this.height * 0.5 - vNorm * this.height;
        const zWave =
          Math.sin(uNorm * Math.PI * 10) * 0.12 * (0.25 + 0.75 * vNorm) +
          Math.cos(uNorm * Math.PI * 4) * 0.05;

        this.restX[idx] = x;
        this.topPinned[idx] = r === 0 ? 1 : 0;

        this.pos[idx * 3] = x;
        this.pos[idx * 3 + 1] = y;
        this.pos[idx * 3 + 2] = zWave;

        this.prevPos[idx * 3] = x;
        this.prevPos[idx * 3 + 1] = y;
        this.prevPos[idx * 3 + 2] = zWave;
      }
    }

    for (let r = 0; r <= this.rows; r++) {
      for (let c = 0; c <= this.cols; c++) {
        const a = this.index(c, r);
        if (c < this.cols) {
          this.constraints.push({
            a,
            b: this.index(c + 1, r),
            rest: dx * pleatCompression,
            stiffness: 0.92,
          });
        }
        if (r < this.rows) {
          this.constraints.push({
            a,
            b: this.index(c, r + 1),
            rest: dy,
            stiffness: 0.98,
          });
        }
        if (c < this.cols && r < this.rows) {
          const diag = Math.hypot(dx * pleatCompression, dy);
          this.constraints.push({
            a,
            b: this.index(c + 1, r + 1),
            rest: diag,
            stiffness: 0.65,
          });
          this.constraints.push({
            a: this.index(c + 1, r),
            b: this.index(c, r + 1),
            rest: diag,
            stiffness: 0.65,
          });
        }
        if (c + 2 <= this.cols) {
          this.constraints.push({
            a,
            b: this.index(c + 2, r),
            rest: dx * 2 * pleatCompression,
            stiffness: 0.38,
          });
        }
      }
    }
  }

  setState(nextState: CurtainState): void {
    if (this.currentState !== nextState) {
      this.currentState = nextState;
      this.stateTime = 0;
      if (nextState === 'CURTAIN_DROPPING') {
        this.railVelocityY = -1.8;
      }
    }
  }

  getStateTime(): number {
    return this.stateTime;
  }

  step(dtRaw: number): void {
    const dt = Math.min(Math.max(dtRaw, 0.004), 0.025);
    this.elapsed += dt;
    this.stateTime += dt;

    this.updateDrivers(dt);

    const isDropping = this.currentState === 'CURTAIN_DROPPING';
    const damping = isDropping ? 0.988 : 0.974;
    const gravityY = isDropping ? -24.0 : -11.5;
    const dtSq = dt * dt;

    for (let r = 0; r <= this.rows; r++) {
      const vNorm = r / this.rows;
      for (let c = 0; c <= this.cols; c++) {
        const uNorm = c / this.cols;
        const idx = this.index(c, r);
        const i3 = idx * 3;

        if (this.topPinned[idx]) {
          const dropSag = isDropping
            ? -Math.sin(uNorm * Math.PI) * Math.min(0.28, this.stateTime * 0.28)
            : 0;
          const railZ = isDropping
            ? Math.sin(uNorm * Math.PI * 8 + this.stateTime * 3.5) * 0.16
            : Math.sin(uNorm * Math.PI * 10) * 0.09;

          const rx = this.restX[idx];
          const ry = this.railY + dropSag;

          this.pos[i3] = rx;
          this.pos[i3 + 1] = ry;
          this.pos[i3 + 2] = railZ;
          this.prevPos[i3] = rx;
          this.prevPos[i3 + 1] = ry;
          this.prevPos[i3 + 2] = railZ;
          continue;
        }

        const x = this.pos[i3];
        const y = this.pos[i3 + 1];
        const z = this.pos[i3 + 2];

        const vx = (x - this.prevPos[i3]) * damping;
        const vy = (y - this.prevPos[i3 + 1]) * damping;
        const vz = (z - this.prevPos[i3 + 2]) * damping;

        this.prevPos[i3] = x;
        this.prevPos[i3 + 1] = y;
        this.prevPos[i3 + 2] = z;

        const windX = Math.sin(this.elapsed * 1.15 + vNorm * 2.8 + uNorm * 3.5) * 0.3;
        const windZ = isDropping
          ? Math.sin(vNorm * Math.PI * 2.4 - this.stateTime * 5.2) * 3.6 +
            Math.cos(uNorm * Math.PI * 7 + this.elapsed * 2.1) * 1.1
          : Math.sin(this.elapsed * 1.45 + uNorm * 4.6 + vNorm * 2.2) * 0.62;

        const airBuoyancyY = isDropping ? Math.sin(uNorm * Math.PI * 3 + vNorm * 4) * 1.8 : 0;

        this.pos[i3] = x + vx + windX * dtSq;
        this.pos[i3 + 1] = y + vy + (gravityY + airBuoyancyY) * dtSq;
        this.pos[i3 + 2] = z + vz + windZ * dtSq;
      }
    }

    const cLen = this.constraints.length;
    for (let iter = 0; iter < this.constraintIterations; iter++) {
      for (let i = 0; i < cLen; i++) {
        const con = this.constraints[i];
        const a3 = con.a * 3;
        const b3 = con.b * 3;

        const dx = this.pos[b3] - this.pos[a3];
        const dy = this.pos[b3 + 1] - this.pos[a3 + 1];
        const dz = this.pos[b3 + 2] - this.pos[a3 + 2];

        const dist = Math.sqrt(dx * dx + dy * dy + dz * dz) || 1e-6;
        const diff = ((dist - con.rest) / dist) * con.stiffness;

        const aPin = this.topPinned[con.a] === 1;
        const bPin = this.topPinned[con.b] === 1;

        if (aPin && bPin) continue;
        if (aPin) {
          this.pos[b3] -= dx * diff;
          this.pos[b3 + 1] -= dy * diff;
          this.pos[b3 + 2] -= dz * diff;
        } else if (bPin) {
          this.pos[a3] += dx * diff;
          this.pos[a3 + 1] += dy * diff;
          this.pos[a3 + 2] += dz * diff;
        } else {
          const halfDiff = diff * 0.5;
          this.pos[a3] += dx * halfDiff;
          this.pos[a3 + 1] += dy * halfDiff;
          this.pos[a3 + 2] += dz * halfDiff;
          this.pos[b3] -= dx * halfDiff;
          this.pos[b3 + 1] -= dy * halfDiff;
          this.pos[b3 + 2] -= dz * halfDiff;
        }
      }
    }
  }

  private updateDrivers(dt: number): void {
    switch (this.currentState) {
      case 'RAISED': {
        this.railY = this.height * 0.5;
        this.railVelocityY = 0;
        break;
      }
      case 'CURTAIN_DROPPING': {
        this.railVelocityY = Math.max(-14.5, this.railVelocityY - 12.5 * dt);
        this.railY += this.railVelocityY * dt;
        break;
      }
      case 'COMPLETED': {
        break;
      }
    }
  }

  /**
   * Normalized vertical drop exit progress [0..1] based on top edge (row 0) descending
   * from +height/2 all the way below -visibleHeight/2.
   */
  getDropExitProgress(): number {
    const startY = this.height * 0.5;
    const endY = -this.visibleHeight * 0.56;
    const p = (startY - this.railY) / (startY - endY);
    return Math.min(1, Math.max(0, p));
  }

  syncToGeometry(geometry: THREE.PlaneGeometry): void {
    const attr = geometry.attributes.position as THREE.BufferAttribute;
    const arr = attr.array as Float32Array;
    arr.set(this.pos);
    attr.needsUpdate = true;
    geometry.computeVertexNormals();
  }
}
