/**
 * Shared 2-Layer Text System (Kinetic Subtitles + 4 Glassmorphism Explainer Overlays)
 * and 7 Subtle Context-Aware Mood VFX (`frontend/src/engine3d/overlaysAndMoodV7.ts`).
 *
 * Used identically by BOTH 3D V7 (`EngineV7Runtime.ts`) AND 2D (`RickClipsEngineV2.ts`).
 * Strictly obeys 9:16 Safe Zones (`x ∈ [7%, 93%]`, top cards `y ∈ [10%, 30%]`,
 * captions `y ≈ 75%`) so UI never collides with YouTube Shorts / TikTok controls or character faces!
 */

import { INK_HEX } from './toonMaterials';

export interface ExplainerOverlaySpec {
  type: 'stat_counter' | 'callout_badge' | 'definition_card' | 'chapter_stamp';
  label?: string;
  value?: number;
  displayValue?: string;
  unit?: string;
  term?: string;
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
}

function easeOutCubic(x: number): number {
  const t = Math.max(0, Math.min(1, x));
  return 1 - Math.pow(1 - t, 3);
}

function formatNumberWithCommas(val: number): string {
  if (!Number.isFinite(val)) return '0';
  if (Math.abs(val) >= 100) return Math.round(val).toLocaleString('en-US');
  if (Math.abs(val - Math.round(val)) < 0.05) return String(Math.round(val));
  return val.toFixed(1);
}

/**
 * Applies restrained, cinematic Mood VFX (vignette, drifting light-dust bokeh,
 * brief 2-frame transition flash, twist desaturation) — NEVER flashy or garish!
 */
export function drawSubtleMoodVfxLayer(
  ctx: CanvasRenderingContext2D,
  W: number,
  H: number,
  vfx: MoodVfxSpec | null | undefined,
  beatLocalSec: number,
  timeSec: number
): void {
  if (!vfx) return;

  // 1. Subtle twist desaturation wash (only during `twist_freeze`!)
  const desat = Math.max(0, Math.min(0.35, vfx.desaturate ?? 0));
  if (desat > 0.02) {
    ctx.save();
    ctx.fillStyle = `rgba(15, 23, 42, ${(desat * 0.42).toFixed(3)})`;
    ctx.fillRect(0, 0, W, H);
    ctx.restore();
  }

  // 2. Soft drifting light-dust / bokeh depth motes (`opacity <= 0.22`)
  const bokeh = Math.max(0, Math.min(0.22, vfx.bokehOpacity ?? 0));
  if (bokeh > 0.02) {
    ctx.save();
    for (let i = 0; i < 8; i++) {
      const seed = (i + 1) * 1.618;
      const px = ((Math.sin(seed * 7.3 + timeSec * 0.22) * 0.45 + 0.5) * W);
      const py = ((Math.cos(seed * 5.1 + timeSec * 0.16) * 0.42 + 0.46) * H);
      const r = W * (0.012 + (i % 3) * 0.008);
      const grad = ctx.createRadialGradient(px, py, 0, px, py, r);
      grad.addColorStop(0, `rgba(255, 250, 230, ${(bokeh * 0.9).toFixed(3)})`);
      grad.addColorStop(1, 'rgba(255, 250, 230, 0)');
      ctx.fillStyle = grad;
      ctx.beginPath();
      ctx.arc(px, py, r, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.restore();
  }

  // 3. Soft radial vignette focusing attention cleanly on center 9:16 subject
  const vig = Math.max(0, Math.min(0.32, vfx.vignette ?? 0));
  if (vig > 0.02) {
    ctx.save();
    const grad = ctx.createRadialGradient(W * 0.5, H * 0.46, W * 0.24, W * 0.5, H * 0.5, H * 0.66);
    grad.addColorStop(0, 'rgba(0,0,0,0)');
    grad.addColorStop(1, `rgba(8, 12, 24, ${vig.toFixed(3)})`);
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, W, H);
    ctx.restore();
  }

  // 4. Ultra-brief transition glow flash (strictly capped to first 2–3 frames <= 0.08s!)
  const flashSec = Math.min(0.08, Math.max(0, vfx.transitionFlashSec ?? 0));
  if (flashSec > 0.005 && beatLocalSec >= 0 && beatLocalSec < flashSec) {
    const alpha = (1 - beatLocalSec / flashSec) * 0.22;
    ctx.save();
    ctx.fillStyle = `rgba(255, 252, 238, ${alpha.toFixed(3)})`;
    ctx.fillRect(0, 0, W, H);
    ctx.restore();
  }
}

/**
 * Layer 2 — Safe-Zone Glassmorphism Explainer Overlays (`stat_counter`, `callout_badge`,
 * `definition_card`, `chapter_stamp`) with smooth `easeOutCubic` entrance/exit.
 */
export function drawExplainerOverlaysLayer(
  ctx: CanvasRenderingContext2D,
  W: number,
  H: number,
  overlays: ExplainerOverlaySpec[] | null | undefined,
  beatNorm: number
): void {
  if (!overlays || overlays.length === 0) return;

  const safeMarginX = Math.round(W * 0.07);
  const safeMaxW = W - safeMarginX * 2;
  let stackY = Math.round(H * 0.11);

  for (let i = 0; i < Math.min(2, overlays.length); i++) {
    const ov = overlays[i];
    const enter = ov.enterNorm ?? 0.08;
    const exit = ov.exitNorm ?? 0.92;
    if (beatNorm < enter || beatNorm > exit) continue;

    // Smooth fade + gentle 14px slide on entrance & exit
    const inSpan = Math.max(0.06, Math.min(0.16, (exit - enter) * 0.25));
    const outSpan = Math.max(0.06, Math.min(0.14, (exit - enter) * 0.2));
    let alpha = 1.0;
    let slideY = 0;
    if (beatNorm < enter + inSpan) {
      const p = easeOutCubic((beatNorm - enter) / inSpan);
      alpha = p;
      slideY = (1 - p) * -16;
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
      const targetVal = typeof ov.value === 'number' ? ov.value : Number(ov.displayValue || 0) || 0;
      const countP = easeOutCubic(Math.min(1, (beatNorm - enter) / Math.max(0.15, (exit - enter) * 0.55)));
      const curText = `${formatNumberWithCommas(targetVal * countP)}${ov.unit ? ` ${ov.unit}` : ''}`.trim();
      const label = (ov.label || 'CHỈ SỐ').toUpperCase();

      const cardW = Math.min(safeMaxW, Math.round(W * 0.72));
      const cardH = Math.round(H * 0.095);
      const x = Math.round((W - cardW) / 2);
      const y = stackY;

      // Frosted dark glass card
      ctx.fillStyle = 'rgba(15, 23, 42, 0.80)';
      ctx.strokeStyle = accent;
      ctx.lineWidth = Math.max(3, Math.round(W * 0.0045));
      ctx.beginPath();
      ctx.roundRect(x, y, cardW, cardH, 20);
      ctx.fill();
      ctx.stroke();

      ctx.fillStyle = '#CBD5E1';
      ctx.font = `800 ${Math.round(W * 0.024)}px "Arial Rounded MT Bold", Arial, sans-serif`;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText(label, x + cardW / 2, y + cardH * 0.28);

      ctx.fillStyle = accent;
      ctx.font = `900 ${Math.round(W * 0.056)}px "Arial Rounded MT Bold", Arial, sans-serif`;
      ctx.fillText(curText, x + cardW / 2, y + cardH * 0.68, cardW - 28);

      stackY += cardH + Math.round(H * 0.016);
    } else if (ov.type === 'definition_card') {
      const term = (ov.term || ov.label || 'KHÁI NIỆM').toUpperCase();
      const desc = (ov.description || '').trim();
      const cardW = Math.min(safeMaxW, Math.round(W * 0.82));
      const cardH = Math.round(H * (desc.length > 42 ? 0.11 : 0.09));
      const x = Math.round((W - cardW) / 2);
      const y = stackY;

      ctx.fillStyle = 'rgba(15, 23, 42, 0.82)';
      ctx.strokeStyle = 'rgba(255, 255, 255, 0.22)';
      ctx.lineWidth = 2.5;
      ctx.beginPath();
      ctx.roundRect(x, y, cardW, cardH, 18);
      ctx.fill();
      ctx.stroke();

      // Left vertical accent stripe
      ctx.fillStyle = accent;
      ctx.beginPath();
      ctx.roundRect(x + 12, y + 14, 7, cardH - 28, 4);
      ctx.fill();

      ctx.fillStyle = accent;
      ctx.font = `900 ${Math.round(W * 0.03)}px "Arial Rounded MT Bold", Arial, sans-serif`;
      ctx.textAlign = 'left';
      ctx.textBaseline = 'top';
      ctx.fillText(term, x + 32, y + 14, cardW - 46);

      if (desc) {
        ctx.fillStyle = '#F1F5F9';
        const dFont = Math.round(W * 0.027);
        ctx.font = `600 ${dFont}px "Helvetica Neue", Arial, sans-serif`;
        // Simple 2-line wrap
        const words = desc.split(/\s+/);
        let line1 = '';
        let line2 = '';
        for (const w of words) {
          const test = line1 ? `${line1} ${w}` : w;
          if (ctx.measureText(test).width <= cardW - 48) line1 = test;
          else line2 = line2 ? `${line2} ${w}` : w;
        }
        ctx.fillText(line1, x + 32, y + Math.round(cardH * 0.45), cardW - 48);
        if (line2) {
          ctx.fillText(line2, x + 32, y + Math.round(cardH * 0.72), cardW - 48);
        }
      }
      stackY += cardH + Math.round(H * 0.016);
    } else if (ov.type === 'chapter_stamp') {
      const label = (ov.label || 'MỐC THỜI GIAN').toUpperCase();
      const fontSize = Math.round(W * 0.029);
      ctx.font = `900 ${fontSize}px "Arial Rounded MT Bold", Arial, sans-serif`;
      const pillW = Math.min(safeMaxW, Math.round(ctx.measureText(label).width + W * 0.11));
      const pillH = Math.round(fontSize * 1.95);
      const x =
        ov.position === 'top_left'
          ? safeMarginX
          : ov.position === 'top_right'
          ? W - safeMarginX - pillW
          : Math.round((W - pillW) / 2);
      const y = stackY;

      ctx.fillStyle = 'rgba(15, 23, 42, 0.80)';
      ctx.strokeStyle = accent;
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.roundRect(x, y, pillW, pillH, pillH / 2);
      ctx.fill();
      ctx.stroke();

      // Accent dot
      ctx.fillStyle = accent;
      ctx.beginPath();
      ctx.arc(x + Math.round(pillH * 0.46), y + pillH / 2, Math.round(pillH * 0.16), 0, Math.PI * 2);
      ctx.fill();

      ctx.fillStyle = '#FFFFFF';
      ctx.textAlign = 'left';
      ctx.textBaseline = 'middle';
      ctx.fillText(label, x + Math.round(pillH * 0.82), y + pillH / 2 + 1, pillW - pillH);

      stackY += pillH + Math.round(H * 0.014);
    } else {
      // `callout_badge` — glassmorphism tag + delicate pointer leader line!
      const label = (ov.label || 'ĐIỂM NỔI BẬT').toUpperCase();
      const fontSize = Math.round(W * 0.03);
      ctx.font = `900 ${fontSize}px "Arial Rounded MT Bold", Arial, sans-serif`;
      const bw = Math.min(safeMaxW * 0.72, Math.round(ctx.measureText(label).width + W * 0.09));
      const bh = Math.round(fontSize * 1.95);
      const x =
        ov.position === 'top_left'
          ? safeMarginX
          : ov.position === 'top_right'
          ? W - safeMarginX - bw
          : Math.round((W - bw) / 2);
      const y = stackY;

      ctx.fillStyle = 'rgba(15, 23, 42, 0.76)';
      ctx.strokeStyle = accent;
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.roundRect(x, y, bw, bh, 14);
      ctx.fill();
      ctx.stroke();

      ctx.fillStyle = '#FFFFFF';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText(label, x + bw / 2, y + bh / 2 + 1, bw - 20);

      // Thin leader line + pointer dot extending slightly downward toward subject
      const lx = x + bw / 2;
      const ly0 = y + bh;
      const ly1 = ly0 + Math.round(H * 0.032);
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

      stackY += bh + Math.round(H * 0.044);
    }

    ctx.restore();
  }
}

/**
 * Layer 1 — Kinetic Subtitles with Keyword Highlighting (`highlightWords[]`) + subtle scale pop
 * strictly inside the 9:16 bottom Safe Zone (`y = 75.5%`).
 */
export function drawKineticSubtitlesLayer(
  ctx: CanvasRenderingContext2D,
  W: number,
  H: number,
  words: string[],
  activeWordIdx: number,
  highlightWords: string[] | null | undefined,
  isDialogue: boolean
): void {
  if (!words || words.length === 0) return;

  const hlSet = new Set(
    (highlightWords || []).map((w) => w.toLowerCase().replace(/[.,!?;:"“”()]/g, '').trim()).filter(Boolean)
  );
  const baseFontSize = Math.round(W * 0.06);
  const centerY = Math.round(H * 0.755);
  const maxLineW = W * 0.86;

  ctx.save();
  ctx.font = `900 ${baseFontSize}px "Arial Rounded MT Bold", "Helvetica Neue", Arial, sans-serif`;
  ctx.textBaseline = 'middle';
  ctx.lineJoin = 'round';

  const gap = Math.round(baseFontSize * 0.28);
  const widths = words.map((w) => ctx.measureText(w).width);
  let totalW = widths.reduce((a, b) => a + b, 0) + gap * Math.max(0, words.length - 1);
  const scaleFit = totalW > maxLineW ? maxLineW / totalW : 1.0;
  totalW *= scaleFit;

  let cursorX = (W - totalW) / 2;
  for (let i = 0; i < words.length; i++) {
    const word = words[i];
    const cleanWord = word.toLowerCase().replace(/[.,!?;:"“”()]/g, '').trim();
    const isKeyword = hlSet.has(cleanWord) || /\d/.test(word);
    const isActive = i === activeWordIdx;
    const wScaled = widths[i] * scaleFit;
    const cx = cursorX + wScaled / 2;

    const popScale = isActive ? 1.09 : isKeyword ? 1.04 : 1.0;
    const fillHex = isKeyword
      ? '#FACC15'
      : isActive
      ? isDialogue
        ? '#FDE047'
        : '#38BDF8'
      : isDialogue
      ? '#FEF08A'
      : '#FFFFFF';

    ctx.save();
    ctx.translate(cx, centerY);
    ctx.scale(scaleFit * popScale, scaleFit * popScale);
    ctx.textAlign = 'center';

    ctx.shadowColor = 'rgba(0, 0, 0, 0.48)';
    ctx.shadowBlur = 10;
    ctx.shadowOffsetY = 5;
    ctx.strokeStyle = INK_HEX;
    ctx.lineWidth = Math.max(10, Math.round(baseFontSize * 0.22));
    ctx.strokeText(word, 0, 0);

    ctx.shadowColor = 'transparent';
    ctx.fillStyle = fillHex;
    ctx.fillText(word, 0, 0);
    ctx.restore();

    cursorX += wScaled + gap * scaleFit;
  }

  ctx.restore();
}
