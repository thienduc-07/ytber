/**
 * 7-Shot 3D Camera Director (`frontend/src/engine3d/CameraDirectorV7.ts`).
 *
 * Evaluates deterministic camera position, lookAt target, FOV, microDrift,
 * shock shake, and dutch roll across all 9 V7 `shotType`s!
 *
 * Phase 4A Auto-Director:
 *   - Respects explicit authored camera coordinates when supplied.
 *   - When camera directives are generic/defaults, deterministically selects varied
 *     safe shot presets (establishing wide, medium two-shot, speaking close-up,
 *     subtle push-in / pull-back, light pan/whip transition, tense handheld drift)
 *     from beat mood, speaker and staging structure.
 *   - Keeps heads uncropped in 9:16, hero action above the bottom subtitle band,
 *     preserves Phase 2A spatial clamping and Phase 3A floor/apron safety, and
 *     smoothly carries camera pose across beats for calm bg_plate parallax.
 */

import * as THREE from 'three';
import type { BeatV7, CameraDirectiveV7, CharacterStagingV7, TopologySpecV7 } from './typesV7';
import { hashSeedV7 } from './characterRigPerformanceV7';
import { resolveMoodToneV7, type MoodToneV7 } from './moodPoseGuardV7';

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

function clamp01(v: number): number {
  if (!Number.isFinite(v)) return 0;
  return Math.max(0, Math.min(1, v));
}

function smooth01(v: number): number {
  const x = clamp01(v);
  return x * x * (3 - 2 * x);
}

function vec3Eq(a: number[] | undefined | null, b: number[], eps = 0.02): boolean {
  if (!a || !Array.isArray(a) || a.length < 3) return false;
  return (
    Math.abs(Number(a[0]) - b[0]) <= eps &&
    Math.abs(Number(a[1]) - b[1]) <= eps &&
    Math.abs(Number(a[2]) - b[2]) <= eps
  );
}

/**
 * Distinguishes authored camera moves from generic/default directives. Validator
 * coercion stamps `[0,4.2,10.5] / [0,1.8,0]` when a beat only declares a shot type,
 * and newer storyboards may omit coordinates entirely.
 */
function hasExplicitCameraDirective(cam: CameraDirectiveV7, beat: BeatV7): boolean {
  if (cam.shotType === 'split_screen_vs' || beat.camera?.shotType === 'split_screen_vs') return true;
  const hasAnyCoord =
    Array.isArray(cam.fromPos) ||
    Array.isArray(cam.toPos) ||
    Array.isArray(cam.fromTarget) ||
    Array.isArray(cam.toTarget);
  if (!hasAnyCoord) return false;

  const legacyPos = [0, 4.2, 10.5];
  const legacyTarget = [0, 1.8, 0];
  const fromPosLegacy = !cam.fromPos || vec3Eq(cam.fromPos, legacyPos);
  const toPosLegacy = !cam.toPos || vec3Eq(cam.toPos, legacyPos);
  const fromTgtLegacy = !cam.fromTarget || vec3Eq(cam.fromTarget, legacyTarget);
  const toTgtLegacy = !cam.toTarget || vec3Eq(cam.toTarget, legacyTarget);
  if (fromPosLegacy && toPosLegacy && fromTgtLegacy && toTgtLegacy) return false;

  // Engine fallback pose when fields are partially missing.
  const fallbackPos = [0, 3.8, 9.6];
  const fallbackTarget = [0, 1.8, 0];
  const fromPosFallback = !cam.fromPos || vec3Eq(cam.fromPos, fallbackPos);
  const toPosFallback = !cam.toPos || vec3Eq(cam.toPos, fallbackPos) || vec3Eq(cam.toPos, [0, 3.4, 8.2]);
  const fromTgtFallback = !cam.fromTarget || vec3Eq(cam.fromTarget, fallbackTarget);
  const toTgtFallback = !cam.toTarget || vec3Eq(cam.toTarget, fallbackTarget);
  if (fromPosFallback && toPosFallback && fromTgtFallback && toTgtFallback) return false;

  return true;
}

type AutoShotKindV7 =
  | 'establishing_wide'
  | 'medium_two_shot'
  | 'medium_single'
  | 'speaking_close'
  | 'push_in'
  | 'pull_back'
  | 'tense_handheld'
  | 'scene_establishing'
  | 'scene_push'
  | 'scene_pull_back'
  | 'scene_tense';

interface AutoShotPoseV7 {
  px: number;
  py: number;
  pz: number;
  tx: number;
  ty: number;
  tz: number;
  fov: number;
  dutchRad: number;
  kind: AutoShotKindV7;
}

interface StagedActorPosV7 {
  st: CharacterStagingV7;
  x: number;
  y: number;
  z: number;
}

function beatOrdinal(beat: BeatV7): number {
  if (Number.isFinite(beat.beatIndex)) return Math.max(0, Math.trunc(Number(beat.beatIndex)));
  return Math.floor(hashSeedV7(String(beat.beatId || 'beat')) * 7);
}

function resolveSpeakerActor(
  beat: BeatV7,
  stagedActors: StagedActorPosV7[]
): StagedActorPosV7 | null {
  if (beat.speech?.mode !== 'dialogue') return null;
  const wanted = beat.speech?.lipSyncTargetId || beat.speech?.speakerId || null;
  if (wanted) {
    const found = stagedActors.find((a) => a.st.characterId === wanted);
    if (found) return found;
  }
  if (stagedActors.length === 1) return stagedActors[0];
  return null;
}

function selectAutoShotKind(
  beat: BeatV7,
  cam: CameraDirectiveV7,
  stagedActors: StagedActorPosV7[],
  tone: MoodToneV7
): AutoShotKindV7 {
  const idx = beatOrdinal(beat);
  const n = stagedActors.length;
  const speakerActor = resolveSpeakerActor(beat, stagedActors);
  const isDialogue = beat.speech?.mode === 'dialogue';
  const hasPropAction = stagedActors.some(
    (a) => Boolean(a.st.twoHandAction && a.st.twoHandAction.kind && a.st.twoHandAction.kind !== 'none')
  );

  if (n === 0) {
    if (cam.shotType === 'macro_detail_3d' || cam.shotType === 'diegetic_screen_push') {
      return idx % 2 === 0 ? 'scene_push' : 'scene_tense';
    }
    if (tone === 'tense') return idx % 2 === 0 ? 'scene_tense' : 'scene_push';
    if (tone === 'sad') return idx % 2 === 0 ? 'scene_establishing' : 'scene_pull_back';
    if (tone === 'angry' || tone === 'happy') return idx % 2 === 0 ? 'scene_push' : 'scene_establishing';
    return idx % 2 === 0 ? 'scene_establishing' : 'scene_pull_back';
  }

  if (n >= 2) {
    if (tone === 'tense' && idx % 2 === 0) return 'tense_handheld';
    if (isDialogue && speakerActor && idx % 2 === 1) return 'speaking_close';
    if (tone === 'sad' && idx % 2 === 1) return 'pull_back';
    if (tone === 'angry' && idx % 2 === 1) return 'push_in';
    if (tone === 'happy' && idx % 2 === 1 && !hasPropAction) return 'push_in';
    return 'medium_two_shot';
  }

  // Single staged actor
  if (hasPropAction || cam.shotType === 'character_two_hand_demo') return 'medium_single';
  if (isDialogue) return 'speaking_close';
  if (cam.shotType === 'character_reaction') return 'speaking_close';
  if (idx === 0) return 'establishing_wide';

  switch (tone) {
    case 'tense':
      return idx % 2 === 1 ? 'tense_handheld' : 'establishing_wide';
    case 'sad':
      return idx % 2 === 1 ? 'pull_back' : 'medium_single';
    case 'angry':
      return idx % 2 === 1 ? 'push_in' : 'medium_single';
    case 'happy':
      return idx % 2 === 1 ? 'push_in' : 'establishing_wide';
    default:
      return idx % 2 === 1 ? 'medium_single' : 'push_in';
  }
}

/**
 * Deterministic auto-director pose builder for generic/default camera directives.
 * All vertical framing uses portrait-safe bands:
 *   - full figure: top ~8-15% .. feet ~62-65% (above 66% caption safe band)
 *   - close-up: head top ~7-12% .. chin ~40-48% (face inside hero band 25-62%)
 */
function resolveAutoShotPose(
  beat: BeatV7,
  beatNorm: number,
  timeSec: number,
  aspect: number,
  cam: CameraDirectiveV7,
  stagedActorsInput: StagedActorPosV7[],
  topology?: TopologySpecV7 | null
): AutoShotPoseV7 {
  const toneInfo = resolveMoodToneV7(beat.bgmMood, beat.moodPreset, beat.energy);
  const tone = toneInfo.tone;
  const idx = beatOrdinal(beat);
  const kind = selectAutoShotKind(beat, cam, stagedActorsInput, tone);
  const aspectSafe = Math.max(0.3, Number.isFinite(aspect) && aspect > 0 ? aspect : 9 / 16);
  const eased = smooth01(beatNorm);
  const side = hashSeedV7(`${beat.zoneId || 'zone'}|camera-side`) < 0.5 ? -1 : 1;
  const seed = hashSeedV7(`${beat.beatId || beat.zoneId || 'beat'}|${kind}`);

  if (stagedActorsInput.length === 0) {
    return buildSceneAutoPose(kind, beatNorm, timeSec, aspectSafe, cam, topology, side, seed, idx);
  }

  const actors = stagedActorsInput;
  const speaker = resolveSpeakerActor(beat, actors);

  if (kind === 'speaking_close') {
    const focus = speaker || actors[0];
    const other = actors.find((a) => a !== focus) || null;
    const seated = focus.st.attachSlot === 'seated';
    const fov = 40;
    const halfFovTan = Math.tan(THREE.MathUtils.degToRad(fov * 0.5));
    const anchorHeadY = seated ? 2.08 : 2.26;
    const anchorTopPct = 0.06;
    // Gentle push-in over the beat while keeping head anchor fixed.
    const zoom = 1.045 - 0.095 * eased;
    let visH = 2.34 * zoom;
    const padX = 0.1;
    const requiredWidth = (2 * 0.5) / (aspectSafe * (1 - 2 * padX));
    visH = Math.max(visH, requiredWidth);
    const targetY = anchorHeadY - (0.5 - anchorTopPct) * visH;
    const leadX = other
      ? Math.max(-0.06, Math.min(0.06, (other.x - focus.x) * 0.08))
      : 0;
    const targetX = focus.x + leadX;
    const targetZ = focus.z;
    const dist = visH / (2 * halfFovTan);
    const breathing = Math.sin(timeSec * 0.75 + seed * Math.PI * 2) * 0.025;
    return {
      px: targetX + side * 0.07 + breathing * 0.4,
      py: Math.max(0.95, targetY + 0.1) + breathing * 0.25,
      pz: targetZ + dist - eased * 0.18,
      tx: targetX + breathing * 0.18,
      ty: targetY,
      tz: targetZ,
      fov,
      dutchRad: side * 0.004 + Math.sin(timeSec * 0.6 + seed * 4.1) * 0.003,
      kind,
    };
  }

  // Full-figure / medium / two-shot framing presets.
  let bodyFrac = 0.535;
  let midPct = 0.372;
  let padX = 0.09;
  let halfW = 0.68;
  let zoomStart = 0.98;
  let zoomEnd = 1.015;
  let fov = 42;
  let camOffsetX = side * 0.18;
  let driftX = 0;
  let driftY = 0;
  let dutchRad = 0;
  let includeAll = true;
  let focusActor: StagedActorPosV7 | null = null;

  switch (kind) {
    case 'establishing_wide':
      bodyFrac = 0.5;
      midPct = 0.375;
      padX = 0.1;
      halfW = 0.68;
      zoomStart = 0.955;
      zoomEnd = 1.015;
      camOffsetX = side * 0.22;
      break;
    case 'medium_two_shot':
      bodyFrac = 0.53;
      midPct = 0.37;
      padX = 0.075;
      halfW = 0.62;
      zoomStart = 0.98;
      zoomEnd = 1.012;
      camOffsetX = side * 0.18;
      break;
    case 'medium_single':
      bodyFrac = 0.545;
      midPct = 0.372;
      padX = 0.09;
      halfW = 0.66;
      zoomStart = 0.975;
      zoomEnd = 1.02;
      camOffsetX = side * 0.16;
      includeAll = actors.length === 1;
      focusActor = actors[0];
      break;
    case 'push_in':
      bodyFrac = 0.528;
      midPct = 0.37;
      padX = 0.09;
      halfW = 0.66;
      zoomStart = 0.965;
      zoomEnd = 1.04;
      fov = 41;
      camOffsetX = side * 0.15;
      break;
    case 'pull_back':
      bodyFrac = 0.537;
      midPct = 0.372;
      padX = 0.09;
      halfW = 0.66;
      zoomStart = 1.035;
      zoomEnd = 0.965;
      camOffsetX = side * 0.2;
      break;
    case 'tense_handheld':
      bodyFrac = 0.53;
      midPct = 0.372;
      padX = 0.09;
      halfW = 0.68;
      zoomStart = 0.99;
      zoomEnd = 1.025;
      fov = 41;
      camOffsetX = side * 0.12;
      break;
    default:
      break;
  }

  if (kind === 'tense_handheld') {
    const phase = seed * Math.PI * 2;
    driftX =
      Math.sin(timeSec * 1.12 + phase) * 0.05 + Math.sin(timeSec * 0.53 + phase * 1.7) * 0.028;
    driftY =
      Math.cos(timeSec * 0.9 + phase * 0.8) * 0.026 + Math.sin(timeSec * 1.7 + phase) * 0.011;
    dutchRad = Math.sin(timeSec * 0.72 + phase * 1.3) * 0.011 + Math.cos(timeSec * 1.3 + phase) * 0.004;
  }

  const focusList = includeAll || !focusActor ? actors : [focusActor];
  const minAx = Math.min(...focusList.map((a) => a.x));
  const maxAx = Math.max(...focusList.map((a) => a.x));
  const topY = Math.max(...focusList.map((a) => (a.st.attachSlot === 'seated' ? 2.14 : 2.3)));
  const bottomY = 0.0;
  const yMid = (topY + bottomY) / 2;
  const zoom = zoomStart + (zoomEnd - zoomStart) * eased;
  const effectiveFrac = bodyFrac * zoom;
  const halfFovTan = Math.tan(THREE.MathUtils.degToRad(fov * 0.5));
  const visHv = (topY - bottomY) / Math.max(0.2, effectiveFrac);
  const spanX = maxAx - minAx + 2 * halfW;
  const visWh = spanX / Math.max(0.05, aspectSafe * (1 - 2 * padX));
  const visH = Math.max(visHv, visWh);
  const targetY = yMid + (midPct - 0.5) * visH;
  const targetX = (minAx + maxAx) / 2;
  const targetZ =
    focusList.reduce((sum, a) => sum + a.z, 0) / Math.max(1, focusList.length);
  const maxZ = Math.max(...actors.map((a) => a.z));
  const dist = visH / (2 * halfFovTan);

  return {
    px: targetX + camOffsetX + driftX,
    py: Math.max(0.95, targetY + 0.07) + driftY,
    pz: maxZ + dist,
    tx: targetX + driftX * 0.42,
    ty: targetY + driftY * 0.35,
    tz: targetZ,
    fov,
    dutchRad,
    kind,
  };
}

function buildSceneAutoPose(
  kind: AutoShotKindV7,
  beatNorm: number,
  timeSec: number,
  aspectSafe: number,
  cam: CameraDirectiveV7,
  topology: TopologySpecV7 | null | undefined,
  side: number,
  seed: number,
  idx: number
): AutoShotPoseV7 {
  const dims = topology?.dimensions || [16, 8, 18];
  const H = Math.max(4, Number(dims[1]) || 8);
  const D = Math.max(6, Number(dims[2]) || 18);
  const eased = smooth01(beatNorm);
  const baseD = Math.min(Math.max(D * 0.42, 5.8), 9.6);
  const isMacro = cam.shotType === 'macro_detail_3d';
  let fov = isMacro ? 38 : 44;
  let px = side * 1.1;
  let py = Math.min(H - 0.6, 3.35);
  let pz = baseD;
  let tx = side * 0.18;
  let ty = 1.72;
  let tz = 0;
  let dutchRad = 0;

  if (kind === 'scene_push') {
    const d0 = baseD * (isMacro ? 0.64 : 1.04);
    const d1 = baseD * (isMacro ? 0.54 : 0.9);
    pz = d0 + (d1 - d0) * eased;
    py = Math.min(H - 0.6, isMacro ? 2.45 : 3.1);
    ty = isMacro ? 1.3 : 1.55 + 0.14 * eased;
    px = side * (isMacro ? 0.65 : 1.0);
    tx = side * 0.16;
  } else if (kind === 'scene_pull_back') {
    const d0 = baseD * 0.88;
    const d1 = baseD * 1.04;
    pz = d0 + (d1 - d0) * eased;
    py = Math.min(H - 0.6, 3.25);
    ty = 1.68;
    px = side * 1.15;
    tx = side * 0.2;
  } else if (kind === 'scene_tense') {
    const phase = seed * Math.PI * 2;
    const hx =
      Math.sin(timeSec * 1.1 + phase) * 0.06 + Math.sin(timeSec * 0.51 + phase * 1.6) * 0.032;
    const hy = Math.cos(timeSec * 0.88 + phase * 0.7) * 0.03;
    px = side * 0.95 + hx;
    py = Math.min(H - 0.6, 3.02) + hy;
    pz = baseD * 0.93;
    tx = side * 0.14 + hx * 0.35;
    ty = 1.58 + hy * 0.3;
    dutchRad = Math.sin(timeSec * 0.7 + phase) * 0.012;
  } else {
    // scene_establishing
    pz = baseD * (1.05 - 0.055 * eased);
    py = Math.min(H - 0.55, 3.4);
    ty = 1.72;
    px = side * 1.25;
    tx = side * 0.22;
  }

  // Portrait-safe sanity: ensure reasonable distance and camera above floor (clamped later too).
  if (aspectSafe > 1.2) pz *= 0.94;
  pz += ((idx % 3) - 1) * 0.14;
  return { px, py, pz, tx, ty, tz, fov, dutchRad, kind };
}

/**
 * Computes the deterministic end pose of the previous beat so the auto-director can
 * carry the camera continuously across a shot change (calm bg_plate parallax).
 */
function resolvePrevBeatEndPose(
  prevBeat: BeatV7,
  aspect: number,
  topology: TopologySpecV7 | null | undefined
): AutoShotPoseV7 | null {
  const prevCam = prevBeat.camera || ({ shotType: 'crane_wide_3d' } as CameraDirectiveV7);
  const prevDur = Math.max(0.2, (prevBeat.endSec ?? prevBeat.durationSec ?? 2) - (prevBeat.startSec ?? 0));
  const prevEndTime = (prevBeat.startSec ?? 0) + prevDur;
  if (!hasExplicitCameraDirective(prevCam, prevBeat)) {
    const prevStagedRaw = resolveCharacterStagingPositions(prevBeat, 1.0);
    const prevActors: StagedActorPosV7[] = prevStagedRaw.map(({ st, pos }) => ({
      st,
      x: pos[0],
      y: pos[1],
      z: pos[2],
    }));
    return resolveAutoShotPose(prevBeat, 1.0, prevEndTime, aspect, prevCam, prevActors, topology);
  }
  const fp = prevCam.fromPos || [0, 3.8, 9.6];
  const tp = prevCam.toPos || fp;
  const ft = prevCam.fromTarget || [0, 1.8, 0];
  const tt = prevCam.toTarget || ft;
  return {
    px: tp[0],
    py: tp[1],
    pz: tp[2],
    tx: tt[0],
    ty: tt[1],
    tz: tt[2],
    fov: prevCam.fov ?? 44,
    dutchRad: 0,
    kind: 'scene_establishing',
  };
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

    // -----------------------------------------------------------------------
    // PHASE 4A AUTO-DIRECTOR: generic/default camera directives get varied,
    // portrait-safe cinematic presets driven by mood, speaker & beat structure.
    // Explicit authored coordinates keep the legacy pipeline below untouched.
    // -----------------------------------------------------------------------
    if (!splitSide && !hasExplicitCameraDirective(cam, beat) && cam.shotType !== 'split_screen_vs') {
      const beatDur = Math.max(0.2, (beat.endSec ?? beat.durationSec ?? 2) - (beat.startSec ?? 0));
      const beatLocalSec = Math.max(0, beatNorm * beatDur);
      const stagedRaw = resolveCharacterStagingPositions(beat, beatNorm);
      const stagedActors: StagedActorPosV7[] = stagedRaw.map(({ st, pos }) => ({
        st,
        x: pos[0],
        y: pos[1],
        z: pos[2],
      }));
      const aspect = camera.aspect || 9 / 16;
      const pose = resolveAutoShotPose(beat, beatNorm, timeSec, aspect, cam, stagedActors, topology);
      let px = pose.px;
      let py = pose.py;
      let pz = pose.pz;
      let tx = pose.tx;
      let ty = pose.ty;
      let tz = pose.tz;
      let fov = pose.fov;
      let shotRollRad = 0;
      const shotType = String(cam.shotType || '');
      const viewDx = px - tx;
      const viewDz = pz - tz;
      const viewDistance = Math.max(0.1, Math.hypot(viewDx, viewDz));
      if (shotType === 'macro_closeup' || shotType === 'macro_detail_3d' || shotType === 'diegetic_screen_push') {
        px = tx + viewDx * 0.76;
        pz = tz + viewDz * 0.76;
        fov = Math.min(fov, 37);
      } else if (shotType === 'dutch_tilt_detail') {
        px = tx + viewDx * 0.82 + 0.18;
        pz = tz + viewDz * 0.82;
        fov = Math.min(fov, 39);
        shotRollRad = THREE.MathUtils.degToRad(4.5);
      } else if (shotType === 'top_down') {
        px = tx + 0.25;
        py = Math.max(py, ty + viewDistance * 0.7);
        pz = tz + viewDistance * 0.18;
        ty = Math.max(0.25, ty - 0.4);
        fov = 48;
      } else if (shotType === 'orbit_medium') {
        const angle = 0.38 + Math.sin(timeSec * 0.28) * 0.035;
        px = tx + Math.sin(angle) * viewDistance;
        pz = tz + Math.cos(angle) * viewDistance;
        fov = 42;
      } else if (shotType === 'tracking_side') {
        px += 1.35 + Math.sin(timeSec * 0.32) * 0.12;
        tx += 1.0;
        fov = 43;
      } else if (shotType === 'crane_wide_3d') {
        py += 0.65;
        pz += 2.2;
        ty -= 0.18;
        fov = 49;
      }

      const transition = String(beat.entryTransition || '').toLowerCase().replaceAll('-', '_');
      if (prevBeat && prevBeat.zoneId === beat.zoneId) {
        const blendDur = transition === 'whip_pan' ? 0.45 : 0.42;
        if (beatLocalSec < blendDur) {
          const prevPose = resolvePrevBeatEndPose(prevBeat, aspect, topology);
          if (prevPose) {
            const t = clamp01(beatLocalSec / blendDur);
            const k = t * t * (3 - 2 * t);
            px = prevPose.px + (px - prevPose.px) * k;
            py = prevPose.py + (py - prevPose.py) * k;
            pz = prevPose.pz + (pz - prevPose.pz) * k;
            tx = prevPose.tx + (tx - prevPose.tx) * k;
            ty = prevPose.ty + (ty - prevPose.ty) * k;
            tz = prevPose.tz + (tz - prevPose.tz) * k;
            fov = prevPose.fov + (fov - prevPose.fov) * k;
          }
        }
      }

      const ambientDrift = timeSec * 1.1 + hashSeedV7(`${beat.beatId}|continuous-camera`) * Math.PI * 2;
      px += Math.sin(ambientDrift) * 0.20;
      py += Math.cos(ambientDrift * 0.73) * 0.11;

      if (Math.abs(camera.fov - fov) > 0.05) {
        camera.fov = fov;
        camera.updateProjectionMatrix();
      }
      camera.position.set(px, py, pz);
      camera.lookAt(tx, ty, tz);

      // Phase 2A spatial clamp (walls / ceiling / floor) + Phase 3A floor/apron safety.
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
      const dutchDeg = cam.dutchDeg
        ? Math.max(-3.5, Math.min(3.5, cam.dutchDeg))
        : 0;
      const totalRoll = THREE.MathUtils.degToRad(dutchDeg) + pose.dutchRad + shotRollRad;
      if (Math.abs(totalRoll) > 0.0002) camera.rotateZ(totalRoll);
      return;
    }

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

    // Shot-type framing remains distinct after the portrait-safe character fit.
    const shotType = String(cam.shotType || '');
    const dx = camera.position.x - tx;
    const dz = camera.position.z - tz;
    const distance = Math.max(0.1, Math.hypot(dx, dz));
    let shotRollRad = 0;
    if (shotType === 'macro_closeup' || shotType === 'macro_detail_3d' || shotType === 'diegetic_screen_push') {
      camera.position.x = tx + dx * 0.76;
      camera.position.z = tz + dz * 0.76;
      camera.fov = Math.min(camera.fov, 35);
    } else if (shotType === 'dutch_tilt_detail') {
      camera.position.x = tx + dx * 0.82 + 0.18;
      camera.position.z = tz + dz * 0.82;
      camera.fov = Math.min(camera.fov, 38);
      shotRollRad = THREE.MathUtils.degToRad(5);
    } else if (shotType === 'top_down') {
      camera.position.set(tx + 0.2, ty + distance * 0.72, tz + distance * 0.18);
      ty = Math.max(0.2, ty - 0.35);
      camera.fov = 48;
    } else if (shotType === 'orbit_medium') {
      const angle = 0.38 + Math.sin(timeSec * 0.28) * 0.035;
      camera.position.x = tx + Math.sin(angle) * distance;
      camera.position.z = tz + Math.cos(angle) * distance;
      camera.fov = 42;
    } else if (shotType === 'tracking_side') {
      camera.position.x += 1.35 + Math.sin(timeSec * 0.32) * 0.12;
      tx += 1.0;
      camera.fov = 43;
    } else if (shotType === 'crane_wide_3d') {
      camera.position.y += 0.65;
      camera.position.z += 2.2;
      ty -= 0.18;
      camera.fov = 49;
    }

    // Blend all same-zone shot changes over 0.42s, including authored hard cuts.
    if (prevBeat && prevBeat.zoneId === beat.zoneId && beatLocalSec < 0.42) {
      const prevPose = resolvePrevBeatEndPose(prevBeat, camera.aspect, topology);
      if (prevPose) {
        const t = clamp01(beatLocalSec / 0.42);
        const k = t * t * (3 - 2 * t);
        camera.position.set(
          prevPose.px + (camera.position.x - prevPose.px) * k,
          prevPose.py + (camera.position.y - prevPose.py) * k,
          prevPose.pz + (camera.position.z - prevPose.pz) * k,
        );
        tx = prevPose.tx + (tx - prevPose.tx) * k;
        ty = prevPose.ty + (ty - prevPose.ty) * k;
        tz = prevPose.tz + (tz - prevPose.tz) * k;
      }
    }
    const ambientDrift = timeSec * 1.1 + hashSeedV7(`${beat.beatId}|continuous-camera`) * Math.PI * 2;
    camera.position.x += Math.sin(ambientDrift) * 0.20;
    camera.position.y += Math.cos(ambientDrift * 0.73) * 0.11;
    camera.lookAt(tx, ty, tz);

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
    camera.updateProjectionMatrix();
    const authoredRoll = THREE.MathUtils.degToRad(Math.max(-3.5, Math.min(3.5, cam.dutchDeg || 0)));
    if (Math.abs(authoredRoll + shotRollRad) > 0.0002) camera.rotateZ(authoredRoll + shotRollRad);
  }
}
