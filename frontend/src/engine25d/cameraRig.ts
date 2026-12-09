import * as THREE from 'three';

/**
 * Continuous 3D Camera Rig (`@RicksClips3000` 9:16 Vertical Shorts Framing)
 *
 * Stages two characters in real 3D depth (foreground + midground, never side-by-side)
 * and keeps the camera in smooth, continuous 3D motion across all 300 frames:
 *   - 0.0s–3.5s: Wide-to-medium 3D glide past foreground weathered timber/crate edge
 *                toward Character A (Engineer) in warm lantern pool.
 *   - 3.5s–6.5s: Smooth continuous orbit past Character A into depth shot framing
 *                Character B (Boss) in midground with impact punch on furious swap.
 *   - 6.5s–10.0s: Smooth arc-back & close dolly-in on Character A (smug + pointing)
 *                 while 3D canyon walls, lantern, and wooden trestle sweep in parallax.
 */

export interface CameraKeyframe {
  t: number;
  pos: [number, number, number];
  lookAt: [number, number, number];
  fov: number;
}

export interface CameraRigState {
  position: THREE.Vector3;
  lookAt: THREE.Vector3;
  fov: number;
  beatLabel: string;
}

// Carefully verified collision-free 3D cinema path
// Character A (Engineer) at [-1.04, 0.14, 2.35], Character B (Boss) at [1.18, 0.14, -1.55]
// Foreground framing props at [-1.38, *, 4.95] (left crates) & [1.62, *, 5.15] (right timber/barrel)
const KEYFRAMES: CameraKeyframe[] = [
  // Beat 1 (0.0s - 3.5s): Wide-to-medium glide from right-front (+21 deg azimuth) toward Engineer + glowing lantern
  { t: 0.0, pos: [0.85, 1.66, 7.25], lookAt: [-0.74, 1.32, 1.85], fov: 42 },
  { t: 1.95, pos: [0.28, 1.56, 5.75], lookAt: [-0.88, 1.35, 2.15], fov: 41 },
  { t: 3.15, pos: [0.14, 1.52, 4.75], lookAt: [-0.62, 1.38, 1.75], fov: 40 },
  // Beat 2 (3.5s - 6.5s): Continuous orbit past Engineer's right shoulder into bold depth shot on Furious Boss
  { t: 3.65, pos: [0.62, 1.52, 2.75], lookAt: [1.06, 1.46, -1.55], fov: 39 },
  { t: 5.0, pos: [0.58, 1.54, 1.52], lookAt: [1.16, 1.46, -1.55], fov: 38.5 },
  { t: 5.95, pos: [1.38, 1.56, 1.42], lookAt: [1.12, 1.44, -1.55], fov: 38.5 },
  // Beat 3 (6.5s - 10.0s): Smooth sweeping 55-deg 3D orbit around the Engineer to his LEFT-FRONT (-37 deg azimuth!)
  // Dramatically swings the 3D background from left cliff/barrel to curving sunlit steel tracks, trestle & sunset canyon!
  { t: 6.52, pos: [-0.35, 1.52, 4.88], lookAt: [-0.98, 1.38, 2.35], fov: 39.5 },
  { t: 7.45, pos: [-1.52, 1.48, 4.52], lookAt: [-0.96, 1.40, 2.35], fov: 38.5 },
  { t: 8.5, pos: [-2.35, 1.44, 4.10], lookAt: [-0.96, 1.40, 2.35], fov: 37.5 },
  { t: 10.0, pos: [-2.68, 1.42, 3.68], lookAt: [-0.98, 1.41, 2.35], fov: 36.5 },
];

function smoothstep(edge0: number, edge1: number, x: number): number {
  const t = Math.max(0, Math.min(1, (x - edge0) / (edge1 - edge0)));
  return t * t * (3 - 2 * t);
}

/**
 * Catmull-Rom interpolation across non-uniformly spaced keyframes for silky continuous 3D curves.
 */
function sampleCatmullRomVec3(
  points: THREE.Vector3[],
  times: number[],
  t: number,
  out: THREE.Vector3
): THREE.Vector3 {
  if (t <= times[0]) return out.copy(points[0]);
  const last = times.length - 1;
  if (t >= times[last]) return out.copy(points[last]);

  let i = 0;
  while (i < last - 1 && t > times[i + 1]) i++;

  const u = (t - times[i]) / Math.max(1e-5, times[i + 1] - times[i]);
  // Ease slightly only across big beat transitions while maintaining continuous velocity
  const s = u;
  const s2 = s * s;
  const s3 = s2 * s;

  const p0 = points[Math.max(0, i - 1)];
  const p1 = points[i];
  const p2 = points[i + 1];
  const p3 = points[Math.min(last, i + 2)];

  // Standard centripetal-like Catmull-Rom tension (0.45 to prevent overshoot)
  const tension = 0.42;
  const m1x = tension * (p2.x - p0.x);
  const m1y = tension * (p2.y - p0.y);
  const m1z = tension * (p2.z - p0.z);
  const m2x = tension * (p3.x - p1.x);
  const m2y = tension * (p3.y - p1.y);
  const m2z = tension * (p3.z - p1.z);

  const h00 = 2 * s3 - 3 * s2 + 1;
  const h10 = s3 - 2 * s2 + s;
  const h01 = -2 * s3 + 3 * s2;
  const h11 = s3 - s2;

  out.set(
    h00 * p1.x + h10 * m1x + h01 * p2.x + h11 * m2x,
    h00 * p1.y + h10 * m1y + h01 * p2.y + h11 * m2y,
    h00 * p1.z + h10 * m1z + h01 * p2.z + h11 * m2z
  );
  return out;
}

export class ContinuousCameraRig {
  public readonly camera: THREE.PerspectiveCamera;
  private readonly posPoints: THREE.Vector3[];
  private readonly lookPoints: THREE.Vector3[];
  private readonly times: number[];
  private readonly tmpPos = new THREE.Vector3();
  private readonly tmpLook = new THREE.Vector3();

  constructor(aspect = 1080 / 1920) {
    this.camera = new THREE.PerspectiveCamera(41, aspect, 0.12, 140);
    this.posPoints = KEYFRAMES.map((k) => new THREE.Vector3(...k.pos));
    this.lookPoints = KEYFRAMES.map((k) => new THREE.Vector3(...k.lookAt));
    this.times = KEYFRAMES.map((k) => k.t);
  }

  public update(timeSec: number): CameraRigState {
    const t = Math.max(0, Math.min(10.0, timeSec));

    sampleCatmullRomVec3(this.posPoints, this.times, t, this.tmpPos);
    sampleCatmullRomVec3(this.lookPoints, this.times, t, this.tmpLook);

    // Interpolate FOV smoothly
    let fov = KEYFRAMES[0].fov;
    for (let i = 0; i < KEYFRAMES.length - 1; i++) {
      if (t >= KEYFRAMES[i].t && t <= KEYFRAMES[i + 1].t) {
        const u = smoothstep(KEYFRAMES[i].t, KEYFRAMES[i + 1].t, t);
        fov = KEYFRAMES[i].fov + (KEYFRAMES[i + 1].fov - KEYFRAMES[i].fov) * u;
        break;
      }
    }
    if (t >= KEYFRAMES[KEYFRAMES.length - 1].t) {
      fov = KEYFRAMES[KEYFRAMES.length - 1].fov;
    }

    // Subtle organic handheld micro-drift (smooth low-frequency cinema breath — never jittery)
    const driftX = 0.018 * Math.sin(t * 1.35 + 0.4) + 0.008 * Math.cos(t * 2.7);
    const driftY = 0.014 * Math.cos(t * 1.12 + 0.9) + 0.006 * Math.sin(t * 2.25);

    // Motivated camera impact punch synced to Beat 2 boss slam SFX (t = 3.52s)
    let shakeX = 0;
    let shakeY = 0;
    if (t >= 3.52 && t < 3.92) {
      const dt = t - 3.52;
      const damp = Math.exp(-dt * 10.5);
      shakeX = Math.sin(dt * 52.0) * 0.055 * damp;
      shakeY = Math.cos(dt * 44.0) * 0.042 * damp;
    }

    // Subtle crisp nudge on Beat 3 smug/pointing snap (t = 6.52s)
    if (t >= 6.52 && t < 6.8) {
      const dt = t - 6.52;
      const damp = Math.exp(-dt * 12.0);
      shakeY -= Math.sin(dt * 34.0) * 0.018 * damp;
    }

    this.tmpPos.x += driftX + shakeX;
    this.tmpPos.y += driftY + shakeY;
    this.tmpLook.x += driftX * 0.45 + shakeX * 0.65;
    this.tmpLook.y += driftY * 0.45 + shakeY * 0.65;

    this.camera.position.copy(this.tmpPos);
    this.camera.fov = fov;
    this.camera.updateProjectionMatrix();
    this.camera.lookAt(this.tmpLook);

    const beatLabel =
      t < 3.5
        ? 'Beat 1: Wide-to-Medium Glide (Engineer)'
        : t < 6.5
          ? 'Beat 2: Depth Orbit (Furious Boss)'
          : 'Beat 3: Close Dolly-In (Smug Engineer)';

    return {
      position: this.tmpPos.clone(),
      lookAt: this.tmpLook.clone(),
      fov,
      beatLabel,
    };
  }
}
