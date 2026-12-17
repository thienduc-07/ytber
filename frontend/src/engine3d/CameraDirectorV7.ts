/**
 * 7-Shot 3D Camera Director (`frontend/src/engine3d/CameraDirectorV7.ts`).
 *
 * Evaluates deterministic camera position, lookAt target, FOV, microDrift,
 * shock shake, and dutch roll across all 9 V7 `shotType`s!
 */

import * as THREE from 'three';
import type { BeatV7, CameraDirectiveV7 } from './typesV7';

function applyEase(t: number, ease: CameraDirectiveV7['ease'] = 'cubic'): number {
  const x = Math.max(0, Math.min(1, t));
  if (ease === 'linear') return x;
  if (ease === 'quartic') return 1 - Math.pow(1 - x, 4);
  if (ease === 'back') {
    const c1 = 1.4;
    const c3 = c1 + 1;
    return 1 + c3 * Math.pow(x - 1, 3) + c1 * Math.pow(x - 1, 2);
  }
  // Smooth cubic ease-in-out
  return x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2;
}

export class CameraDirectorV7 {
  applyToCamera(
    camera: THREE.PerspectiveCamera,
    beat: BeatV7,
    beatNorm: number,
    timeSec: number,
    splitSide?: 'left' | 'right',
    prevBeat?: BeatV7 | null
  ): void {
    const cam = beat.camera || ({ shotType: 'crane_wide_3d' } as CameraDirectiveV7);
    const vfx = beat.vfx || {};
    const beatDur = Math.max(0.2, (beat.endSec ?? beat.durationSec) - (beat.startSec ?? 0));
    const beatLocalSec = beatNorm * beatDur;

    // `twist_freeze`: cleanly freeze camera progress for `freezeSec` right after beat midpoint!
    const freezeSec = Math.min(0.6, Math.max(0, vfx.freezeSec ?? 0));
    const effectiveNorm =
      freezeSec > 0.05 && beatLocalSec > beatDur * 0.35 && beatLocalSec < beatDur * 0.35 + freezeSec
        ? 0.35
        : beatNorm;
    const e = applyEase(effectiveNorm, cam.ease || 'cubic');

    const fp = cam.fromPos || [0, 3.8, 9.6];
    const tp = cam.toPos || [0, 3.4, 8.2];
    const ft = cam.fromTarget || [0, 1.8, 0];
    const tt = cam.toTarget || [0, 1.8, 0];

    let px = fp[0] + (tp[0] - fp[0]) * e;
    let py = fp[1] + (tp[1] - fp[1]) * e;
    let pz = fp[2] + (tp[2] - fp[2]) * e;

    let tx = ft[0] + (tt[0] - ft[0]) * e;
    let ty = ft[1] + (tt[1] - ft[1]) * e;
    let tz = ft[2] + (tt[2] - ft[2]) * e;

    // Distinct camera perspectives for `split_screen_vs` left vs right panel!
    if (splitSide === 'left') {
      px -= 2.4;
      tx -= 1.2;
    } else if (splitSide === 'right') {
      px += 2.4;
      tx += 1.2;
      py += 0.4;
    }

    // Subtle organic handheld breathing drift (deterministic trig, ZERO Math.random!)
    const drift = (cam.microDrift ?? 0.03) + (vfx.breathing ?? 0);
    px += Math.sin(timeSec * 1.15) * drift;
    py += Math.cos(timeSec * 0.92) * drift * 0.6;

    // Deterministic impact micro-shake (smooth decay over up to `0.35s`!)
    const shakeSec = Math.min(0.35, Math.max(0, vfx.microShakeSec ?? 0));
    const shake = cam.shakeIntensity ?? (shakeSec > 0 ? 0.095 : 0);
    if (shake > 0.001) {
      const decay =
        shakeSec > 0
          ? beatLocalSec <= shakeSec
            ? Math.max(0, 1 - beatLocalSec / shakeSec)
            : 0
          : Math.max(0, 1 - beatNorm * 0.65);
      px += Math.sin(timeSec * 48.0) * shake * decay;
      py += Math.cos(timeSec * 57.0) * shake * decay;
    }

    // Gentle Ken Burns FOV push
    const kenBurns = Math.max(0, Math.min(0.08, vfx.kenBurns ?? 0));
    const fov = (cam.fov ?? 44.0) * (1 - kenBurns * e * 0.65);
    if (Math.abs(camera.fov - fov) > 0.05) {
      camera.fov = fov;
      camera.updateProjectionMatrix();
    }

    camera.position.set(px, py, pz);
    camera.lookAt(tx, ty, tz);

    if (cam.dutchDeg) {
      camera.rotateZ(THREE.MathUtils.degToRad(cam.dutchDeg));
    }

    // V6 match-cut carryover: bridge camera pose from the prior beat before settling on
    // this beat's subject, preserving visual direction across a zone or subject change.
    const transition = String(beat.entryTransition || '').toLowerCase().replaceAll('-', '_');
    if (prevBeat && transition === 'match_cut' && beatLocalSec < 0.24) {
      const prevCam = prevBeat.camera;
      const fromPos = prevCam?.toPos || prevCam?.fromPos || [px, py, pz];
      const fromTarget = prevCam?.toTarget || prevCam?.fromTarget || [tx, ty, tz];
      const t = 1 - Math.pow(1 - Math.max(0, Math.min(1, beatLocalSec / 0.24)), 3);
      px = fromPos[0] + (px - fromPos[0]) * t;
      py = fromPos[1] + (py - fromPos[1]) * t;
      pz = fromPos[2] + (pz - fromPos[2]) * t;
      tx = fromTarget[0] + (tx - fromTarget[0]) * t;
      ty = fromTarget[1] + (ty - fromTarget[1]) * t;
      tz = fromTarget[2] + (tz - fromTarget[2]) * t;
      camera.position.set(px, py, pz);
      camera.lookAt(tx, ty, tz);
    }
  }
}
