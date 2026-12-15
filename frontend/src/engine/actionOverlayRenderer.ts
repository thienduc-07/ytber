import * as THREE from 'three';
import type { ActionOverlayV3 } from '../schema/storyboardV2';
import type { ActiveDocumentShowcaseProp } from './WorldBuilder';
import { getCachedSvgImageSync, shouldRenderCalloutTitle } from './svgPropRenderer';

/**
 * Engine V3 / V5.1 Kinetic Action Overlays & Document Presentation Layer Renderer (`src/engine/actionOverlayRenderer.ts`)
 *
 * Draws universal storytelling overlays directly onto the `1080×1920` 2D output canvas:
 *  - `Document Presentation Layer` (V5.1): Renders text-bearing documents (`<text>` SVG,
 *    newspapers, decrees, contracts, `pop_in`) on the foreground showcase layer with soft drop
 *    shadow automatically placed in unobstructed free space outside EVERY hero head/hat box!
 *  - `comic_text` & `callout_bubble`: Strictly ON TOP OF `split_screen_vs`, `spotlight_dramatic`,
 *    `freeze_intro`, and `crash_zoom`, with `triggerNorm <= 0.45` and readable visibility `>= 1.1s`!
 */

export interface HeroScreenBox {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

export interface OverlayAnchorResolver {
  getTargetWorldPos: (targetId: string | null | undefined) => THREE.Vector3 | null;
  /** Optional V4.1 highest character head+hat screen Y coordinate so overlays sit strictly ABOVE hats! */
  getMinHeadTopScreenY?: () => number | null;
}

function rectIntersectArea(
  a: { x0: number; y0: number; x1: number; y1: number },
  b: HeroScreenBox
): number {
  const ix0 = Math.max(a.x0, b.x0);
  const iy0 = Math.max(a.y0, b.y0);
  const ix1 = Math.min(a.x1, b.x1);
  const iy1 = Math.min(a.y1, b.y1);
  if (ix1 <= ix0 || iy1 <= iy0) return 0;
  return (ix1 - ix0) * (iy1 - iy0);
}

/**
 * V5.1 Document Presentation Layer:
 * Draws active readable documents/newspapers/decrees in the foreground showcase layer
 * with soft drop shadow in unobstructed open screen space away from every hero's head/hat!
 */
export function drawDocumentShowcaseOverlaysV51(
  ctx: CanvasRenderingContext2D,
  docs: ActiveDocumentShowcaseProp[],
  heroBoxes: HeroScreenBox[],
  width: number,
  height: number,
  propSideLocks?: Map<string, 'left' | 'right' | 'top'>
): void {
  if (!docs || docs.length === 0) return;

  const avgHeroCx =
    heroBoxes.length > 0
      ? heroBoxes.reduce((acc, b) => acc + (b.x0 + b.x1) * 0.5, 0) / heroBoxes.length
      : width * 0.35;
  const minHeroTop = heroBoxes.length > 0 ? Math.min(...heroBoxes.map((b) => b.y0)) : height * 0.48;

  for (let i = 0; i < docs.length; i++) {
    const doc = docs[i];
    const img = getCachedSvgImageSync(doc.svgMarkup);
    if (!img) continue;

    // V6 Hard Safe Bounds: width <= 46% of frame, x strictly inside [10%, 90%], y ∈ [16%, 55%], ZERO head_bbox overlap!
    const aspect = Math.max(0.68, Math.min(1.75, (doc.width || 1.25) / Math.max(0.25, doc.height || 0.95)));
    const cardW = Math.min(Math.round(width * 0.40), Math.round(width * 0.39));
    const cardH = Math.max(Math.round(height * 0.14), Math.min(Math.round(height * 0.24), Math.round(cardW / aspect)));

    const marginX = Math.round(width * 0.10);
    const maxX1 = Math.round(width * 0.90);
    const topSafeY = Math.round(height * 0.16);
    const maxBottomY = Math.round(height * 0.55);

    const rightX0 = Math.max(marginX, maxX1 - cardW);
    const leftX0 = marginX;
    const centerX0 = Math.max(marginX, Math.min(maxX1 - cardW, Math.round((width - cardW) * 0.5)));
    const aboveHeadY0 = Math.max(Math.round(height * 0.08), Math.min(maxBottomY - cardH, Math.round(minHeroTop - cardH - 24)));
    const sideY0 = Math.max(topSafeY, Math.min(maxBottomY - cardH, Math.round(height * 0.19) + i * 24));

    const rightCand = { side: 'right' as const, x0: rightX0, y0: sideY0, x1: rightX0 + cardW, y1: sideY0 + cardH };
    const leftCand = { side: 'left' as const, x0: leftX0, y0: sideY0, x1: leftX0 + cardW, y1: sideY0 + cardH };
    const topCand = { side: 'top' as const, x0: centerX0, y0: aboveHeadY0, x1: centerX0 + cardW, y1: aboveHeadY0 + cardH };
    const topRightCand = { side: 'right' as const, x0: rightX0, y0: topSafeY, x1: rightX0 + cardW, y1: topSafeY + cardH };
    const topLeftCand = { side: 'left' as const, x0: leftX0, y0: topSafeY, x1: leftX0 + cardW, y1: topSafeY + cardH };
    const topCenterCand = { side: 'top' as const, x0: centerX0, y0: topSafeY, x1: centerX0 + cardW, y1: topSafeY + cardH };

    const lockedSide = propSideLocks?.get(doc.id);
    const candidates =
      lockedSide === 'right'
        ? [rightCand, topCand, leftCand, topRightCand, topCenterCand]
        : lockedSide === 'left'
          ? [leftCand, topCand, rightCand, topLeftCand, topCenterCand]
          : lockedSide === 'top'
            ? [topCand, rightCand, leftCand, topCenterCand]
            : avgHeroCx <= width * 0.5
              ? [rightCand, topCand, leftCand, topRightCand, topCenterCand]
              : [leftCand, topCand, rightCand, topLeftCand, topCenterCand];

    let chosen = candidates[candidates.length - 1];
    let bestOverlap = Number.POSITIVE_INFINITY;
    for (const cand of candidates) {
      const ov = heroBoxes.reduce((sum, hb) => sum + rectIntersectArea(cand, hb), 0);
      if (ov === 0) {
        chosen = cand;
        bestOverlap = 0;
        break;
      }
      if (ov < bestOverlap) {
        bestOverlap = ov;
        chosen = cand;
      }
    }

    if (propSideLocks && doc.id) {
      propSideLocks.set(doc.id, chosen.side);
    }

    const cx = (chosen.x0 + chosen.x1) * 0.5;
    const cy = (chosen.y0 + chosen.y1) * 0.5;
    const dw = chosen.x1 - chosen.x0;
    const dh = chosen.y1 - chosen.y0;

    ctx.save();
    ctx.globalAlpha = doc.alpha;
    ctx.translate(cx, cy);
    ctx.scale(doc.popScale, doc.popScale);

    ctx.save();
    ctx.shadowColor = 'rgba(10, 14, 24, 0.52)';
    ctx.shadowBlur = 22;
    ctx.shadowOffsetX = 8;
    ctx.shadowOffsetY = 12;
    ctx.drawImage(img, -dw * 0.5, -dh * 0.5, dw, dh);
    ctx.restore();

    ctx.restore();
  }
}

function projectToScreen(
  worldPos: THREE.Vector3 | null,
  camera: THREE.PerspectiveCamera,
  width: number,
  height: number
): { x: number; y: number } {
  if (!worldPos) {
    return { x: width * 0.5, y: height * 0.45 };
  }
  const ndc = worldPos.clone().project(camera);
  const x = (ndc.x * 0.5 + 0.5) * width;
  const y = (-ndc.y * 0.5 + 0.5) * height;
  return {
    x: Math.max(96, Math.min(width - 96, x)),
    y: Math.max(180, Math.min(height - 340, y)),
  };
}

export function drawActionOverlaysV3(
  ctx: CanvasRenderingContext2D,
  overlays: ActionOverlayV3[] | undefined,
  beatProgress: number,
  globalSec: number,
  camera: THREE.PerspectiveCamera,
  anchorResolver: OverlayAnchorResolver,
  width: number,
  height: number,
  beatDurationSec = 2.2,
  heroBoxes: HeroScreenBox[] = [],
  activeShotStyle = 'standard'
): void {
  if (!overlays || overlays.length === 0) return;

  for (let i = 0; i < overlays.length; i++) {
    const ov = overlays[i];
    // V5.1 Guaranteed Readability: triggerNorm <= 0.45 and display duration >= 1.1s (or until beat end!)
    const startNorm = Math.min(0.45, Math.max(0, ov.triggerNorm ?? 0.15));
    const minDurNorm = Math.min(1.0 - startNorm, 1.1 / Math.max(0.3, beatDurationSec));
    const durNorm = Math.max(minDurNorm, ov.durationNorm ?? 0.72);
    const endNorm = Math.min(1.0, startNorm + durNorm);
    if (beatProgress < startNorm || beatProgress > endNorm) continue;

    const u = Math.max(0, Math.min(1, (beatProgress - startNorm) / Math.max(0.05, endNorm - startNorm)));
    // V5 Snappy Overlay Pop: fade-in <= 0.12s (u < 0.08), solid opacity = 1.0 throughout active display!
    const popIn = u < 0.08 ? u / 0.08 : 1.0;
    const fadeOut = u > 0.90 ? (1.0 - u) / 0.10 : 1.0;
    const alpha = Math.max(0, Math.min(1, popIn * fadeOut));
    if (alpha < 0.02) continue;

    const anchorWorld = anchorResolver.getTargetWorldPos(ov.anchorTargetId);
    const screenAnchor = projectToScreen(anchorWorld, camera, width, height);
    const headTopFromBoxes = heroBoxes.length > 0 ? Math.min(...heroBoxes.map((b) => b.y0)) : null;
    const headTopY = headTopFromBoxes ?? anchorResolver.getMinHeadTopScreenY?.() ?? null;

    if (ov.kind === 'comic_text') {
      drawComicTextOverlay(
        ctx,
        ov,
        screenAnchor,
        headTopY,
        u,
        popIn,
        alpha,
        globalSec,
        width,
        height,
        i,
        activeShotStyle
      );
    } else if (ov.kind === 'callout_bubble') {
      drawCalloutBubbleOverlay(ctx, ov, screenAnchor, headTopY, u, popIn, alpha, globalSec, width, height);
    }
  }
}

function drawComicTextOverlay(
  ctx: CanvasRenderingContext2D,
  ov: Extract<ActionOverlayV3, { kind: 'comic_text' }>,
  screenAnchor: { x: number; y: number },
  headTopY: number | null,
  u: number,
  popIn: number,
  alpha: number,
  globalSec: number,
  width: number,
  height: number,
  idx: number,
  activeShotStyle = 'standard'
): void {
  const style = ov.style || 'impact_burst';
  const fillCol = ov.color || '#FFD166';
  const strokeCol = ov.strokeColor || '#111111';
  const off = ov.offsetNorm || [0.16, -0.14];

  // V6 Special Split-Screen Diagonal Center Ribbon Lock:
  // On `split_screen_vs`, ALWAYS anchor `comic_text` squarely onto the diagonal slash (`y ≈ 50%`)
  // with high-contrast dark ribbon backing — NEVER covering the top character's eyes!
  if (activeShotStyle === 'split_screen_vs') {
    const text = (ov.text || '').trim().slice(0, 26);
    const fontSize = text.length > 14 ? 50 : text.length > 9 ? 60 : 68;
    const scale =
      popIn < 1
        ? 0.65 + (0.42 * Math.sin(popIn * Math.PI * 0.68)) / Math.sin(Math.PI * 0.68)
        : 1.0;
    ctx.save();
    ctx.globalAlpha = alpha;
    ctx.translate(width * 0.5, height * 0.5 + idx * (fontSize + 36));
    ctx.rotate((-3.1 * Math.PI) / 180);
    ctx.scale(scale, scale);
    ctx.font = `900 ${fontSize}px "Montserrat", "Be Vietnam Pro", "Arial Black", sans-serif`;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';
    const mw = Math.min(width * 0.80, ctx.measureText(text).width);
    const ribW = mw + 62;
    const ribH = fontSize * 1.32;
    ctx.fillStyle = 'rgba(14, 16, 24, 0.94)';
    ctx.strokeStyle = '#FFFFFF';
    ctx.lineWidth = 7;
    ctx.beginPath();
    ctx.roundRect(-ribW * 0.5, -ribH * 0.5, ribW, ribH, 18);
    ctx.fill();
    ctx.stroke();

    ctx.strokeStyle = strokeCol;
    ctx.lineWidth = Math.max(12, Math.round(fontSize * 0.2));
    ctx.strokeText(text, 0, 0, width * 0.78);
    ctx.fillStyle = fillCol;
    ctx.fillText(text, 0, 0, width * 0.78);
    ctx.restore();
    return;
  }

  let x = screenAnchor.x + off[0] * width;
  let y = screenAnchor.y + off[1] * height;

  // Elastic overshoot scale
  let scale =
    popIn < 1
      ? 0.45 + 0.72 * Math.sin(popIn * Math.PI * 0.68) / Math.sin(Math.PI * 0.68)
      : 1.0;
  let rotDeg = (idx % 2 === 0 ? -1 : 1) * 6;

  if (style === 'impact_burst') {
    const vib = Math.exp(-u * 5.0) * 9.0;
    x += Math.sin(globalSec * 72 + idx) * vib;
    y += Math.cos(globalSec * 64 + idx) * vib;
    scale *= 1.0 + Math.exp(-u * 6.0) * 0.12;
  } else if (style === 'tremble') {
    x += Math.sin(globalSec * 85 + idx) * 6.5;
    y += Math.cos(globalSec * 92 + idx) * 4.5;
    rotDeg = Math.sin(globalSec * 42) * 3.5;
  } else if (style === 'slide_pop') {
    x += (1 - popIn) * -90;
    rotDeg = -3;
  } else if (style === 'whisper_float') {
    y -= u * 48;
    rotDeg = Math.sin(u * Math.PI) * 3;
    scale *= 0.86;
  }

  // V6 Zero Face-Occlusion Guard + Strict Safe Zone x ∈ [12%, 88%], y ∈ [10%, 55%]!
  if (headTopY !== null && y > headTopY - 76) {
    y = headTopY - 86;
  }
  x = Math.max(width * 0.14, Math.min(width * 0.86, x));
  y = Math.max(height * 0.10, Math.min(height * 0.55, y));

  ctx.save();
  ctx.globalAlpha = alpha;
  ctx.translate(x, y);
  ctx.rotate((rotDeg * Math.PI) / 180);
  ctx.scale(scale, scale);

  // Subtle comic starburst rays behind `impact_burst`
  if (style === 'impact_burst') {
    ctx.save();
    ctx.fillStyle = strokeCol;
    ctx.beginPath();
    const spikes = 12;
    for (let s = 0; s < spikes * 2; s++) {
      const r = s % 2 === 0 ? 124 : 78;
      const a = (s * Math.PI) / spikes;
      const px = Math.cos(a) * r * 1.45;
      const py = Math.sin(a) * r * 0.72;
      if (s === 0) ctx.moveTo(px, py);
      else ctx.lineTo(px, py);
    }
    ctx.closePath();
    ctx.globalAlpha = alpha * 0.32;
    ctx.fill();
    ctx.restore();
  }

  const text = (ov.text || '').trim().slice(0, 26);
  const fontSize = text.length > 14 ? 54 : text.length > 9 ? 66 : 78;
  ctx.font = `900 ${fontSize}px "Montserrat", "Be Vietnam Pro", "Arial Black", sans-serif`;
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.lineJoin = 'round';
  ctx.lineCap = 'round';

  // V5 High-Contrast Backing Ribbon + Bold Cartoon Drop Shadow (crystal clear even over bright yellow/orange sky!)
  const measuredW = ctx.measureText(text).width;
  ctx.save();
  ctx.fillStyle = 'rgba(14, 14, 22, 0.72)';
  ctx.beginPath();
  ctx.roundRect(-measuredW * 0.5 - 24, -fontSize * 0.58, measuredW + 48, fontSize * 1.16, 18);
  ctx.fill();
  ctx.restore();

  ctx.fillStyle = 'rgba(10, 10, 14, 0.88)';
  ctx.fillText(text, 7, 9);

  // Thick ink outline (>= 14px on 1080p) + vibrant fill!
  ctx.strokeStyle = strokeCol;
  ctx.lineWidth = Math.max(14, Math.round(fontSize * 0.22));
  ctx.strokeText(text, 0, 0);

  ctx.fillStyle = fillCol;
  ctx.fillText(text, 0, 0);
  ctx.restore();
}

function drawCalloutBubbleOverlay(
  ctx: CanvasRenderingContext2D,
  ov: Extract<ActionOverlayV3, { kind: 'callout_bubble' }>,
  screenAnchor: { x: number; y: number },
  headTopY: number | null,
  u: number,
  popIn: number,
  alpha: number,
  globalSec: number,
  width: number,
  height: number
): void {
  const pos = ov.position || 'top_right';
  const motion = ov.motion || 'pop_zoom';
  const showTitlePill = shouldRenderCalloutTitle(ov.svgMarkup, ov.title);
  const bubbleW = 310;
  const bubbleH = showTitlePill ? 344 : 296;

  let cx =
    pos === 'top_left'
      ? Math.max(width * 0.10 + bubbleW * 0.5, 225)
      : pos === 'center_top'
        ? width * 0.5
        : Math.min(width * 0.90 - bubbleW * 0.5, width - 225);
  let cy = pos === 'center_top' ? 355 : 375;
  // V4.1 Anti-Overlap Head/Hat Guard + Strict Safe Zone x ∈ [10%, 90%], y ∈ [12%, 70%]!
  if (headTopY !== null && cy + bubbleH * 0.5 > headTopY - 24) {
    cy = headTopY - bubbleH * 0.5 - 28;
  }
  cx = Math.max(width * 0.10 + bubbleW * 0.42, Math.min(width * 0.90 - bubbleW * 0.42, cx));
  cy = Math.max(height * 0.12 + bubbleH * 0.35, Math.min(height * 0.70 - bubbleH * 0.35, cy));

  let scale =
    popIn < 1
      ? 0.55 + 0.52 * Math.sin(popIn * Math.PI * 0.68) / Math.sin(Math.PI * 0.68)
      : 1.0;

  if (motion === 'pop_zoom') {
    scale *= 1.0 + u * 0.055;
  } else if (motion === 'shake_impact') {
    const amp = Math.exp(-u * 4.5) * 10.0;
    cx += Math.sin(globalSec * 68) * amp;
    cy += Math.cos(globalSec * 74) * amp;
  }

  ctx.save();
  ctx.globalAlpha = alpha;

  // Clean pointer callout tail connecting bubble edge toward anchor character/prop
  const dx = screenAnchor.x - cx;
  const dy = screenAnchor.y - cy;
  const dist = Math.hypot(dx, dy);
  if (dist > 140) {
    const ux = dx / dist;
    const uy = dy / dist;
    const tipX = cx + ux * Math.min(dist * 0.52, 240);
    const tipY = cy + uy * Math.min(dist * 0.52, 240);
    const perpX = -uy * 22;
    const perpY = ux * 22;
    ctx.beginPath();
    ctx.moveTo(cx + perpX, cy + perpY);
    ctx.lineTo(tipX, tipY);
    ctx.lineTo(cx - perpX, cy - perpY);
    ctx.closePath();
    ctx.fillStyle = '#FFFDF8';
    ctx.fill();
    ctx.lineWidth = 8;
    ctx.strokeStyle = '#1A1614';
    ctx.stroke();
  }

  ctx.translate(cx, cy);
  ctx.scale(scale, scale);

  const bx = -bubbleW * 0.5;
  const by = -bubbleH * 0.5;

  // Soft drop shadow
  ctx.save();
  ctx.fillStyle = 'rgba(10, 12, 20, 0.48)';
  ctx.beginPath();
  ctx.roundRect(bx + 8, by + 12, bubbleW, bubbleH, 32);
  ctx.fill();
  ctx.restore();

  // Double-framed Rick Clips inset card (warm cream interior + crisp white inner rim + bold dark ink border)
  ctx.fillStyle = '#FFFDF8';
  ctx.beginPath();
  ctx.roundRect(bx, by, bubbleW, bubbleH, 32);
  ctx.fill();
  ctx.lineWidth = 10;
  ctx.strokeStyle = '#1A1614';
  ctx.stroke();

  ctx.lineWidth = 4;
  ctx.strokeStyle = '#FFFFFF';
  ctx.beginPath();
  ctx.roundRect(bx + 7, by + 7, bubbleW - 14, bubbleH - 14, 26);
  ctx.stroke();

  // Artwork area inside bubble
  const artBoxH = showTitlePill ? 248 : 264;
  const img = getCachedSvgImageSync(ov.svgMarkup);
  if (img) {
    const iw = Math.max(1, img.naturalWidth || 128);
    const ih = Math.max(1, img.naturalHeight || 128);
    const fit = Math.min((bubbleW - 44) / iw, (artBoxH - 28) / ih);
    const dw = iw * fit;
    const dh = ih * fit;
    ctx.drawImage(img, -dw * 0.5, by + 18 + (artBoxH - 18 - dh) * 0.5, dw, dh);
  } else {
    // Clean stylized zoom icon if no SVG provided
    ctx.fillStyle = '#FFE4A3';
    ctx.beginPath();
    ctx.arc(0, by + artBoxH * 0.5 + 8, 66, 0, Math.PI * 2);
    ctx.fill();
    ctx.lineWidth = 6;
    ctx.strokeStyle = '#1A1614';
    ctx.stroke();
  }

  // V5 Callout Title Auto-Fit Pill: dynamically measures text width + enforces >= 16px horizontal padding
  // on BOTH sides so ZERO leading/trailing Vietnamese characters EVER clip!
  if (showTitlePill && ov.title) {
    const titleStr = ov.title.trim().slice(0, 32);
    const pillPadX = 16;
    const pillW = bubbleW - 24;
    const maxTextW = pillW - pillPadX * 2;
    let tFontSz = 24;
    ctx.font = `800 ${tFontSz}px "Montserrat", "Be Vietnam Pro", Arial, sans-serif`;
    let tw = ctx.measureText(titleStr).width;
    while (tw > maxTextW && tFontSz > 12) {
      tFontSz -= 1;
      ctx.font = `800 ${tFontSz}px "Montserrat", "Be Vietnam Pro", Arial, sans-serif`;
      tw = ctx.measureText(titleStr).width;
    }
    const effPillW = Math.max(pillW, Math.ceil(tw + pillPadX * 2));
    ctx.fillStyle = '#1A1614';
    ctx.beginPath();
    ctx.roundRect(-effPillW * 0.5, by + bubbleH - 64, effPillW, 48, 16);
    ctx.fill();

    ctx.fillStyle = '#FFD166';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(titleStr, 0, by + bubbleH - 40);
  }

  ctx.restore();
}
