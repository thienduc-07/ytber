/**
 * Phase 4A Rig Performance Helpers (`frontend/src/engine3d/characterRigPerformanceV7.ts`).
 *
 * Pure deterministic helpers for `CharacterRigV7`: canonical pose resolution, mood-guard
 * application, asymmetric seeded blinking, breathing / center-of-gravity bob, speech-rhythm
 * head nod/tilt, and smooth speaking-window lip-sync shapes (`closed | small | open | wide | o`).
 * ZERO `Math.random()` — every motion is derived from `timeSec`, character seed and energy.
 */

import type { CharacterStagingV7, ExpressionV7, TwoHandActionKindV7 } from './typesV7';
import {
  resolveMoodPoseGuardV7,
  resolveMoodToneV7,
  type MoodGuardResultV7,
  type MoodResolutionV7,
} from './moodPoseGuardV7';

/** Unified Phase 3A world/rig ink (`backend/style_bibles/ricks_clips.json -> world3D.inkOutlineHex`). */
export const RIG_INK_HEX = '#141418';

export type MouthShapeV7 = 'closed' | 'small' | 'open' | 'wide' | 'o';

export interface SpeakingWindowV7 {
  startSec: number;
  endSec: number;
}

export interface MouthStateV7 {
  shape: MouthShapeV7;
  active: boolean;
  energy: number;
  rounded: boolean;
  windowActive: boolean;
}

export function hashSeedV7(value: string): number {
  let h = 2166136261;
  for (let i = 0; i < value.length; i++) {
    h ^= value.charCodeAt(i);
    h = Math.imul(h, 16777619);
  }
  return (h >>> 0) / 4294967295;
}

function clamp01(value: number): number {
  if (!Number.isFinite(value)) return 0;
  return Math.max(0, Math.min(1, value));
}

function smoothstep01(t: number): number {
  const x = clamp01(t);
  return x * x * (3 - 2 * x);
}

/**
 * Asymmetric seeded blink: fast close (`~70ms`), slower eased open (`~185ms`), deterministic
 * per-character phase and occasional double-blink. Returns `0..1` closure (0 = open).
 */
export function resolveBlinkAmountV7(timeSec: number, seed: number, suppress = false): number {
  if (suppress) return 0;
  const cycleLen = 3.65 + seed * 2.35;
  const offset = seed * 17.31;
  const absolute = Math.max(0, timeSec + offset);
  const cycleIndex = Math.floor(absolute / cycleLen);
  const local = absolute - cycleIndex * cycleLen;

  const envelope = (start: number): number => {
    const closeDur = 0.07;
    const openDur = 0.185;
    if (local < start || local > start + closeDur + openDur) return 0;
    if (local < start + closeDur) {
      return smoothstep01((local - start) / closeDur);
    }
    const openT = (local - start - closeDur) / openDur;
    // Asymmetric reopen: quick initial release then gentle settle.
    return 1 - Math.pow(openT, 0.72);
  };

  let amount = envelope(0);
  // Deterministic light double-blink every few cycles for natural acting cadence.
  if ((cycleIndex + Math.floor(seed * 9)) % 5 === 0) {
    amount = Math.max(amount, envelope(0.34) * 0.85);
  }
  return clamp01(amount);
}

/**
 * Smooth deterministic speaking-window mouth state. Strict gate: mouth stays cleanly
 * `closed` when `isSpeaking` is false, outside the speaking window, or at silent RMS.
 */
export function resolveMouthStateV7(options: {
  isSpeaking: boolean;
  timeSec: number;
  rmsAmplitude: number;
  speakingWindow?: SpeakingWindowV7 | null;
  speechText?: string | null;
  seed?: number;
}): MouthStateV7 {
  const { isSpeaking, timeSec, rmsAmplitude, speakingWindow, speechText } = options;
  const window = speakingWindow;
  const windowActive =
    !window ||
    (Number.isFinite(window.startSec) &&
      Number.isFinite(window.endSec) &&
      timeSec >= window.startSec - 0.001 &&
      timeSec <= window.endSec + 0.001);
  const amp = clamp01(rmsAmplitude);
  const active = Boolean(isSpeaking && windowActive && amp > 0.025);
  if (!active) {
    return { shape: 'closed', active: false, energy: 0, rounded: false, windowActive };
  }

  const text = String(speechText || '').trim();
  const textSeed = hashSeedV7(text || `rig_seed_${options.seed ?? 0}`);
  // Smooth syllable-shaped envelope (two low-frequency oscillators scaled by RMS).
  const syllable = 0.5 + 0.5 * Math.sin(timeSec * 2 * Math.PI * 4.2 + textSeed * 2 * Math.PI);
  const cadence = 0.5 + 0.5 * Math.sin(timeSec * 2 * Math.PI * 1.55 + textSeed * 5.7);
  const energy = clamp01(amp * (0.62 + 0.28 * syllable + 0.10 * cadence));

  // Pick a deterministic vowel cursor from the speech text for rounded (`o`) shapes.
  let rounded = false;
  if (text.length > 0) {
    const compact = text.replace(/\s+/g, ' ');
    const cursor = Math.floor(
      (Math.abs(timeSec) * 6.2 + textSeed * 11 + (options.seed ?? 0) * 3) % compact.length
    );
    rounded = /[oOôÔơƠưƯuU]/.test(compact[cursor] || '');
  } else {
    rounded = syllable > 0.58;
  }

  let shape: MouthShapeV7;
  if (energy < 0.30) shape = 'small';
  else if (energy < 0.58) shape = 'open';
  else shape = rounded ? 'o' : 'wide';

  return { shape, active: true, energy, rounded, windowActive };
}

/** Subtle idle breathing + center-of-gravity bob (deterministic, never jittery). */
export function resolveIdleMotionV7(timeSec: number, seed: number): {
  bobY: number;
  breathLift: number;
  swayX: number;
  headSettleY: number;
} {
  const breath = Math.sin(timeSec * 1.42 + seed * Math.PI * 2);
  const lower = Math.sin(timeSec * 0.83 + seed * Math.PI * 3.1);
  return {
    bobY: breath * 1.5 + lower * 1.35,
    breathLift: breath * 2.6,
    swayX: Math.sin(timeSec * 0.56 + seed * Math.PI * 4.3) * 1.8,
    headSettleY: -breath * 0.9,
  };
}

/** Smooth low-frequency speech-rhythm head nod/tilt (ZERO high-frequency jitter). */
export function resolveSpeechHeadMotionV7(
  timeSec: number,
  isSpeaking: boolean,
  energy: number,
  seed: number
): { nodY: number; tiltRad: number } {
  const gate = isSpeaking ? clamp01(0.35 + energy) : 0;
  if (gate <= 0) return { nodY: 0, tiltRad: 0 };
  const phase = timeSec * 2 * Math.PI * 1.42 + seed * Math.PI * 2;
  const nodY = Math.sin(phase) * (1.8 + energy * 3.4) * gate;
  const tiltRad =
    (Math.sin(phase * 0.5 + 0.85) * 0.022 + Math.sin(phase * 0.25 + 1.7) * 0.008) * gate;
  return { nodY, tiltRad };
}

export interface CanonicalActingV7 {
  expression: ExpressionV7;
  pose: string;
  mood: MoodResolutionV7;
  guard: MoodGuardResultV7;
  authoredExpression: ExpressionV7 | null;
  rawPose: string;
  rawAction: string;
}

/**
 * Backward-compatible canonical pose resolver + Phase 4A mood-pose guard.
 * Accepts all existing English/Vietnamese pose/action synonyms and never lets `neutral`
 * mask an authored `action`.
 */
export function resolveCanonicalActingV7(options: {
  staging: CharacterStagingV7;
  bgmMood?: string | null;
  moodPreset?: string | null;
  energy?: string | null;
  twoHandActionKind?: TwoHandActionKindV7 | string | null;
}): CanonicalActingV7 {
  const { staging, bgmMood, moodPreset, energy, twoHandActionKind } = options;
  const rawPose = String(staging.pose || '').toLowerCase().trim();
  const rawAct = String(staging.action || '').toLowerCase().trim();
  const combinedPose = `${rawPose !== 'neutral' && rawPose !== 'idle' ? rawPose : ''} ${
    rawAct !== 'neutral' && rawAct !== 'idle' ? rawAct : ''
  }`.trim();
  const authoredExpression = staging.expression ? (String(staging.expression) as ExpressionV7) : null;
  const baseExpr: ExpressionV7 = authoredExpression || 'calm_smile';

  let pose = 'neutral';
  if (/(cover_ear|covering_ear|hands_on_ear|hold_ear|ear|ôm tai|bịt tai)/.test(combinedPose)) {
    pose = 'cover_ears';
  } else if (/(shield_head|shielding|protect_head|hands_on_head|cover_head|duck|cower|che đầu)/.test(combinedPose)) {
    pose = 'shield_head';
  } else if (/(panic_fall|falling|free_fall|fall|flail|arms_up|rơi|ngã)/.test(combinedPose)) {
    pose = 'panic_fall';
  } else if (/(point_up|pointing_up|point_sky|pointing|point|look_up|chỉ lên|chỉ tay)/.test(combinedPose)) {
    pose = 'point_up';
  } else if (/(hold_tablet|holding_tablet|tablet|clipboard|hold_prop|present|máy tính bảng)/.test(combinedPose)) {
    pose = 'hold_tablet';
  } else if (/(hold_flashlight|flashlight|đèn pin)/.test(combinedPose)) {
    pose = 'hold_flashlight';
  } else if (/(hold_doll|ôm búp bê|búp bê|cradle_doll)/.test(combinedPose)) {
    pose = 'hold_doll';
  } else if (/(run_crouch|running|chạy|quay đầu chạy)/.test(combinedPose)) {
    pose = 'run_crouch';
  } else if (/(fear_crouch|khụy gối|khuỵu gối|co rúm)/.test(combinedPose)) {
    pose = 'fear_crouch';
  } else if (/(deep_breath|breathing|inhale|relieved|relief|celebrat|arms_wide|thở phào|hít sâu)/.test(combinedPose)) {
    pose = 'deep_breath';
  } else if (/(idle_confident|confident|hands_on_hips|akimbo|tự tin|chống nạnh)/.test(combinedPose)) {
    pose = 'idle_confident';
  } else if (/(explain_gesture|explain|explaining|presenting_hand|giải thích)/.test(combinedPose)) {
    pose = 'explain_gesture';
  } else if (/(tense_guard|guarded|tense|lo lắng|đề phòng)/.test(combinedPose)) {
    pose = 'tense_guard';
  } else if (/(sad_slump|sad|slump|buồn|ủ rũ)/.test(combinedPose)) {
    pose = 'sad_slump';
  } else if (/(angry_clench|angry|clench|giận|nắm tay)/.test(combinedPose)) {
    pose = 'angry_clench';
  } else if (baseExpr === 'pain') {
    pose = 'cover_ears';
  } else if (baseExpr === 'panic') {
    pose = 'panic_fall';
  } else if (baseExpr === 'relieved' || baseExpr === 'happy_arc') {
    pose = 'deep_breath';
  } else if (baseExpr === 'smug' || baseExpr === 'smug_half_lid') {
    pose = 'idle_confident';
  }

  const mood = resolveMoodToneV7(bgmMood, moodPreset, energy);
  const guard = resolveMoodPoseGuardV7({
    expression: baseExpr,
    pose,
    action: rawAct,
    twoHandActionKind,
    tone: mood.tone,
    fallbackNeutral: mood.fallbackNeutral,
    fearful: mood.fearful,
    expressionWasDefaulted: !authoredExpression,
    poseWasDefaulted: !combinedPose,
    rawMood: mood.raw,
  });

  return {
    expression: guard.expression,
    pose: guard.pose,
    mood,
    guard,
    authoredExpression,
    rawPose,
    rawAction: rawAct,
  };
}
