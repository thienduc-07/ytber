import * as THREE from 'three';
import type {
  CharacterDNASpec,
  CharacterPose,
  GazeTarget,
  HeldPropType,
  VisemeCode,
} from './types25d';

export type { CharacterDNASpec, CharacterPose, GazeTarget, VisemeCode } from './types25d';
export type CharacterId = 'engineer' | 'boss';

/**
 * Parametric 2D Cutout Character DNA System (`@RicksClips3000` Look — Phase B)
 *
 * Dynamically composes crisp high-resolution (`512x1024`) flat 2D `#1A1614` ink-outlined
 * cartoon characters from any `CharacterDNASpec` JSON:
 * - bodyBuild: slim | average | stocky | tall
 * - hairStyle: short | long | bun | bald | messy | braid
 * - facialHair: none | mustache | beard | stubble
 * - headgear: none | pith_helmet | bowler_hat | crown_turban | astronaut_visor | hood | cap | glasses
 * - outfitStyle: modern_suit | historical_tunic | lab_coat | casual_street | armor_uniform | worker_vest
 * - heldProp: none | scroll | blueprint | tablet | lantern | sword_hilt | newspaper | flask | briefcase | bolt
 * - 9 snappy expression/pose states (zero sinusoidal idle wobble, zero white alpha seams,
 *   organic sloped shoulders, curved radial form shading, warm/scene rim-light edge integration).
 */

const INK = '#1A1614';
const TEX_W = 512;
const TEX_H = 1024;
/** 1.5x supersampled texture (`768×1536`) so `medium_chest`, `closeup_face`, and `extreme_eyes` stay razor-sharp! */
const TEX_SCALE = 1.5;

// Built-in Phase A presets so `/preview-25d` continues working seamlessly
export const LEGACY_PHASE_A_DNA: Record<CharacterId, CharacterDNASpec> = {
  engineer: {
    id: 'engineer',
    name: 'Kỹ sư trẻ',
    role: 'protagonist',
    bodyBuild: 'average',
    skinTone: '#F8C69B',
    hairStyle: 'short',
    hairColor: '#3B2823',
    facialHair: 'none',
    headgear: 'pith_helmet',
    outfitStyle: 'worker_vest',
    primaryColor: '#4B3A38',
    secondaryColor: '#F6EAD5',
    accentColor: '#CC5839',
    heldProp: 'blueprint',
    rimLightColor: '#FFD08A',
  },
  boss: {
    id: 'boss',
    name: 'Gã quản đốc',
    role: 'antagonist',
    bodyBuild: 'stocky',
    skinTone: '#EAB088',
    hairStyle: 'short',
    hairColor: '#2B2024',
    facialHair: 'mustache',
    headgear: 'bowler_hat',
    outfitStyle: 'modern_suit',
    primaryColor: '#562F3E',
    secondaryColor: '#F7EFE2',
    accentColor: '#C83232',
    heldProp: 'none',
    rimLightColor: '#FFD08A',
  },
};

function clamp(v: number, lo: number, hi: number): number {
  return Math.max(lo, Math.min(hi, v));
}

function hexToRgb(hex: string): [number, number, number] {
  const raw = (hex || '#665566').trim();
  const rgbMatch = raw.match(/^rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)/i);
  if (rgbMatch) {
    return [
      clamp(parseInt(rgbMatch[1], 10), 0, 255),
      clamp(parseInt(rgbMatch[2], 10), 0, 255),
      clamp(parseInt(rgbMatch[3], 10), 0, 255),
    ];
  }
  const clean = raw.replace('#', '');
  const full =
    clean.length === 3
      ? clean
          .split('')
          .map((c) => c + c)
          .join('')
      : clean.padEnd(6, '0').slice(0, 6);
  const n = parseInt(full, 16);
  if (Number.isNaN(n)) return [100, 90, 110];
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

function shadeHex(hex: string, factor: number, violetBias = 0): string {
  const [r, g, b] = hexToRgb(hex);
  const nr = clamp(Math.round(r * factor + violetBias * 6), 18, 255);
  const ng = clamp(Math.round(g * factor), 16, 255);
  const nb = clamp(Math.round(b * factor + violetBias * 18), 24, 255);
  return `rgb(${nr}, ${ng}, ${nb})`;
}

function hexToRgba(hex: string, alpha: number): string {
  const [r, g, b] = hexToRgb(hex);
  return `rgba(${r}, ${g}, ${b}, ${alpha})`;
}

function drawRoundedRect(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  w: number,
  h: number,
  r: number
): void {
  const rr = Math.min(r, w * 0.5, h * 0.5);
  ctx.beginPath();
  ctx.moveTo(x + rr, y);
  ctx.lineTo(x + w - rr, y);
  ctx.quadraticCurveTo(x + w, y, x + w, y + rr);
  ctx.lineTo(x + w, y + h - rr);
  ctx.quadraticCurveTo(x + w, y + h, x + w - rr, y + h);
  ctx.lineTo(x + rr, y + h);
  ctx.quadraticCurveTo(x, y + h, x, y + h - rr);
  ctx.lineTo(x, y + rr);
  ctx.quadraticCurveTo(x, y, x + rr, y);
  ctx.closePath();
}

function drawInkHatch(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  w: number,
  h: number,
  spacing = 14,
  alpha = 0.18
): void {
  ctx.save();
  ctx.strokeStyle = `rgba(26, 22, 20, ${alpha})`;
  ctx.lineWidth = 2.2;
  ctx.beginPath();
  for (let d = -h; d < w + h; d += spacing) {
    ctx.moveTo(x + d, y);
    ctx.lineTo(x + d - h * 0.5, y + h);
  }
  ctx.stroke();
  ctx.restore();
}

export type ActingToneMode = 'normal' | 'horror' | 'noir';

export interface CharacterActingOptions {
  toneMode?: ActingToneMode;
  /** HARD LIP-SYNC GATE: false during narrator VO or silent listening -> mouth stays 100% CLOSED! */
  isSpeakingDialogue?: boolean;
  /** Directional eye-gaze target for living silent acting. */
  gazeTarget?: GazeTarget;
  /** Deterministic periodic eye-blink closed state (4-frame blink every ~3.8s). */
  blinkClosed?: boolean;
  /** Distance-aware ink weight factor (`0.84` on extreme close-ups, `1.0` default). */
  inkScale?: number;
}

function drawCartoonMouth(
  ctx: CanvasRenderingContext2D,
  cx: number,
  cy: number,
  viseme: VisemeCode,
  pose: CharacterPose,
  scale = 1.0,
  toneMode: ActingToneMode = 'normal',
  isSpeakingDialogue = false
): void {
  const isSeriousTone = toneMode === 'horror' || toneMode === 'noir';
  ctx.save();
  ctx.translate(cx, cy);
  ctx.scale(scale, scale);
  ctx.strokeStyle = INK;
  ctx.lineWidth = 5.4;
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';

  // --- HARD LIP-SYNC GATE ---
  // During third-person narrator voice-over or silent listening (`isSpeakingDialogue === false`),
  // characters ALWAYS keep their mouths strictly CLOSED with expressive silent lip shapes!
  if (!isSpeakingDialogue || viseme === 'rest') {
    ctx.beginPath();
    if (pose === 'terrified_pale') {
      // Taut trembling closed dread mouth (zero open cavity while narrator speaks!)
      ctx.moveTo(-21, 9);
      ctx.quadraticCurveTo(-10, 1, 0, 6);
      ctx.quadraticCurveTo(10, 1, 21, 9);
      ctx.stroke();
      // Subtle tense chin crease below tightly shut mouth
      ctx.lineWidth = 3.0;
      ctx.beginPath();
      ctx.moveTo(-9, 17);
      ctx.quadraticCurveTo(0, 14, 9, 17);
      ctx.stroke();
    } else if (pose === 'shocked_sweat') {
      // Tight pursed shocked closed mouth
      ctx.moveTo(-16, 7);
      ctx.quadraticCurveTo(0, 1, 16, 7);
      ctx.stroke();
    } else if (pose === 'furious_purple_steam') {
      // Hard clenched scowl line (angry closed jaw)
      ctx.lineWidth = 6.2;
      ctx.moveTo(-26, 9);
      ctx.quadraticCurveTo(0, -3, 26, 9);
      ctx.stroke();
    } else if (pose === 'worried') {
      ctx.moveTo(-20, 9);
      ctx.quadraticCurveTo(-8, 1, 0, 5);
      ctx.quadraticCurveTo(10, 9, 20, 3);
      ctx.stroke();
    } else if (pose === 'thinking') {
      ctx.moveTo(-15, 5);
      ctx.quadraticCurveTo(2, 1, 18, 6);
      ctx.stroke();
    } else if (isSeriousTone) {
      // Horror / Noir tone lock: NEVER cheerful smiles — taut solemn closed mouth!
      ctx.moveTo(-19, 7);
      ctx.quadraticCurveTo(0, 2, 19, 7);
      ctx.stroke();
    } else if (pose === 'smug' || pose === 'pointing' || pose === 'celebrating') {
      ctx.moveTo(-23, 5);
      ctx.quadraticCurveTo(4, 14, 27, -6);
      ctx.stroke();
    } else if (pose === 'explaining') {
      ctx.moveTo(-21, 1);
      ctx.quadraticCurveTo(0, 10, 21, 0);
      ctx.stroke();
    } else {
      ctx.moveTo(-19, 3);
      ctx.quadraticCurveTo(0, 8, 20, 2);
      ctx.stroke();
    }
    ctx.restore();
    return;
  }

  // --- ACTIVE DIALOGUE LIP-SYNC: 5-SHAPE SNAPPY CARTOON VISEMES ---
  // 1) `tense_m` (M): pressed bilabial consonant mouth
  if (viseme === 'M') {
    ctx.lineWidth = 6.4;
    ctx.beginPath();
    ctx.moveTo(-22, 4);
    ctx.quadraticCurveTo(0, isSeriousTone ? 1 : 6, 22, 4);
    ctx.stroke();
    ctx.lineWidth = 3.2;
    ctx.beginPath();
    ctx.moveTo(-25, 0);
    ctx.lineTo(-22, 8);
    ctx.moveTo(25, 0);
    ctx.lineTo(22, 8);
    ctx.stroke();
    ctx.restore();
    return;
  }

  // 2) `small_o` (O / U): crisp rounded O/U mouth
  if (viseme === 'O' || viseme === 'U') {
    const rx = viseme === 'O' ? 16 : 12;
    const ry = viseme === 'O' ? 20 : 14;
    ctx.fillStyle = isSeriousTone ? '#2C1426' : '#521B28';
    ctx.beginPath();
    ctx.ellipse(0, 6, rx, ry, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = '#B8485A';
    ctx.beginPath();
    ctx.ellipse(0, 6 + ry * 0.48, rx * 0.56, ry * 0.28, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.beginPath();
    ctx.ellipse(0, 6, rx, ry, 0, 0, Math.PI * 2);
    ctx.stroke();
    ctx.restore();
    return;
  }

  // 3) `teeth_e` (E / I / F / L): wide crisp teeth-showing E mouth
  if (viseme === 'E' || viseme === 'I' || viseme === 'F' || viseme === 'L') {
    const w = viseme === 'F' ? 21 : 28;
    const h = viseme === 'F' ? 12 : 16;
    ctx.fillStyle = isSeriousTone ? '#331526' : '#5A1B2A';
    ctx.beginPath();
    if (isSeriousTone) {
      ctx.moveTo(-w, 5);
      ctx.quadraticCurveTo(0, -3, w, 5);
      ctx.quadraticCurveTo(w * 0.82, h + 4, 0, h + 2);
      ctx.quadraticCurveTo(-w * 0.82, h + 4, -w, 5);
    } else {
      ctx.moveTo(-w, 1);
      ctx.quadraticCurveTo(0, -4, w, 1);
      ctx.quadraticCurveTo(w * 0.86, h + 3, 0, h + 3);
      ctx.quadraticCurveTo(-w * 0.86, h + 3, -w, 1);
    }
    ctx.closePath();
    ctx.fill();
    ctx.fillStyle = '#FFF9EE';
    ctx.fillRect(-w + 5, 1, (w - 5) * 2, 7.5);
    ctx.stroke();
    ctx.restore();
    return;
  }

  // 4) `wide_a` (A): expressive wide open speaking mouth with upper teeth & tongue
  const w = pose === 'furious_purple_steam' ? 32 : 25;
  const h = pose === 'furious_purple_steam' ? 32 : 25;
  ctx.fillStyle = isSeriousTone ? '#301324' : '#5A1B2A';
  ctx.beginPath();
  if (isSeriousTone) {
    ctx.moveTo(-w, 5);
    ctx.quadraticCurveTo(0, -5, w, 5);
    ctx.quadraticCurveTo(w * 0.78, h + 5, 0, h + 3);
    ctx.quadraticCurveTo(-w * 0.78, h + 5, -w, 5);
  } else if (pose === 'smug' || pose === 'pointing') {
    ctx.moveTo(-w, 1);
    ctx.quadraticCurveTo(4, -5, w + 4, -6);
    ctx.quadraticCurveTo(w, h + 3, 0, h + 1);
    ctx.quadraticCurveTo(-w, h - 1, -w, 1);
  } else {
    ctx.moveTo(-w, 0);
    ctx.quadraticCurveTo(0, -4, w, 0);
    ctx.quadraticCurveTo(w * 0.85, h + 2, 0, h + 2);
    ctx.quadraticCurveTo(-w * 0.85, h + 2, -w, 0);
  }
  ctx.closePath();
  ctx.fill();
  ctx.fillStyle = '#FFF9EE';
  ctx.fillRect(-w + 6, 0, (w - 6) * 2, 7);
  ctx.fillStyle = '#C94B61';
  ctx.beginPath();
  ctx.ellipse(0, h - 4, w * 0.52, 6.5, 0, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();

  ctx.restore();
}

/**
 * Draws a held character prop cleanly in hand (scroll, blueprint, tablet, lantern, sword hilt,
 * newspaper, glowing flask, briefcase, forged iron bolt).
 */
function drawHeldPropInHand(
  ctx: CanvasRenderingContext2D,
  prop: HeldPropType,
  x: number,
  y: number,
  accentColor: string,
  rimColor: string
): void {
  if (prop === 'none') return;
  ctx.save();
  ctx.translate(x, y);
  ctx.strokeStyle = INK;
  ctx.lineWidth = 5.2;
  ctx.lineJoin = 'round';
  ctx.lineCap = 'round';

  switch (prop) {
    case 'scroll': {
      ctx.rotate(-0.24);
      ctx.fillStyle = '#F5E4BA';
      drawRoundedRect(ctx, -18, -56, 36, 108, 10);
      ctx.fill();
      ctx.stroke();
      // Wooden scroll rollers top/bottom
      ctx.fillStyle = '#6E3B26';
      drawRoundedRect(ctx, -26, -64, 52, 14, 6);
      ctx.fill();
      ctx.stroke();
      drawRoundedRect(ctx, -26, 46, 52, 14, 6);
      ctx.fill();
      ctx.stroke();
      // Crimson imperial tie ribbon
      ctx.fillStyle = accentColor || '#C8342E';
      ctx.fillRect(-18, -10, 36, 18);
      ctx.strokeRect(-18, -10, 36, 18);
      break;
    }
    case 'blueprint': {
      ctx.rotate(-0.18);
      const bpGrad = ctx.createLinearGradient(0, -22, 0, 22);
      bpGrad.addColorStop(0, '#5BA1C4');
      bpGrad.addColorStop(1, '#295775');
      ctx.fillStyle = bpGrad;
      drawRoundedRect(ctx, -95, -20, 190, 40, 12);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = '#FFF6E5';
      ctx.beginPath();
      ctx.ellipse(-89, 0, 12, 19, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = accentColor || '#C94836';
      ctx.fillRect(-10, -20, 20, 40);
      ctx.strokeRect(-10, -20, 20, 40);
      break;
    }
    case 'tablet': {
      ctx.rotate(-0.15);
      ctx.fillStyle = '#2A3346';
      drawRoundedRect(ctx, -36, -54, 72, 92, 10);
      ctx.fill();
      ctx.stroke();
      const scr = ctx.createLinearGradient(-28, -44, 28, 28);
      scr.addColorStop(0, '#6DF0FF');
      scr.addColorStop(1, '#2D7AE6');
      ctx.fillStyle = scr;
      drawRoundedRect(ctx, -28, -44, 56, 70, 5);
      ctx.fill();
      ctx.strokeStyle = '#FFFFFF';
      ctx.lineWidth = 3.2;
      ctx.beginPath();
      ctx.moveTo(-18, -22);
      ctx.lineTo(18, -22);
      ctx.moveTo(-18, -6);
      ctx.lineTo(10, -6);
      ctx.moveTo(-18, 10);
      ctx.lineTo(16, 10);
      ctx.stroke();
      break;
    }
    case 'flask': {
      ctx.rotate(-0.18);
      // Glowing emerald/cyan chemistry Erlenmeyer flask
      ctx.fillStyle = '#DCEEFF';
      ctx.beginPath();
      ctx.moveTo(-11, -56);
      ctx.lineTo(11, -56);
      ctx.lineTo(11, -24);
      ctx.lineTo(34, 26);
      ctx.quadraticCurveTo(38, 40, 22, 42);
      ctx.lineTo(-22, 42);
      ctx.quadraticCurveTo(-38, 40, -34, 26);
      ctx.lineTo(-11, -24);
      ctx.closePath();
      ctx.fill();
      // Glowing liquid inside
      ctx.fillStyle = accentColor || '#2FE6B8';
      ctx.beginPath();
      ctx.moveTo(-22, 2);
      ctx.lineTo(22, 2);
      ctx.lineTo(32, 26);
      ctx.quadraticCurveTo(35, 38, 22, 40);
      ctx.lineTo(-22, 40);
      ctx.quadraticCurveTo(-35, 38, -32, 26);
      ctx.closePath();
      ctx.fill();
      // Re-stroke flask silhouette
      ctx.beginPath();
      ctx.moveTo(-11, -56);
      ctx.lineTo(11, -56);
      ctx.lineTo(11, -24);
      ctx.lineTo(34, 26);
      ctx.quadraticCurveTo(38, 40, 22, 42);
      ctx.lineTo(-22, 42);
      ctx.quadraticCurveTo(-38, 40, -34, 26);
      ctx.lineTo(-11, -24);
      ctx.closePath();
      ctx.stroke();
      break;
    }
    case 'sword_hilt': {
      ctx.rotate(-0.18);
      // Gleaming steel blade upward
      const bladeG = ctx.createLinearGradient(-10, -120, 10, -120);
      bladeG.addColorStop(0, '#FFF4D4');
      bladeG.addColorStop(0.5, '#C4D2E4');
      bladeG.addColorStop(1, '#68768C');
      ctx.fillStyle = bladeG;
      ctx.beginPath();
      ctx.moveTo(-9, -18);
      ctx.lineTo(-6, -118);
      ctx.lineTo(0, -138);
      ctx.lineTo(6, -118);
      ctx.lineTo(9, -18);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
      // Ornate gold crossguard
      ctx.fillStyle = '#E6B24C';
      drawRoundedRect(ctx, -34, -22, 68, 16, 7);
      ctx.fill();
      ctx.stroke();
      // Wrapped leather grip + pommel
      ctx.fillStyle = '#6B2A26';
      drawRoundedRect(ctx, -9, -6, 18, 42, 4);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = '#E6B24C';
      ctx.beginPath();
      ctx.arc(0, 42, 12, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
      break;
    }
    case 'newspaper': {
      ctx.rotate(-0.16);
      ctx.fillStyle = '#F5EDD8';
      drawRoundedRect(ctx, -40, -48, 80, 92, 6);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = '#252028';
      ctx.fillRect(-30, -36, 60, 12);
      ctx.fillStyle = accentColor || '#C83E32';
      ctx.fillRect(-30, -16, 26, 26);
      ctx.fillStyle = '#554E5A';
      for (const ly of [-14, -4, 6, 20, 30]) {
        ctx.fillRect(ly < 15 ? 2 : -30, ly, ly < 15 ? 28 : 60, 5);
      }
      break;
    }
    case 'lantern': {
      ctx.fillStyle = '#332C36';
      drawRoundedRect(ctx, -24, -44, 48, 12, 5);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = '#FFE488';
      drawRoundedRect(ctx, -20, -32, 40, 50, 6);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = '#332C36';
      drawRoundedRect(ctx, -24, 18, 48, 12, 5);
      ctx.fill();
      ctx.stroke();
      break;
    }
    case 'briefcase': {
      ctx.fillStyle = '#593626';
      drawRoundedRect(ctx, -44, -18, 88, 62, 10);
      ctx.fill();
      ctx.stroke();
      ctx.strokeStyle = INK;
      ctx.lineWidth = 6;
      ctx.beginPath();
      ctx.arc(0, -18, 16, Math.PI, 0);
      ctx.stroke();
      ctx.fillStyle = '#E8B852';
      ctx.fillRect(-10, 4, 20, 12);
      ctx.strokeRect(-10, 4, 20, 12);
      break;
    }
    case 'bolt': {
      ctx.rotate(-0.22);
      const shaftGrad = ctx.createLinearGradient(-12, 0, 14, 0);
      shaftGrad.addColorStop(0.0, rimColor);
      shaftGrad.addColorStop(0.32, '#B5C4D6');
      shaftGrad.addColorStop(0.75, '#6B7A90');
      shaftGrad.addColorStop(1.0, '#444E63');
      ctx.fillStyle = shaftGrad;
      ctx.beginPath();
      ctx.moveTo(-10, -42);
      ctx.lineTo(10, -42);
      ctx.lineTo(8, 34);
      ctx.quadraticCurveTo(0, 46, -8, 34);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
      ctx.strokeStyle = '#3A4356';
      ctx.lineWidth = 3;
      for (const ty of [-24, -14, -4]) {
        ctx.beginPath();
        ctx.moveTo(-8, ty);
        ctx.lineTo(8, ty + 4);
        ctx.stroke();
      }
      ctx.fillStyle = '#D8E3F2';
      ctx.strokeStyle = INK;
      ctx.lineWidth = 5.2;
      ctx.beginPath();
      ctx.moveTo(-18, -64);
      ctx.quadraticCurveTo(0, -72, 18, -64);
      ctx.lineTo(22, -52);
      ctx.quadraticCurveTo(22, -40, 14, -39);
      ctx.lineTo(-14, -39);
      ctx.quadraticCurveTo(-22, -40, -22, -52);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
      ctx.strokeStyle = rimColor;
      ctx.lineWidth = 4;
      ctx.beginPath();
      ctx.moveTo(-28, -58);
      ctx.lineTo(-40, -70);
      ctx.moveTo(28, -58);
      ctx.lineTo(40, -68);
      ctx.stroke();
      break;
    }
  }

  ctx.restore();
}

/**
 * Renders a haunting supernatural `shadow_entity` (dark indigo-ink silhouette, swirling
 * smoky violet tendrils, clawed shadow hands, and piercing glowing red-amber eyes).
 */
function renderShadowEntityCanvas(
  ctx: CanvasRenderingContext2D,
  dna: CharacterDNASpec,
  pose: CharacterPose
): void {
  ctx.clearRect(0, 0, TEX_W, TEX_H);
  ctx.save();
  ctx.lineJoin = 'round';
  ctx.lineCap = 'round';
  const cx = 256;
  const eyeGlow = dna.accentColor || '#FF3B4E';

  // Swirling dark-violet outer ink aura tendrils behind silhouette
  const auraGrad = ctx.createRadialGradient(cx, 440, 45, cx, 460, 240);
  auraGrad.addColorStop(0.0, 'rgba(58, 30, 92, 0.85)');
  auraGrad.addColorStop(0.55, 'rgba(34, 22, 58, 0.45)');
  auraGrad.addColorStop(1.0, 'rgba(20, 16, 36, 0.0)');
  ctx.fillStyle = auraGrad;
  ctx.beginPath();
  ctx.ellipse(cx, 460, 210, 390, 0, 0, Math.PI * 2);
  ctx.fill();

  // Wispy jagged ink aura flames radiating off shoulders & cloak hem
  ctx.fillStyle = '#281C3E';
  ctx.strokeStyle = INK;
  ctx.lineWidth = 5;
  for (const [wx, wy, rx, ry, rot] of [
    [138, 340, 34, 78, -0.35],
    [374, 340, 34, 78, 0.35],
    [118, 560, 30, 96, -0.2],
    [394, 560, 30, 96, 0.2],
  ]) {
    ctx.save();
    ctx.translate(wx, wy);
    ctx.rotate(rot);
    ctx.beginPath();
    ctx.moveTo(0, -ry);
    ctx.quadraticCurveTo(rx, 0, 0, ry);
    ctx.quadraticCurveTo(-rx, 0, 0, -ry);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
    ctx.restore();
  }

  // Elongated towering dark-indigo shadow cloak body (draped wisps reaching near ground)
  const bodyGrad = ctx.createLinearGradient(cx, 130, cx, 975);
  bodyGrad.addColorStop(0.0, '#1B162C');
  bodyGrad.addColorStop(0.65, '#151222');
  bodyGrad.addColorStop(1.0, '#271D3D');
  ctx.fillStyle = bodyGrad;
  ctx.strokeStyle = INK;
  ctx.lineWidth = 7.5;
  ctx.beginPath();
  ctx.moveTo(cx, 128);
  ctx.quadraticCurveTo(cx - 102, 148, cx - 96, 290);
  ctx.quadraticCurveTo(cx - 146, 365, cx - 134, 580);
  ctx.quadraticCurveTo(cx - 150, 790, cx - 106, 965);
  ctx.quadraticCurveTo(cx - 58, 912, cx - 22, 972);
  ctx.quadraticCurveTo(cx + 12, 918, cx + 48, 976);
  ctx.quadraticCurveTo(cx + 88, 918, cx + 114, 962);
  ctx.quadraticCurveTo(cx + 150, 790, cx + 134, 580);
  ctx.quadraticCurveTo(cx + 146, 365, cx + 96, 290);
  ctx.quadraticCurveTo(cx + 102, 148, cx, 128);
  ctx.closePath();
  ctx.fill();
  ctx.stroke();

  // Eerie cold moonlit teal-violet rim highlight along left silhouette edge
  ctx.strokeStyle = dna.rimLightColor || '#9EF5CE';
  ctx.lineWidth = 6.5;
  ctx.beginPath();
  ctx.moveTo(cx - 88, 224);
  ctx.quadraticCurveTo(cx - 134, 386, cx - 126, 620);
  ctx.stroke();

  // Menacing clawed shadow arms reaching outward
  const armLift = pose === 'furious_purple_steam' || pose === 'pointing' ? -55 : 0;
  for (const sgn of [-1, 1]) {
    ctx.strokeStyle = INK;
    ctx.lineWidth = 38;
    ctx.beginPath();
    ctx.moveTo(cx + sgn * 84, 396);
    ctx.quadraticCurveTo(cx + sgn * 176, 442 + armLift, cx + sgn * 188, 362 + armLift);
    ctx.stroke();
    ctx.strokeStyle = '#1B162C';
    ctx.lineWidth = 26;
    ctx.stroke();

    // Sharp shadow claws
    const tipX = cx + sgn * 188;
    const tipY = 354 + armLift;
    ctx.strokeStyle = INK;
    ctx.lineWidth = 6;
    for (let c = -1; c <= 1; c++) {
      ctx.beginPath();
      ctx.moveTo(tipX, tipY);
      ctx.lineTo(tipX + sgn * (24 + Math.abs(c) * 4), tipY - 26 + c * 18);
      ctx.stroke();
    }
  }

  // Piercing glowing crimson-amber eyes burning inside the dark hood!
  const drawGlowingEye = (ex: number, ey: number, sgn: -1 | 1) => {
    const g = ctx.createRadialGradient(ex, ey, 3, ex, ey, 34);
    g.addColorStop(0.0, '#FFF8D6');
    g.addColorStop(0.32, eyeGlow);
    g.addColorStop(1.0, 'rgba(255, 50, 70, 0.0)');
    ctx.fillStyle = g;
    ctx.beginPath();
    ctx.arc(ex, ey, 34, 0, Math.PI * 2);
    ctx.fill();

    // Sharp glowing eye slit
    ctx.fillStyle = '#FFF5D0';
    ctx.strokeStyle = eyeGlow;
    ctx.lineWidth = 4;
    ctx.beginPath();
    ctx.moveTo(ex - sgn * 22, ey - 8);
    ctx.quadraticCurveTo(ex, ey + 14, ex + sgn * 20, ey + 2);
    ctx.quadraticCurveTo(ex, ey - 10, ex - sgn * 22, ey - 8);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
  };
  drawGlowingEye(cx - 34, 246, -1);
  drawGlowingEye(cx + 34, 246, 1);

  // Subtle jagged ghostly grin if furious / menacing
  if (pose === 'furious_purple_steam' || pose === 'smug') {
    ctx.strokeStyle = eyeGlow;
    ctx.lineWidth = 4.5;
    ctx.beginPath();
    ctx.moveTo(cx - 36, 306);
    ctx.lineTo(cx - 18, 318);
    ctx.lineTo(cx, 308);
    ctx.lineTo(cx + 18, 318);
    ctx.lineTo(cx + 36, 306);
    ctx.stroke();
  }

  ctx.restore();
}

/**
 * Renders a semi-translucent pale Vietnamese `ghost_apparition` (floating tattered spectral
 * robes, long dark floating hair, hollow luminous eyes, and moonlit cyan-mint rim glow).
 */
function renderGhostApparitionCanvas(
  ctx: CanvasRenderingContext2D,
  dna: CharacterDNASpec,
  _pose: CharacterPose,
  viseme: VisemeCode = 'rest',
  isSpeakingDialogue = false
): void {
  ctx.clearRect(0, 0, TEX_W, TEX_H);
  ctx.save();
  ctx.lineJoin = 'round';
  ctx.lineCap = 'round';
  const cx = 256;

  // Soft ethereal teal-moonlight outer halo
  const halo = ctx.createRadialGradient(cx, 380, 40, cx, 420, 230);
  halo.addColorStop(0.0, 'rgba(154, 255, 228, 0.52)');
  halo.addColorStop(0.6, 'rgba(98, 198, 212, 0.22)');
  halo.addColorStop(1.0, 'rgba(60, 120, 148, 0.0)');
  ctx.fillStyle = halo;
  ctx.beginPath();
  ctx.ellipse(cx, 420, 200, 340, 0, 0, Math.PI * 2);
  ctx.fill();

  // Long streaming dark spectral hair behind head
  ctx.fillStyle = '#1E2538';
  ctx.strokeStyle = INK;
  ctx.lineWidth = 6;
  ctx.beginPath();
  ctx.moveTo(cx - 88, 180);
  ctx.quadraticCurveTo(cx - 126, 380, cx - 98, 560);
  ctx.lineTo(cx + 98, 560);
  ctx.quadraticCurveTo(cx + 126, 380, cx + 88, 180);
  ctx.quadraticCurveTo(cx, 118, cx - 88, 180);
  ctx.closePath();
  ctx.fill();
  ctx.stroke();

  // Floating tattered spectral áo dài / robe (fades upward above ground — NO boots!)
  const robeGrad = ctx.createLinearGradient(cx, 340, cx, 920);
  robeGrad.addColorStop(0.0, '#E4FBF5');
  robeGrad.addColorStop(0.55, '#9BDAD2');
  robeGrad.addColorStop(1.0, 'rgba(92, 162, 178, 0.35)');
  ctx.fillStyle = robeGrad;
  ctx.strokeStyle = '#1F2C38';
  ctx.lineWidth = 6.2;
  ctx.beginPath();
  ctx.moveTo(cx - 48, 348);
  ctx.quadraticCurveTo(cx - 106, 400, cx - 118, 610);
  ctx.quadraticCurveTo(cx - 126, 760, cx - 96, 898);
  ctx.quadraticCurveTo(cx - 48, 840, cx - 12, 916);
  ctx.quadraticCurveTo(cx + 22, 848, cx + 56, 908);
  ctx.quadraticCurveTo(cx + 92, 845, cx + 108, 886);
  ctx.quadraticCurveTo(cx + 124, 740, cx + 118, 610);
  ctx.quadraticCurveTo(cx + 106, 400, cx + 48, 348);
  ctx.closePath();
  ctx.fill();
  ctx.stroke();

  // Pale drifting ghost sleeves
  for (const sgn of [-1, 1]) {
    ctx.fillStyle = '#C9F2EA';
    ctx.beginPath();
    ctx.moveTo(cx + sgn * 66, 392);
    ctx.quadraticCurveTo(cx + sgn * 158, 434, cx + sgn * 168, 520);
    ctx.quadraticCurveTo(cx + sgn * 124, 536, cx + sgn * 84, 486);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
  }

  // Pale spectral head with hollow shadowed eyes + eerie mint glow
  ctx.fillStyle = '#DFF5F0';
  ctx.strokeStyle = INK;
  ctx.lineWidth = 6.2;
  ctx.beginPath();
  ctx.ellipse(cx, 250, 78, 96, 0, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();

  // Wispy front hair strands falling over forehead
  ctx.fillStyle = '#1E2538';
  ctx.beginPath();
  ctx.moveTo(cx - 80, 232);
  ctx.quadraticCurveTo(cx - 72, 148, cx, 148);
  ctx.quadraticCurveTo(cx + 72, 148, cx + 80, 232);
  ctx.lineTo(cx + 52, 206);
  ctx.lineTo(cx + 24, 242);
  ctx.lineTo(cx + 4, 198);
  ctx.lineTo(cx - 26, 246);
  ctx.lineTo(cx - 52, 206);
  ctx.closePath();
  ctx.fill();
  ctx.stroke();

  // Hollow dark sockets with pale luminous pupils
  for (const ex of [cx - 30, cx + 30]) {
    ctx.fillStyle = '#141A24';
    ctx.beginPath();
    ctx.ellipse(ex, 260, 17, 21, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = dna.accentColor || '#8CFFE2';
    ctx.beginPath();
    ctx.arc(ex, 260, 5.5, 0, Math.PI * 2);
    ctx.fill();
  }

  // Strict lip-sync gate on ghost apparition too: closed mournful lip line under narrator VO, open ONLY during dialogue!
  if (!isSpeakingDialogue || viseme === 'rest' || viseme === 'M') {
    ctx.strokeStyle = '#1B2430';
    ctx.lineWidth = 5;
    ctx.beginPath();
    ctx.moveTo(cx - 16, 314);
    ctx.quadraticCurveTo(cx, 307, cx + 16, 314);
    ctx.stroke();
  } else {
    ctx.fillStyle = '#1B2430';
    ctx.beginPath();
    const rx = viseme === 'O' || viseme === 'U' ? 12 : 17;
    const ry = viseme === 'A' ? 22 : 15;
    ctx.ellipse(cx, 312, rx, ry, 0, 0, Math.PI * 2);
    ctx.fill();
  }

  ctx.restore();
}

/**
 * Draws the parametric 2D ink-outlined character from any `CharacterDNASpec` + pose + viseme.
 * Preserves Phase A.5 craft: sloped organic shoulders, zero white alpha seams, radial form shading,
 * expressive oval eyes with blinks & directional gaze, strict narrator/dialogue lip-sync gate,
 * and warm/scene rim-light edge integration.
 */
export function renderCharacterFromDNA(
  ctx: CanvasRenderingContext2D,
  dna: CharacterDNASpec,
  pose: CharacterPose,
  viseme: VisemeCode,
  toneOrOptions: ActingToneMode | CharacterActingOptions = 'normal'
): void {
  const opts: CharacterActingOptions =
    typeof toneOrOptions === 'string' ? { toneMode: toneOrOptions } : toneOrOptions;
  const toneMode: ActingToneMode = opts.toneMode ?? 'normal';
  const isSpeakingDialogue = Boolean(opts.isSpeakingDialogue);
  const gazeTarget: GazeTarget = opts.gazeTarget ?? 'camera';
  const blinkClosed = Boolean(opts.blinkClosed);

  if (dna.entityType === 'shadow_entity') {
    renderShadowEntityCanvas(ctx, dna, pose);
    return;
  }
  if (dna.entityType === 'ghost_apparition') {
    renderGhostApparitionCanvas(ctx, dna, pose, viseme, isSpeakingDialogue);
    return;
  }

  const isSeriousTone = toneMode === 'horror' || toneMode === 'noir';

  ctx.clearRect(0, 0, TEX_W, TEX_H);
  ctx.save();
  ctx.lineJoin = 'round';
  ctx.lineCap = 'round';

  const rimColor = dna.rimLightColor || '#FFD08A';
  const isFurious = pose === 'furious_purple_steam';
  const isSmug = pose === 'smug' || pose === 'pointing';
  const isPointing = pose === 'pointing';
  const isShocked = pose === 'shocked_sweat' || pose === 'terrified_pale';
  const isTerrified = pose === 'terrified_pale';
  const isExplaining = pose === 'explaining';
  const isWorried = pose === 'worried';
  const isThinking = pose === 'thinking';
  const isCelebrating = pose === 'celebrating';

  // Body build scaling parameters (distinct silhouettes across characters!)
  const buildMetrics = {
    slim: { torsoW: 76, shoulderY: 406, headRx: 82, headRy: 102, headY: 254, legW: 26, hemY: 676 },
    average: { torsoW: 90, shoulderY: 402, headRx: 88, headRy: 108, headY: 252, legW: 30, hemY: 682 },
    stocky: { torsoW: 122, shoulderY: 394, headRx: 104, headRy: 112, headY: 266, legW: 39, hemY: 738 },
    tall: { torsoW: 84, shoulderY: 382, headRx: 82, headRy: 102, headY: 234, legW: 28, hemY: 662 },
  }[dna.bodyBuild || 'average'];

  const cx = 256;
  const shoulderLift = isFurious ? -14 : isCelebrating ? -8 : 0;
  const sY = buildMetrics.shoulderY + shoulderLift;
  const tW = buildMetrics.torsoW;
  const hY = buildMetrics.headY + (isFurious ? -10 : 0);

  // --- 0. BEHIND-HEAD FX (Furious Steam Clouds / Celebrating Stars / Thinking Dots / Long Hair Back) ---
  if (isFurious) {
    const drawSteamCloud = (sx: number, sy: number, dir: number) => {
      const puffs: Array<[number, number, number]> = [
        [0, 0, 30],
        [dir * 26, -18, 26],
        [dir * 52, -40, 21],
        [dir * 16, 16, 18],
        [dir * 72, -60, 14],
      ];
      ctx.save();
      ctx.translate(sx, sy);
      ctx.fillStyle = INK;
      for (const [px, py, pr] of puffs) {
        ctx.beginPath();
        ctx.arc(px, py, pr + 6, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.fillStyle = '#F7EFFA';
      for (const [px, py, pr] of puffs) {
        ctx.beginPath();
        ctx.arc(px, py, pr, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.fillStyle = '#D6C0E8';
      ctx.beginPath();
      ctx.arc(dir * 14, 14, 14, 0, Math.PI * 2);
      ctx.arc(dir * 26, -6, 14, 0, Math.PI * 2);
      ctx.fill();
      ctx.restore();
    };
    drawSteamCloud(cx - buildMetrics.headRx - 34, hY - 8, -1);
    drawSteamCloud(cx + buildMetrics.headRx + 34, hY - 8, 1);

    ctx.strokeStyle = '#FFDF88';
    ctx.lineWidth = 6.5;
    for (const [x1, y1, x2, y2] of [
      [88, 140, 48, 108],
      [424, 140, 464, 108],
      [118, 92, 92, 54],
      [394, 92, 420, 54],
    ]) {
      ctx.beginPath();
      ctx.moveTo(x1, y1);
      ctx.lineTo(x2, y2);
      ctx.stroke();
    }
  }

  if (isCelebrating) {
    // Joyful comic golden burst sparks
    ctx.strokeStyle = '#FFE28A';
    ctx.lineWidth = 6;
    for (const [sx, sy] of [
      [84, 144],
      [428, 138],
      [126, 86],
      [390, 86],
    ]) {
      ctx.beginPath();
      ctx.moveTo(sx - 14, sy);
      ctx.lineTo(sx + 14, sy);
      ctx.moveTo(sx, sy - 14);
      ctx.lineTo(sx, sy + 14);
      ctx.stroke();
    }
  }

  // Back hair layer for long hair / braid / hood
  if (dna.hairStyle === 'long' || dna.hairStyle === 'braid') {
    ctx.fillStyle = dna.hairColor;
    ctx.strokeStyle = INK;
    ctx.lineWidth = 6.5;
    ctx.beginPath();
    ctx.moveTo(cx - buildMetrics.headRx - 14, hY - 24);
    ctx.quadraticCurveTo(cx - buildMetrics.headRx - 26, hY + 135, cx - buildMetrics.headRx + 4, hY + 215);
    ctx.lineTo(cx + buildMetrics.headRx - 4, hY + 215);
    ctx.quadraticCurveTo(cx + buildMetrics.headRx + 26, hY + 135, cx + buildMetrics.headRx + 14, hY - 24);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
  }

  if (dna.headgear === 'hood') {
    ctx.fillStyle = shadeHex(dna.primaryColor, 0.82, 1);
    ctx.strokeStyle = INK;
    ctx.lineWidth = 7;
    ctx.beginPath();
    ctx.arc(cx, hY - 8, buildMetrics.headRx + 36, Math.PI * 0.82, Math.PI * 2.18);
    ctx.lineTo(cx + buildMetrics.headRx + 28, sY + 28);
    ctx.lineTo(cx - buildMetrics.headRx - 28, sY + 28);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
  }

  // --- 1. LEGS & BOOTS (Cohesive curved painterly form shading on BOTH legs — ZERO split-color bug!) ---
  const trouserBaseColor =
    dna.outfitStyle === 'modern_suit' || dna.outfitStyle === 'armor_uniform'
      ? shadeHex(dna.primaryColor, 0.72, 1)
      : dna.outfitStyle === 'historical_tunic'
        ? shadeHex(dna.secondaryColor, 0.75, 1)
        : '#544B46';

  ctx.strokeStyle = INK;
  ctx.lineWidth = 6.5;
  ctx.fillStyle = trouserBaseColor;
  ctx.fillRect(cx - tW * 0.78, buildMetrics.hemY - 56, tW * 1.56, 86);

  const legOffset = tW * 0.44;
  const legW = buildMetrics.legW;
  for (const sgn of [-1, 1]) {
    const lx = cx + sgn * legOffset;
    const legGrad = ctx.createLinearGradient(lx - legW, buildMetrics.hemY, lx + legW, buildMetrics.hemY);
    legGrad.addColorStop(0.0, sgn < 0 ? shadeHex(trouserBaseColor, 1.08, 0) : trouserBaseColor);
    legGrad.addColorStop(0.55, trouserBaseColor);
    legGrad.addColorStop(1.0, shadeHex(trouserBaseColor, 0.76, 0.5));
    ctx.fillStyle = legGrad;
    ctx.beginPath();
    ctx.moveTo(lx - legW, buildMetrics.hemY - 28);
    ctx.quadraticCurveTo(lx - legW * 1.06, 815, lx - legW * 0.92, 924);
    ctx.lineTo(lx + legW * 0.92, 924);
    ctx.quadraticCurveTo(lx + legW * 1.06, 815, lx + legW, buildMetrics.hemY - 28);
    ctx.closePath();
    ctx.fill();
    if (sgn < 0) {
      ctx.save();
      ctx.clip();
      ctx.strokeStyle = hexToRgba(rimColor, 0.62);
      ctx.lineWidth = 6.5;
      ctx.beginPath();
      ctx.moveTo(lx - legW + 2, buildMetrics.hemY - 12);
      ctx.lineTo(lx - legW * 0.9 + 2, 916);
      ctx.stroke();
      ctx.restore();
    }
    ctx.stroke();

    // Rounded leather boots (consistent winding for both left sgn=-1 and right sgn=+1!)
    ctx.fillStyle = '#332628';
    ctx.beginPath();
    ctx.moveTo(lx - sgn * (legW * 0.96), 910);
    ctx.lineTo(lx + sgn * (legW * 0.96), 910);
    ctx.quadraticCurveTo(lx + sgn * (legW * 1.48), 968, lx + sgn * (legW * 1.35), 990);
    ctx.lineTo(lx - sgn * (legW * 1.05), 990);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
  }

  // --- 2. ORGANIC ARMS (Extending solidly inside torso shoulder so ZERO armpit alpha seams!) ---
  const sleeveColor =
    dna.outfitStyle === 'worker_vest'
      ? dna.secondaryColor
      : dna.outfitStyle === 'lab_coat'
        ? '#F2F5FA'
        : dna.primaryColor;

  const drawOrganicArm = (
    sgn: -1 | 1,
    elbowX: number,
    elbowY: number,
    handX: number,
    handY: number,
    openPalm: boolean,
    raisedFist: boolean,
    pointingHand: boolean
  ) => {
    const shX = cx + sgn * (tW - 14); // Deep inside torso contour -> ZERO seam!
    const shY = sY + 26;

    ctx.save();
    ctx.strokeStyle = INK;
    ctx.lineWidth = dna.bodyBuild === 'stocky' ? 58 : 52;
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    ctx.beginPath();
    ctx.moveTo(shX, shY);
    ctx.quadraticCurveTo(elbowX, elbowY, handX, handY);
    ctx.stroke();

    ctx.strokeStyle = sgn < 0 ? sleeveColor : shadeHex(sleeveColor, 0.88, 1);
    ctx.lineWidth = dna.bodyBuild === 'stocky' ? 45 : 39;
    ctx.stroke();

    // Warm rim highlight along left outer arm
    if (sgn < 0) {
      ctx.strokeStyle = hexToRgba(rimColor, 0.72);
      ctx.lineWidth = 7;
      ctx.beginPath();
      ctx.moveTo(shX - 18, shY + 6);
      ctx.quadraticCurveTo(elbowX - 18, elbowY, handX - 14, handY);
      ctx.stroke();
    }
    ctx.restore();

    // Cuff ring
    ctx.fillStyle = dna.secondaryColor;
    ctx.strokeStyle = INK;
    ctx.lineWidth = 5;
    ctx.beginPath();
    ctx.arc(handX, handY, 18, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();

    // Hand drawing
    ctx.fillStyle = isFurious ? '#E47E7A' : dna.skinTone;
    ctx.strokeStyle = INK;
    ctx.lineWidth = 5.4;

    if (pointingHand) {
      // Dynamic curved pointing hand (screen-right)
      ctx.beginPath();
      ctx.moveTo(handX - 6, handY - 18);
      ctx.quadraticCurveTo(handX + 14, handY - 34, handX + 30, handY - 28);
      ctx.quadraticCurveTo(handX + 36, handY - 22, handX + 30, handY - 14);
      ctx.lineTo(handX + 74, handY - 12);
      ctx.quadraticCurveTo(handX + 86, handY - 6, handX + 76, handY + 4);
      ctx.lineTo(handX + 34, handY + 8);
      ctx.quadraticCurveTo(handX + 38, handY + 24, handX + 24, handY + 30);
      ctx.quadraticCurveTo(handX + 6, handY + 34, handX - 8, handY + 22);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
      for (let i = 0; i < 2; i++) {
        ctx.beginPath();
        ctx.ellipse(handX + 26 - i * 4, handY + 14 + i * 11, 12, 6, 0.08, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
      }
      ctx.strokeStyle = rimColor;
      ctx.lineWidth = 4.2;
      ctx.beginPath();
      ctx.moveTo(handX + 58, handY - 36);
      ctx.lineTo(handX + 76, handY - 52);
      ctx.moveTo(handX + 72, handY + 22);
      ctx.lineTo(handX + 86, handY + 34);
      ctx.stroke();
    } else if (raisedFist) {
      drawRoundedRect(ctx, handX - 26, handY - 38, 52, 48, 15);
      ctx.fill();
      ctx.stroke();
      ctx.lineWidth = 3.8;
      for (const kx of [-11, 0, 11]) {
        ctx.beginPath();
        ctx.moveTo(handX + kx, handY - 28);
        ctx.lineTo(handX + kx, handY - 10);
        ctx.stroke();
      }
    } else if (openPalm) {
      ctx.beginPath();
      ctx.ellipse(handX, handY - 8, 24, 21, sgn * 0.25, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
      // Expressive splayed fingers
      for (let f = -1; f <= 1; f++) {
        ctx.beginPath();
        ctx.ellipse(handX + f * 12, handY - 28, 6.5, 13, f * 0.22, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
      }
    } else {
      ctx.beginPath();
      ctx.ellipse(handX, handY, 22, 19, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    }
  };

  // Natural asymmetric @RicksClips3000 storytelling silhouettes (ZERO stiff "hands-up surrender" poses!)
  const activeProp: HeldPropType =
    isPointing && dna.id === 'engineer' ? 'bolt' : dna.heldProp;

  if (isFurious) {
    // Asymmetric furious stance: left clenched fist braced down at hip, right fist shaken high!
    drawOrganicArm(-1, cx - tW - 46, sY + 86, cx - tW - 22, sY + 132, false, true, false);
    drawOrganicArm(1, cx + tW + 58, sY + 54, cx + tW + 46, sY - 26, false, true, false);
  } else if (isCelebrating) {
    // Triumphant asymmetric cheer: left hand on hip/holding prop, right fist/palm raised joyfully
    drawOrganicArm(-1, cx - tW - 44, sY + 82, cx - tW - 8, sY + 130, false, false, false);
    drawOrganicArm(1, cx + tW + 62, sY + 18, cx + tW + 46, sY - 82, true, false, false);
  } else if (isTerrified) {
    // Authentic horror recoil: left hand clutching collar/chest tightly, right arm recoiling back defensively!
    drawOrganicArm(-1, cx - tW - 44, sY + 86, cx - 26, sY + 42, false, false, false);
    drawOrganicArm(1, cx + tW + 58, sY + 72, cx + tW + 44, sY + 18, true, false, false);
  } else if (isShocked) {
    // Startled jolt: left arm braced down/forward gripping prop, right hand raised defensively near cheek
    drawOrganicArm(-1, cx - tW - 42, sY + 96, cx - tW - 14, sY + 124, false, false, false);
    drawOrganicArm(1, cx + tW + 54, sY + 56, cx + tW + 16, sY - 12, true, false, false);
  } else if (isPointing) {
    // Left hand holds prop cleanly inside frame, right hand points decisively!
    const propHandX = Math.max(106, cx - tW - 34);
    const propHandY = sY + 34;
    drawOrganicArm(-1, propHandX - 10, sY + 104, propHandX, propHandY, false, false, false);
    if (activeProp !== 'none') {
      drawHeldPropInHand(ctx, activeProp, propHandX - 4, propHandY - 22, dna.accentColor, rimColor);
      ctx.fillStyle = dna.skinTone;
      ctx.strokeStyle = INK;
      ctx.lineWidth = 5;
      for (let i = 0; i < 3; i++) {
        ctx.beginPath();
        ctx.ellipse(propHandX + 12, propHandY - 12 + i * 10, 10, 5.5, -0.1, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
      }
    }
    drawOrganicArm(1, cx + tW + 26, sY + 54, Math.min(410, cx + tW + 58), sY + 48, false, false, true);
  } else if (isExplaining) {
    // Classic @RicksClips3000 presenter stance: left arm relaxed at waist, right arm gesturing expressively!
    drawOrganicArm(-1, cx - tW - 44, sY + 92, cx - tW - 16, sY + 132, false, false, false);
    drawOrganicArm(1, cx + tW + 48, sY + 84, cx + tW + 56, sY + 30, true, false, false);
  } else if (isThinking) {
    // Left arm folded cleanly across waist supporting elbow, right hand thoughtfully on chin!
    drawOrganicArm(-1, cx - tW - 42, sY + 98, cx - 12, sY + 122, false, false, false);
    drawOrganicArm(1, cx + tW + 46, sY + 76, cx + 36, hY + 114, false, false, false);
  } else if (isWorried) {
    // Tense guarded posture: left hand clutching lapel/collar, right arm tense down at side
    drawOrganicArm(-1, cx - tW - 44, sY + 84, cx - 34, sY + 48, false, false, false);
    drawOrganicArm(1, cx + tW + 44, sY + 92, cx + tW + 18, sY + 136, false, false, false);
  } else if (isSmug) {
    // Confident asymmetric posture: left hand tucked near hip, right hand gesturing coolly near chest
    drawOrganicArm(-1, cx - tW - 48, sY + 84, cx - tW - 6, sY + 144, false, false, false);
    drawOrganicArm(1, cx + tW + 44, sY + 88, cx + 44, sY + 88, false, false, false);
  } else {
    // Natural storytelling neutral posture with subtle organic asymmetry
    const leftHandX = cx - tW - 24;
    const leftHandY = sY + 134;
    const rightHandX = cx + tW + 14;
    const rightHandY = sY + 144;
    drawOrganicArm(-1, cx - tW - 50, sY + 76, leftHandX, leftHandY, false, false, false);
    drawOrganicArm(1, cx + tW + 46, sY + 82, rightHandX, rightHandY, false, false, false);
  }

  // --- 3. ORGANIC SLOPED-SHOULDER TORSO & OUTFIT STYLE ---
  const traceTorso = () => {
    ctx.beginPath();
    ctx.moveTo(cx - 42, sY - 14); // Collar left
    ctx.quadraticCurveTo(cx - tW * 0.92, sY - 6, cx - tW, sY + 28); // Naturally sloped left shoulder
    ctx.quadraticCurveTo(cx - tW * 1.04, (sY + buildMetrics.hemY) * 0.5, cx - tW * 0.9, buildMetrics.hemY - 14);
    ctx.quadraticCurveTo(cx, buildMetrics.hemY + 16, cx + tW * 0.9, buildMetrics.hemY - 14);
    ctx.quadraticCurveTo(cx + tW * 1.04, (sY + buildMetrics.hemY) * 0.5, cx + tW, sY + 28); // Naturally sloped right shoulder
    ctx.quadraticCurveTo(cx + tW * 0.92, sY - 6, cx + 42, sY - 14); // Collar right
    ctx.closePath();
  };

  // Base radial painterly form gradient (eliminates flat plastic & hard 50/50 vertical splits!)
  const baseBodyCol = dna.outfitStyle === 'lab_coat' ? '#EDF2F8' : dna.primaryColor;
  const torsoGrad = ctx.createRadialGradient(
    cx - tW * 0.42,
    sY + 95,
    24,
    cx,
    sY + 165,
    tW * 2.1
  );
  torsoGrad.addColorStop(0.0, shadeHex(baseBodyCol, 1.16));
  torsoGrad.addColorStop(0.58, baseBodyCol);
  torsoGrad.addColorStop(1.0, shadeHex(baseBodyCol, 0.64, 1));
  ctx.fillStyle = torsoGrad;
  traceTorso();
  ctx.fill();

  ctx.save();
  traceTorso();
  ctx.clip();

  // Outfit-specific hand-drawn details inside torso contour
  if (dna.outfitStyle === 'historical_tunic') {
    // Traditional Vietnamese / Imperial crossover robe (Áo giao lĩnh / Áo dài cổ trang)
    ctx.strokeStyle = dna.accentColor;
    ctx.lineWidth = 14;
    ctx.beginPath();
    ctx.moveTo(cx - 46, sY - 10);
    ctx.quadraticCurveTo(cx + 10, sY + 75, cx + tW * 0.85, sY + 165);
    ctx.stroke();
    ctx.strokeStyle = INK;
    ctx.lineWidth = 5;
    ctx.beginPath();
    ctx.moveTo(cx - 46, sY - 10);
    ctx.quadraticCurveTo(cx + 10, sY + 75, cx + tW * 0.85, sY + 165);
    ctx.stroke();

    // Ornate embroidered sash belt + central medallion
    ctx.fillStyle = dna.accentColor;
    ctx.fillRect(cx - tW - 10, sY + 152, tW * 2 + 20, 34);
    ctx.strokeRect(cx - tW - 10, sY + 152, tW * 2 + 20, 34);
    // Gold imperial circular chest emblem (Bổ tử)
    ctx.fillStyle = dna.secondaryColor;
    ctx.beginPath();
    ctx.arc(cx, sY + 92, 28, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
    ctx.strokeStyle = dna.accentColor;
    ctx.lineWidth = 4;
    ctx.beginPath();
    ctx.arc(cx, sY + 92, 16, 0, Math.PI * 2);
    ctx.stroke();
  } else if (dna.outfitStyle === 'armor_uniform') {
    // Layered military / general armor plates + sash & shoulder pauldrons
    ctx.fillStyle = dna.secondaryColor;
    ctx.strokeStyle = INK;
    ctx.lineWidth = 5;
    for (const py of [sY + 58, sY + 114, sY + 170]) {
      drawRoundedRect(ctx, cx - tW * 0.78, py, tW * 1.56, 38, 10);
      ctx.fill();
      ctx.stroke();
    }
    // Diagonal officer cross-belt + gold buckle
    ctx.strokeStyle = dna.accentColor;
    ctx.lineWidth = 20;
    ctx.beginPath();
    ctx.moveTo(cx - tW * 0.8, sY + 10);
    ctx.lineTo(cx + tW * 0.8, sY + 215);
    ctx.stroke();
    ctx.fillStyle = '#EBB852';
    drawRoundedRect(ctx, cx - 18, sY + 164, 36, 30, 5);
    ctx.fill();
    ctx.strokeStyle = INK;
    ctx.lineWidth = 4.5;
    ctx.stroke();
  } else if (dna.outfitStyle === 'lab_coat') {
    // Crisp white lab coat open over colored tech/science shirt + lanyard + pen pocket
    ctx.fillStyle = dna.primaryColor;
    ctx.beginPath();
    ctx.moveTo(cx - 38, sY - 12);
    ctx.lineTo(cx + 38, sY - 12);
    ctx.lineTo(cx + 26, buildMetrics.hemY + 16);
    ctx.lineTo(cx - 26, buildMetrics.hemY + 16);
    ctx.closePath();
    ctx.fill();
    ctx.strokeStyle = INK;
    ctx.lineWidth = 5.5;
    ctx.stroke();
    // Lab coat lapels
    ctx.fillStyle = '#E2EAF4';
    ctx.beginPath();
    ctx.moveTo(cx - 38, sY - 10);
    ctx.lineTo(cx - 64, sY + 42);
    ctx.lineTo(cx - 34, sY + 94);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(cx + 38, sY - 10);
    ctx.lineTo(cx + 64, sY + 42);
    ctx.lineTo(cx + 34, sY + 94);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
    // Glowing ID badge on chest pocket
    ctx.fillStyle = dna.accentColor;
    drawRoundedRect(ctx, cx + 32, sY + 104, 32, 22, 4);
    ctx.fill();
    ctx.stroke();
  } else if (dna.outfitStyle === 'modern_suit') {
    // Crisp shirt V + tie + curved suit lapels + pocket watch/handkerchief
    ctx.fillStyle = dna.secondaryColor;
    ctx.beginPath();
    ctx.moveTo(cx - 42, sY - 10);
    ctx.lineTo(cx + 42, sY - 10);
    ctx.lineTo(cx, sY + 98);
    ctx.closePath();
    ctx.fill();
    ctx.strokeStyle = INK;
    ctx.lineWidth = 5;
    ctx.stroke();

    ctx.fillStyle = dna.accentColor;
    ctx.beginPath();
    ctx.moveTo(cx - 14, sY - 4);
    ctx.lineTo(cx + 14, sY - 4);
    ctx.lineTo(cx + 9, sY + 84);
    ctx.lineTo(cx - 9, sY + 84);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();

    // Curved suit lapels
    ctx.fillStyle = shadeHex(dna.primaryColor, 1.18);
    ctx.beginPath();
    ctx.moveTo(cx - 42, sY - 8);
    ctx.quadraticCurveTo(cx - 72, sY + 18, cx - 82, sY + 34);
    ctx.quadraticCurveTo(cx - 64, sY + 82, cx - 44, sY + 114);
    ctx.lineTo(cx, sY + 98);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();

    ctx.fillStyle = shadeHex(dna.primaryColor, 0.92, 1);
    ctx.beginPath();
    ctx.moveTo(cx + 42, sY - 8);
    ctx.quadraticCurveTo(cx + 72, sY + 18, cx + 82, sY + 34);
    ctx.quadraticCurveTo(cx + 64, sY + 82, cx + 44, sY + 114);
    ctx.lineTo(cx, sY + 98);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
  } else if (dna.outfitStyle === 'worker_vest') {
    // Shirt collar V + leather suspenders + brass buttons + neckerchief
    ctx.fillStyle = dna.secondaryColor;
    ctx.beginPath();
    ctx.moveTo(cx - 48, sY - 12);
    ctx.lineTo(cx, sY + 62);
    ctx.lineTo(cx + 48, sY - 12);
    ctx.closePath();
    ctx.fill();
    ctx.fillStyle = '#7E492D';
    ctx.strokeStyle = INK;
    ctx.lineWidth = 4.8;
    ctx.fillRect(cx - 56, sY - 10, 20, 290);
    ctx.strokeRect(cx - 56, sY - 10, 20, 290);
    ctx.fillRect(cx + 36, sY - 10, 20, 290);
    ctx.strokeRect(cx + 36, sY - 10, 20, 290);
    // Neckerchief
    ctx.fillStyle = dna.accentColor;
    ctx.beginPath();
    ctx.moveTo(cx - 42, sY - 16);
    ctx.quadraticCurveTo(cx, sY - 2, cx + 42, sY - 16);
    ctx.quadraticCurveTo(cx + 26, sY + 26, cx, sY + 56);
    ctx.quadraticCurveTo(cx - 26, sY + 26, cx - 42, sY - 16);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
  } else {
    // casual_street: modern layered jacket over tee + collar zip/stripes
    ctx.fillStyle = dna.secondaryColor;
    ctx.fillRect(cx - 32, sY - 12, 64, 300);
    ctx.strokeStyle = INK;
    ctx.lineWidth = 5;
    ctx.strokeRect(cx - 32, sY - 12, 64, 300);
    ctx.fillStyle = dna.accentColor;
    ctx.fillRect(cx - 24, sY + 64, 48, 22);
  }

  // Curved organic right-side form shadow + delicate ink hatch (never flat 50/50 split!)
  const rightCurveShade = ctx.createLinearGradient(cx + tW * 0.25, sY + 80, cx + tW + 10, sY + 140);
  rightCurveShade.addColorStop(0.0, 'rgba(30, 18, 42, 0.0)');
  rightCurveShade.addColorStop(0.6, 'rgba(30, 18, 42, 0.22)');
  rightCurveShade.addColorStop(1.0, 'rgba(26, 16, 38, 0.48)');
  ctx.fillStyle = rightCurveShade;
  ctx.beginPath();
  ctx.moveTo(cx + tW * 0.36, sY - 20);
  ctx.quadraticCurveTo(cx + tW * 0.2, sY + 160, cx + tW * 0.44, buildMetrics.hemY + 20);
  ctx.lineTo(cx + tW + 30, buildMetrics.hemY + 20);
  ctx.lineTo(cx + tW + 30, sY - 20);
  ctx.closePath();
  ctx.fill();
  drawInkHatch(ctx, cx + tW * 0.35, sY + 50, tW * 0.72, 240, 15, 0.14);

  // Warm rim-light highlight painted cleanly along left shoulder & torso contour!
  const leftRim = ctx.createLinearGradient(cx - tW - 4, sY + 110, cx - tW + 42, sY + 110);
  leftRim.addColorStop(0.0, hexToRgba(rimColor, 0.86));
  leftRim.addColorStop(0.45, hexToRgba(rimColor, 0.26));
  leftRim.addColorStop(1.0, hexToRgba(rimColor, 0.0));
  ctx.fillStyle = leftRim;
  ctx.fillRect(cx - tW - 8, sY - 12, 54, 340);

  ctx.restore();

  // Re-stroke bold ink outline of torso
  ctx.strokeStyle = INK;
  ctx.lineWidth = 6.6;
  traceTorso();
  ctx.stroke();

  // Buttons for suit / vest
  if (dna.outfitStyle === 'modern_suit' || dna.outfitStyle === 'worker_vest') {
    const xs = dna.outfitStyle === 'modern_suit' ? [cx - 34, cx + 34] : [cx - 12];
    for (const by of [sY + 122, sY + 174, sY + 224]) {
      for (const bx of xs) {
        ctx.fillStyle = '#EBB856';
        ctx.beginPath();
        ctx.arc(bx, by, 7.5, 0, Math.PI * 2);
        ctx.fill();
        ctx.lineWidth = 3.5;
        ctx.stroke();
      }
    }
    ctx.lineWidth = 6.6;
  }

  // Front held prop in neutral/smug pose (if not pointing/furious/celebrating)
  if ((pose === 'neutral' || pose === 'smug') && dna.heldProp !== 'none') {
    if (dna.heldProp === 'blueprint') {
      drawHeldPropInHand(ctx, 'blueprint', cx - 6, sY + 148, dna.accentColor, rimColor);
      ctx.fillStyle = dna.skinTone;
      ctx.strokeStyle = INK;
      ctx.lineWidth = 5.4;
      for (const hx of [cx - 88, cx + 82]) {
        ctx.beginPath();
        ctx.ellipse(hx, sY + 144, 22, 18, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
      }
    } else {
      drawHeldPropInHand(
        ctx,
        dna.heldProp,
        cx - tW - 22,
        sY + 126,
        dna.accentColor,
        rimColor
      );
    }
  }

  // --- 4. NECK & EXPRESSIVE HEAD WITH WARM RIM LIGHT ---
  ctx.fillStyle = shadeHex(dna.skinTone, 0.92);
  ctx.strokeStyle = INK;
  ctx.lineWidth = 6.2;
  const neckTopY = hY + buildMetrics.headRy - 36;
  const neckHeight = Math.max(76, sY - neckTopY + 18);
  drawRoundedRect(ctx, cx - 28, neckTopY, 56, neckHeight, 14);
  ctx.fill();
  ctx.stroke();

  const hRx = buildMetrics.headRx;
  const hRy = buildMetrics.headRy;

  // Ears
  for (const [ex, isLit] of [
    [cx - hRx - 4, true],
    [cx + hRx + 4, false],
  ] as const) {
    ctx.fillStyle = isFurious
      ? isLit
        ? '#C84266'
        : '#963054'
      : isLit
        ? dna.skinTone
        : shadeHex(dna.skinTone, 0.9);
    ctx.beginPath();
    ctx.ellipse(ex, hY + 6, 18, 24, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
  }

  const traceHead = () => {
    ctx.beginPath();
    ctx.moveTo(cx - hRx, hY - 26);
    ctx.quadraticCurveTo(cx - hRx, hY + hRy, cx, hY + hRy + 6);
    ctx.quadraticCurveTo(cx + hRx, hY + hRy, cx + hRx, hY - 26);
    ctx.quadraticCurveTo(cx + hRx, hY - hRy, cx, hY - hRy);
    ctx.quadraticCurveTo(cx - hRx, hY - hRy, cx - hRx, hY - 26);
    ctx.closePath();
  };

  if (isFurious) {
    const furyGrad = ctx.createLinearGradient(0, hY - hRy, 0, hY + hRy);
    furyGrad.addColorStop(0.0, '#6F2A84');
    furyGrad.addColorStop(0.46, '#B83358');
    furyGrad.addColorStop(1.0, '#DE5E54');
    ctx.fillStyle = furyGrad;
  } else if (isTerrified) {
    // Drained cold bluish-pale horrified face gradient!
    const paleGrad = ctx.createLinearGradient(0, hY - hRy, 0, hY + hRy);
    paleGrad.addColorStop(0.0, '#9EB0CC');
    paleGrad.addColorStop(0.45, '#D8E3F2');
    paleGrad.addColorStop(1.0, '#E8EEF5');
    ctx.fillStyle = paleGrad;
  } else {
    ctx.fillStyle = dna.skinTone;
  }
  traceHead();
  ctx.fill();

  // Soft curved face shading + warm rim-light crescent along left cheek!
  ctx.save();
  traceHead();
  ctx.clip();
  if (!isFurious && !isTerrified) {
    const cheekShadow = ctx.createRadialGradient(
      cx + hRx + 4,
      hY + 18,
      16,
      cx + hRx * 0.72,
      hY + 16,
      115
    );
    cheekShadow.addColorStop(0.0, 'rgba(116, 62, 86, 0.32)');
    cheekShadow.addColorStop(0.65, 'rgba(130, 72, 92, 0.14)');
    cheekShadow.addColorStop(1.0, 'rgba(130, 72, 92, 0.0)');
    ctx.fillStyle = cheekShadow;
    ctx.fillRect(cx - hRx - 10, hY - hRy - 10, hRx * 2 + 20, hRy * 2 + 20);

    // Subtle rosy cheek warmth
    ctx.fillStyle = 'rgba(232, 126, 102, 0.16)';
    ctx.beginPath();
    ctx.ellipse(cx - 50, hY + 40, 20, 10, 0, 0, Math.PI * 2);
    ctx.ellipse(cx + 50, hY + 40, 20, 10, 0, 0, Math.PI * 2);
    ctx.fill();
  }

  // Painted warm/scene rim light on left cheek & jaw
  const faceRim = ctx.createLinearGradient(cx - hRx, hY, cx - hRx + 48, hY);
  faceRim.addColorStop(0.0, hexToRgba(rimColor, 0.9));
  faceRim.addColorStop(0.45, hexToRgba(rimColor, 0.32));
  faceRim.addColorStop(1.0, hexToRgba(rimColor, 0.0));
  ctx.fillStyle = faceRim;
  ctx.fillRect(cx - hRx - 4, hY - hRy, 56, hRy * 2 + 12);
  ctx.restore();

  ctx.strokeStyle = INK;
  ctx.lineWidth = 6.6;
  traceHead();
  ctx.stroke();

  // --- 5. HAIR STYLE ---
  if (dna.hairStyle !== 'bald') {
    ctx.fillStyle = dna.hairColor;
    ctx.strokeStyle = INK;
    ctx.lineWidth = 6.2;

    if (dna.hairStyle === 'bun') {
      // Top knot / historical bun
      ctx.beginPath();
      ctx.arc(cx, hY - hRy - 20, 34, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    }

    if (dna.hairStyle === 'messy') {
      ctx.beginPath();
      ctx.moveTo(cx - hRx - 10, hY - 22);
      ctx.lineTo(cx - hRx - 16, hY - 68);
      ctx.lineTo(cx - 58, hY - hRy - 18);
      ctx.lineTo(cx - 24, hY - hRy + 4);
      ctx.lineTo(cx + 8, hY - hRy - 24);
      ctx.lineTo(cx + 46, hY - hRy + 2);
      ctx.lineTo(cx + hRx + 14, hY - 72);
      ctx.lineTo(cx + hRx + 8, hY - 20);
      ctx.quadraticCurveTo(cx, hY - 64, cx - hRx - 10, hY - 22);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    } else {
      // Clean stylized front hair silhouette
      ctx.beginPath();
      ctx.moveTo(cx - hRx - 6, hY - 12);
      ctx.quadraticCurveTo(cx - hRx - 6, hY - hRy - 14, cx, hY - hRy - 12);
      ctx.quadraticCurveTo(cx + hRx + 6, hY - hRy - 14, cx + hRx + 6, hY - 12);
      ctx.lineTo(cx + hRx - 8, hY - 38);
      ctx.quadraticCurveTo(cx + 30, hY - 66, cx - 12, hY - 42);
      ctx.quadraticCurveTo(cx - 48, hY - 62, cx - hRx + 8, hY - 34);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    }
  }

  // --- 6. HEADGEAR (Pops upward in furious_purple_steam!) ---
  const hatLift = isFurious ? -38 : 0;
  const hatTilt = isFurious ? -0.08 : 0.02;

  if (dna.headgear !== 'none' && dna.headgear !== 'hood' && dna.headgear !== 'glasses') {
    ctx.save();
    ctx.translate(cx, hY - hRy + 24 + hatLift);
    ctx.rotate(hatTilt);
    ctx.strokeStyle = INK;
    ctx.lineWidth = 6.2;

    if (dna.headgear === 'pith_helmet') {
      ctx.fillStyle = '#BC8C56';
      ctx.beginPath();
      ctx.moveTo(-104, 24);
      ctx.quadraticCurveTo(-84, -68, 0, -72);
      ctx.quadraticCurveTo(84, -68, 104, 24);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = '#4B2F26';
      ctx.fillRect(-98, 2, 196, 22);
      ctx.strokeRect(-98, 2, 196, 22);
      ctx.fillStyle = '#EBB95E';
      drawRoundedRect(ctx, -18, 1, 36, 24, 4);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = '#92673C';
      ctx.beginPath();
      ctx.moveTo(-134, 28);
      ctx.quadraticCurveTo(0, 6, 134, 30);
      ctx.quadraticCurveTo(0, 48, -134, 28);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    } else if (dna.headgear === 'bowler_hat') {
      ctx.fillStyle = '#2B2532';
      ctx.beginPath();
      ctx.arc(0, -4, 90, Math.PI, 0);
      ctx.lineTo(92, 20);
      ctx.lineTo(-92, 20);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = dna.accentColor || '#8C2D3E';
      ctx.fillRect(-91, 2, 182, 19);
      ctx.strokeRect(-91, 2, 182, 19);
      ctx.fillStyle = '#241F2A';
      ctx.beginPath();
      ctx.moveTo(-122, 18);
      ctx.quadraticCurveTo(0, 34, 122, 18);
      ctx.quadraticCurveTo(130, 30, 112, 34);
      ctx.quadraticCurveTo(0, 46, -112, 34);
      ctx.quadraticCurveTo(-130, 30, -122, 18);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    } else if (dna.headgear === 'crown_turban') {
      // Vietnamese Imperial Khăn Đóng / Quan Mão (Golden/Crimson wrapped turban + jade crest!)
      ctx.fillStyle = dna.accentColor || '#C83B2E';
      drawRoundedRect(ctx, -98, -28, 196, 54, 24);
      ctx.fill();
      ctx.stroke();
      // Wrapped silk folds
      ctx.strokeStyle = '#F2C75C';
      ctx.lineWidth = 4.5;
      ctx.beginPath();
      ctx.moveTo(-88, -12);
      ctx.quadraticCurveTo(0, -2, 88, -12);
      ctx.moveTo(-88, 6);
      ctx.quadraticCurveTo(0, 16, 88, 6);
      ctx.stroke();
      // Central imperial gold/jade crest
      ctx.strokeStyle = INK;
      ctx.lineWidth = 5.5;
      ctx.fillStyle = '#F4C95D';
      ctx.beginPath();
      ctx.moveTo(0, -68);
      ctx.lineTo(28, -24);
      ctx.lineTo(0, 14);
      ctx.lineTo(-28, -24);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = '#28A88B';
      ctx.beginPath();
      ctx.arc(0, -24, 10, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    } else if (dna.headgear === 'cap') {
      ctx.fillStyle = dna.accentColor || '#2C5E9E';
      ctx.beginPath();
      ctx.arc(0, 18, 92, Math.PI, 0);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = shadeHex(dna.accentColor || '#2C5E9E', 0.78);
      ctx.beginPath();
      ctx.moveTo(-94, 18);
      ctx.lineTo(126, 22);
      ctx.quadraticCurveTo(132, 36, 98, 38);
      ctx.lineTo(-92, 26);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    } else if (dna.headgear === 'astronaut_visor') {
      // Translucent futuristic helmet dome rim around head
      ctx.restore();
      ctx.save();
      ctx.strokeStyle = '#E8F2FC';
      ctx.lineWidth = 14;
      ctx.beginPath();
      ctx.arc(cx, hY - 2, hRx + 26, 0, Math.PI * 2);
      ctx.stroke();
      ctx.strokeStyle = INK;
      ctx.lineWidth = 6;
      ctx.beginPath();
      ctx.arc(cx, hY - 2, hRx + 33, 0, Math.PI * 2);
      ctx.stroke();
      ctx.beginPath();
      ctx.arc(cx, hY - 2, hRx + 19, 0, Math.PI * 2);
      ctx.stroke();
      // Soft cyan glass reflection arc
      ctx.strokeStyle = 'rgba(128, 240, 255, 0.65)';
      ctx.lineWidth = 8;
      ctx.beginPath();
      ctx.arc(cx, hY - 2, hRx + 10, Math.PI * 1.1, Math.PI * 1.48);
      ctx.stroke();
      // Antenna pod on helmet right side
      ctx.fillStyle = dna.accentColor || '#FF7B42';
      ctx.strokeStyle = INK;
      ctx.lineWidth = 5;
      drawRoundedRect(ctx, cx + hRx + 24, hY - 22, 20, 44, 7);
      ctx.fill();
      ctx.stroke();
      ctx.restore();
      ctx.save();
    }

    if (dna.headgear !== 'astronaut_visor') {
      ctx.restore();
    }
  }

  // --- 7. EXPRESSIVE STYLIZED OVAL EYES (WITH DETERMINISTIC BLINKS & DIRECTIONAL GAZE), BROWS, GLASSES, FACIAL HAIR & MOUTH ---
  const eyeY = hY + 4;
  const eyeSpread = Math.round(hRx * 0.42);
  let glanceX = isPointing ? 5.5 : isThinking ? 5.0 : isSmug ? 4.0 : 1.0;
  let glanceY = isThinking ? -4.5 : 1.0;
  if (gazeTarget === 'left') {
    glanceX = -7.0;
    glanceY = 0.8;
  } else if (gazeTarget === 'right') {
    glanceX = 7.0;
    glanceY = 0.8;
  } else if (gazeTarget === 'prop') {
    glanceX = 5.5;
    glanceY = 5.2;
  } else if (gazeTarget === 'down') {
    glanceX = 0.0;
    glanceY = 6.8;
  } else if (gazeTarget === 'camera') {
    glanceX = isPointing ? 3.0 : 0.0;
    glanceY = 0.5;
  }

  const drawEye = (ex: number) => {
    const rx = isFurious ? 22 : 18;
    const ry = isShocked ? 24 : isFurious ? 22 : 20;

    // Crisp deterministic periodic eye-blink (skip blink only on terrified wide-stare)
    if (blinkClosed && !isTerrified && !isShocked) {
      ctx.fillStyle = shadeHex(dna.skinTone, 0.94);
      ctx.beginPath();
      ctx.ellipse(ex, eyeY, rx, ry * 0.55, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = INK;
      ctx.lineWidth = 5.6;
      ctx.beginPath();
      ctx.moveTo(ex - rx - 1, eyeY + 1);
      ctx.quadraticCurveTo(ex, eyeY + 11, ex + rx + 1, eyeY + 1);
      ctx.stroke();
      return;
    }

    ctx.fillStyle = isFurious ? '#FFF7D6' : '#FFFDF8';
    ctx.strokeStyle = INK;
    ctx.lineWidth = 4.5;
    ctx.beginPath();
    ctx.ellipse(ex, eyeY, rx, ry, 0, 0, Math.PI * 2);
    ctx.fill();

    ctx.save();
    ctx.beginPath();
    ctx.ellipse(ex, eyeY, rx, ry, 0, 0, Math.PI * 2);
    ctx.clip();
    ctx.fillStyle = 'rgba(130, 112, 134, 0.2)';
    ctx.fillRect(ex - rx - 2, eyeY - ry - 2, rx * 2 + 4, 9);

    const px = ex + glanceX;
    const py = eyeY + glanceY;
    const irisRx = isShocked || isFurious ? 7.2 : 10.6;
    const irisRy = isShocked || isFurious ? 8.2 : 12.6;
    // Layered hand-painted iris ring gradient + crisp catchlights for close-up & extreme_eyes fidelity!
    const irisGrad = ctx.createRadialGradient(px - 2, py - 2, 1.5, px, py, irisRy + 1);
    irisGrad.addColorStop(0.0, isFurious ? '#C63D28' : '#6E4A3A');
    irisGrad.addColorStop(0.65, isFurious ? '#7A1C1C' : '#452C24');
    irisGrad.addColorStop(1.0, '#22171B');
    ctx.fillStyle = irisGrad;
    ctx.beginPath();
    ctx.ellipse(px, py, irisRx, irisRy, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = '#141016';
    ctx.beginPath();
    ctx.ellipse(px, py + 0.5, isShocked || isFurious ? 4.2 : 5.8, isShocked || isFurious ? 4.8 : 7.2, 0, 0, Math.PI * 2);
    ctx.fill();
    // Primary + secondary specular catchlights
    ctx.fillStyle = '#FFFDF5';
    ctx.beginPath();
    ctx.arc(px - 3.4, py - 4.0, 3.3, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = hexToRgba(rimColor, 0.85);
    ctx.beginPath();
    ctx.arc(px + 2.8, py + 3.4, 1.6, 0, Math.PI * 2);
    ctx.fill();

    if (isSmug) {
      ctx.fillStyle = shadeHex(dna.skinTone, 0.96);
      ctx.fillRect(ex - rx - 4, eyeY - ry - 4, rx * 2 + 8, 21);
      ctx.strokeStyle = INK;
      ctx.lineWidth = 5.5;
      ctx.beginPath();
      ctx.moveTo(ex - rx - 2, eyeY - 3);
      ctx.quadraticCurveTo(ex, eyeY - 1, ex + rx + 2, eyeY - 4);
      ctx.stroke();
    } else if (!isShocked && !isFurious) {
      ctx.fillStyle = shadeHex(dna.skinTone, 0.98);
      ctx.fillRect(ex - rx - 4, eyeY - ry - 4, rx * 2 + 8, 9);
      ctx.strokeStyle = INK;
      ctx.lineWidth = 5.8;
      ctx.beginPath();
      ctx.moveTo(ex - rx - 2, eyeY - 11);
      ctx.quadraticCurveTo(ex, eyeY - 16, ex + rx + 2, eyeY - 11);
      ctx.stroke();
    }
    ctx.restore();

    ctx.strokeStyle = INK;
    ctx.lineWidth = 4.2 * (opts.inkScale ?? 1.0);
    ctx.beginPath();
    ctx.ellipse(ex, eyeY, rx, ry, 0, 0, Math.PI * 2);
    ctx.stroke();
    // Subtle hand-inked upper lash accent & lower lid crease (reads crisply on closeup_face & extreme_eyes!)
    ctx.lineWidth = 5.4 * (opts.inkScale ?? 1.0);
    ctx.beginPath();
    ctx.arc(ex, eyeY, rx + 0.5, Math.PI * 1.12, Math.PI * 1.88);
    ctx.stroke();
  };

  drawEye(cx - eyeSpread);
  drawEye(cx + eyeSpread);

  // Subtle painted nose-bridge shadow & collar/neck form crease for close-up depth
  ctx.fillStyle = 'rgba(72, 46, 56, 0.14)';
  ctx.beginPath();
  ctx.moveTo(cx - 2, eyeY + 8);
  ctx.quadraticCurveTo(cx + 12, eyeY + 24, cx + 4, eyeY + 38);
  ctx.quadraticCurveTo(cx - 4, eyeY + 26, cx - 2, eyeY + 8);
  ctx.closePath();
  ctx.fill();

  // Glasses headgear overlay
  if (dna.headgear === 'glasses') {
    ctx.strokeStyle = '#1F1B24';
    ctx.lineWidth = 5.2;
    ctx.fillStyle = 'rgba(180, 232, 255, 0.22)';
    for (const gx of [cx - eyeSpread, cx + eyeSpread]) {
      drawRoundedRect(ctx, gx - 26, eyeY - 22, 52, 42, 11);
      ctx.fill();
      ctx.stroke();
    }
    ctx.beginPath();
    ctx.moveTo(cx - eyeSpread + 26, eyeY - 4);
    ctx.lineTo(cx + eyeSpread - 26, eyeY - 4);
    ctx.stroke();
  }

  // Terrified / Horror tense dark under-eye dread shadows
  if (isTerrified || (isSeriousTone && (isWorried || isShocked || isThinking))) {
    ctx.strokeStyle = 'rgba(28, 34, 66, 0.58)';
    ctx.lineWidth = 3.6;
    for (const ex of [cx - eyeSpread, cx + eyeSpread]) {
      ctx.beginPath();
      ctx.arc(ex, eyeY + 14, 15, 0.2, Math.PI - 0.2);
      ctx.stroke();
    }
    if (isTerrified) {
      ctx.strokeStyle = '#9ED8FF';
      ctx.lineWidth = 4.2;
      for (const sgn of [-1, 1]) {
        ctx.beginPath();
        ctx.moveTo(cx + sgn * (hRx + 24), hY - 62);
        ctx.lineTo(cx + sgn * (hRx + 36), hY - 34);
        ctx.lineTo(cx + sgn * (hRx + 22), hY - 8);
        ctx.stroke();
      }
    }
  }

  // Expressive Eyebrows (furrowed & serious in horror/noir — never goofy!)
  ctx.strokeStyle = dna.hairColor;
  ctx.lineWidth = isFurious ? 12 : 8;
  ctx.beginPath();
  if (isFurious) {
    ctx.moveTo(cx - eyeSpread - 28, eyeY - 34);
    ctx.lineTo(cx - 8, eyeY - 8);
    ctx.moveTo(cx + eyeSpread + 28, eyeY - 34);
    ctx.lineTo(cx + 8, eyeY - 8);
  } else if (isWorried || (isSeriousTone && (isThinking || pose === 'neutral' || isExplaining))) {
    ctx.moveTo(cx - eyeSpread - 24, eyeY - 22);
    ctx.quadraticCurveTo(cx - eyeSpread, eyeY - 32, cx - 10, eyeY - 34);
    ctx.moveTo(cx + eyeSpread + 24, eyeY - 22);
    ctx.quadraticCurveTo(cx + eyeSpread, eyeY - 32, cx + 10, eyeY - 34);
  } else if (isSmug || isThinking) {
    ctx.moveTo(cx - eyeSpread - 24, eyeY - 28);
    ctx.lineTo(cx - eyeSpread + 22, eyeY - 24);
    ctx.moveTo(cx + eyeSpread - 22, eyeY - 30);
    ctx.quadraticCurveTo(cx + eyeSpread, eyeY - 46, cx + eyeSpread + 26, eyeY - 32);
  } else if (isShocked || isCelebrating || isExplaining) {
    ctx.moveTo(cx - eyeSpread - 24, eyeY - 32);
    ctx.quadraticCurveTo(cx - eyeSpread, eyeY - 46, cx - eyeSpread + 22, eyeY - 34);
    ctx.moveTo(cx + eyeSpread - 22, eyeY - 34);
    ctx.quadraticCurveTo(cx + eyeSpread, eyeY - 46, cx + eyeSpread + 24, eyeY - 32);
  } else {
    ctx.moveTo(cx - eyeSpread - 22, eyeY - 28);
    ctx.quadraticCurveTo(cx - eyeSpread, eyeY - 36, cx - eyeSpread + 20, eyeY - 30);
    ctx.moveTo(cx + eyeSpread - 20, eyeY - 30);
    ctx.quadraticCurveTo(cx + eyeSpread, eyeY - 36, cx + eyeSpread + 22, eyeY - 28);
  }
  ctx.stroke();

  // Stylized cartoon nose
  ctx.strokeStyle = INK;
  ctx.lineWidth = 4.8;
  ctx.beginPath();
  ctx.moveTo(cx, eyeY + 12);
  ctx.quadraticCurveTo(cx + 9, eyeY + 28, cx + 6, eyeY + 36);
  ctx.quadraticCurveTo(cx - 2, eyeY + 38, cx - 7, eyeY + 35);
  ctx.stroke();

  // Facial hair: beard / stubble beneath mouth
  if (dna.facialHair === 'beard') {
    ctx.fillStyle = dna.hairColor;
    ctx.strokeStyle = INK;
    ctx.lineWidth = 5.5;
    ctx.beginPath();
    ctx.moveTo(cx - hRx + 14, hY + 38);
    ctx.quadraticCurveTo(cx - hRx + 10, hY + hRy + 42, cx, hY + hRy + 52);
    ctx.quadraticCurveTo(cx + hRx - 10, hY + hRy + 42, cx + hRx - 14, hY + 38);
    ctx.quadraticCurveTo(cx, hY + 52, cx - hRx + 14, hY + 38);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
  } else if (dna.facialHair === 'stubble') {
    ctx.fillStyle = 'rgba(42, 32, 38, 0.24)';
    ctx.beginPath();
    ctx.ellipse(cx, hY + 72, hRx * 0.72, 36, 0, 0, Math.PI);
    ctx.fill();
  }

  // Snappy viseme mouth (strictly lip-sync gated: 100% CLOSED during narrator VO, 5-shape visemes during dialogue!)
  drawCartoonMouth(
    ctx,
    cx,
    hY + 66,
    viseme,
    pose,
    isFurious ? 1.12 : 1.0,
    toneMode,
    isSpeakingDialogue
  );

  // Mustache (drawn over top of mouth/beard)
  if (dna.facialHair === 'mustache' || dna.facialHair === 'beard') {
    ctx.fillStyle = dna.hairColor;
    ctx.strokeStyle = INK;
    ctx.lineWidth = 5.5;
    ctx.beginPath();
    ctx.moveTo(cx, hY + 42);
    ctx.quadraticCurveTo(cx - 38, hY + 34, cx - 74, hY + 56);
    ctx.quadraticCurveTo(cx - 48, hY + 74, cx, hY + 58);
    ctx.quadraticCurveTo(cx + 48, hY + 74, cx + 74, hY + 56);
    ctx.quadraticCurveTo(cx + 38, hY + 34, cx, hY + 42);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
  }

  // Comic expression accents (Sweat drops, Fury vein, Thinking bubbles)
  if (isFurious) {
    ctx.strokeStyle = '#FFD5E5';
    ctx.lineWidth = 5;
    const vx = cx + hRx * 0.55;
    const vy = hY - hRy * 0.52;
    for (const [dx1, dy1, dx2, dy2] of [
      [-12, -16, -4, -4],
      [12, -16, 4, -4],
      [-12, 16, -4, 4],
      [12, 16, 4, 4],
    ]) {
      ctx.beginPath();
      ctx.moveTo(vx + dx1, vy + dy1);
      ctx.lineTo(vx + dx2, vy + dy2);
      ctx.stroke();
    }
  } else if (isShocked || isWorried) {
    ctx.fillStyle = '#8AD8FF';
    ctx.strokeStyle = INK;
    ctx.lineWidth = 4.8;
    const sx = cx + hRx + 12;
    const sy = hY - 38;
    ctx.beginPath();
    ctx.moveTo(sx, sy);
    ctx.quadraticCurveTo(sx + 18, sy + 32, sx, sy + 42);
    ctx.quadraticCurveTo(sx - 18, sy + 32, sx, sy);
    ctx.fill();
    ctx.stroke();
  } else if (isThinking && !isSeriousTone) {
    // Only draw comic thought bubbles in non-horror / light explainer tones!
    // In horror/noir, `thinking` relies purely on furrowed brows & tense expression (ZERO comic bubbles!).
    ctx.fillStyle = '#FFFDF5';
    ctx.strokeStyle = INK;
    ctx.lineWidth = 4.5;
    for (const [bx, by, br] of [
      [cx + hRx + 22, hY - 56, 10],
      [cx + hRx + 44, hY - 82, 15],
      [cx + hRx + 68, hY - 114, 20],
    ]) {
      ctx.beginPath();
      ctx.arc(bx, by, br, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    }
  }

  ctx.restore();
}

/**
 * Generates a crisp PNG data URL portrait for the Web UI Character Cast Sheet.
 */
export function renderCharacterPortraitDataURL(
  dna: CharacterDNASpec,
  pose: CharacterPose = 'neutral'
): string {
  const full = document.createElement('canvas');
  full.width = TEX_W;
  full.height = TEX_H;
  const fctx = full.getContext('2d')!;
  renderCharacterFromDNA(fctx, dna, pose, 'rest');

  // Crop upper portrait bust nicely for square Cast Sheet cards
  const out = document.createElement('canvas');
  out.width = 256;
  out.height = 256;
  const octx = out.getContext('2d')!;
  octx.drawImage(full, 36, 48, 440, 560, 12, 8, 232, 248);
  return out.toDataURL('image/png');
}

export class CutoutBillboardCharacter {
  public readonly id: string;
  public readonly dna: CharacterDNASpec;
  public readonly group: THREE.Group;
  public readonly billboardMesh: THREE.Mesh;
  public readonly shadowDecal: THREE.Mesh;

  private readonly canvas: HTMLCanvasElement;
  private readonly ctx: CanvasRenderingContext2D;
  private readonly texture: THREE.CanvasTexture;
  private readonly material: THREE.MeshBasicMaterial;
  private readonly depthMaterial: THREE.MeshDepthMaterial;
  private readonly shadowMat: THREE.MeshBasicMaterial;
  private readonly shadowTex: THREE.CanvasTexture;
  private readonly geometries: THREE.BufferGeometry[] = [];

  private currentPose: CharacterPose = 'neutral';
  private currentViseme: VisemeCode = 'rest';
  private currentToneMode: ActingToneMode = 'normal';
  private currentSpeaking = false;
  private currentGaze: GazeTarget = 'camera';
  private currentBlinkClosed = false;
  private currentInkScale = 1.0;
  private dirty = true;

  private readonly baseWidth: number;
  private readonly baseHeight: number;
  private readonly charSeed: number;
  private poseSwapTime = -99;

  constructor(
    specOrLegacyId: CharacterDNASpec | CharacterId,
    anchorPos: THREE.Vector3,
    heightMeters?: number
  ) {
    this.dna =
      typeof specOrLegacyId === 'string'
        ? LEGACY_PHASE_A_DNA[specOrLegacyId]
        : specOrLegacyId;
    this.id = this.dna.id;
    let seedAcc = 137;
    for (let i = 0; i < this.id.length; i++) {
      seedAcc = (seedAcc * 31 + this.id.charCodeAt(i)) % 9973;
    }
    this.charSeed = seedAcc;

    const defaultH =
      this.dna.bodyBuild === 'tall'
        ? 2.08
        : this.dna.bodyBuild === 'stocky'
          ? 2.02
          : this.dna.bodyBuild === 'slim'
            ? 1.84
            : 1.92;
    this.baseHeight = heightMeters ?? defaultH;
    this.baseWidth = this.baseHeight * (TEX_W / TEX_H);

    this.group = new THREE.Group();
    this.group.name = `CutoutCharacter_${this.id}`;
    this.group.position.copy(anchorPos);

    this.canvas = document.createElement('canvas');
    this.canvas.width = Math.round(TEX_W * TEX_SCALE);
    this.canvas.height = Math.round(TEX_H * TEX_SCALE);
    this.ctx = this.canvas.getContext('2d')!;

    this.texture = new THREE.CanvasTexture(this.canvas);
    this.texture.colorSpace = THREE.SRGBColorSpace;
    this.texture.minFilter = THREE.LinearMipmapLinearFilter;
    this.texture.magFilter = THREE.LinearFilter;
    this.texture.anisotropy = 4;

    const isGhost = this.dna.entityType === 'ghost_apparition';
    this.material = new THREE.MeshBasicMaterial({
      map: this.texture,
      alphaTest: isGhost ? 0.06 : 0.5,
      transparent: isGhost,
      opacity: isGhost ? 0.8 : 1.0,
      depthWrite: !isGhost,
      depthTest: true,
      side: THREE.DoubleSide,
    });

    this.depthMaterial = new THREE.MeshDepthMaterial({
      depthPacking: THREE.RGBADepthPacking,
      map: this.texture,
      alphaTest: 0.5,
    });

    const planeGeo = new THREE.PlaneGeometry(this.baseWidth, this.baseHeight);
    planeGeo.translate(0, this.baseHeight * 0.5 - 0.04, 0);
    this.geometries.push(planeGeo);

    this.billboardMesh = new THREE.Mesh(planeGeo, this.material);
    this.billboardMesh.castShadow = true;
    this.billboardMesh.receiveShadow = false;
    this.billboardMesh.customDepthMaterial = this.depthMaterial;
    // Render cleanly after background architecture/volumetric shafts so zero window bars ever bleed through!
    this.billboardMesh.renderOrder = isGhost ? 25 : 15;
    this.group.add(this.billboardMesh);

    const shCanvas = document.createElement('canvas');
    shCanvas.width = 128;
    shCanvas.height = 128;
    const sctx = shCanvas.getContext('2d')!;
    const sgrad = sctx.createRadialGradient(64, 64, 8, 64, 64, 60);
    sgrad.addColorStop(0.0, 'rgba(38, 31, 66, 0.78)');
    sgrad.addColorStop(0.55, 'rgba(42, 34, 74, 0.38)');
    sgrad.addColorStop(1.0, 'rgba(42, 34, 74, 0.0)');
    sctx.fillStyle = sgrad;
    sctx.fillRect(0, 0, 128, 128);
    this.shadowTex = new THREE.CanvasTexture(shCanvas);
    this.shadowTex.colorSpace = THREE.SRGBColorSpace;

    this.shadowMat = new THREE.MeshBasicMaterial({
      map: this.shadowTex,
      transparent: true,
      depthWrite: false,
      polygonOffset: true,
      polygonOffsetFactor: -2,
      polygonOffsetUnits: -2,
    });

    const shadowGeo = new THREE.PlaneGeometry(this.baseWidth * 1.15, this.baseWidth * 0.72);
    shadowGeo.rotateX(-Math.PI / 2);
    this.geometries.push(shadowGeo);
    this.shadowDecal = new THREE.Mesh(shadowGeo, this.shadowMat);
    this.shadowDecal.position.y = 0.025;
    this.group.add(this.shadowDecal);

    this.redrawIfDirty();
  }

  public setState(
    pose: CharacterPose,
    viseme: VisemeCode,
    timeSec: number,
    toneOrOptions: ActingToneMode | CharacterActingOptions = 'normal'
  ): void {
    const opts: CharacterActingOptions =
      typeof toneOrOptions === 'string' ? { toneMode: toneOrOptions } : toneOrOptions;
    const toneMode: ActingToneMode = opts.toneMode ?? 'normal';
    const isSpeaking = Boolean(opts.isSpeakingDialogue);
    const gazeTarget: GazeTarget = opts.gazeTarget ?? 'camera';
    const inkScale = opts.inkScale ?? 1.0;

    // Deterministic periodic eye-blink (~3.6s–4.8s period, 0.13s crisp blink — ZERO Math.random!)
    const blinkPeriod = 3.6 + (this.charSeed % 5) * 0.28;
    const blinkPhase = ((timeSec + (this.charSeed % 17) * 0.23) % blinkPeriod + blinkPeriod) % blinkPeriod;
    const autoBlink = blinkPhase < 0.13 && pose !== 'terrified_pale' && pose !== 'shocked_sweat';
    const blinkClosed = opts.blinkClosed !== undefined ? opts.blinkClosed : autoBlink;

    // Hard lip-sync gate enforcement at the character controller level too!
    const effectiveViseme: VisemeCode = isSpeaking ? viseme : 'rest';

    if (toneMode !== this.currentToneMode) {
      this.currentToneMode = toneMode;
      this.dirty = true;
    }
    if (pose !== this.currentPose) {
      this.currentPose = pose;
      this.poseSwapTime = timeSec;
      this.dirty = true;
    }
    if (isSpeaking !== this.currentSpeaking) {
      this.currentSpeaking = isSpeaking;
      if (isSpeaking) {
        // Subtle 2-frame beat anticipation pop right as dialogue begins!
        this.poseSwapTime = timeSec;
      }
      this.dirty = true;
    }
    if (effectiveViseme !== this.currentViseme) {
      this.currentViseme = effectiveViseme;
      this.dirty = true;
    }
    if (gazeTarget !== this.currentGaze) {
      this.currentGaze = gazeTarget;
      this.dirty = true;
    }
    if (blinkClosed !== this.currentBlinkClosed) {
      this.currentBlinkClosed = blinkClosed;
      this.dirty = true;
    }
    if (Math.abs(inkScale - this.currentInkScale) > 0.04) {
      this.currentInkScale = inkScale;
      this.dirty = true;
    }
    this.redrawIfDirty();

    // Snappy 2-frame squash-and-stretch pop + anticipation settle ONLY on explicit pose/dialogue beats (ZERO idle wobble!)
    const dt = timeSec - this.poseSwapTime;
    let sx = 1.0;
    let sy = 1.0;
    let shiftX = 0.0;
    if (dt >= 0 && dt < 0.14) {
      const u = dt / 0.14;
      if (u < 0.36) {
        // 2-frame squash anticipation
        const k = Math.sin((u / 0.36) * Math.PI);
        sx = 1.0 + 0.062 * k;
        sy = 1.0 - 0.052 * k;
        shiftX = (this.charSeed % 2 === 0 ? 1 : -1) * 0.014 * k;
      } else {
        // Crisp vertical stretch overshoot -> settle
        const k = Math.sin(((u - 0.36) / 0.64) * Math.PI);
        sx = 1.0 - 0.028 * k;
        sy = 1.0 + 0.048 * k;
      }
    }

    // Subtle deterministic fear micro-tremble ONLY in terrified_pale horror pose
    if (pose === 'terrified_pale' && (toneMode === 'horror' || toneMode === 'noir')) {
      shiftX += Math.sin(timeSec * 46.0 + this.charSeed) * 0.009;
    }

    this.billboardMesh.scale.set(sx, sy, 1);
    this.billboardMesh.position.x = shiftX;
  }

  public updateBillboardAndLight(cameraPos: THREE.Vector3, lightTint: THREE.Color): void {
    const dx = cameraPos.x - this.group.position.x;
    const dz = cameraPos.z - this.group.position.z;
    this.billboardMesh.rotation.y = Math.atan2(dx, dz);
    this.material.color.copy(lightTint);
  }

  private redrawIfDirty(): void {
    if (!this.dirty) return;
    this.ctx.setTransform(TEX_SCALE, 0, 0, TEX_SCALE, 0, 0);
    renderCharacterFromDNA(this.ctx, this.dna, this.currentPose, this.currentViseme, {
      toneMode: this.currentToneMode,
      isSpeakingDialogue: this.currentSpeaking,
      gazeTarget: this.currentGaze,
      blinkClosed: this.currentBlinkClosed,
      inkScale: this.currentInkScale,
    });
    this.ctx.setTransform(1, 0, 0, 1, 0, 0);
    this.texture.needsUpdate = true;
    this.dirty = false;
  }

  public getEyeHeightMeters(): number {
    // Eyes are drawn at y ≈ 256/1024 from top (75% of character height above ground anchor)
    return this.baseHeight * 0.745;
  }

  public dispose(): void {
    for (const g of this.geometries) g.dispose();
    this.material.dispose();
    this.depthMaterial.dispose();
    this.shadowMat.dispose();
    this.texture.dispose();
    this.shadowTex.dispose();
  }
}
