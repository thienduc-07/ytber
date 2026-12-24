/**
 * Phase 4A Mood-Pose Guard (`frontend/src/engine3d/moodPoseGuardV7.ts`).
 *
 * General, character-agnostic acting safety layer shared by `CharacterRigV7`:
 *   - Classifies arbitrary `bgmMood` / `moodPreset` strings into five broad tones:
 *     `tense`, `sad`, `angry`, `happy`, `neutral`.
 *   - Maps/holds tone-appropriate pose + expression defaults and blocks smiling /
 *     celebratory arm gestures during `tense` / `fear` / `horror`, `sad` / `regret`
 *     and `angry` / `confront` beats.
 *   - Falls back to a controlled neutral acting state for unknown mood tokens instead
 *     of throwing or leaking an upbeat performance.
 */

import type { ExpressionV7, TwoHandActionKindV7 } from './typesV7';

export type MoodToneV7 = 'tense' | 'sad' | 'angry' | 'happy' | 'neutral';

export interface MoodResolutionV7 {
  tone: MoodToneV7;
  recognized: boolean;
  fallbackNeutral: boolean;
  fearful: boolean;
  raw: string;
}

const VALID_EXPRESSIONS: ReadonlySet<string> = new Set<ExpressionV7>([
  'calm_smile',
  'smug_half_lid',
  'wide_shock',
  'nervous_wavy',
  'angry_brow',
  'happy_arc',
  'open_gasp',
  'speaking',
  'smug',
  'serious',
  'shocked',
  'pain',
  'panic',
  'relieved',
]);

/** Expressions that read as smiling / pleased and must never leak into negative moods. */
const HAPPY_FAMILY: ReadonlySet<ExpressionV7> = new Set<ExpressionV7>([
  'calm_smile',
  'happy_arc',
  'relieved',
  'smug',
  'smug_half_lid',
  'speaking',
]);

/** Upbeat body-language poses that must never leak into tense / sad / angry beats. */
export const CHEERFUL_POSES: ReadonlySet<string> = new Set([
  'deep_breath',
  'idle_confident',
]);

/** Playful two-hand actions blocked during negative beats. */
const CHEERFUL_TWO_HAND_ACTIONS: ReadonlySet<string> = new Set([
  'twirl_prop',
  'count_fingers',
]);

const NEUTRAL_SAFE_EXPRESSIONS: ReadonlySet<ExpressionV7> = new Set<ExpressionV7>([
  'calm_smile',
  'serious',
  'speaking',
  'nervous_wavy',
]);

/** Exported default acting register per mood (used when staging omits expression/pose). */
export const MOOD_ACTING_DEFAULTS_V7 = {
  tense: { expression: 'nervous_wavy', fearfulExpression: 'wide_shock', pose: 'tense_guard', fearfulPose: 'fear_crouch' },
  sad: { expression: 'serious', pose: 'sad_slump' },
  angry: { expression: 'angry_brow', pose: 'angry_clench' },
  neutral: { expression: 'calm_smile', pose: 'explain_gesture' },
  happy: { expression: 'calm_smile', pose: 'neutral' },
} as const;

export function resolveMoodToneV7(
  bgmMood?: string | null,
  moodPreset?: string | null,
  _energy?: string | null
): MoodResolutionV7 {
  const raw = `${bgmMood || ''} ${moodPreset || ''}`.trim().toLowerCase();
  if (!raw) {
    return {
      tone: 'neutral',
      recognized: true,
      fallbackNeutral: false,
      fearful: false,
      raw,
    };
  }

  const angryRe = /(angry|anger|rage|furious|fury|wrath|confront|hostile|aggressive|fight|giận|tức|phẫn nộ)/;
  const sadRe = /(sad|sorrow|regret|grief|melancholy|depress|tragic|heartbreak|weep|cry|tearful|buồn|hối hận|đau lòng)/;
  const tenseRe = /(tense|tension|fear|scared|horror|dread|terror|panic|suspense|mystery|mysterious|danger|thriller|creep|sinister|noir|dark|drama_tension|twist_freeze|high_impact|căng thẳng|sợ|kinh dị|rùng mình)/;
  const neutralRe = /(neutral|explain|explainer|science|calm|balanced|normal|diagram|inform|documentary|educational|awe|wonder|curious|reflective|piano|general|slice_of_life)/;
  const happyRe = /(happy|joy|excited|excitement|smug|triumph|celebrat|comedy|comedic|playful|bright|cheer|fun|warm|wholesome|delight|vui|hạnh phúc)/;

  // Safety order: negative / high-stakes moods always win over upbeat words.
  if (angryRe.test(raw)) {
    return { tone: 'angry', recognized: true, fallbackNeutral: false, fearful: false, raw };
  }
  if (sadRe.test(raw)) {
    return { tone: 'sad', recognized: true, fallbackNeutral: false, fearful: false, raw };
  }
  if (tenseRe.test(raw)) {
    const fearful = /(fear|scared|horror|dread|terror|panic|thriller|creep|sinister|sợ|kinh dị)/.test(raw);
    return { tone: 'tense', recognized: true, fallbackNeutral: false, fearful, raw };
  }
  if (neutralRe.test(raw)) {
    return { tone: 'neutral', recognized: true, fallbackNeutral: false, fearful: false, raw };
  }
  if (happyRe.test(raw)) {
    return { tone: 'happy', recognized: true, fallbackNeutral: false, fearful: false, raw };
  }

  return {
    tone: 'neutral',
    recognized: false,
    fallbackNeutral: true,
    fearful: false,
    raw,
  };
}

export interface MoodGuardInputV7 {
  expression?: ExpressionV7 | string | null;
  pose?: string | null;
  action?: string | null;
  twoHandActionKind?: TwoHandActionKindV7 | string | null;
  tone?: MoodToneV7;
  fallbackNeutral?: boolean;
  fearful?: boolean;
  /** True when the staging did not explicitly author an expression. */
  expressionWasDefaulted?: boolean;
  /** True when the staging did not explicitly author a pose/action. */
  poseWasDefaulted?: boolean;
  /** Raw mood token string, used to avoid over-acting legacy blank-mood storyboards. */
  rawMood?: string;
}

export interface MoodGuardResultV7 {
  tone: MoodToneV7;
  expression: ExpressionV7;
  pose: string;
  guardApplied: boolean;
  fallbackNeutral: boolean;
  blockedExpression: ExpressionV7 | null;
  blockedPose: string | null;
  allowTwoHandAction: boolean;
  fearful: boolean;
}

function normalizeExpression(raw?: ExpressionV7 | string | null): ExpressionV7 {
  const s = String(raw || '').trim().toLowerCase();
  if (VALID_EXPRESSIONS.has(s)) return s as ExpressionV7;
  return 'calm_smile';
}

export function resolveMoodPoseGuardV7(input: MoodGuardInputV7): MoodGuardResultV7 {
  const tone: MoodToneV7 = input.tone || 'neutral';
  const fallbackNeutral = Boolean(input.fallbackNeutral);
  const fearful = Boolean(input.fearful);
  const defaults = MOOD_ACTING_DEFAULTS_V7[tone];

  let expression = normalizeExpression(input.expression);
  let pose = String(input.pose || 'neutral').trim() || 'neutral';
  let guardApplied = false;
  let blockedExpression: ExpressionV7 | null = null;
  let blockedPose: string | null = null;
  let allowTwoHandAction = true;

  const blockExpression = (next: ExpressionV7) => {
    if (next === expression) return;
    blockedExpression = expression;
    expression = next;
    guardApplied = true;
  };

  const blockPose = (next: string) => {
    if (next === pose) return;
    blockedPose = pose;
    pose = next;
    guardApplied = true;
  };

  const actionKind = String(input.twoHandActionKind || '');

  if (tone === 'tense') {
    const safeExpr: ExpressionV7 = fearful ? 'wide_shock' : 'nervous_wavy';
    const safePose = fearful ? 'fear_crouch' : 'tense_guard';
    if (input.expressionWasDefaulted && expression !== safeExpr) {
      blockExpression(safeExpr);
    } else if (HAPPY_FAMILY.has(expression)) {
      blockExpression(safeExpr);
    }
    if (pose === 'neutral' || pose === 'idle' || pose === 'relaxed') {
      blockPose(safePose);
    }
    if (CHEERFUL_POSES.has(pose)) {
      blockPose(safePose);
    } else if (pose === 'point_up' && fearful) {
      blockPose(safePose);
    }
    if (CHEERFUL_TWO_HAND_ACTIONS.has(actionKind)) {
      allowTwoHandAction = false;
      guardApplied = true;
    }
  } else if (tone === 'sad') {
    const safeExpr: ExpressionV7 = 'serious';
    if (input.expressionWasDefaulted) {
      if (expression !== safeExpr) blockExpression(safeExpr);
    } else if (HAPPY_FAMILY.has(expression)) {
      blockExpression(safeExpr);
    }
    if (pose === 'neutral' || pose === 'idle' || pose === 'relaxed') {
      blockPose(defaults.pose);
    } else if (CHEERFUL_POSES.has(pose)) {
      blockPose(defaults.pose);
    }
    if (CHEERFUL_TWO_HAND_ACTIONS.has(actionKind)) {
      allowTwoHandAction = false;
      guardApplied = true;
    }
  } else if (tone === 'angry') {
    const safeExpr: ExpressionV7 = 'angry_brow';
    if (input.expressionWasDefaulted) {
      if (expression !== safeExpr) blockExpression(safeExpr);
    } else if (HAPPY_FAMILY.has(expression)) {
      blockExpression(safeExpr);
    }
    if (pose === 'neutral' || pose === 'idle' || pose === 'relaxed') {
      blockPose(defaults.pose);
    } else if (CHEERFUL_POSES.has(pose)) {
      blockPose(defaults.pose);
    }
    if (CHEERFUL_TWO_HAND_ACTIONS.has(actionKind)) {
      allowTwoHandAction = false;
      guardApplied = true;
    }
  } else if (tone === 'neutral') {
    if (fallbackNeutral) {
      // Unknown mood token: controlled neutral fallback (never crash, never over-act).
      if (!NEUTRAL_SAFE_EXPRESSIONS.has(expression)) {
        blockExpression('calm_smile');
      }
      if (pose === 'idle' || pose === 'relaxed') blockPose('neutral');
      if (CHEERFUL_POSES.has(pose)) {
        blockPose('neutral');
      }
    } else {
      // Recognised explainer / neutral beats keep a composed presenter register.
      if (expression === 'happy_arc' || expression === 'relieved' || expression === 'smug' || expression === 'smug_half_lid') {
        blockExpression('calm_smile');
      }
      if (pose === 'deep_breath') {
        blockPose('neutral');
      } else if (
        pose === 'neutral' &&
        (input.poseWasDefaulted || input.expressionWasDefaulted) &&
        Boolean(input.rawMood)
      ) {
        // Default neutral beats present with a calm explaining hand instead of dead arms.
        blockPose(defaults.pose);
      }
    }
  }
  // `happy` keeps authored expression / pose / prop actions intact.

  return {
    tone,
    expression,
    pose,
    guardApplied,
    fallbackNeutral,
    blockedExpression,
    blockedPose,
    allowTwoHandAction,
    fearful,
  };
}
