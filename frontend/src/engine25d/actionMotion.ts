import * as THREE from 'three';
import type { ActionPrefabHandle } from './actionPrefabs';
import type { ActionActorSpec, PhysicalEventType, SpeedCurveType } from './types25d';

/**
 * Deterministic Keyframe Motion & Physical Event System (`actionMotion.ts`)
 *
 * Pure functional evaluator of `(spec, normProgress, localSec, durationSec, prevState)`
 * with ZERO `Math.random()` so interactive scrubbing and WebCodecs frame-by-frame
 * rendering are 100% frame-exact.
 */

export interface ActorContinuityState {
  id: string;
  endPos: [number, number, number];
  distanceTraveled: number;
  eventProgress: number;
}

export interface CameraShakeOffset {
  x: number;
  y: number;
  roll: number;
}

export function evaluateSpeedCurve(uRaw: number, curve: SpeedCurveType = 'linear'): number {
  const u = Math.max(0, Math.min(1, uRaw));
  if (curve === 'ease_in') return u * u;
  if (curve === 'ease_out') return 1 - (1 - u) * (1 - u);
  if (curve === 'ease_in_out') {
    return u < 0.5 ? 2 * u * u : 1 - Math.pow(-2 * u + 2, 2) / 2;
  }
  return u;
}

/**
 * Evaluates a single `ActionActorSpec` at normalized scene progress `u` (0..1)
 * and updates its `ActionPrefabHandle` deterministically. Also returns the
 * camera impact shake contribution (if any) triggered at `eventAt`.
 */
export function evaluateActionActorFrame(
  spec: ActionActorSpec,
  handle: ActionPrefabHandle,
  uRaw: number,
  localSec: number,
  durationSec: number,
  prevState?: ActorContinuityState | null
): {
  shake: CameraShakeOffset;
  currentState: ActorContinuityState;
} {
  const u = Math.max(0, Math.min(1, uRaw));
  const curvedU = evaluateSpeedCurve(u, spec.speedCurve ?? 'linear');

  // Continuity chaining: if continuing from previous scene's actor state, start seamlessly there!
  const startPos: [number, number, number] = prevState
    ? prevState.endPos
    : spec.startPos ?? [0, 0, 0];
  const endPos: [number, number, number] = spec.endPos ?? startPos;
  const baseDistance = prevState ? prevState.distanceTraveled : 0;

  const dx = endPos[0] - startPos[0];
  const dy = endPos[1] - startPos[1];
  const dz = endPos[2] - startPos[2];
  const segLen = Math.hypot(dx, dy, dz);

  // If derailment hits, slow forward travel naturally along the track!
  const eventType: PhysicalEventType = spec.eventType ?? 'none';
  const eventAt = spec.eventAt ?? 0.5;
  const initP = prevState ? Math.max(prevState.eventProgress, spec.initialEventProgress ?? 0) : (spec.initialEventProgress ?? 0);

  let eventProgress = initP;
  if (eventType !== 'none') {
    if (eventType === 'float_glide') {
      eventProgress = u;
    } else if (u >= eventAt) {
      const span = Math.max(0.08, 1.0 - eventAt);
      const rawP = Math.min(1, (u - eventAt) / span);
      eventProgress = initP + (1 - initP) * rawP;
    }
  }

  let travelU = curvedU;
  if (eventType === 'derail_tilt' && u > eventAt) {
    // Decelerate along path as train derails off the rails
    const uAtEvent = evaluateSpeedCurve(eventAt, spec.speedCurve ?? 'linear');
    const postFrac = (u - eventAt) / Math.max(0.08, 1 - eventAt);
    const dampedAdvance = (1 - Math.pow(1 - Math.min(1, postFrac), 2.2)) * 0.42;
    travelU = uAtEvent + (1 - uAtEvent) * dampedAdvance;
  }

  let px = startPos[0] + dx * travelU;
  let py = startPos[1] + dy * travelU;
  let pz = startPos[2] + dz * travelU;

  // Deterministic bobbing oscillation (waves, road bumps, floating blood cells)
  const bobAmp = spec.bobAmplitude ?? 0;
  if (bobAmp !== 0) {
    py += Math.sin(localSec * 3.4 + (spec.id.length * 1.13)) * bobAmp;
  }

  // Root-level transforms for universal events (`fall_drop`, `scale_pop`, `float_glide`, `impact_jolt`)
  let extraScale = 1.0;
  let extraRotZ = 0.0;
  let extraRotX = 0.0;

  if (eventType === 'float_glide') {
    py += Math.sin(localSec * 2.5 + px * 0.7) * 0.14;
    extraRotZ = Math.sin(localSec * 1.8 + pz * 0.5) * 0.1;
  } else if (eventType === 'fall_drop' && eventProgress > 0 && handle.kind !== 'custom_svg_actor') {
    py -= eventProgress * eventProgress * 2.2;
    extraRotZ = eventProgress * 0.48;
  } else if (eventType === 'scale_pop' && eventProgress > 0 && handle.kind !== 'custom_svg_actor') {
    extraScale = 1 + Math.sin(Math.min(1, eventProgress * 2.4) * Math.PI) * 0.28;
  } else if (eventType === 'impact_jolt' && eventProgress > 0 && handle.kind !== 'steam_train') {
    const damp = Math.exp(-eventProgress * 5.0);
    extraRotX = Math.sin(eventProgress * 28) * 0.14 * damp;
    extraRotZ = Math.cos(eventProgress * 24) * 0.14 * damp;
  }

  const baseScale = spec.scale ?? 1.0;
  handle.group.position.set(px, py, pz);
  handle.group.scale.setScalar(baseScale * extraScale);

  // Align rotationY automatically along travel vector when not explicitly specified
  let rotY = spec.rotationY;
  if (rotY == null) {
    if (segLen > 0.05 && !handle.isBillboardCutout) {
      rotY = Math.atan2(dx, dz);
    } else {
      rotY = 0;
    }
  }
  handle.group.rotation.set(extraRotX, rotY, extraRotZ);

  // Roll wheels / rotating sub-parts deterministically from traveled distance
  const totalDist = baseDistance + segLen * travelU;
  handle.setWheelRoll(totalDist);
  handle.setEventProgress(eventType, eventProgress, localSec);

  // Compute synchronized deterministic camera impact shake triggered at `eventAt`!
  const shake: CameraShakeOffset = { x: 0, y: 0, roll: 0 };
  const intensity = spec.shakeIntensity ?? 0;
  if (intensity > 0 && u >= eventAt) {
    const dtSec = Math.max(0, (u - eventAt) * Math.max(0.5, durationSec));
    const decay = spec.shakeDecay ?? 4.8;
    const amp = intensity * Math.exp(-dtSec * decay);
    if (amp > 0.0008) {
      // Multi-harmonic deterministic camera impact rumble (ZERO Math.random!)
      shake.x = (Math.sin(dtSec * 52.0) * 0.65 + Math.cos(dtSec * 83.0) * 0.35) * amp;
      shake.y = (Math.cos(dtSec * 46.0) * 0.65 + Math.sin(dtSec * 74.0) * 0.35) * amp * 0.85;
      shake.roll = Math.sin(dtSec * 38.0) * amp * 0.22;
    }
  }

  return {
    shake,
    currentState: {
      id: spec.id,
      endPos: [px, py, pz],
      distanceTraveled: totalDist,
      eventProgress,
    },
  };
}

/**
 * Predicts the final `ActorContinuityState` at `u = 1.0` for a scene's actors
 * so `continue_from_prev` works identically even when scrubbing directly to Scene N+1
 * without having played Scene N sequentially!
 */
export function computeDeterministicEndState(
  spec: ActionActorSpec,
  prevState?: ActorContinuityState | null
): ActorContinuityState {
  const startPos: [number, number, number] = prevState
    ? prevState.endPos
    : spec.startPos ?? [0, 0, 0];
  const endPos: [number, number, number] = spec.endPos ?? startPos;
  const segLen = Math.hypot(
    endPos[0] - startPos[0],
    endPos[1] - startPos[1],
    endPos[2] - startPos[2]
  );
  const eventType = spec.eventType ?? 'none';
  const initP = prevState ? Math.max(prevState.eventProgress, spec.initialEventProgress ?? 0) : (spec.initialEventProgress ?? 0);
  const finalP = eventType === 'none' ? initP : 1.0;

  let travelU = 1.0;
  if (eventType === 'derail_tilt') {
    const eventAt = spec.eventAt ?? 0.5;
    const uAtEvent = evaluateSpeedCurve(eventAt, spec.speedCurve ?? 'linear');
    travelU = uAtEvent + (1 - uAtEvent) * 0.42;
  }

  return {
    id: spec.id,
    endPos: [
      startPos[0] + (endPos[0] - startPos[0]) * travelU,
      startPos[1] + (endPos[1] - startPos[1]) * travelU,
      startPos[2] + (endPos[2] - startPos[2]) * travelU,
    ],
    distanceTraveled: (prevState?.distanceTraveled ?? 0) + segLen * travelU,
    eventProgress: finalP,
  };
}

export function orientBillboardActor(handle: ActionPrefabHandle, cameraPos: THREE.Vector3): void {
  if (!handle.isBillboardCutout) return;
  const dx = cameraPos.x - handle.group.position.x;
  const dz = cameraPos.z - handle.group.position.z;
  handle.group.rotation.y = Math.atan2(dx, dz);
}
