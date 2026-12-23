/**
 * 7-Shot 3D Camera Director (`frontend/src/engine3d/CameraDirectorV7.ts`).
 *
 * Evaluates deterministic camera position, lookAt target, FOV, microDrift,
 * shock shake, and dutch roll across all 9 V7 `shotType`s!
 */

import * as THREE from 'three';
import type { BeatV7, CameraDirectiveV7, CharacterStagingV7, TopologySpecV7 } from './typesV7';

interface SpatialClampBoundsV7 {
  minX: number;
  maxX: number;
  minY: number;
  maxY: number;
  minZ: number;
  maxZ: number;
  targetMinY: number;
}

function resolveSpatialClampBounds(topology?: TopologySpecV7 | null): SpatialClampBoundsV7 {
  const dims = topology?.dimensions || [16, 8, 18];
  const W = Math.max(6, dims[0] || 16);
  const H = Math.max(4, dims[1] || 8);
  const D = Math.max(6, dims[2] || 18);
  const wallMargin = 0.55;
  const type = topology?.type;

  if (type === 'enclosed_box' || type === 'windowed_interior') {
    // `open_rafters` has no ceiling slab: rafters sit at H-0.18 and the ridge top
    // reaches ~H+0.05. A flat `H-0.5` ceiling clamp would cut off the roof top, so
    // allow high shots above the open roof while still keeping walls bounded.
    const maxY = topology?.ceilingStyle === 'open_rafters'
      ? H + 0.75
      : Math.max(1.4, H - 0.5);
    return {
      minX: -W / 2 + wallMargin,
      maxX: W / 2 - wallMargin,
      minY: 0.85,
      maxY,
      minZ: -D / 2 + wallMargin,
      maxZ: Infinity,
      targetMinY: 0.45,
    };
  }

  if (type === 'corridor_tunnel') {
    const bays = Math.max(3, topology?.bayCount ?? 6);
    const bayLen = Math.max(1.8, topology?.bayLength ?? 3.4);
    const deepestBayZ = 4.0 - (bays - 1) * bayLen;
    return {
      minX: -W / 2 + wallMargin,
      maxX: W / 2 - wallMargin,
      minY: 0.85,
      maxY: Math.max(1.4, H - 0.5),
      minZ: deepestBayZ - bayLen * 0.5 + wallMargin,
      maxZ: Infinity,
      targetMinY: 0.45,
    };
  }

  if (type === 'aerial_void') {
    // Space / underwater / sky void has no walls, floor, or ceiling: never constrain it.
    return {
      minX: -Infinity,
      maxX: Infinity,
      minY: -Infinity,
      maxY: Infinity,
      minZ: -Infinity,
      maxZ: Infinity,
      targetMinY: -Infinity,
    };
  }

  // `open_horizon` (and any unknown no-wall topology): no walls/ceiling, only keep
  // the camera above the ground plane at y=0.
  return {
    minX: -Infinity,
    maxX: Infinity,
    minY: 0.35,
    maxY: Infinity,
    minZ: -Infinity,
    maxZ: Infinity,
    targetMinY: 0.05,
  };
}

export function resolveCharacterStagingPositions(
  beat: BeatV7,
  beatNorm: number
): Array<{ st: CharacterStagingV7; pos: [number, number, number] }> {
  const result: Array<{ st: CharacterStagingV7; pos: [number, number, number] }> = [];
  const seen = new Set<string>();
  const placedX: number[] = [];
  for (const st of beat.staging || []) {
    if (seen.has(st.characterId)) continue;
    seen.add(st.characterId);
    const p0 = st.position || [0, 0, 1.5];
    const p1 = st.endPosition || p0;
    let px = p0[0] + (p1[0] - p0[0]) * beatNorm;
    const py = p0[1] + (p1[1] - p0[1]) * beatNorm;
    const pz = p0[2] + (p1[2] - p0[2]) * beatNorm;

    if (st.entryMotion === 'exit_offscreen') {
      const dir = st.entryDirection === 'left' ? -1 : 1;
      px += dir * beatNorm * beatNorm * 9.0;
    } else if (st.entryMotion === 'enter_from_side') {
      const dir = st.entryDirection === 'right' ? 1 : -1;
      px += dir * Math.pow(1 - beatNorm, 2) * 6.0;
    }

    // Keep people fully composed within the central portrait safe band.
    px = Math.max(-2.2, Math.min(2.2, px));
    for (const otherX of placedX) {
      if (Math.abs(px - otherX) < 0.58) {
        px = Math.max(-2.2, Math.min(2.2, otherX + (px >= otherX ? 0.62 : -0.62)));
      }
    }
    placedX.push(px);
    result.push({ st, pos: [px, py, pz] });
  }
  return result;
}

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
    prevBeat?: BeatV7 | null,
    topology?: TopologySpecV7 | null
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

    const stagedActors = resolveCharacterStagingPositions(beat, beatNorm);
    const stagedPositions = stagedActors.map(({ pos }) => pos);
    const actorCenterX = stagedActors.length
      ? stagedActors.reduce((sum, actor) => sum + actor.pos[0], 0) / stagedActors.length
      : 0;
    const actorCenterZ = stagedActors.length
      ? stagedActors.reduce((sum, actor) => sum + actor.pos[2], 0) / stagedActors.length
      : 0;
    const actorMaxZ = stagedPositions.length
      ? Math.max(...stagedPositions.map((p) => p[2]))
      : 0;
    const actorMinX = stagedPositions.length
      ? Math.min(...stagedPositions.map((p) => p[0]))
      : 0;
    const actorMaxX = stagedPositions.length
      ? Math.max(...stagedPositions.map((p) => p[0]))
      : 0;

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
    const drift = Math.min(0.04, Math.max(0, cam.microDrift ?? 0.01) + Math.max(0, vfx.breathing ?? 0));
    px += Math.sin(timeSec * 1.15) * drift;
    py += Math.cos(timeSec * 0.92) * drift * 0.6;

    // Deterministic impact micro-shake (smooth decay over up to `0.35s`!)
    const shakeSec = Math.min(0.35, Math.max(0, vfx.microShakeSec ?? 0));
    const shake = shakeSec > 0 ? Math.min(0.05, Math.max(0, cam.shakeIntensity ?? 0.04)) : 0;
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
    const requestedFov = (cam.fov ?? 44.0) * (1 - kenBurns * e * 0.65);
    // When people are staged, preserve a full-figure medium/wide composition. Close
    // detail shots should focus on the object instead of cropping the actor.
    const fov = stagedPositions.length ? Math.max(42, Math.min(46, requestedFov)) : requestedFov;
    if (Math.abs(camera.fov - fov) > 0.05) {
      camera.fov = fov;
      camera.updateProjectionMatrix();
    }

    camera.position.set(px, py, pz);
    camera.lookAt(tx, ty, tz);

    if (cam.dutchDeg) {
      camera.rotateZ(THREE.MathUtils.degToRad(Math.max(-3.5, Math.min(3.5, cam.dutchDeg))));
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

    if (stagedPositions.length) {
      // Keep all character centers in the vertical-video safe band. This limits
      // lateral reframing to roughly 6% of the frame and keeps full bodies visible.
      camera.position.x = actorCenterX + Math.max(-0.32, Math.min(0.32, camera.position.x - actorCenterX));
      camera.position.y = Math.max(2.55, Math.min(3.45, camera.position.y));
      const verticalFov = THREE.MathUtils.degToRad(42);
      const safeFrameWidth = 0.52 * 2 * Math.tan(verticalFov * 0.5) * camera.aspect;
      const fittedDistance = (actorMaxX - actorMinX + 1.95) / Math.max(0.01, safeFrameWidth);
      camera.position.z = actorMaxZ + Math.max(8.6, fittedDistance);
      tx = actorCenterX + Math.max(-0.26, Math.min(0.26, tx - actorCenterX));
      ty = Math.max(1.25, Math.min(1.65, ty));
      tz = actorCenterZ;
      camera.lookAt(tx, ty, tz);
    }

    // Spatial Clamping: keep the final camera (including match-cut carryover and staged fits)
    // inside interior walls/ceiling and above the floor so walls or foreground objects cannot
    // slice through the frame or block its bottom edge.
    const bounds = resolveSpatialClampBounds(topology);
    const clampedX = Math.max(bounds.minX, Math.min(bounds.maxX, camera.position.x));
    const clampedY = Math.max(bounds.minY, Math.min(bounds.maxY, camera.position.y));
    const clampedZ = Math.max(bounds.minZ, Math.min(bounds.maxZ, camera.position.z));
    const clampedTargetY = Math.max(bounds.targetMinY, ty);
    if (
      Math.abs(clampedX - camera.position.x) > 1e-4 ||
      Math.abs(clampedY - camera.position.y) > 1e-4 ||
      Math.abs(clampedZ - camera.position.z) > 1e-4 ||
      Math.abs(clampedTargetY - ty) > 1e-4
    ) {
      ty = clampedTargetY;
      camera.position.set(clampedX, clampedY, clampedZ);
      camera.lookAt(tx, ty, tz);
    }
  }
}
