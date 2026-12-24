/**
 * Shared 2-Layer Text System (Kinetic Subtitles + Fixed Glassmorphism Explainer Overlays)
 * AND Real Dynamic VFX & Beat Transition Engine (`frontend/src/engine3d/overlaysAndMoodV7.ts`).
 *
 * Used identically by BOTH 3D V7 (`EngineV7Runtime.ts`) AND 2D (`RickClipsEngineV2.ts`).
 * Guarantees:
 *   1. ZERO `"ĐIỂM NỔI BẬT"` trash: skips any overlay with `enabled === false` or empty headline/value.
 *   2. Full `headline` + word-wrapped `subtext` inside auto-sized cards (never clipped/missing).
 *   3. Signed `stat_counter` parser (`"-21% ÁP SUẤT"`, `"45% VỎ TRÁI ĐẤT"`, `"+150%"`) animates smoothly
 *      from `0` to target signed value (NEVER stuck at `0`!), plus renders `subtext` below.
 *   4. Visibly unmistakable Dynamic VFX layers (`uv_rays`, `sun_burn`, `pressure_wave`, `dust_crumble`,
 *      `vapor_rise`, `speed_lines_soft`, `freeze_desaturate`, `vignette_focus`) + real transitions
 *      (`whip_pan`, `light_flash`, `zoom_through`, `hard_cut`).
 */

import { INK_HEX, LOOK_DEV_PALETTES, resolveLookDevMood } from './toonMaterials';

export interface ExplainerOverlaySpec {
  enabled?: boolean;
  type: 'stat_counter' | 'callout_badge' | 'definition_card' | 'chapter_stamp';
  headline?: string;
  label?: string;
  value?: number | string | null;
  displayValue?: string | null;
  unit?: string;
  suffixText?: string;
  term?: string;
  subtext?: string;
  description?: string;
  accentColor?: string;
  position?: 'top_center' | 'top_left' | 'top_right' | string;
  enterNorm?: number;
  exitNorm?: number;
}

export interface MoodVfxSpec {
  kenBurns?: number;
  breathing?: number;
  microShakeSec?: number;
  freezeSec?: number;
  desaturate?: number;
  vignette?: number;
  bokehOpacity?: number;
  softGlow?: number;
  transitionFlashSec?: number;
  effects?: string[];
}

function easeOutCubic(x: number): number {
  const t = Math.max(0, Math.min(1, x));
  return 1 - Math.pow(1 - t, 3);
}

function formatNumberWithCommas(val: number, decimals = 0, preserveCalendarYears = false): string {
  if (!Number.isFinite(val)) return '0';
  const sign = val < 0 ? '-' : '';
  const absV = Math.abs(val);
  if (decimals > 0) {
    return `${sign}${absV.toFixed(decimals)}`;
  }
  const rounded = Math.round(absV);
  if (rounded >= 1000 && !preserveCalendarYears) {
    return `${sign}${rounded.toLocaleString('en-US')}`;
  }
  return `${sign}${rounded}`;
}

interface ParsedStat {
  hasNumber: boolean;
  prefix: string;
  targetNum: number;
  decimals: number;
  unit: string;
  suffixText: string;
}

/**
 * Parses signed stat strings (`"-21% ÁP SUẤT"`, `"45% VỎ TRÁI ĐẤT"`, `"+150%"`, `"2,260 J"`)
 * cleanly so negative numbers and unit-suffixed headlines animate smoothly instead of sticking at `0`!
 */
export function parseSignedStat(ov: ExplainerOverlaySpec): ParsedStat {
  const rawHeadline = String(ov.headline || ov.label || ov.term || '').trim();
  const explicitUnit = String(ov.unit || '').trim();
  const explicitSuffix = String(ov.suffixText || '').trim();

  if (typeof ov.value === 'number' && Number.isFinite(ov.value)) {
    const dec = Math.abs(ov.value - Math.round(ov.value)) > 0.01 ? 1 : 0;
    // Extract extra suffix label from headline if headline contains more than the number
    let suffix = explicitSuffix;
    if (!suffix && rawHeadline) {
      const stripped = rawHeadline
        .replace(/[+\-−]?\s*\d[\d.,]*\s*(%|°c|°f|atm|km\/h|m\/s|tỷ|tỉ|triệu|nghìn|ngàn|tấn|mét|km|cm|mm|kg|m|g|j|s|giây|phút|giờ|năm|lần)?/i, '')
        .trim();
      if (stripped && stripped.toUpperCase() !== 'CHỈ SỐ THỰC TẾ') {
        suffix = stripped;
      }
    }
    return {
      hasNumber: true,
      prefix: '',
      targetNum: ov.value,
      decimals: dec,
      unit: explicitUnit,
      suffixText: suffix,
    };
  }

  const candidate = String(ov.value ?? ov.displayValue ?? rawHeadline).trim();
  const m = candidate.match(
    /([+\-−]?)\s*(\d[\d.,]*)\s*(%|°c|°f|atm|km\/h|m\/s|tỷ|tỉ|triệu|nghìn|ngàn|tấn|mét|km|cm|mm|kg|m|g|j|s|giây|phút|giờ|năm|lần)?/i
  );
  if (!m) {
    return {
      hasNumber: false,
      prefix: '',
      targetNum: 0,
      decimals: 0,
      unit: explicitUnit,
      suffixText: rawHeadline,
    };
  }

  const signChar = m[1] === '-' || m[1] === '−' ? -1 : 1;
  const rawNum = m[2];
  let absNum = 0;
  let decimals = 0;
  if (rawNum.includes('.') && rawNum.split('.').pop()?.length === 3 && !rawNum.includes(',')) {
    absNum = Number(rawNum.replace(/\./g, ''));
  } else if (rawNum.includes(',') && rawNum.split(',').pop()?.length === 3 && !rawNum.includes('.')) {
    absNum = Number(rawNum.replace(/,/g, ''));
  } else {
    const norm = rawNum.replace(',', '.');
    absNum = Number(norm);
    const dotIdx = norm.indexOf('.');
    if (dotIdx >= 0) decimals = Math.min(2, norm.length - dotIdx - 1);
  }
  const unit = (m[3] || explicitUnit || '').trim();
  const idx = m.index ?? 0;
  const before = candidate.slice(0, idx).replace(/[:\-·]+$/, '').trim();
  const after = candidate.slice(idx + m[0].length).replace(/^[:\-·]+/, '').trim();
  const suffixText = explicitSuffix || [before, after].filter(Boolean).join(' ').trim();

  return {
    hasNumber: Number.isFinite(absNum),
    prefix: m[1] === '+' ? '+' : '',
    targetNum: signChar * (Number.isFinite(absNum) ? absNum : 0),
    decimals,
    unit,
    suffixText,
  };
}

function wrapTextLines(
  ctx: CanvasRenderingContext2D,
  text: string,
  maxWidth: number,
  maxLines = 3
): string[] {
  const clean = text.replace(/\s+/g, ' ').trim();
  if (!clean) return [];
  const words = clean.split(' ');
  const lines: string[] = [];
  let cur = '';
  for (const w of words) {
    const cand = cur ? `${cur} ${w}` : w;
    if (ctx.measureText(cand).width <= maxWidth) {
      cur = cand;
      continue;
    }
    if (!cur || lines.length >= maxLines - 1 || ctx.measureText(w).width > maxWidth) return [];
    lines.push(cur);
    cur = w;
  }
  if (cur) lines.push(cur);
  return lines.length <= maxLines ? lines : [];
}

/**
 * Real Dynamic Beat VFX Engine:
 * Renders unmistakably visible, deterministic Canvas VFX synced to `(beatNorm, beatLocalSec, timeSec)`:
 *   - `uv_rays` / `sun_burn`: sharp diagonal UV beams + warm reddish solar-burn edge glow
 *   - `pressure_wave` / `shockwave`: expanding concentric compression rings from center
 *   - `dust_crumble` / `debris`: falling/tumbling concrete chunks + fine swirling dust
 *   - `vapor_rise`: rising translucent white steam plumes from ground to sky
 *   - `speed_lines_soft`: dynamic falling speed lines framing all 4 corners
 *   - `freeze_desaturate`: luminance desaturation + crisp 2-frame white flash
 *   - `vignette_focus`: focused edge darkening
 */
export function drawSubtleMoodVfxLayer(
  ctx: CanvasRenderingContext2D,
  W: number,
  H: number,
  vfx: MoodVfxSpec | null | undefined,
  beatLocalSec: number,
  timeSec: number,
  beatNorm = 0.5
): void {
  if (!vfx) return;
  const effSet = new Set((vfx.effects || []).map((e) => String(e).toLowerCase()));

  // 1. `uv_rays` / `sun_burn`: sharp diagonal UV beams sweeping from upper-right + warm sunburn edge glow!
  if (effSet.has('uv_rays') || effSet.has('sun_burn')) {
    ctx.save();
    // Diagonal solar/UV shafts
    const rayColors = [
      'rgba(253, 224, 71, 0.34)',
      'rgba(251, 146, 60, 0.28)',
      'rgba(192, 132, 252, 0.24)',
      'rgba(250, 204, 21, 0.32)',
      'rgba(249, 115, 22, 0.26)',
      'rgba(216, 180, 254, 0.22)',
    ];
    for (let i = 0; i < 6; i++) {
      const shift = Math.sin(timeSec * 2.8 + i * 1.1) * W * 0.025;
      const x0 = W * (0.35 + i * 0.14) + shift;
      const bw = W * (0.045 + (i % 2) * 0.028);
      const grad = ctx.createLinearGradient(x0, 0, x0 - W * 0.52, H * 0.92);
      grad.addColorStop(0.0, rayColors[i]);
      grad.addColorStop(0.65, rayColors[i].replace(/0\.\d+\)/, '0.12)'));
      grad.addColorStop(1.0, 'rgba(251, 146, 60, 0)');
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.moveTo(x0, 0);
      ctx.lineTo(x0 + bw, 0);
      ctx.lineTo(x0 - W * 0.52 + bw * 2.2, H);
      ctx.lineTo(x0 - W * 0.52, H);
      ctx.closePath();
      ctx.fill();
    }
    // Blazing upper-right UV solar flare
    const flare = ctx.createRadialGradient(W * 0.9, H * 0.07, 10, W * 0.9, H * 0.07, W * 0.52);
    flare.addColorStop(0, 'rgba(255, 251, 235, 0.58)');
    flare.addColorStop(0.45, 'rgba(251, 146, 60, 0.24)');
    flare.addColorStop(1, 'rgba(251, 146, 60, 0)');
    ctx.fillStyle = flare;
    ctx.fillRect(0, 0, W, H * 0.55);

    // Warm sun-burn reddish glow around frame perimeter
    const burn = ctx.createRadialGradient(W * 0.5, H * 0.48, W * 0.28, W * 0.5, H * 0.5, H * 0.65);
    burn.addColorStop(0, 'rgba(239, 68, 68, 0)');
    burn.addColorStop(1, 'rgba(239, 68, 68, 0.30)');
    ctx.fillStyle = burn;
    ctx.fillRect(0, 0, W, H);
    ctx.restore();
  }

  // 2. `pressure_wave` / `shockwave`: expanding concentric compression rings from center!
  if (effSet.has('pressure_wave') || effSet.has('shockwave')) {
    ctx.save();
    const cx = W * 0.5;
    const cy = H * 0.46;
    const maxR = Math.hypot(W, H) * 0.56;
    for (let ring = 0; ring < 3; ring++) {
      const phase = ((beatNorm * 1.65 + ring * 0.33) % 1.0);
      const r = W * 0.07 + easeOutCubic(phase) * maxR;
      const alpha = (1 - phase) * 0.72;
      ctx.strokeStyle = `rgba(224, 242, 254, ${alpha.toFixed(3)})`;
      ctx.lineWidth = Math.max(4, Math.round(W * 0.016 * (1 - phase * 0.55)));
      ctx.beginPath();
      ctx.arc(cx, cy, r, 0, Math.PI * 2);
      ctx.stroke();

      ctx.strokeStyle = `rgba(250, 204, 21, ${(alpha * 0.55).toFixed(3)})`;
      ctx.lineWidth = Math.max(2, Math.round(W * 0.006));
      ctx.beginPath();
      ctx.arc(cx, cy, r * 0.94, 0, Math.PI * 2);
      ctx.stroke();
    }
    ctx.restore();
  }

  // 3. `dust_crumble` / `debris`: falling concrete chunks & swirling dust particles with depth!
  if (effSet.has('dust_crumble') || effSet.has('debris')) {
    ctx.save();
    // Swirling dusty bottom haze
    const haze = ctx.createLinearGradient(0, H * 0.58, 0, H);
    haze.addColorStop(0, 'rgba(180, 155, 125, 0)');
    haze.addColorStop(1, 'rgba(120, 100, 82, 0.44)');
    ctx.fillStyle = haze;
    ctx.fillRect(0, H * 0.58, W, H * 0.42);

    const chunkColors = ['#64748B', '#94A3B8', '#475569', '#A8A29E', '#78716C'];
    for (let i = 0; i < 42; i++) {
      const seed = (i + 1) * 1.7321;
      const depth = i % 3 === 0 ? 1.35 : i % 3 === 1 ? 0.95 : 0.62;
      const baseX = ((Math.sin(seed * 19.7) * 0.5 + 0.5) * W);
      const speedY = (0.38 + (i % 5) * 0.14) * depth;
      const py = (((Math.cos(seed * 13.3) * 0.5 + 0.5) + beatNorm * speedY * 1.45) % 1.15 - 0.08) * H;
      const px = baseX + Math.sin(timeSec * 3.0 + seed * 7.0) * W * 0.025 * depth;
      const sz = W * (0.009 + (i % 4) * 0.0055) * depth;
      const rot = timeSec * (2.5 + (i % 4)) * (i % 2 === 0 ? 1 : -1) + seed;

      ctx.save();
      ctx.translate(px, py);
      ctx.rotate(rot);
      ctx.fillStyle = chunkColors[i % chunkColors.length];
      ctx.strokeStyle = INK_HEX;
      ctx.lineWidth = Math.max(2, Math.round(sz * 0.18));
      ctx.beginPath();
      ctx.moveTo(-sz, -sz * 0.6);
      ctx.lineTo(sz * 0.8, -sz * 0.85);
      ctx.lineTo(sz, sz * 0.55);
      ctx.lineTo(-sz * 0.55, sz * 0.9);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
      ctx.restore();
    }
    ctx.restore();
  }

  // 4. `vapor_rise`: billowing white steam/vapor plumes rising strongly from ground to sky!
  if (effSet.has('vapor_rise')) {
    ctx.save();
    for (let i = 0; i < 24; i++) {
      const seed = (i + 1) * 2.137;
      const progress = ((beatNorm * 1.1 + (i * 0.19)) % 1.0);
      const px = ((Math.sin(seed * 11.3) * 0.44 + 0.5) * W) + Math.sin(timeSec * 2.2 + seed) * W * 0.035;
      const py = H * (1.02 - progress * 0.98);
      const r = W * (0.045 + progress * 0.085);
      const alpha = Math.sin(progress * Math.PI) * 0.36;
      const grad = ctx.createRadialGradient(px, py, r * 0.1, px, py, r);
      grad.addColorStop(0, `rgba(248, 250, 252, ${alpha.toFixed(3)})`);
      grad.addColorStop(1, 'rgba(248, 250, 252, 0)');
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.arc(px, py, r, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.restore();
  }

  // 5. `speed_lines_soft`: crisp cartoon falling speed lines framing all 4 corners!
  if (effSet.has('speed_lines_soft') || effSet.has('crash_zoom')) {
    ctx.save();
    const cx = W * 0.5;
    const cy = H * 0.48;
    const outerR = Math.hypot(W, H) * 0.62;
    ctx.strokeStyle = 'rgba(248, 250, 252, 0.52)';
    for (let i = 0; i < 32; i++) {
      const ang = (i / 32) * Math.PI * 2 + Math.sin(timeSec * 8 + i) * 0.015;
      const innerFrac = 0.54 + (i % 3) * 0.07;
      const r0 = outerR * innerFrac;
      const r1 = outerR * 1.05;
      ctx.lineWidth = Math.max(2, Math.round(W * (0.003 + (i % 2) * 0.0025)));
      ctx.beginPath();
      ctx.moveTo(cx + Math.cos(ang) * r0, cy + Math.sin(ang) * r0);
      ctx.lineTo(cx + Math.cos(ang) * r1, cy + Math.sin(ang) * r1);
      ctx.stroke();
    }
    ctx.restore();
  }

  // V6 spotlight dramatic shot carried into the unified WebGL compositor.
  if (effSet.has('spotlight_dramatic')) {
    ctx.save();
    const spotlight = ctx.createRadialGradient(W * 0.5, H * 0.43, W * 0.06, W * 0.5, H * 0.43, H * 0.62);
    spotlight.addColorStop(0, 'rgba(4, 8, 20, 0)');
    spotlight.addColorStop(0.34, 'rgba(4, 8, 20, 0.02)');
    spotlight.addColorStop(0.72, 'rgba(4, 8, 20, 0.24)');
    spotlight.addColorStop(1, 'rgba(4, 8, 20, 0.52)');
    ctx.fillStyle = spotlight;
    ctx.fillRect(0, 0, W, H);
    ctx.restore();
  }

  // 6. `freeze_desaturate` / twist desaturation wash
  const desat = Math.max(effSet.has('freeze_desaturate') ? 0.34 : 0, Math.min(0.4, vfx.desaturate ?? 0));
  if (desat > 0.02) {
    ctx.save();
    ctx.fillStyle = `rgba(15, 23, 42, ${(desat * 0.45).toFixed(3)})`;
    ctx.fillRect(0, 0, W, H);
    ctx.restore();
  }

  // 7. Soft drifting light-dust bokeh (`opacity <= 0.18`)
  const bokeh = Math.max(0, Math.min(0.18, vfx.bokehOpacity ?? 0));
  if (bokeh > 0.02 && !effSet.has('dust_crumble')) {
    ctx.save();
    for (let i = 0; i < 6; i++) {
      const seed = (i + 1) * 1.618;
      const px = ((Math.sin(seed * 7.3 + timeSec * 0.22) * 0.45 + 0.5) * W);
      const py = ((Math.cos(seed * 5.1 + timeSec * 0.16) * 0.42 + 0.46) * H);
      const r = W * (0.01 + (i % 3) * 0.006);
      const grad = ctx.createRadialGradient(px, py, 0, px, py, r);
      grad.addColorStop(0, `rgba(255, 250, 230, ${(bokeh * 0.85).toFixed(3)})`);
      grad.addColorStop(1, 'rgba(255, 250, 230, 0)');
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.arc(px, py, r, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.restore();
  }

  // 8. Soft cinematic vignette (`vignette_focus` boosts edge contrast smoothly)
  const vig = Math.max(effSet.has('vignette_focus') ? 0.30 : 0, Math.min(0.38, vfx.vignette ?? 0));
  if (vig > 0.02) {
    ctx.save();
    const grad = ctx.createRadialGradient(W * 0.5, H * 0.46, W * 0.24, W * 0.5, H * 0.5, H * 0.66);
    grad.addColorStop(0, 'rgba(0,0,0,0)');
    grad.addColorStop(1, `rgba(4, 7, 18, ${vig.toFixed(3)})`);
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, W, H);
    ctx.restore();
  }

  // 9. Crisp 2-frame transition flash (e.g. `freeze_desaturate` / `high_impact`)
  const flashSec = Math.min(0.10, Math.max(effSet.has('freeze_desaturate') ? 0.07 : 0, vfx.transitionFlashSec ?? 0));
  if (flashSec > 0.005 && beatLocalSec >= 0 && beatLocalSec < flashSec) {
    const alpha = (1 - beatLocalSec / flashSec) * 0.35;
    ctx.save();
    ctx.fillStyle = `rgba(255, 253, 244, ${alpha.toFixed(3)})`;
    ctx.fillRect(0, 0, W, H);
    ctx.restore();
  }
}

/** Mood matched color grade ported from the V6 cinema post pass. */
export function drawCinematicColorGradeLayer(
  ctx: CanvasRenderingContext2D,
  W: number,
  H: number,
  bgmMood: string | undefined,
  moodPreset: string | undefined
): void {
  const mood = `${String(bgmMood || '')} ${String(moodPreset || '')}`.toLowerCase();
  const tint = mood.includes('horror') || mood.includes('dread')
    ? 'rgba(18, 34, 62, 0.085)'
    : mood.includes('tension') || mood.includes('drama') || mood.includes('impact')
      ? 'rgba(38, 62, 108, 0.055)'
      : mood.includes('reflect') || mood.includes('warm') || mood.includes('relief')
        ? 'rgba(255, 198, 132, 0.055)'
        : mood.includes('awe') || mood.includes('wonder')
          ? 'rgba(82, 132, 214, 0.035)'
          : '';
  if (!tint) return;
  ctx.save();
  ctx.fillStyle = tint;
  ctx.fillRect(0, 0, W, H);
  ctx.restore();
}

function parseHexRgbLocal(hex: string): [number, number, number] {
  const clean = String(hex || '').replace('#', '').trim();
  if (clean.length === 6) {
    return [
      parseInt(clean.slice(0, 2), 16) || 0,
      parseInt(clean.slice(2, 4), 16) || 0,
      parseInt(clean.slice(4, 6), 16) || 0,
    ];
  }
  return [20, 20, 24];
}

/**
 * Look-Dev 2.5D mood post pass (Pha 3A):
 *  - Palette-split key-side atmospheric sheen (`ricks_clips.json -> lightingAndPost.paletteSplits`)
 *  - Soft outer vignette in a darkened shade of the mood shadow colour for depth separation
 *  - Hero center stays fully transparent so the 2D inked character face is never dimmed
 */
export function drawLookDevMoodPostLayer(
  ctx: CanvasRenderingContext2D,
  W: number,
  H: number,
  bgmMood: string | undefined,
  moodPreset: string | undefined
): void {
  const mood = resolveLookDevMood(bgmMood, moodPreset);
  const palette = LOOK_DEV_PALETTES[mood];
  const [kr, kg, kb] = parseHexRgbLocal(palette.keyHex);
  const [sr, sg, sb] = parseHexRgbLocal(palette.shadowHex);
  ctx.save();

  // 1. Directional key-side sheen (top-right -> lower-left) for rim/volume separation.
  const keyGrad = ctx.createLinearGradient(W * 0.12, 0, W, H * 0.74);
  const keyAlpha = mood === 'night_noir' ? 0.075 : 0.06;
  keyGrad.addColorStop(0, `rgba(${kr},${kg},${kb},0)`);
  keyGrad.addColorStop(0.68, `rgba(${kr},${kg},${kb},${(keyAlpha * 0.5).toFixed(3)})`);
  keyGrad.addColorStop(1, `rgba(${kr},${kg},${kb},${keyAlpha.toFixed(3)})`);
  ctx.fillStyle = keyGrad;
  ctx.fillRect(0, 0, W, H);

  // 2. Palette-shadow vignette mixed toward ink-dark, transparent through the hero band.
  const edgeR = Math.round(sr * 0.34 + 8 * 0.66);
  const edgeG = Math.round(sg * 0.34 + 10 * 0.66);
  const edgeB = Math.round(sb * 0.34 + 18 * 0.66);
  const edgeAlpha = mood === 'night_noir' ? 0.24 : 0.17;
  const vig = ctx.createRadialGradient(
    W * 0.5,
    H * 0.43,
    Math.max(1, W * 0.44),
    W * 0.5,
    H * 0.48,
    H * 0.72
  );
  vig.addColorStop(0, `rgba(${edgeR},${edgeG},${edgeB},0)`);
  vig.addColorStop(0.62, `rgba(${edgeR},${edgeG},${edgeB},${(edgeAlpha * 0.35).toFixed(3)})`);
  vig.addColorStop(1, `rgba(${edgeR},${edgeG},${edgeB},${edgeAlpha.toFixed(3)})`);
  ctx.fillStyle = vig;
  ctx.fillRect(0, 0, W, H);
  ctx.restore();
}

/**
 * Beat Entry Transitions (`whip_pan`, `light_flash`, `zoom_through`, `diagonal_wipe`, `hard_cut`):
 * Applies directional motion streaks, bloom flashes, or zoom lines across the opening `0.24s`.
 */
export function drawBeatEntryTransitionOverlay(
  ctx: CanvasRenderingContext2D,
  W: number,
  H: number,
  entryTransition: string | undefined,
  beatLocalSec: number
): void {
  const tr = String(entryTransition || 'hard_cut').toLowerCase();
  if (tr === 'hard_cut' || tr === 'none' || beatLocalSec < 0 || beatLocalSec > 0.28) return;

  if (tr === 'light_flash') {
    const p = Math.min(1, beatLocalSec / 0.26);
    const alpha = Math.pow(1 - p, 2) * 0.72;
    ctx.save();
    ctx.fillStyle = `rgba(255, 251, 235, ${alpha.toFixed(3)})`;
    ctx.fillRect(0, 0, W, H);
    ctx.restore();
  } else if (tr === 'whip_pan') {
    const p = Math.min(1, beatLocalSec / 0.22);
    const strength = 1 - easeOutCubic(p);
    if (strength > 0.04) {
      ctx.save();
      ctx.strokeStyle = `rgba(255, 255, 255, ${(strength * 0.42).toFixed(3)})`;
      for (let i = 0; i < 16; i++) {
        const y = ((i + 0.5) / 16) * H;
        ctx.lineWidth = Math.max(3, Math.round(W * 0.008 * strength));
        ctx.beginPath();
        ctx.moveTo(0, y);
        ctx.lineTo(W, y);
        ctx.stroke();
      }
      ctx.restore();
    }
  } else if (tr === 'zoom_through' || tr === 'zoom_blur_transition') {
    const p = Math.min(1, beatLocalSec / 0.24);
    const strength = 1 - easeOutCubic(p);
    if (strength > 0.04) {
      ctx.save();
      const grad = ctx.createRadialGradient(W * 0.5, H * 0.48, W * 0.16, W * 0.5, H * 0.48, H * 0.6);
      grad.addColorStop(0, 'rgba(255,255,255,0)');
      grad.addColorStop(1, `rgba(224, 242, 254, ${(strength * 0.45).toFixed(3)})`);
      ctx.fillStyle = grad;
      ctx.fillRect(0, 0, W, H);
      ctx.restore();
    }
  } else if (tr === 'diagonal_wipe') {
    const p = Math.min(1, beatLocalSec / 0.22);
    const edge = W * (1 - p) * 1.35;
    ctx.save();
    ctx.fillStyle = `rgba(15, 23, 42, ${(1 - p) * 0.76})`;
    ctx.beginPath();
    ctx.moveTo(0, 0);
    ctx.lineTo(edge, 0);
    ctx.lineTo(edge - H * 0.32, H);
    ctx.lineTo(0, H);
    ctx.closePath();
    ctx.fill();
    ctx.restore();
  }
}

/**
 * Layer 2 — Fixed Safe-Zone Glassmorphism Explainer Overlays:
 *   - NEVER renders when `ov.enabled === false` OR headline/value is empty (ZERO `"ĐIỂM NỔI BẬT"`!).
 *   - Draws BOTH `headline` AND multi-line word-wrapped `subtext` inside auto-height cards!
 *   - Smoothly animates signed `stat_counter` values (`"-21% ÁP SUẤT"`, `"45% VỎ TRÁI ĐẤT"`) from 0!
 */
export interface OverlayAvoidRectV7 {
  x: number;
  y: number;
  width: number;
  height: number;
}

function rectsOverlap(a: OverlayAvoidRectV7, b: OverlayAvoidRectV7): boolean {
  return a.x < b.x + b.width && a.x + a.width > b.x && a.y < b.y + b.height && a.y + a.height > b.y;
}

function placeOverlaySlot(
  W: number,
  H: number,
  width: number,
  height: number,
  preferred: string | undefined,
  occupied: OverlayAvoidRectV7[],
  avoid: OverlayAvoidRectV7[],
): OverlayAvoidRectV7 | null {
  const margin = Math.round(W * 0.11);
  const maxW = W - margin * 2;
  const slotW = Math.min(maxW, width);
  const columns = preferred === 'top_left'
    ? ['left', 'center', 'right']
    : preferred === 'top_right'
      ? ['right', 'center', 'left']
      : ['center', 'left', 'right'];
  const rows = [0.075, 0.17, 0.265, 0.36, 0.455];
  // 0.66H leaves a hard caption reservation from 70% down.
  for (const row of rows) {
    const y = Math.round(H * row);
    if (y + height > H * 0.66) continue;
    for (const column of columns) {
      const x = column === 'left' ? margin : column === 'right' ? W - margin - slotW : Math.round((W - slotW) / 2);
      const candidate = { x, y, width: slotW, height };
      if ([...occupied, ...avoid].some((rect) => rectsOverlap(candidate, rect))) continue;
      occupied.push(candidate);
      return candidate;
    }
  }
  return null;
}

export function drawExplainerOverlaysLayer(
  ctx: CanvasRenderingContext2D,
  W: number,
  H: number,
  overlays: ExplainerOverlaySpec[] | null | undefined,
  beatNorm: number,
  avoidRects: OverlayAvoidRectV7[] = [],
): void {
  if (!overlays || overlays.length === 0) return;

  const safeMarginX = Math.round(W * 0.11);
  const safeMaxW = W - safeMarginX * 2;
  const occupiedRects: OverlayAvoidRectV7[] = [];

  for (let i = 0; i < Math.min(2, overlays.length); i++) {
    const ov = overlays[i];
    if (!ov || ov.enabled === false) continue;

    const headlineRaw = String(ov.headline || ov.term || ov.label || '').trim();
    const subtextRaw = String(ov.subtext || ov.description || '').trim();
    const hasStatVal = ov.value !== undefined && ov.value !== null && String(ov.value).trim() !== '';

    // HARD RULE: ZERO empty cards & ZERO `"ĐIỂM NỔI BẬT"` placeholder garbage!
    if (!headlineRaw && !subtextRaw && !hasStatVal) continue;

    const enter = ov.enterNorm ?? 0.05;
    const exit = ov.exitNorm ?? 0.94;
    if (beatNorm < enter || beatNorm > exit) continue;

    const inSpan = Math.max(0.05, Math.min(0.14, (exit - enter) * 0.22));
    const outSpan = Math.max(0.05, Math.min(0.12, (exit - enter) * 0.18));
    let alpha = 1.0;
    let slideY = 0;
    if (beatNorm < enter + inSpan) {
      const p = easeOutCubic((beatNorm - enter) / inSpan);
      alpha = p;
      slideY = (1 - p) * -14;
    } else if (beatNorm > exit - outSpan) {
      const p = easeOutCubic((exit - beatNorm) / outSpan);
      alpha = p;
      slideY = (1 - p) * -10;
    }

    const accent = ov.accentColor || '#FACC15';
    ctx.save();
    ctx.globalAlpha = Math.max(0, Math.min(1, alpha));
    ctx.translate(0, slideY);

    if (ov.type === 'stat_counter') {
      const parsed = parseSignedStat(ov);
      const countEndNorm = Math.min(exit, Math.max(enter + 0.12, 0.65));
      const countP = easeOutCubic(Math.max(0, Math.min(1, (beatNorm - enter) / Math.max(0.12, countEndNorm - enter))));
      let bigStatText = headlineRaw.toUpperCase();
      if (parsed.hasNumber) {
        const curNum = parsed.targetNum * countP;
        const hasCalendarYear = /(?<!\d)(?:1\d{3}|20\d{2}|2100)(?!\d)/u.test(headlineRaw);
        const formattedNum = `${parsed.prefix}${formatNumberWithCommas(curNum, parsed.decimals, hasCalendarYear)}`;
        const unitGap = parsed.unit === '%' || parsed.unit.startsWith('°') ? '' : parsed.unit ? ' ' : '';
        const numPart = `${formattedNum}${unitGap}${parsed.unit}`.trim();
        bigStatText = parsed.suffixText ? `${numPart} ${parsed.suffixText.toUpperCase()}` : numPart;
      }

      const cardW = Math.min(safeMaxW, Math.round(W * 0.84));
      const padX = Math.round(W * 0.045);
      const bigFont = Math.round(W * (bigStatText.length > 14 ? 0.044 : 0.056));
      const subFont = Math.round(W * 0.028);
      ctx.font = `600 ${subFont}px "Helvetica Neue", Arial, sans-serif`;
      const subLines = subtextRaw ? wrapTextLines(ctx, subtextRaw, cardW - padX * 2, 2) : [];
      const lineH = Math.round(subFont * 1.32);

      const topBlockH = Math.round(bigFont * 1.45);
      const subBlockH = subLines.length > 0 ? subLines.length * lineH + Math.round(H * 0.012) : 0;
      const cardH = topBlockH + subBlockH + Math.round(H * 0.026);
      const slot = placeOverlaySlot(W, H, cardW, cardH, ov.position, occupiedRects, avoidRects);
      if (!slot) {
        ctx.restore();
        continue;
      }
      const { x, y } = slot;

      ctx.fillStyle = 'rgba(10, 15, 32, 0.86)';
      ctx.strokeStyle = accent;
      ctx.lineWidth = Math.max(3, Math.round(W * 0.005));
      ctx.beginPath();
      ctx.roundRect(x, y, cardW, cardH, 20);
      ctx.fill();
      ctx.stroke();

      ctx.fillStyle = accent;
      ctx.font = `900 ${bigFont}px "Arial Rounded MT Bold", Arial, sans-serif`;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText(bigStatText, x + cardW / 2, y + Math.round(H * 0.014) + topBlockH * 0.5, cardW - padX * 2);

      if (subLines.length > 0) {
        ctx.fillStyle = '#F1F5F9';
        ctx.font = `600 ${subFont}px "Helvetica Neue", Arial, sans-serif`;
        ctx.textAlign = 'center';
        ctx.textBaseline = 'top';
        const subY0 = y + Math.round(H * 0.014) + topBlockH + Math.round(H * 0.004);
        for (let li = 0; li < subLines.length; li++) {
          ctx.fillText(subLines[li], x + cardW / 2, subY0 + li * lineH, cardW - padX * 2);
        }
      }

    } else if (ov.type === 'definition_card') {
      const term = headlineRaw.toUpperCase();
      const cardW = Math.min(safeMaxW, Math.round(W * 0.86));
      const padLeft = Math.round(W * 0.055);
      const padRight = Math.round(W * 0.04);
      const textMaxW = cardW - padLeft - padRight;

      const headFont = Math.round(W * 0.034);
      const subFont = Math.round(W * 0.028);
      ctx.font = `900 ${headFont}px "Arial Rounded MT Bold", Arial, sans-serif`;
      const headLines = wrapTextLines(ctx, term, textMaxW, 2);
      ctx.font = `600 ${subFont}px "Helvetica Neue", Arial, sans-serif`;
      const subLines = subtextRaw ? wrapTextLines(ctx, subtextRaw, textMaxW, 3) : [];

      const headLH = Math.round(headFont * 1.24);
      const subLH = Math.round(subFont * 1.32);
      const padY = Math.round(H * 0.015);
      const gapY = subLines.length > 0 ? Math.round(H * 0.008) : 0;
      const cardH = padY * 2 + headLines.length * headLH + gapY + subLines.length * subLH;

      const slot = placeOverlaySlot(W, H, cardW, cardH, ov.position, occupiedRects, avoidRects);
      if (!slot) {
        ctx.restore();
        continue;
      }
      const { x, y } = slot;

      ctx.fillStyle = 'rgba(10, 15, 32, 0.88)';
      ctx.strokeStyle = 'rgba(255, 255, 255, 0.28)';
      ctx.lineWidth = 2.5;
      ctx.beginPath();
      ctx.roundRect(x, y, cardW, cardH, 18);
      ctx.fill();
      ctx.stroke();

      // Bold left vertical accent bar
      ctx.fillStyle = accent;
      ctx.beginPath();
      ctx.roundRect(x + Math.round(W * 0.022), y + padY, Math.max(6, Math.round(W * 0.011)), cardH - padY * 2, 4);
      ctx.fill();

      // Render headline lines
      ctx.fillStyle = accent;
      ctx.font = `900 ${headFont}px "Arial Rounded MT Bold", Arial, sans-serif`;
      ctx.textAlign = 'left';
      ctx.textBaseline = 'top';
      let curY = y + padY;
      for (const hl of headLines) {
        ctx.fillText(hl, x + padLeft, curY, textMaxW);
        curY += headLH;
      }

      // Render crisp multi-line subtext below headline!
      if (subLines.length > 0) {
        curY += gapY;
        ctx.fillStyle = '#F8FAFC';
        ctx.font = `600 ${subFont}px "Helvetica Neue", Arial, sans-serif`;
        for (const sl of subLines) {
          ctx.fillText(sl, x + padLeft, curY, textMaxW);
          curY += subLH;
        }
      }

    } else if (ov.type === 'chapter_stamp') {
      const label = headlineRaw.toUpperCase();
      const headFont = Math.round(W * 0.03);
      const subFont = Math.round(W * 0.025);
      ctx.font = `900 ${headFont}px "Arial Rounded MT Bold", Arial, sans-serif`;
      const headW = ctx.measureText(label).width;
      ctx.font = `600 ${subFont}px "Helvetica Neue", Arial, sans-serif`;
      const subW = subtextRaw ? ctx.measureText(subtextRaw).width : 0;

      const cardW = Math.min(safeMaxW, Math.round(Math.max(headW, subW) + W * 0.13));
      const subLines = subtextRaw ? wrapTextLines(ctx, subtextRaw, cardW - W * 0.1, 2) : [];
      const padY = Math.round(H * 0.012);
      const cardH = padY * 2 + Math.round(headFont * 1.35) + (subLines.length > 0 ? subLines.length * Math.round(subFont * 1.3) + 6 : 0);

      const slot = placeOverlaySlot(W, H, cardW, cardH, ov.position, occupiedRects, avoidRects);
      if (!slot) {
        ctx.restore();
        continue;
      }
      const { x, y } = slot;

      ctx.fillStyle = 'rgba(10, 15, 32, 0.86)';
      ctx.strokeStyle = accent;
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.roundRect(x, y, cardW, cardH, subLines.length > 0 ? 18 : cardH / 2);
      ctx.fill();
      ctx.stroke();

      ctx.fillStyle = accent;
      ctx.beginPath();
      ctx.arc(x + Math.round(W * 0.042), y + padY + headFont * 0.65, Math.max(5, Math.round(W * 0.01)), 0, Math.PI * 2);
      ctx.fill();

      ctx.fillStyle = '#FFFFFF';
      ctx.font = `900 ${headFont}px "Arial Rounded MT Bold", Arial, sans-serif`;
      ctx.textAlign = 'left';
      ctx.textBaseline = 'top';
      const textX = x + Math.round(W * 0.075);
      ctx.fillText(label, textX, y + padY + 2, cardW - W * 0.095);

      if (subLines.length > 0) {
        ctx.fillStyle = '#E2E8F0';
        ctx.font = `600 ${subFont}px "Helvetica Neue", Arial, sans-serif`;
        let sy = y + padY + Math.round(headFont * 1.35) + 4;
        for (const sl of subLines) {
          ctx.fillText(sl, textX, sy, cardW - W * 0.095);
          sy += Math.round(subFont * 1.3);
        }
      }

    } else {
      // `callout_badge` — ONLY renders when `headlineRaw` is non-empty; supports BOTH `headline` & `subtext`!
      const label = headlineRaw.toUpperCase();
      if (!label) {
        ctx.restore();
        continue;
      }
      const headFont = Math.round(W * 0.031);
      const subFont = Math.round(W * 0.026);
      ctx.font = `900 ${headFont}px "Arial Rounded MT Bold", Arial, sans-serif`;
      const headW = ctx.measureText(label).width;
      ctx.font = `600 ${subFont}px "Helvetica Neue", Arial, sans-serif`;
      const subW = subtextRaw ? Math.min(safeMaxW * 0.78, ctx.measureText(subtextRaw).width) : 0;

      const bw = Math.min(safeMaxW * 0.84, Math.round(Math.max(headW, subW) + W * 0.1));
      const subLines = subtextRaw ? wrapTextLines(ctx, subtextRaw, bw - W * 0.06, 2) : [];
      const padY = Math.round(H * 0.012);
      const bh = padY * 2 + Math.round(headFont * 1.35) + (subLines.length > 0 ? subLines.length * Math.round(subFont * 1.3) + 6 : 0);

      const slot = placeOverlaySlot(W, H, bw, bh + Math.round(H * 0.03), ov.position, occupiedRects, avoidRects);
      if (!slot) {
        ctx.restore();
        continue;
      }
      const { x, y } = slot;

      ctx.fillStyle = 'rgba(10, 15, 32, 0.86)';
      ctx.strokeStyle = accent;
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.roundRect(x, y, bw, bh, 16);
      ctx.fill();
      ctx.stroke();

      ctx.fillStyle = accent;
      ctx.font = `900 ${headFont}px "Arial Rounded MT Bold", Arial, sans-serif`;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'top';
      ctx.fillText(label, x + bw / 2, y + padY, bw - 24);

      if (subLines.length > 0) {
        ctx.fillStyle = '#F8FAFC';
        ctx.font = `600 ${subFont}px "Helvetica Neue", Arial, sans-serif`;
        let sy = y + padY + Math.round(headFont * 1.35) + 4;
        for (const sl of subLines) {
          ctx.fillText(sl, x + bw / 2, sy, bw - 24);
          sy += Math.round(subFont * 1.3);
        }
      }

      // Thin pointer leader line + dot
      const lx = x + bw / 2;
      const ly0 = y + bh;
      const ly1 = ly0 + Math.round(H * 0.028);
      ctx.strokeStyle = accent;
      ctx.lineWidth = 2.5;
      ctx.beginPath();
      ctx.moveTo(lx, ly0);
      ctx.lineTo(lx, ly1);
      ctx.stroke();
      ctx.fillStyle = accent;
      ctx.beginPath();
      ctx.arc(lx, ly1, 5, 0, Math.PI * 2);
      ctx.fill();

    }

    ctx.restore();
  }
}

export interface KineticSubtitleOptionsV7 {
  opacity?: number;
  avoidRects?: OverlayAvoidRectV7[];
}

/** Group short caption phrases at punctuation first, then at a phone-readable word limit. */
export function chunkKineticCaptionWords(text: string, maxWords = 4): string[][] {
  const tokens = String(text || '').trim().split(/\s+/).filter(Boolean);
  const chunks: string[][] = [];
  const limit = Math.max(1, maxWords);
  const connectors = new Set(['một', 'của', 'và', 'là', 'với', 'trong', 'rất', 'đang', 'bị', 'thì', 'mà', 'cho', 'từ', 'đến', 'những', 'các']);
  let index = 0;
  while (index < tokens.length) {
    const remaining = tokens.length - index;
    if (remaining <= limit + 1) {
      chunks.push(tokens.slice(index));
      break;
    }
    const candidates = [limit - 1, limit, limit + 1].filter((size) => size > 0 && size < remaining);
    let bestSize = Math.min(limit, remaining);
    let bestScore = Number.POSITIVE_INFINITY;
    for (const size of candidates) {
      const last = tokens[index + size - 1].toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '');
      const terminal = /[.!?…]$/.test(tokens[index + size - 1]);
      const clause = /[,;:]$/.test(tokens[index + size - 1]);
      const score = Math.abs(limit - size) * 0.7 +
        (connectors.has(last) ? 2.4 : 0) - (terminal ? 2.5 : clause ? 0.8 : 0);
      if (score < bestScore) {
        bestScore = score;
        bestSize = size;
      }
    }
    chunks.push(tokens.slice(index, index + bestSize));
    index += bestSize;
  }
  return chunks;
}

/**
 * Layer 1 — audioTimeline-synced kinetic subtitles in the 9:16 platform-safe band.
 */
export function drawKineticSubtitlesLayer(
  ctx: CanvasRenderingContext2D,
  W: number,
  H: number,
  words: string[],
  activeWordIdx: number,
  highlightWords: string[] | null | undefined,
  isDialogue: boolean,
  speakerLabel?: string | null,
  accentColor = '#FACC15',
  options: KineticSubtitleOptionsV7 = {},
): void {
  if (!words || words.length === 0) return;

  const hlSet = new Set(
    (highlightWords || []).map((w) => w.toLowerCase().replace(/[.,!?;:"“”()]/g, '').trim()).filter(Boolean)
  );
  const baseFontSize = Math.round(W * 0.06);
  // Keep a wider 14% horizontal inset on 9:16 frames, including the active-word pop.
  const maxLineW = W * 0.72;
  const captionH = baseFontSize * 2.55;
  const candidateYs = [0.675, 0.635, 0.705, 0.605].map((fraction) => Math.round(H * fraction));
  const captionBox = (centerY: number): OverlayAvoidRectV7 => ({
    x: (W - maxLineW) / 2,
    y: centerY - captionH / 2,
    width: maxLineW,
    height: captionH,
  });
  const safeCenterY = candidateYs.find((y) => !(options.avoidRects || []).some((avoid) => rectsOverlap(captionBox(y), avoid)));
  if (safeCenterY === undefined && (options.avoidRects || []).length > 0) return;
  const centerY = safeCenterY ?? candidateYs[0];

  ctx.save();
  const opacity = Math.max(0, Math.min(1, options.opacity ?? 1));
  // Apply a quadratic fade uniformly to glyph fill, outline and shadow during dramatic pauses.
  ctx.globalAlpha *= opacity * opacity;
  // Dialogue speaker pill stays above the karaoke line, inside the 9:16 subtitle safe zone.
  if (isDialogue && speakerLabel?.trim()) {
    const label = speakerLabel.trim().toLocaleUpperCase();
    const badgeFontSize = Math.max(16, Math.round(baseFontSize * 0.62));
    const badgePadX = Math.round(badgeFontSize * 0.85);
    const badgeH = Math.round(badgeFontSize * 1.8);
    ctx.font = `900 ${badgeFontSize}px "Arial Rounded MT Bold", "Helvetica Neue", Arial, sans-serif`;
    const badgeW = Math.min(W * 0.62, ctx.measureText(label).width + badgePadX * 2);
    const badgeX = (W - badgeW) / 2;
    const badgeY = Math.round(centerY - captionH / 2 - badgeH - H * 0.01);
    const badgeRect = { x: badgeX, y: badgeY, width: badgeW, height: badgeH };
    if (!(options.avoidRects || []).some((avoid) => rectsOverlap(badgeRect, avoid))) {
      ctx.beginPath();
      ctx.roundRect(badgeX, badgeY, badgeW, badgeH, badgeH / 2);
      ctx.fillStyle = accentColor;
      ctx.fill();
      ctx.font = `900 ${badgeFontSize}px "Arial Rounded MT Bold", "Helvetica Neue", Arial, sans-serif`;
      ctx.fillStyle = '#17151C';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText(label, W / 2, badgeY + badgeH / 2, badgeW - badgePadX);
    }
  }

  ctx.font = `900 ${baseFontSize}px "Arial Rounded MT Bold", "Helvetica Neue", Arial, sans-serif`;
  ctx.textBaseline = 'middle';
  ctx.lineJoin = 'round';

  const gap = Math.round(baseFontSize * 0.38);
  const widths = words.map((w) => ctx.measureText(w).width);
  const keywordAt = (index: number): boolean => {
    const clean = words[index].toLowerCase().replace(/[.,!?;:"“”()]/g, '').trim();
    return hlSet.has(clean) || /\d/.test(words[index]);
  };
  const layoutWidthAt = (index: number): number =>
    widths[index] * (index === activeWordIdx ? 1.09 : keywordAt(index) ? 1.04 : 1);
  const measureLine = (start: number, end: number): number =>
    widths.slice(start, end).reduce((_sum, _width, offset) => _sum + layoutWidthAt(start + offset), 0) +
    gap * Math.max(0, end - start - 1);
  let splitAt = words.length;
  if (measureLine(0, words.length) > maxLineW * 0.91 && words.length > 1) {
    let bestImbalance = Number.POSITIVE_INFINITY;
    for (let candidate = 1; candidate < words.length; candidate++) {
      // Avoid stranded one-word second lines when there are enough words to balance both rows.
      if (words.length >= 3 && candidate === words.length - 1) continue;
      const firstWidth = measureLine(0, candidate);
      const secondWidth = measureLine(candidate, words.length);
      const imbalance = Math.abs(firstWidth - secondWidth);
      if (imbalance < bestImbalance) {
        bestImbalance = imbalance;
        splitAt = candidate;
      }
    }
  }
  const lineRanges: Array<[number, number]> = splitAt < words.length
    ? [[0, splitAt], [splitAt, words.length]]
    : [[0, words.length]];
  const lineStep = baseFontSize * 1.08;

  for (let lineIndex = 0; lineIndex < lineRanges.length; lineIndex++) {
    const [start, end] = lineRanges[lineIndex];
    const lineWidth = measureLine(start, end);
    // Reserve room for the active-word pop and leave breathing space inside the safe margins.
    const scaleFit = Math.min(1, (maxLineW * 0.91) / Math.max(1, lineWidth));
    const totalW = lineWidth * scaleFit;
    let cursorX = (W - totalW) / 2;
    const lineY = centerY + (lineIndex - (lineRanges.length - 1) / 2) * lineStep;
    for (let i = start; i < end; i++) {
      const word = words[i];
      const cleanWord = word.toLowerCase().replace(/[.,!?;:"“”()]/g, '').trim();
      const isKeyword = hlSet.has(cleanWord) || /\d/.test(word);
      const isActive = i === activeWordIdx;
      const layoutWidth = layoutWidthAt(i) * scaleFit;
      const cx = cursorX + layoutWidth / 2;

      const popScale = isActive ? 1.09 : isKeyword ? 1.04 : 1.0;
      // A fixed bright yellow active fill stays legible on light/dark shots; the ink stroke anchors contrast.
      const fillHex = isActive ? '#FFE45C' : isKeyword ? accentColor : isDialogue ? '#FEF08A' : '#FFFFFF';

      ctx.save();
      ctx.translate(cx, lineY);
      ctx.scale(scaleFit * popScale, scaleFit * popScale);
      ctx.textAlign = 'center';

      ctx.shadowColor = 'rgba(0, 0, 0, 0.38)';
      ctx.shadowBlur = 8;
      ctx.shadowOffsetY = 3;
      ctx.strokeStyle = INK_HEX;
      ctx.lineWidth = Math.max(2, Math.round(baseFontSize * 0.1));
      ctx.strokeText(word, 0, 0);

      ctx.shadowColor = 'transparent';
      ctx.fillStyle = fillHex;
      ctx.fillText(word, 0, 0);
      ctx.restore();

      cursorX += layoutWidth + gap * scaleFit;
    }
  }

  ctx.restore();
}
