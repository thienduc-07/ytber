/**
 * Cel-Shading Toon Materials, Crisp `#18181D` Ink Outlines, and 15 Procedural Surface Patterns
 * (`frontend/src/engine3d/toonMaterials.ts`).
 *
 * Matches the clean 3-band stylized look of `video_1.mp4`:
 *  - NearestFilter 3-step DataTexture gradient map for `THREE.MeshToonMaterial`
 *  - `#18181D` ink outline edges + optional inverted-hull outline for curved shapes
 *  - All 15 procedural surface patterns + `custom_svg` + `decalSvg`
 *  - Deterministic seeded PRNG (ZERO `Math.random()` inside rendering!)
 */

import * as THREE from 'three';
import type { SurfaceSpecV7 } from './typesV7';

export const INK_HEX = '#18181D';
export const INK_COLOR = 0x18181d;

export class DisposableBag {
  private geometries: THREE.BufferGeometry[] = [];
  private materials: THREE.Material[] = [];
  private textures: THREE.Texture[] = [];

  trackGeometry<T extends THREE.BufferGeometry>(g: T): T {
    this.geometries.push(g);
    return g;
  }

  trackMaterial<T extends THREE.Material>(m: T): T {
    this.materials.push(m);
    return m;
  }

  trackTexture<T extends THREE.Texture>(t: T): T {
    this.textures.push(t);
    return t;
  }

  disposeAll(): void {
    for (const g of this.geometries) g.dispose();
    for (const m of this.materials) m.dispose();
    for (const t of this.textures) t.dispose();
    this.geometries = [];
    this.materials = [];
    this.textures = [];
  }
}

export function seededRand(seed: number): () => number {
  let s = (Math.floor(seed) || 1337) >>> 0;
  return () => {
    s = (s * 1664525 + 1013904223) >>> 0;
    return s / 4294967296;
  };
}

let _sharedGradientMap: THREE.DataTexture | null = null;

export function getThreeBandToonGradient(): THREE.DataTexture {
  if (_sharedGradientMap) return _sharedGradientMap;
  // Crisp 3-band cel-shading steps: shadow (110), midtone (196), lit (255)
  const data = new Uint8Array([
    116, 116, 116, 255,
    198, 198, 198, 255,
    255, 255, 255, 255,
  ]);
  const tex = new THREE.DataTexture(data, 3, 1, THREE.RGBAFormat);
  tex.minFilter = THREE.NearestFilter;
  tex.magFilter = THREE.NearestFilter;
  tex.generateMipmaps = false;
  tex.needsUpdate = true;
  _sharedGradientMap = tex;
  return tex;
}

/**
 * Strips `<script>`, inline event handlers (`on*`), `javascript:` URIs, and external `href`
 * from any declarative SVG before rasterizing to CanvasTexture.
 */
export function sanitizeSvgMarkup(raw: string): string {
  if (!raw || typeof raw !== 'string') return '';
  let clean = raw
    .replace(/<script[\s\S]*?<\/script>/gi, '')
    .replace(/<foreignObject[\s\S]*?<\/foreignObject>/gi, '')
    .replace(/\son[a-z]+\s*=\s*("[^"]*"|'[^']*'|[^\s>]+)/gi, '')
    .replace(/(href|xlink:href)\s*=\s*["']\s*(https?:|javascript:|data:text\/html)[^"']*["']/gi, '');
  if (!clean.includes('xmlns=')) {
    clean = clean.replace('<svg', '<svg xmlns="http://www.w3.org/2000/svg"');
  }
  return clean.trim();
}

/**
 * Draws an SVG synchronously onto a 2D canvas if cached, or falls back to clean vector decode.
 * For headless deterministic rendering, we pre-decode all SVGs into `HTMLImageElement` map
 * during `loadStoryboard()` so `seekAndRender(t)` is 100% synchronous and frame-exact!
 */
export async function preloadSvgImage(svgMarkup: string): Promise<HTMLImageElement | null> {
  const clean = sanitizeSvgMarkup(svgMarkup);
  if (!clean.includes('<svg')) return null;
  return new Promise((resolve) => {
    const img = new Image();
    img.crossOrigin = 'anonymous';
    const blob = new Blob([clean], { type: 'image/svg+xml;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    img.onload = () => {
      URL.revokeObjectURL(url);
      resolve(img);
    };
    img.onerror = () => {
      URL.revokeObjectURL(url);
      resolve(null);
    };
    img.src = url;
  });
}

export function createSurfaceTexture(
  surface: SurfaceSpecV7,
  bag: DisposableBag,
  svgCache?: Map<string, HTMLImageElement>,
  repeatX = 2,
  repeatY = 2
): THREE.CanvasTexture {
  const size = 512;
  const canvas = document.createElement('canvas');
  canvas.width = size;
  canvas.height = size;
  const ctx = canvas.getContext('2d')!;
  const base = surface.baseColor || '#CBD5E1';
  const accent = surface.accentColor || '#64748B';
  const pattern = surface.pattern || 'solid';
  const rng = seededRand(
    base.split('').reduce((a, c) => a + c.charCodeAt(0) * 31, 17) + pattern.length * 97
  );

  // Base fill
  ctx.fillStyle = base;
  ctx.fillRect(0, 0, size, size);

  ctx.strokeStyle = INK_HEX;
  ctx.lineWidth = 3;

  switch (pattern) {
    case 'tiles': {
      const step = 64;
      for (let y = 0; y < size; y += step) {
        for (let x = 0; x < size; x += step) {
          if (((x / step + y / step) | 0) % 2 === 0) {
            ctx.fillStyle = accent;
            ctx.globalAlpha = 0.22;
            ctx.fillRect(x, y, step, step);
            ctx.globalAlpha = 1;
          }
          ctx.strokeStyle = 'rgba(24,24,29,0.45)';
          ctx.lineWidth = 2.5;
          ctx.strokeRect(x + 1, y + 1, step - 2, step - 2);
        }
      }
      break;
    }
    case 'wood_planks': {
      const plankH = 64;
      for (let row = 0; row < size / plankH; row++) {
        const y = row * plankH;
        ctx.fillStyle = row % 2 === 0 ? base : accent;
        ctx.globalAlpha = row % 2 === 0 ? 1 : 0.25;
        ctx.fillRect(0, y, size, plankH);
        ctx.globalAlpha = 1;
        // Subtle grain lines
        ctx.strokeStyle = 'rgba(24,24,29,0.22)';
        ctx.lineWidth = 2;
        for (let g = 0; g < 3; g++) {
          const gy = y + 14 + g * 18;
          ctx.beginPath();
          ctx.moveTo(0, gy);
          ctx.bezierCurveTo(170, gy + (rng() - 0.5) * 8, 340, gy + (rng() - 0.5) * 8, size, gy);
          ctx.stroke();
        }
        // Plank seams & nails
        ctx.strokeStyle = 'rgba(24,24,29,0.65)';
        ctx.lineWidth = 3;
        ctx.beginPath();
        ctx.moveTo(0, y);
        ctx.lineTo(size, y);
        ctx.stroke();
        const jointX = ((row * 160 + 96) % size);
        ctx.beginPath();
        ctx.moveTo(jointX, y);
        ctx.lineTo(jointX, y + plankH);
        ctx.stroke();
      }
      break;
    }
    case 'bricks': {
      const bw = 96;
      const bh = 48;
      for (let row = 0; row < size / bh + 1; row++) {
        const offset = (row % 2) * (bw / 2);
        const y = row * bh;
        for (let col = -1; col < size / bw + 1; col++) {
          const x = col * bw + offset;
          ctx.fillStyle = rng() > 0.55 ? accent : base;
          ctx.globalAlpha = rng() > 0.55 ? 0.35 : 0.95;
          ctx.fillRect(x + 3, y + 3, bw - 6, bh - 6);
          ctx.globalAlpha = 1;
          ctx.strokeStyle = 'rgba(24,24,29,0.52)';
          ctx.lineWidth = 3;
          ctx.strokeRect(x + 2, y + 2, bw - 4, bh - 4);
        }
      }
      break;
    }
    case 'metal_panels': {
      const pw = 128;
      const ph = 128;
      for (let y = 0; y < size; y += ph) {
        for (let x = 0; x < size; x += pw) {
          ctx.fillStyle = accent;
          ctx.globalAlpha = 0.16;
          ctx.fillRect(x + 6, y + 6, pw - 12, ph - 12);
          ctx.globalAlpha = 1;
          ctx.strokeStyle = 'rgba(24,24,29,0.55)';
          ctx.lineWidth = 3;
          ctx.strokeRect(x + 2, y + 2, pw - 4, ph - 4);
          // Corner rivets
          ctx.fillStyle = 'rgba(24,24,29,0.55)';
          for (const [rx, ry] of [
            [x + 12, y + 12],
            [x + pw - 12, y + 12],
            [x + 12, y + ph - 12],
            [x + pw - 12, y + ph - 12],
          ]) {
            ctx.beginPath();
            ctx.arc(rx, ry, 3.5, 0, Math.PI * 2);
            ctx.fill();
          }
        }
      }
      break;
    }
    case 'concrete_stripes': {
      // Industrial hangar / workshop floor with crisp grid + safety yellow stripes!
      ctx.strokeStyle = 'rgba(24,24,29,0.34)';
      ctx.lineWidth = 2.5;
      for (let i = 0; i <= size; i += 128) {
        ctx.beginPath();
        ctx.moveTo(i, 0);
        ctx.lineTo(i, size);
        ctx.stroke();
        ctx.beginPath();
        ctx.moveTo(0, i);
        ctx.lineTo(size, i);
        ctx.stroke();
      }
      // Subtle concrete speckle
      for (let k = 0; k < 140; k++) {
        ctx.fillStyle = k % 2 === 0 ? 'rgba(255,255,255,0.08)' : 'rgba(24,24,29,0.07)';
        ctx.fillRect(rng() * size, rng() * size, 5, 5);
      }
      // Safety stripe band near border
      ctx.fillStyle = accent;
      ctx.fillRect(0, 20, size, 18);
      ctx.strokeStyle = INK_HEX;
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.moveTo(0, 20);
      ctx.lineTo(size, 20);
      ctx.moveTo(0, 38);
      ctx.lineTo(size, 38);
      ctx.stroke();
      break;
    }
    case 'road_asphalt': {
      for (let k = 0; k < 220; k++) {
        ctx.fillStyle = k % 2 === 0 ? 'rgba(255,255,255,0.07)' : 'rgba(0,0,0,0.10)';
        ctx.fillRect(rng() * size, rng() * size, 4, 4);
      }
      // Dashed lane divider in center
      ctx.fillStyle = accent;
      for (let y = 16; y < size; y += 96) {
        ctx.fillRect(size / 2 - 10, y, 20, 56);
        ctx.strokeStyle = INK_HEX;
        ctx.lineWidth = 2.5;
        ctx.strokeRect(size / 2 - 10, y, 20, 56);
      }
      break;
    }
    case 'water_ripples': {
      ctx.strokeStyle = accent;
      ctx.lineWidth = 6;
      ctx.globalAlpha = 0.55;
      for (let row = 0; row < 10; row++) {
        const y = row * 52 + 20;
        ctx.beginPath();
        for (let x = 0; x <= size; x += 32) {
          const wy = y + Math.sin((x / size) * Math.PI * 4 + row) * 10;
          if (x === 0) ctx.moveTo(x, wy);
          else ctx.lineTo(x, wy);
        }
        ctx.stroke();
      }
      ctx.globalAlpha = 1;
      break;
    }
    case 'grass_field': {
      for (let k = 0; k < 180; k++) {
        const gx = rng() * size;
        const gy = rng() * size;
        ctx.strokeStyle = k % 3 === 0 ? accent : 'rgba(24,24,29,0.28)';
        ctx.lineWidth = 3;
        ctx.beginPath();
        ctx.moveTo(gx, gy);
        ctx.lineTo(gx - 5, gy - 16);
        ctx.moveTo(gx, gy);
        ctx.lineTo(gx + 5, gy - 14);
        ctx.stroke();
      }
      break;
    }
    case 'sand_dunes': {
      ctx.fillStyle = accent;
      ctx.globalAlpha = 0.3;
      for (let row = 0; row < 8; row++) {
        const y = row * 68;
        ctx.beginPath();
        ctx.moveTo(0, y);
        ctx.bezierCurveTo(170, y - 22, 340, y + 22, size, y);
        ctx.lineTo(size, y + 24);
        ctx.lineTo(0, y + 24);
        ctx.closePath();
        ctx.fill();
      }
      ctx.globalAlpha = 1;
      break;
    }
    case 'stone_blocks': {
      const blocks = [
        [0, 0, 170, 128], [170, 0, 190, 128], [360, 0, 152, 128],
        [0, 128, 120, 128], [120, 128, 220, 128], [340, 128, 172, 128],
        [0, 256, 200, 128], [200, 256, 150, 128], [350, 256, 162, 128],
        [0, 384, 140, 128], [140, 384, 210, 128], [350, 384, 162, 128],
      ];
      for (const [x, y, w, h] of blocks) {
        ctx.fillStyle = rng() > 0.5 ? accent : base;
        ctx.globalAlpha = rng() > 0.5 ? 0.25 : 0.9;
        ctx.fillRect(x + 4, y + 4, w - 8, h - 8);
        ctx.globalAlpha = 1;
        ctx.strokeStyle = 'rgba(24,24,29,0.6)';
        ctx.lineWidth = 4;
        ctx.strokeRect(x + 3, y + 3, w - 6, h - 6);
      }
      break;
    }
    case 'striped_awning': {
      const sw = 64;
      for (let x = 0; x < size; x += sw * 2) {
        ctx.fillStyle = accent;
        ctx.fillRect(x, 0, sw, size);
        ctx.strokeStyle = INK_HEX;
        ctx.lineWidth = 3;
        ctx.beginPath();
        ctx.moveTo(x, 0);
        ctx.lineTo(x, size);
        ctx.moveTo(x + sw, 0);
        ctx.lineTo(x + sw, size);
        ctx.stroke();
      }
      break;
    }
    case 'circuit_grid': {
      ctx.strokeStyle = accent;
      ctx.lineWidth = 4;
      for (let i = 32; i < size; i += 64) {
        ctx.beginPath();
        ctx.moveTo(i, 0);
        ctx.lineTo(i, size);
        ctx.stroke();
        ctx.beginPath();
        ctx.moveTo(0, i);
        ctx.lineTo(size, i);
        ctx.stroke();
        ctx.fillStyle = accent;
        ctx.beginPath();
        ctx.arc(i, (i * 3) % size, 8, 0, Math.PI * 2);
        ctx.fill();
      }
      break;
    }
    case 'organic_membrane': {
      ctx.strokeStyle = accent;
      ctx.lineWidth = 5;
      for (let k = 0; k < 18; k++) {
        const cx = rng() * size;
        const cy = rng() * size;
        const r = 24 + rng() * 38;
        ctx.fillStyle = accent;
        ctx.globalAlpha = 0.22;
        ctx.beginPath();
        ctx.arc(cx, cy, r, 0, Math.PI * 2);
        ctx.fill();
        ctx.globalAlpha = 0.65;
        ctx.stroke();
      }
      ctx.globalAlpha = 1;
      break;
    }
    case 'custom_svg': {
      if (surface.svgMarkup && svgCache?.has(surface.svgMarkup)) {
        const img = svgCache.get(surface.svgMarkup)!;
        ctx.drawImage(img, 0, 0, size, size);
      }
      break;
    }
    case 'solid':
    default: {
      // Subtle cel paper tone variation so surfaces never look flat plastic
      ctx.fillStyle = accent;
      ctx.globalAlpha = 0.08;
      ctx.fillRect(0, 0, size, size / 2);
      ctx.globalAlpha = 1;
      break;
    }
  }

  // Optional SVG decal stamped onto surface
  if (surface.decalSvg && svgCache?.has(surface.decalSvg)) {
    const img = svgCache.get(surface.decalSvg)!;
    ctx.drawImage(img, size * 0.15, size * 0.15, size * 0.7, size * 0.7);
  }

  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  const sc = Math.max(0.2, surface.scale || 1.0);
  tex.repeat.set(repeatX * sc, repeatY * sc);
  tex.anisotropy = 4;
  tex.needsUpdate = true;
  return bag.trackTexture(tex);
}

export function createToonMaterial(
  colorHex: string,
  bag: DisposableBag,
  options?: {
    surface?: SurfaceSpecV7 | null;
    svgCache?: Map<string, HTMLImageElement>;
    repeatX?: number;
    repeatY?: number;
    side?: THREE.Side;
    transparent?: boolean;
    opacity?: number;
  }
): THREE.MeshToonMaterial {
  const map = options?.surface
    ? createSurfaceTexture(
        options.surface,
        bag,
        options.svgCache,
        options.repeatX ?? 2,
        options.repeatY ?? 2
      )
    : null;
  const mat = new THREE.MeshToonMaterial({
    color: map ? 0xffffff : new THREE.Color(colorHex || '#E2E8F0'),
    map,
    gradientMap: getThreeBandToonGradient(),
    side: options?.side ?? THREE.FrontSide,
    transparent: options?.transparent ?? false,
    opacity: options?.opacity ?? 1.0,
  });
  return bag.trackMaterial(mat);
}

/**
 * Adds crisp `#18181D` cel-shaded ink outline to a mesh.
 * Uses `EdgesGeometry` for crisp architectural edges and optional inverted-hull shell for rounded parts.
 */
export function addToonOutline(
  mesh: THREE.Mesh,
  bag: DisposableBag,
  options?: { thresholdDeg?: number; hullScale?: number; useHull?: boolean }
): void {
  const threshold = options?.thresholdDeg ?? 26;
  try {
    const edges = bag.trackGeometry(new THREE.EdgesGeometry(mesh.geometry, threshold));
    const lineMat = bag.trackMaterial(
      new THREE.LineBasicMaterial({ color: INK_COLOR, transparent: true, opacity: 0.92 })
    );
    const lines = new THREE.LineSegments(edges, lineMat);
    lines.name = '__toon_outline_edges';
    mesh.add(lines);
  } catch {
    // Some procedural geometries may skip edges
  }

  if (options?.useHull) {
    const hullMat = bag.trackMaterial(
      new THREE.MeshBasicMaterial({
        color: INK_COLOR,
        side: THREE.BackSide,
      })
    );
    const hull = new THREE.Mesh(mesh.geometry, hullMat);
    const s = options.hullScale ?? 1.032;
    hull.scale.set(s, s, s);
    hull.name = '__toon_outline_hull';
    mesh.add(hull);
  }
}

/**
 * Creates a crisp 3D cel-shaded sign/label plate (used for Diegetic Branding `<CHANNEL> / 6A`).
 */
export function createBrandBadgeMesh(
  text: string,
  bag: DisposableBag,
  width = 1.6,
  height = 0.44,
  bgColor = '#1E293B',
  textColor = '#FACC15'
): THREE.Mesh {
  const canvas = document.createElement('canvas');
  canvas.width = 512;
  canvas.height = 144;
  const ctx = canvas.getContext('2d')!;
  ctx.fillStyle = bgColor;
  ctx.fillRect(0, 0, 512, 144);
  ctx.strokeStyle = INK_HEX;
  ctx.lineWidth = 12;
  ctx.strokeRect(6, 6, 500, 132);
  ctx.fillStyle = textColor;
  let fontSize = 58;
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.font = `900 ${fontSize}px "Arial Rounded MT Bold", "Helvetica Neue", Arial, sans-serif`;
  while (ctx.measureText(text).width > 460 && fontSize > 18) {
    fontSize -= 2;
    ctx.font = `900 ${fontSize}px "Arial Rounded MT Bold", "Helvetica Neue", Arial, sans-serif`;
  }
  if (ctx.measureText(text).width <= 460) ctx.fillText(text, 256, 76);

  const tex = bag.trackTexture(new THREE.CanvasTexture(canvas));
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.needsUpdate = true;
  const geo = bag.trackGeometry(new THREE.PlaneGeometry(width, height));
  const mat = bag.trackMaterial(new THREE.MeshBasicMaterial({ map: tex }));
  return new THREE.Mesh(geo, mat);
}
