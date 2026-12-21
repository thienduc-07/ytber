import * as THREE from 'three';
import type { DynamicPropSpec } from './types25d';

/**
 * Dynamic Contextual 3D Prop Builder (`propBuilder.ts`)
 *
 * Generates genuine multi-piece 3D props whose surfaces display custom Vietnamese
 * Canvas 2D headlines, technical diagrams, scrolls, warnings, chests, or glowing
 * artifacts tailored dynamically to each scene of the user's pasted script.
 */

export interface DynamicPropHandle {
  group: THREE.Group;
  updateForTime: (t: number) => void;
  dispose: () => void;
}

function wrapTextLines(
  ctx: CanvasRenderingContext2D,
  text: string,
  maxWidth: number,
  maxLines = 3
): string[] {
  const words = (text || '').trim().split(/\s+/).filter(Boolean);
  if (!words.length) return [];
  const lines: string[] = [];
  let current = '';
  for (const w of words) {
    const test = current ? `${current} ${w}` : w;
    if (ctx.measureText(test).width <= maxWidth) {
      current = test;
      continue;
    }
    if (!current || lines.length >= maxLines - 1) return [];
    lines.push(current);
    current = w;
    if (ctx.measureText(current).width > maxWidth) return [];
  }
  if (current) lines.push(current);
  return lines.length <= maxLines ? lines : [];
}

function createPropCanvasTexture(spec: DynamicPropSpec): THREE.CanvasTexture {
  const canvas = document.createElement('canvas');
  canvas.width = 512;
  canvas.height = 512;
  const ctx = canvas.getContext('2d')!;
  const headline = String(spec.headline || '').trim().toLocaleUpperCase();
  const subtitle = spec.subtitle || '';
  const accent = spec.accentColor || '#C83B2E';

  if (spec.kind === 'newspaper') {
    ctx.fillStyle = '#F3E9D2';
    ctx.fillRect(0, 0, 512, 512);
    ctx.strokeStyle = '#1A1614';
    ctx.lineWidth = 10;
    ctx.strokeRect(12, 12, 488, 488);
    // Newspaper Masthead
    ctx.fillStyle = '#1F1B24';
    ctx.fillRect(28, 28, 456, 62);
    ctx.fillStyle = '#F5EDD8';
    ctx.font = 'bold 34px Georgia, serif';
    ctx.textAlign = 'center';
    if (headline) ctx.fillText(headline, 256, 70, 430);
    // Bold Vietnamese Headline
    ctx.fillStyle = accent;
    ctx.font = '900 44px "Montserrat", Arial, sans-serif';
    const lines = wrapTextLines(ctx, headline, 430, 3);
    lines.forEach((ln, idx) => ctx.fillText(ln, 256, 152 + idx * 52));
    // Illustrated article box + ink lines
    ctx.fillStyle = '#383244';
    ctx.fillRect(36, 310, 200, 156);
    ctx.fillStyle = '#D9B684';
    ctx.fillRect(46, 320, 180, 136);
    ctx.fillStyle = '#2B242C';
    for (let y = 324; y <= 454; y += 22) {
      ctx.fillRect(256, y, 210, 10);
    }
  } else if (spec.kind === 'scroll') {
    // Ancient Vietnamese imperial parchment scroll with gold border & red wax seal
    const g = ctx.createLinearGradient(0, 0, 0, 512);
    g.addColorStop(0, '#E8CE96');
    g.addColorStop(0.5, '#F5E4BA');
    g.addColorStop(1, '#DEC082');
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, 512, 512);
    ctx.strokeStyle = '#8C2D28';
    ctx.lineWidth = 12;
    ctx.strokeRect(24, 24, 464, 464);
    ctx.strokeStyle = '#C9963B';
    ctx.lineWidth = 4;
    ctx.strokeRect(40, 40, 432, 432);
    ctx.fillStyle = '#3B1E1A';
    ctx.font = 'bold 46px Georgia, serif';
    ctx.textAlign = 'center';
    const lines = wrapTextLines(ctx, headline, 390, 3);
    lines.forEach((ln, idx) => ctx.fillText(ln, 256, 165 + idx * 62));
    if (subtitle) {
      let subtitleFont = 28;
      ctx.font = `italic ${subtitleFont}px Georgia, serif`;
      while (ctx.measureText(subtitle).width > 390 && subtitleFont > 14) {
        subtitleFont -= 2;
        ctx.font = `italic ${subtitleFont}px Georgia, serif`;
      }
      if (ctx.measureText(subtitle).width <= 390) {
        ctx.fillStyle = '#6E3B2B';
        ctx.textAlign = 'center';
        ctx.fillText(subtitle, 256, 365);
      }
    }
    // Crimson imperial wax stamp seal
    ctx.fillStyle = '#B82824';
    ctx.strokeStyle = '#1A1614';
    ctx.lineWidth = 5;
    ctx.beginPath();
    ctx.arc(388, 402, 44, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = '#F7DF9C';
    ctx.font = 'bold 26px Georgia, serif';
    ctx.fillText('ẤN', 388, 412);
  } else if (spec.kind === 'blueprint') {
    ctx.fillStyle = '#1C4B78';
    ctx.fillRect(0, 0, 512, 512);
    ctx.strokeStyle = 'rgba(148, 224, 255, 0.24)';
    ctx.lineWidth = 2;
    for (let i = 0; i <= 512; i += 32) {
      ctx.beginPath();
      ctx.moveTo(i, 0);
      ctx.lineTo(i, 512);
      ctx.moveTo(0, i);
      ctx.lineTo(512, i);
      ctx.stroke();
    }
    ctx.strokeStyle = '#D9F4FF';
    ctx.lineWidth = 6;
    ctx.strokeRect(20, 20, 472, 472);
    // Technical schematic circles & callout lines
    ctx.beginPath();
    ctx.arc(256, 290, 110, 0, Math.PI * 2);
    ctx.stroke();
    ctx.beginPath();
    ctx.arc(256, 290, 56, 0, Math.PI * 2);
    ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(96, 290);
    ctx.lineTo(416, 290);
    ctx.moveTo(256, 150);
    ctx.lineTo(256, 430);
    ctx.stroke();
    ctx.fillStyle = '#FFFFFF';
    ctx.font = 'bold 38px "Courier New", monospace';
    ctx.textAlign = 'center';
    const lines = wrapTextLines(ctx, headline, 430, 2);
    lines.forEach((ln, idx) => ctx.fillText(ln, 256, 86 + idx * 46));
  } else if (spec.kind === 'warning_sign') {
    ctx.fillStyle = '#F0B83A';
    ctx.fillRect(0, 0, 512, 512);
    // Hazard stripes top & bottom
    ctx.fillStyle = '#1A1614';
    for (let x = -64; x < 580; x += 64) {
      ctx.beginPath();
      ctx.moveTo(x, 0);
      ctx.lineTo(x + 32, 0);
      ctx.lineTo(x + 64, 58);
      ctx.lineTo(x + 32, 58);
      ctx.closePath();
      ctx.fill();
      ctx.beginPath();
      ctx.moveTo(x, 454);
      ctx.lineTo(x + 32, 454);
      ctx.lineTo(x + 64, 512);
      ctx.lineTo(x + 32, 512);
      ctx.closePath();
      ctx.fill();
    }
    ctx.strokeStyle = '#1A1614';
    ctx.lineWidth = 14;
    ctx.strokeRect(10, 10, 492, 492);
    // Warning triangle icon
    ctx.fillStyle = '#C83228';
    ctx.beginPath();
    ctx.moveTo(256, 86);
    ctx.lineTo(324, 198);
    ctx.lineTo(188, 198);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = '#FFFDF5';
    ctx.font = '900 72px Arial, sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText('!', 256, 184);
    ctx.fillStyle = '#1A1614';
    ctx.font = '900 48px "Montserrat", Arial, sans-serif';
    const lines = wrapTextLines(ctx, headline, 440, 3);
    lines.forEach((ln, idx) => ctx.fillText(ln, 256, 276 + idx * 56));
  } else {
    // document / dossier
    ctx.fillStyle = '#F2EAD9';
    ctx.fillRect(0, 0, 512, 512);
    ctx.strokeStyle = '#1A1614';
    ctx.lineWidth = 10;
    ctx.strokeRect(14, 14, 484, 484);
    ctx.fillStyle = accent;
    ctx.fillRect(36, 42, 440, 58);
    ctx.fillStyle = '#FFFFFF';
    ctx.font = 'bold 34px "Montserrat", Arial, sans-serif';
    ctx.textAlign = 'center';
    ctx.fillText('HỒ SƠ MẬT', 256, 82);
    ctx.fillStyle = '#1E1A22';
    ctx.font = '900 42px "Montserrat", Arial, sans-serif';
    const lines = wrapTextLines(ctx, headline, 420, 3);
    lines.forEach((ln, idx) => ctx.fillText(ln, 256, 180 + idx * 54));
    ctx.fillStyle = '#554E5A';
    for (let y = 360; y <= 450; y += 26) {
      ctx.fillRect(48, y, 416, 9);
    }
  }

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  tex.needsUpdate = true;
  return tex;
}

export function buildDynamicStoryProp(
  spec: DynamicPropSpec,
  anchorPos: THREE.Vector3
): DynamicPropHandle {
  const group = new THREE.Group();
  group.name = `DynamicProp_${spec.kind}`;
  group.position.copy(anchorPos);

  const geometries: THREE.BufferGeometry[] = [];
  const materials: THREE.Material[] = [];
  const textures: THREE.Texture[] = [];

  const woodMat = new THREE.MeshStandardMaterial({
    color: 0x6b432e,
    roughness: 0.82,
    metalness: 0.05,
  });
  const ironMat = new THREE.MeshStandardMaterial({
    color: 0x3b4254,
    roughness: 0.45,
    metalness: 0.65,
  });
  const goldMat = new THREE.MeshStandardMaterial({
    color: 0xe6b554,
    roughness: 0.34,
    metalness: 0.78,
  });
  materials.push(woodMat, ironMat, goldMat);

  let floatingCrystal: THREE.Mesh | null = null;
  let artifactHalo: THREE.Sprite | null = null;

  if (spec.kind === 'chest') {
    // Ornate multi-piece banded wooden & brass treasure/document chest
    const baseGeo = new THREE.BoxGeometry(1.1, 0.56, 0.68);
    const lidGeo = new THREE.CylinderGeometry(0.34, 0.34, 1.1, 14, 1, false, 0, Math.PI);
    lidGeo.rotateZ(Math.PI / 2);
    const bandGeo = new THREE.BoxGeometry(0.1, 0.6, 0.72);
    const lockGeo = new THREE.BoxGeometry(0.18, 0.22, 0.08);
    geometries.push(baseGeo, lidGeo, bandGeo, lockGeo);

    const base = new THREE.Mesh(baseGeo, woodMat);
    base.position.y = 0.28;
    base.castShadow = true;
    base.receiveShadow = true;
    group.add(base);

    const lid = new THREE.Mesh(lidGeo, woodMat);
    lid.position.y = 0.56;
    lid.castShadow = true;
    group.add(lid);

    for (const bx of [-0.36, 0.36]) {
      const band = new THREE.Mesh(bandGeo, goldMat);
      band.position.set(bx, 0.3, 0);
      group.add(band);
    }
    const lock = new THREE.Mesh(lockGeo, goldMat);
    lock.position.set(0, 0.48, 0.35);
    group.add(lock);
  } else if (spec.kind === 'glowing_artifact') {
    // Sculpted stone pedestal + floating glowing crystal relic + additive bloom halo
    const pedGeo = new THREE.CylinderGeometry(0.32, 0.42, 0.92, 10);
    const topGeo = new THREE.BoxGeometry(0.76, 0.12, 0.76);
    const crysGeo = new THREE.OctahedronGeometry(0.28, 0);
    geometries.push(pedGeo, topGeo, crysGeo);

    const pedMat = new THREE.MeshStandardMaterial({
      color: 0x4b4a62,
      roughness: 0.86,
      metalness: 0.08,
    });
    const accentHex = spec.accentColor || '#58E8FF';
    const crysMat = new THREE.MeshStandardMaterial({
      color: new THREE.Color(accentHex),
      emissive: new THREE.Color(accentHex),
      emissiveIntensity: 0.9,
      roughness: 0.2,
      metalness: 0.2,
    });
    materials.push(pedMat, crysMat);

    const ped = new THREE.Mesh(pedGeo, pedMat);
    ped.position.y = 0.46;
    ped.castShadow = true;
    ped.receiveShadow = true;
    group.add(ped);

    const top = new THREE.Mesh(topGeo, pedMat);
    top.position.y = 0.96;
    group.add(top);

    floatingCrystal = new THREE.Mesh(crysGeo, crysMat);
    floatingCrystal.position.y = 1.48;
    floatingCrystal.scale.set(0.85, 1.35, 0.85);
    group.add(floatingCrystal);

    // Soft additive bloom halo around artifact
    const hCanvas = document.createElement('canvas');
    hCanvas.width = 128;
    hCanvas.height = 128;
    const hctx = hCanvas.getContext('2d')!;
    const g = hctx.createRadialGradient(64, 64, 4, 64, 64, 60);
    g.addColorStop(0, 'rgba(255, 255, 255, 0.95)');
    g.addColorStop(0.35, accentHex);
    g.addColorStop(1, 'rgba(0, 0, 0, 0)');
    hctx.fillStyle = g;
    hctx.fillRect(0, 0, 128, 128);
    const hTex = new THREE.CanvasTexture(hCanvas);
    hTex.colorSpace = THREE.SRGBColorSpace;
    textures.push(hTex);
    const hMat = new THREE.SpriteMaterial({
      map: hTex,
      blending: THREE.AdditiveBlending,
      transparent: true,
      depthWrite: false,
      opacity: 0.78,
    });
    materials.push(hMat);
    artifactHalo = new THREE.Sprite(hMat);
    artifactHalo.position.y = 1.48;
    artifactHalo.scale.set(1.35, 1.35, 1);
    group.add(artifactHalo);
  } else {
    // Dynamic Vietnamese Graphic Display Prop (wooden easel / signpost / scroll stand)
    const tex = createPropCanvasTexture(spec);
    textures.push(tex);
    const faceMat = new THREE.MeshStandardMaterial({
      map: tex,
      roughness: 0.72,
      metalness: 0.04,
    });
    materials.push(faceMat);

    const postGeo = new THREE.CylinderGeometry(0.055, 0.068, 1.35, 8);
    const boardGeo = new THREE.BoxGeometry(0.92, 0.92, 0.06);
    const frameGeo = new THREE.BoxGeometry(1.0, 1.0, 0.045);
    geometries.push(postGeo, boardGeo, frameGeo);

    const post = new THREE.Mesh(postGeo, spec.kind === 'warning_sign' ? ironMat : woodMat);
    post.position.y = 0.66;
    post.castShadow = true;
    group.add(post);

    const frame = new THREE.Mesh(frameGeo, spec.kind === 'scroll' ? goldMat : woodMat);
    frame.position.set(0, 1.24, -0.01);
    frame.castShadow = true;
    group.add(frame);

    const board = new THREE.Mesh(boardGeo, faceMat);
    board.position.set(0, 1.24, 0.015);
    board.castShadow = true;
    group.add(board);

    if (spec.kind === 'scroll') {
      const rollerGeo = new THREE.CylinderGeometry(0.055, 0.055, 1.12, 10);
      rollerGeo.rotateZ(Math.PI / 2);
      geometries.push(rollerGeo);
      for (const ry of [0.76, 1.72]) {
        const roller = new THREE.Mesh(rollerGeo, goldMat);
        roller.position.set(0, ry, 0.03);
        group.add(roller);
      }
    }
  }

  const updateForTime = (t: number) => {
    if (floatingCrystal) {
      floatingCrystal.rotation.y = t * 1.15;
      floatingCrystal.position.y = 1.48 + Math.sin(t * 2.2) * 0.08;
    }
    if (artifactHalo) {
      const s = 1.32 + Math.sin(t * 3.4) * 0.1;
      artifactHalo.scale.set(s, s, 1);
      artifactHalo.position.y = 1.48 + Math.sin(t * 2.2) * 0.08;
    }
  };

  const dispose = () => {
    for (const g of geometries) g.dispose();
    for (const m of materials) m.dispose();
    for (const t of textures) t.dispose();
    group.parent?.remove(group);
  };

  return { group, updateForTime, dispose };
}

/**
 * Strict Client-Side SVG Sanitizer (Defense-in-Depth for `customSvgProp`):
 * Strips `<script>`, `<foreignObject>`, `<iframe>`, `<object>`, `<embed>`, `<image>`,
 * all `on*` event handlers, `javascript:` URIs, and external `http(s)://` / `data:` URLs.
 */
export function sanitizeSvgString(rawSvg: string | null | undefined): string | null {
  if (!rawSvg || typeof rawSvg !== 'string') return null;
  const trimmed = rawSvg.trim();
  if (!trimmed || trimmed.length > 45_000) return null;
  const match = trimmed.match(/<svg\b[\s\S]*?<\/svg>/i);
  if (!match) return null;
  let svg = match[0];

  const bannedTags = [
    'script',
    'foreignObject',
    'iframe',
    'object',
    'embed',
    'image',
    'audio',
    'video',
    'link',
    'meta',
  ];
  for (const tag of bannedTags) {
    svg = svg.replace(new RegExp(`<${tag}\\b[^>]*>[\\s\\S]*?<\\/${tag}>`, 'gi'), '');
    svg = svg.replace(new RegExp(`<${tag}\\b[^>]*\\/?>`, 'gi'), '');
  }

  // Strip inline event handlers (onclick=, onload=, onerror=, etc.)
  svg = svg.replace(/\s+on[a-zA-Z0-9_-]+\s*=\s*(?:"[^"]*"|'[^']*'|[^\s>]+)/gi, '');

  // Strip external http(s)://, data:, and javascript: URIs
  svg = svg.replace(
    /\s+(?:xlink:)?(?:href|src)\s*=\s*(?:"\s*(?:https?:|data:|javascript:)[^"]*"|'\s*(?:https?:|data:|javascript:)[^']*')/gi,
    ''
  );
  svg = svg.replace(/url\(\s*['"]?\s*(?:https?:|data:|javascript:)[^)]*\)/gi, 'none');
  svg = svg.replace(/javascript:/gi, '');

  if (!/viewbox=/i.test(svg)) {
    svg = svg.replace(/<svg\b/i, '<svg viewBox="0 0 512 512"');
  }
  if (!/xmlns=/i.test(svg)) {
    svg = svg.replace(/<svg\b/i, '<svg xmlns="http://www.w3.org/2000/svg"');
  }
  if (!/\bwidth=/i.test(svg)) {
    svg = svg.replace(/<svg\b/i, '<svg width="512" height="512"');
  }
  return svg.trim();
}

/**
 * Applies a subtle deterministic @RicksClips3000 Painterly Post-Pass to an offscreen
 * SVG canvas (directional cel-shading shadow, warm upper-left rim highlight, and
 * organic paper/brushwork tooth) so bespoke props read as hand-painted 2.5D illustrated
 * cards instead of flat raw vector clip-art.
 */
function applyPainterlySvgPostPass(ctx: CanvasRenderingContext2D, size: number): void {
  ctx.save();
  // 1. Directional cel-shading wash locked to existing non-transparent SVG pixels (`source-atop`)
  ctx.globalCompositeOperation = 'source-atop';
  const shadeGrad = ctx.createLinearGradient(0, 0, size, size);
  shadeGrad.addColorStop(0.0, 'rgba(255, 228, 178, 0.20)'); // Warm amber key kiss
  shadeGrad.addColorStop(0.46, 'rgba(255, 240, 214, 0.03)');
  shadeGrad.addColorStop(1.0, 'rgba(22, 28, 56, 0.34)'); // Cool indigo cel-shadow (never black!)
  ctx.fillStyle = shadeGrad;
  ctx.fillRect(0, 0, size, size);

  // 2. Subtle deterministic paper/canvas brush strokes for tactile hand-painted grain
  let s = 48271 >>> 0;
  for (let i = 0; i < 420; i++) {
    s = (s * 1664525 + 1013904223) >>> 0;
    const x = s % size;
    s = (s * 1664525 + 1013904223) >>> 0;
    const y = s % size;
    s = (s * 1664525 + 1013904223) >>> 0;
    const w = 8 + (s % 26);
    const h = 2 + (s % 4);
    ctx.fillStyle =
      i % 3 === 0 ? 'rgba(255, 232, 190, 0.065)' : 'rgba(26, 22, 20, 0.055)';
    ctx.fillRect(x, y, w, h);
  }
  ctx.restore();
}

/**
 * Rasterizes a sanitized inline SVG string onto a `512x512` offscreen CanvasTexture
 * with an optional Phase F Painterly Brushwork & Cel-Shading Post-Pass.
 */
export async function rasterizeSvgToCanvasTexture(
  rawSvg: string,
  options?: { painterlyPass?: boolean }
): Promise<THREE.CanvasTexture | null> {
  const safeSvg = sanitizeSvgString(rawSvg);
  if (!safeSvg) return null;

  const blob = new Blob([safeSvg], { type: 'image/svg+xml;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  try {
    const img = await new Promise<HTMLImageElement>((resolve, reject) => {
      const el = new Image();
      el.onload = () => resolve(el);
      el.onerror = (e) => reject(e);
      el.src = url;
    });
    const canvas = document.createElement('canvas');
    canvas.width = 512;
    canvas.height = 512;
    const ctx = canvas.getContext('2d')!;
    ctx.clearRect(0, 0, 512, 512);
    ctx.drawImage(img, 0, 0, 512, 512);
    if (options?.painterlyPass !== false) {
      applyPainterlySvgPostPass(ctx, 512);
    }
    const tex = new THREE.CanvasTexture(canvas);
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.anisotropy = 4;
    tex.needsUpdate = true;
    return tex;
  } catch {
    return null;
  } finally {
    URL.revokeObjectURL(url);
  }
}

/**
 * Rasterizes a user-uploaded transparent PNG ObjectURL onto a bounded `512x512` CanvasTexture.
 */
export async function rasterizePngUrlToCanvasTexture(
  pngUrl: string
): Promise<THREE.CanvasTexture | null> {
  if (!pngUrl) return null;
  try {
    const img = await new Promise<HTMLImageElement>((resolve, reject) => {
      const el = new Image();
      el.crossOrigin = 'anonymous';
      el.onload = () => resolve(el);
      el.onerror = (e) => reject(e);
      el.src = pngUrl;
    });
    const canvas = document.createElement('canvas');
    canvas.width = 512;
    canvas.height = 512;
    const ctx = canvas.getContext('2d')!;
    ctx.clearRect(0, 0, 512, 512);
    // Fit aspect ratio cleanly inside 512x512
    const scale = Math.min(480 / Math.max(1, img.width), 480 / Math.max(1, img.height));
    const dw = img.width * scale;
    const dh = img.height * scale;
    ctx.drawImage(img, (512 - dw) / 2, (512 - dh) / 2, dw, dh);
    const tex = new THREE.CanvasTexture(canvas);
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.anisotropy = 4;
    tex.needsUpdate = true;
    return tex;
  } catch {
    return null;
  }
}

/**
 * Rasterizes a user-uploaded PNG/JPG backdrop onto a 1024x1024 texture
 * for mapping onto the curved 3D cyclorama dome behind the 3D set.
 */
export async function rasterizeBackdropUrlToCanvasTexture(
  imgUrl: string
): Promise<THREE.CanvasTexture | null> {
  if (!imgUrl) return null;
  try {
    const img = await new Promise<HTMLImageElement>((resolve, reject) => {
      const el = new Image();
      el.crossOrigin = 'anonymous';
      el.onload = () => resolve(el);
      el.onerror = (e) => reject(e);
      el.src = imgUrl;
    });
    const canvas = document.createElement('canvas');
    canvas.width = 1024;
    canvas.height = 1024;
    const ctx = canvas.getContext('2d')!;
    ctx.fillStyle = '#1C2038';
    ctx.fillRect(0, 0, 1024, 1024);
    // Cover-crop onto cyclorama canvas cleanly
    const scale = Math.max(1024 / Math.max(1, img.width), 1024 / Math.max(1, img.height));
    const dw = img.width * scale;
    const dh = img.height * scale;
    ctx.drawImage(img, (1024 - dw) / 2, (1024 - dh) / 2, dw, dh);
    const tex = new THREE.CanvasTexture(canvas);
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.anisotropy = 4;
    tex.needsUpdate = true;
    return tex;
  } catch {
    return null;
  }
}

/**
 * Mounts a pre-rasterized `customSvgProp` or user-uploaded PNG CanvasTexture in 3D space
 * as an `alphaTest` billboard cutout that receives real scene lighting & `THREE.FogExp2`.
 */
export function buildCustomCutoutBillboardProp(
  texture: THREE.CanvasTexture,
  anchorPos: THREE.Vector3,
  sizeMeters = 1.38
): DynamicPropHandle {
  const group = new THREE.Group();
  group.name = 'CustomCutoutBillboardProp';
  group.position.copy(anchorPos);

  const geo = new THREE.PlaneGeometry(sizeMeters, sizeMeters);
  // Bottom edge rests cleanly at y = 0 (directly on top of table/pedestal — NEVER floating!)
  geo.translate(0, sizeMeters * 0.48, 0);

  // MeshLambertMaterial with subtle emissive ensures the custom SVG/PNG cutout receives
  // motivated scene lights AND dense fog while staying crisp and readable!
  const mat = new THREE.MeshLambertMaterial({
    map: texture,
    alphaTest: 0.42,
    transparent: false,
    depthWrite: true,
    side: THREE.DoubleSide,
    emissive: new THREE.Color(0xffffff),
    emissiveMap: texture,
    emissiveIntensity: 0.45,
    fog: true,
  });

  const mesh = new THREE.Mesh(geo, mat);
  mesh.castShadow = true;
  group.add(mesh);

  const updateForTime = (_t: number) => {
    // Strictly grounded on table/pedestal — zero mid-air bobbing!
    mesh.position.y = 0;
  };

  const dispose = () => {
    geo.dispose();
    mat.dispose();
    texture.dispose();
    group.parent?.remove(group);
  };

  return { group, updateForTime, dispose };
}
