import * as THREE from 'three';
import type {
  AppearanceOverrideV3,
  CastMemberV2,
  ShellTypeV3,
  VisualBeatV2,
  WorldZoneSpecV2,
} from '../schema/storyboardV2';

/**
 * Universal Infinite SVG Prop & Backdrop Renderer (`src/engine/svgPropRenderer.ts`)
 *
 * Strictly sanitizes inline `<svg>` markup, normalizes `viewBox`, generates automatic
 * `#1A1614` ink-outlined vector fallbacks for novel prop kinds lacking `svgMarkup`,
 * and rasterizes SVGs to crisp `512×512` RGBA textures backed by a content-hash cache.
 */

const _svgImageCache = new Map<string, HTMLImageElement>();
const _svgCanvasCache = new Map<string, HTMLCanvasElement>();
const MAX_CACHE_ENTRIES = 220;

function hashStringHex(str: string): string {
  let h1 = 0x811c9dc5;
  let h2 = 0x9e3779b9;
  for (let i = 0; i < str.length; i++) {
    const ch = str.charCodeAt(i);
    h1 ^= ch;
    h1 = Math.imul(h1, 0x01000193);
    h2 ^= ch + ((i & 0xff) << 3);
    h2 = Math.imul(h2, 0x85ebca6b);
  }
  return `${(h1 >>> 0).toString(16).padStart(8, '0')}${(h2 >>> 0).toString(16).padStart(8, '0')}`;
}

function escapeXml(text: string): string {
  return (text || '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

/**
 * Sanitize inline `<svg>...</svg>` safely (blocking `<script>`, `on*`, external links,
 * `<foreignObject>`, `<iframe>`, `javascript:`) and ensure `xmlns` + normalized `viewBox`.
 */
export function sanitizeSvgMarkupV3(rawSvg: string | null | undefined): string | null {
  if (!rawSvg || typeof rawSvg !== 'string') return null;
  const trimmed = rawSvg.trim();
  if (!trimmed || !/<svg\b/i.test(trimmed)) return null;

  const envMatch = trimmed.match(/<svg\b[\s\S]*?<\/svg\s*>/i);
  if (!envMatch) return null;
  let s = envMatch[0].slice(0, 64000);

  // Strip dangerous elements & event handlers & external URLs
  s = s.replace(/<\s*(script|foreignObject|iframe|object|embed|applet|link|meta|style)\b[^>]*>[\s\S]*?<\s*\/\s*\1\s*>/gi, '');
  s = s.replace(/<\s*(script|foreignObject|iframe|object|embed|applet|link|meta|image)\b[^>]*\/?\s*>/gi, '');
  s = s.replace(/\s+on[a-zA-Z]+\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)/gi, '');
  s = s.replace(/\s+(?:xlink:)?(?:href|src)\s*=\s*(?:"(?:https?:|javascript:|data:text\/html|\/\/)[^"]*"|'(?:https?:|javascript:|data:text\/html|\/\/)[^']*')/gi, '');
  s = s.replace(/url\(\s*['"]?(?:https?:|javascript:|\/\/)[^)]*\)/gi, 'none');
  s = s.replace(/javascript\s*:/gi, '');

  const openMatch = s.match(/^<svg\b([^>]*)>/i);
  if (!openMatch) return null;
  let attrs = openMatch[1];
  if (!/xmlns\s*=/i.test(attrs)) {
    attrs = ` xmlns="http://www.w3.org/2000/svg"${attrs}`;
  }
  if (!/viewBox\s*=/i.test(attrs)) {
    const wm = attrs.match(/\bwidth\s*=\s*["'](\d+(?:\.\d+)?)/i);
    const hm = attrs.match(/\bheight\s*=\s*["'](\d+(?:\.\d+)?)/i);
    const w = wm ? Math.max(16, Math.round(parseFloat(wm[1]))) : 128;
    const h = hm ? Math.max(16, Math.round(parseFloat(hm[1]))) : 128;
    attrs = ` viewBox="0 0 ${w} ${h}"${attrs}`;
  }

  let body = s.slice(openMatch[0].length);
  // V6 Opaque-Grey-Backdrop Guard: strip full-bleed solid neutral grey backdrop `<rect width="100%" height="100%" fill="#ccc"/>`
  // inside prop SVGs so RGBA textures ALWAYS stay crisp and transparent instead of turning into huge grey boxes!
  body = body.replace(
    /<rect\b[^>]*\bwidth\s*=\s*["']100%["'][^>]*\bheight\s*=\s*["']100%["'][^>]*\bfill\s*=\s*["']#(?:7[0-9a-f]|8[0-9a-f]|9[0-9a-f]|a[0-9a-f]|b[0-9a-f]|c[0-9a-f]|d[0-9a-f]){3}["'][^>]*\/?\s*>/gi,
    ''
  );

  return autofitSvgTextElementsV45(`<svg${attrs}>${body}`);
}

/**
 * V4.5 No-Clipped-SVG-Text Guard:
 * Automatically shrinks oversized `<text>` inside `svgMarkup` and clamps `x` within safe viewBox padding
 * so labels like `"BÁN SẮT VỤN"` NEVER clip off the edge!
 */
export function autofitSvgTextElementsV45(cleanSvg: string): string {
  if (!/<text\b/i.test(cleanSvg)) return cleanSvg;
  const vbMatch = cleanSvg.match(/viewBox\s*=\s*["']([^"']+)["']/i);
  const vbNums = vbMatch ? (vbMatch[1].match(/[+-]?\d+(?:\.\d+)?/g) || []).map(Number) : [0, 0, 128, 128];
  const vx = vbNums.length === 4 && vbNums[2] > 0 ? vbNums[0] : 0;
  const vw = vbNums.length === 4 && vbNums[2] > 0 ? vbNums[2] : 128;
  const safeMargin = vw * 0.07;
  const maxTextW = vw * 0.86;

  return cleanSvg.replace(/<text\b([^>]*)>([\s\S]*?)<\/text>/gi, (full, rawAttrs: string, body: string) => {
    const plain = body.replace(/<[^>]+>/g, '').trim();
    if (!plain) return full;
    let tAttrs = rawAttrs;
    const fsMatch = tAttrs.match(/\bfont-size\s*=\s*["']?(\d+(?:\.\d+)?)/i);
    let fs = fsMatch ? parseFloat(fsMatch[1]) : 16;
    let estW = Math.max(1, plain.length * fs * 0.64);
    if (estW > maxTextW) {
      const nextFs = Math.max(5, Math.round(fs * (maxTextW / estW) * 100) / 100);
      if (fsMatch) {
        tAttrs = tAttrs.replace(/(\bfont-size\s*=\s*["']?)\d+(?:\.\d+)?/i, `$1${nextFs}`);
      } else {
        tAttrs = `${tAttrs} font-size="${nextFs}"`;
      }
      fs = nextFs;
      estW = plain.length * fs * 0.64;
    }

    const anchorM = tAttrs.match(/\btext-anchor\s*=\s*["'](\w+)["']/i);
    const anchor = (anchorM ? anchorM[1] : 'start').toLowerCase();
    const xM = tAttrs.match(/\bx\s*=\s*["']([+-]?\d+(?:\.\d+)?)["']/i);
    if (xM) {
      const xVal = parseFloat(xM[1]);
      let clamped = xVal;
      if (anchor === 'middle') {
        const minX = vx + safeMargin + estW * 0.5;
        const maxX = vx + vw - safeMargin - estW * 0.5;
        clamped = minX > maxX ? vx + vw * 0.5 : Math.max(minX, Math.min(maxX, xVal));
      } else if (anchor === 'end') {
        clamped = Math.max(vx + safeMargin + estW, Math.min(vx + vw - safeMargin, xVal));
      } else {
        clamped = Math.max(vx + safeMargin, Math.min(vx + vw - safeMargin - estW, xVal));
      }
      if (Math.abs(clamped - xVal) > 0.5) {
        tAttrs = tAttrs.replace(/(\bx\s*=\s*["'])[+-]?\d+(?:\.\d+)?(["'])/i, `$1${Math.round(clamped * 10) / 10}$2`);
      }
    }
    return `<text${tAttrs}>${body}</text>`;
  });
}

export interface SafePropDimensionsV41 {
  width: number;
  height: number;
  clampedLocalX: number;
  bottomAnchored: boolean;
  isReadableDocument: boolean;
  isLargeEntity: boolean;
  isLowFurniture: boolean;
  isTabletopSmall: boolean;
  isSignBanner: boolean;
}

/** V5 Safe Rotation Clamp: strictly bounds `swing_use` / `shake_vibrate` inside ±12° (±0.2094 rad)! */
export function clampPropAnimRotationRadV5(animType: string, rawRad: number): number {
  const maxRad = (12 * Math.PI) / 180;
  if (animType === 'swing_use' || animType === 'shake_vibrate') {
    return Math.max(-maxRad, Math.min(maxRad, rawRad));
  }
  return rawRad;
}

/**
 * V4.1 / V5 Role-Based Prop Scale, Bottom-Anchor, Waist-Clearance & Frame Bounds Guard:
 *  - Readable documents / newspapers / decrees (`newspaper`, `tờ báo`, `decree`, `mật lệnh`, `contract`,
 *    `hợp đồng`, `document`, `tài liệu`, `notice`, `thông báo`, `letter`, `bức thư`, `map`, `bản đồ`):
 *    kept clearly legible at `34%–56%` of 9:16 screen width (`0.97m–1.46m`, NEVER shrunk to a 60px stamp!).
 *  - Large entities / animals / vehicles (`emu`, `đà điểu`, `bird`, `chim`, `truck`, `xe`, `elephant`,
 *    `horse`, `tower`, `cannon`, `ship`): strictly bounded inside `x ∈ [8%, 92%]` so heads/tails never clip!
 *  - Low furniture (`desk`, `table`, `counter`, `bàn`, `quầy`, `bench`): capped height `<= 0.95m` bottom-anchored.
 *  - Tiny tabletop items (`cup`, `mug`, `suitcase`, `vali`, `phone`, `lamp`, `bell`, `bowl`): capped `<= 0.62m`.
 */
export function computeSafePropDimensionsV41(
  kind: string,
  label?: string,
  localPosY = 0,
  width?: number,
  height?: number,
  layerDepth?: string,
  localPosX = 0
): SafePropDimensionsV41 {
  const low = `${kind || ''} ${label || ''}`.toLowerCase();
  const isBack = (layerDepth || 'mid').toLowerCase() === 'back';
  const isSignBanner = /sign|banner|biển hiệu|hoành phi/.test(low);
  const isReadableDocument =
    !isBack &&
    /(newspaper|tờ báo|\bbáo\b|decree|mật lệnh|chiếu chỉ|contract|hợp đồng|document|tài liệu|hồ sơ|notice|thông báo|letter|bức thư|poster|áp phích|map|bản đồ|biển nhỏ)/.test(
      low
    );
  const isLargeEntity =
    /(emu|đà điểu|bird|chim|truck|xe tải|car|ô tô|elephant|voi|horse|ngựa|tower|tháp|cannon|pháo|tank|ship|tàu|boat|thuyền|train|đoàn tàu)/.test(
      low
    );
  const isLowFurniture =
    !isBack &&
    !isReadableDocument &&
    /(\b(desk|table|counter|bench|stool|bàn|quầy|bục)\b|ban_lam_viec|ban_cafe|quay_bar)/.test(low);
  const isTabletopSmall =
    !isBack &&
    !isLowFurniture &&
    !isReadableDocument &&
    !isLargeEntity &&
    /(cup|mug|glass|\bly\b|\bcốc\b|suitcase|vali|briefcase|cặp|book|ledger|sổ|phone|điện thoại|bottle|chai|bowl|bát|tô|plate|đĩa|lamp|đèn bàn|bell|chuông|stamp|con dấu|money|tiền)/.test(
      low
    );

  const frameWorldW = 2.7;
  let w = width ?? (kind === 'custom_svg_prop' ? 1.55 : 1.35);
  let h = height ?? 1.35;
  if (isReadableDocument) {
    w = Math.max(frameWorldW * 0.36, Math.min(frameWorldW * 0.54, w));
    h = Math.max(0.72, Math.min(1.25, h >= 0.72 ? h : w * 0.78));
  } else if (isLowFurniture) {
    h = Math.min(h, 0.95);
    w = Math.min(w, 1.95);
  } else if (isTabletopSmall) {
    w = Math.min(w, 0.62);
    h = Math.min(h, 0.62);
  } else if (isLargeEntity && !isBack) {
    w = Math.min(w, frameWorldW * 0.78);
    h = Math.min(h, 2.35);
  }

  const maxHalfNorm = 0.42;
  const halfWNorm = Math.min(maxHalfNorm, (w / frameWorldW) * 0.5);
  const maxCenterX = Math.max(0, (maxHalfNorm - halfWNorm) * frameWorldW);
  const clampedLocalX = isBack ? localPosX : Math.max(-maxCenterX, Math.min(maxCenterX, localPosX));

  const bottomAnchored =
    !isSignBanner && (localPosY <= 0.82 || isLowFurniture || isTabletopSmall || isLargeEntity || h >= 2.0);
  return {
    width: w,
    height: h,
    clampedLocalX,
    bottomAnchored,
    isReadableDocument,
    isLargeEntity,
    isLowFurniture,
    isTabletopSmall,
    isSignBanner,
  };
}

/**
 * Automatic crisp ink-outlined SVG illustration fallback when a novel prop `kind`
 * omits `svgMarkup` — ensures ZERO invisible props for ANY story topic!
 */
export function buildFallbackPropSvgV3(
  kind: string,
  label?: string,
  accentHex = '#FFB84D',
  bgHex = '#243044'
): string {
  const cleanLabel = (label || kind || 'Đạo cụ').replace(/\s+/g, ' ').trim();
  const shortText = escapeXml(cleanLabel.slice(0, 16));
  const initial = escapeXml((cleanLabel.slice(0, 1) || '★').toUpperCase());
  const acc = /^#[0-9a-fA-F]{6}$/.test(accentHex) ? accentHex : '#FFB84D';
  const bg = /^#[0-9a-fA-F]{6}$/.test(bgHex) ? bgHex : '#243044';

  return (
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128">` +
    `<rect x="10" y="12" width="108" height="104" rx="20" fill="${bg}" stroke="#1A1614" stroke-width="6"/>` +
    `<rect x="18" y="20" width="92" height="58" rx="12" fill="${acc}" stroke="#1A1614" stroke-width="4"/>` +
    `<circle cx="64" cy="49" r="20" fill="#FFF8EC" stroke="#1A1614" stroke-width="4"/>` +
    `<text x="64" y="57" text-anchor="middle" fill="#1A1614" font-family="Arial,sans-serif" font-weight="900" font-size="24">${initial}</text>` +
    `<text x="64" y="102" text-anchor="middle" fill="#F8FAFC" font-family="Arial,sans-serif" font-weight="800" font-size="13">${shortText}</text>` +
    `</svg>`
  );
}

/**
 * Decode & cache an `HTMLImageElement` from sanitized SVG markup by content hash.
 */
export async function rasterizeSvgToImageCached(rawSvg: string | null | undefined): Promise<HTMLImageElement | null> {
  const clean = sanitizeSvgMarkupV3(rawSvg);
  if (!clean) return null;
  const key = hashStringHex(clean);
  const existing = _svgImageCache.get(key);
  if (existing) return existing;

  const blob = new Blob([clean], { type: 'image/svg+xml;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  try {
    const img = await new Promise<HTMLImageElement>((resolve, reject) => {
      const el = new Image();
      el.onload = () => resolve(el);
      el.onerror = (e) => reject(e);
      el.src = url;
    });
    if (_svgImageCache.size >= MAX_CACHE_ENTRIES) {
      const firstKey = _svgImageCache.keys().next().value;
      if (firstKey) _svgImageCache.delete(firstKey);
    }
    _svgImageCache.set(key, img);
    return img;
  } catch {
    return null;
  } finally {
    URL.revokeObjectURL(url);
  }
}

/**
 * Synchronously retrieves an already-decoded SVG `HTMLImageElement` from the content-hash cache.
 */
export function getCachedSvgImageSync(rawSvg: string | null | undefined): HTMLImageElement | null {
  const clean = sanitizeSvgMarkupV3(rawSvg);
  if (!clean) return null;
  return _svgImageCache.get(hashStringHex(clean)) ?? null;
}

/**
 * Rasterize sanitized SVG into a hash-cached crisp RGBA canvas (`512×512` default).
 */
export async function rasterizeSvgToCanvasCached(
  rawSvg: string | null | undefined,
  size = 512
): Promise<HTMLCanvasElement | null> {
  const clean = sanitizeSvgMarkupV3(rawSvg);
  if (!clean) return null;
  const clampedSize = Math.max(64, Math.min(1024, Math.round(size)));
  const cacheKey = `${hashStringHex(clean)}_${clampedSize}`;
  const hit = _svgCanvasCache.get(cacheKey);
  if (hit) return hit;

  const img = await rasterizeSvgToImageCached(clean);
  if (!img) return null;

  const c = document.createElement('canvas');
  c.width = clampedSize;
  c.height = clampedSize;
  const ctx = c.getContext('2d')!;
  ctx.clearRect(0, 0, clampedSize, clampedSize);

  // Preserve original SVG aspect ratio inside square texture (`contain` — ZERO stretching!)
  const iw = Math.max(1, img.naturalWidth || clampedSize);
  const ih = Math.max(1, img.naturalHeight || clampedSize);
  const scale = Math.min((clampedSize * 0.94) / iw, (clampedSize * 0.94) / ih);
  const dw = iw * scale;
  const dh = ih * scale;
  ctx.drawImage(img, (clampedSize - dw) * 0.5, (clampedSize - dh) * 0.5, dw, dh);

  // V6 Alpha & Flat-Grey-Block Sanity Check: reject empty or 100%-opaque monochromatic grey boxes
  // so `swap_state` automatically falls back cleanly to base `svgMarkup` instead of covering half the screen!
  try {
    const data = ctx.getImageData(0, 0, clampedSize, clampedSize).data;
    const step = 16; // fast deterministic sampling
    let total = 0;
    let visible = 0;
    let transparent = 0;
    let sumR = 0;
    let sumG = 0;
    let sumB = 0;
    let sumR2 = 0;
    for (let y = 0; y < clampedSize; y += step) {
      for (let x = 0; x < clampedSize; x += step) {
        const idx = (y * clampedSize + x) * 4;
        const a = data[idx + 3];
        total++;
        if (a > 24) {
          visible++;
          const r = data[idx];
          const g = data[idx + 1];
          const b = data[idx + 2];
          sumR += r;
          sumG += g;
          sumB += b;
          sumR2 += r * r;
        } else {
          transparent++;
        }
      }
    }
    const visFrac = visible / Math.max(1, total);
    const transFrac = transparent / Math.max(1, total);
    if (visFrac < 0.012) return null;
    if (transFrac < 0.02 && visible > 4) {
      const meanR = sumR / visible;
      const meanG = sumG / visible;
      const meanB = sumB / visible;
      const stdR = Math.sqrt(Math.max(0, sumR2 / visible - meanR * meanR));
      const isNeutralGrey = Math.abs(meanR - meanG) < 10 && Math.abs(meanG - meanB) < 10;
      if (isNeutralGrey && stdR < 6.5) return null;
    }
  } catch {
    // Tainted/offline fallback allowed
  }

  if (_svgCanvasCache.size >= MAX_CACHE_ENTRIES) {
    const firstKey = _svgCanvasCache.keys().next().value;
    if (firstKey) _svgCanvasCache.delete(firstKey);
  }
  _svgCanvasCache.set(cacheKey, c);
  return c;
}

/**
 * Creates a fresh `THREE.CanvasTexture` backed by the hash-cached `512×512` RGBA canvas.
 */
export async function createCachedSvgTexture(
  rawSvg: string | null | undefined,
  size = 512
): Promise<THREE.CanvasTexture | null> {
  const canvas = await rasterizeSvgToCanvasCached(rawSvg, size);
  if (!canvas) return null;
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  tex.needsUpdate = true;
  return tex;
}

/**
 * Resolves canonical V3 `shellType` enforcing the HARD ENCLOSED-ROOM LAW:
 * whenever `skyStyle === 'interior_enclosed'` or `shellType === 'enclosed_room'`,
 * ALWAYS returns `'enclosed_room'`.
 */
export function resolveZoneShellTypeV3(zone: WorldZoneSpecV2): ShellTypeV3 {
  if (zone.shellType === 'enclosed_room' || zone.skyStyle === 'interior_enclosed') {
    return 'enclosed_room';
  }
  if (zone.shellType) return zone.shellType;

  const stageShell = zone.universalStage?.shell;
  if (stageShell === 'indoor_room') return 'enclosed_room';
  if (stageShell === 'street_exterior') return 'outdoor_urban';
  if (stageShell === 'open_nature') return 'outdoor_nature';
  if (stageShell === 'vehicle_cabin') return 'vehicle_interior';
  if (stageShell === 'water_vessel') return 'open_water';

  switch (zone.theme) {
    case 'ancestral_altar':
    case 'courtroom':
    case 'historical_hall':
    case 'science_lab':
      return 'enclosed_room';
    case 'car_interior':
      return 'vehicle_interior';
    case 'ocean_ship':
      return 'open_water';
    case 'city_street':
    case 'highway_traffic':
    case 'office_balcony':
      return 'outdoor_urban';
    case 'village_wooden_house':
    case 'dark_forest':
    case 'canyon_rail':
      return 'outdoor_nature';
    default:
      return 'enclosed_room';
  }
}

export interface StickyCharacterAppearance {
  hairStyle: string;
  customHairSvg: string | null;
  headgear: string;
  customAccessorySvg: string | null;
  outfitStyle: string;
  outfitTint: string;
  heldPropSvg: string | null;
  heldPropLabel: string | null;
  faceEffect: NonNullable<AppearanceOverrideV3['faceEffect']>;
}

/**
 * Computes deterministic V4 physical (sticky) vs transient (non-sticky) appearance state per character:
 *  - STICKY across subsequent beats: `hairStyle`, `customHairSvg`, `headgear`, `customAccessorySvg`,
 *    `outfitStyle`, `outfitTint`.
 *  - NON-STICKY (resets cleanly to `'none'` / character baseline on next beat unless re-declared):
 *    `faceEffect` (`sweat_drop`, `tear_drop`, `pale_shock`, `angry_vein`, ...), `heldPropSvg`, `heldPropLabel`.
 */
export function computeStickyAppearancesV3(
  cast: CastMemberV2[],
  beats: VisualBeatV2[]
): Array<Map<string, StickyCharacterAppearance>> {
  const stickyPhys = new Map<
    string,
    Pick<
      StickyCharacterAppearance,
      'hairStyle' | 'customHairSvg' | 'headgear' | 'customAccessorySvg' | 'outfitStyle' | 'outfitTint'
    >
  >();
  const baseProps = new Map<string, { heldPropSvg: string | null; heldPropLabel: string | null }>();

  for (const c of cast) {
    stickyPhys.set(c.id, {
      hairStyle: c.hairStyle || 'short',
      customHairSvg: null,
      headgear: c.headgear || 'none',
      customAccessorySvg: null,
      outfitStyle: c.outfitStyle || 'casual_street',
      outfitTint: c.primaryColor || '#364958',
    });
    baseProps.set(c.id, {
      heldPropSvg: c.heldPropSvg || c.customPropSvg || null,
      heldPropLabel: c.heldPropLabel || null,
    });
  }

  const timeline: Array<Map<string, StickyCharacterAppearance>> = [];
  for (const beat of beats) {
    // Reset transient effects (`faceEffect` & beat-level `heldPropSvg`) cleanly on every new beat!
    const snap = new Map<string, StickyCharacterAppearance>();
    for (const [cid, phys] of stickyPhys.entries()) {
      const bp = baseProps.get(cid)!;
      snap.set(cid, {
        ...phys,
        heldPropSvg: bp.heldPropSvg,
        heldPropLabel: bp.heldPropLabel,
        faceEffect: 'none',
      });
    }

    for (const st of beat.staging || []) {
      const phys = stickyPhys.get(st.characterId);
      const cur = snap.get(st.characterId);
      if (!phys || !cur) continue;
      if (st.heldPropSvg !== undefined && st.heldPropSvg !== null) {
        cur.heldPropSvg = st.heldPropSvg;
      } else if (st.customPropSvg !== undefined && st.customPropSvg !== null) {
        cur.heldPropSvg = st.customPropSvg;
      }
      if (st.heldPropLabel !== undefined && st.heldPropLabel !== null) {
        cur.heldPropLabel = st.heldPropLabel;
      }
      const ov = st.appearanceOverride;
      if (ov) {
        // 1. Sticky physical changes persist forward
        if (ov.hairStyle !== undefined) {
          phys.hairStyle = ov.hairStyle;
          cur.hairStyle = ov.hairStyle;
        }
        if (ov.customHairSvg !== undefined) {
          phys.customHairSvg = ov.customHairSvg;
          cur.customHairSvg = ov.customHairSvg;
        }
        if (ov.headgear !== undefined) {
          phys.headgear = ov.headgear;
          cur.headgear = ov.headgear;
        }
        if (ov.customAccessorySvg !== undefined) {
          phys.customAccessorySvg = ov.customAccessorySvg;
          cur.customAccessorySvg = ov.customAccessorySvg;
        }
        if (ov.outfitStyle !== undefined) {
          phys.outfitStyle = ov.outfitStyle;
          cur.outfitStyle = ov.outfitStyle;
        }
        if (ov.outfitTint !== undefined) {
          phys.outfitTint = ov.outfitTint;
          cur.outfitTint = ov.outfitTint;
        }
        // 2. Transient per-beat overrides do NOT leak into future beats!
        if (ov.faceEffect !== undefined) cur.faceEffect = ov.faceEffect;
        if (ov.heldPropSvg !== undefined) cur.heldPropSvg = ov.heldPropSvg;
        if (ov.heldPropLabel !== undefined) cur.heldPropLabel = ov.heldPropLabel;
      }
    }
    timeline.push(snap);
  }
  return timeline;
}

/**
 * V4 Active Zone Isolation: returns ONLY the zoneId(s) allowed to be visible at this exact frame.
 */
export function resolveVisibleZoneIdsForBeat(
  beats: VisualBeatV2[],
  beatIndex: number,
  beatLocalSec: number
): Set<string> {
  const visible = new Set<string>();
  const cur = beats[beatIndex];
  if (!cur) return visible;
  visible.add(cur.zoneId);

  if (beatIndex > 0) {
    const prev = beats[beatIndex - 1];
    const moveType = cur.camera?.moveType || 'smooth_fly_pan';
    const transSec = cur.camera?.transitionDurationSec ?? 0.45;
    if (
      prev &&
      prev.zoneId !== cur.zoneId &&
      (moveType === 'dolly_through' || moveType === 'smooth_fly_pan') &&
      beatLocalSec >= 0 &&
      beatLocalSec <= transSec
    ) {
      visible.add(prev.zoneId);
    }
  }
  return visible;
}

function normalizeLabelCmp(s: string): string {
  return (s || '')
    .trim()
    .toLowerCase()
    .replace(/[^0-9a-zA-Z\u00C0-\u1EF9]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim();
}

/**
 * V4 Callout Bubble Dedupe: returns `false` when `svgMarkup` already contains a `<text>` node
 * matching `title`, preventing duplicate bottom caption banners!
 */
export function shouldRenderCalloutTitle(
  svgMarkup: string | null | undefined,
  title: string | null | undefined
): boolean {
  const cleanTitle = normalizeLabelCmp(title || '');
  if (!cleanTitle) return false;
  if (!svgMarkup) return true;
  const matches = Array.from(svgMarkup.matchAll(/<text\b[^>]*>([\s\S]*?)<\/text>/gi));
  if (matches.length === 0) return true;
  const parts = matches
    .map((m) => normalizeLabelCmp(m[1].replace(/<[^>]+>/g, ' ')))
    .filter(Boolean);
  if (parts.length === 0) return true;
  const combined = normalizeLabelCmp(parts.join(' '));
  if (combined.includes(cleanTitle) || cleanTitle.includes(combined)) return false;
  for (const p of parts) {
    if (p === cleanTitle || p.includes(cleanTitle) || cleanTitle.includes(p)) return false;
  }
  return true;
}
