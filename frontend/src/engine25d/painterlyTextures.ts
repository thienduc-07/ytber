import * as THREE from 'three';

/**
 * Painterly Procedural Texture Generator (`@RicksClips3000` Look)
 *
 * Generates crisp offscreen HTML5 Canvas 2D painted textures with brush grain,
 * wood plank seams, rock fissures, riveted iron patina, paper/gouache tooth,
 * and subtle dark-ink cross-hatching so 3D geometry never looks like plastic primitives.
 *
 * Memory discipline (M3 8GB RAM): bounded resolutions (512x512, 1024x512 sky)
 * with centralized disposal registry.
 */

export interface TexturePair {
  map: THREE.CanvasTexture;
  bumpMap: THREE.CanvasTexture;
  roughnessMap?: THREE.CanvasTexture;
}

function mulberry32(seed: number): () => number {
  let a = seed >>> 0;
  return () => {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function makeCanvas(width: number, height: number): [HTMLCanvasElement, CanvasRenderingContext2D] {
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  const ctx = canvas.getContext('2d')!;
  return [canvas, ctx];
}

function configureTexture(
  canvas: HTMLCanvasElement,
  isColor: boolean,
  repeatX = 1,
  repeatY = 1
): THREE.CanvasTexture {
  const tex = new THREE.CanvasTexture(canvas);
  tex.wrapS = THREE.RepeatWrapping;
  tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(repeatX, repeatY);
  tex.anisotropy = 4;
  tex.colorSpace = isColor ? THREE.SRGBColorSpace : THREE.NoColorSpace;
  tex.needsUpdate = true;
  return tex;
}

/**
 * Adds subtle gouache paper grain & painterly bristle drag across a canvas.
 */
function addPainterlyTooth(
  ctx: CanvasRenderingContext2D,
  w: number,
  h: number,
  rand: () => number,
  strength = 0.08
): void {
  ctx.save();
  for (let i = 0; i < 650; i++) {
    const x = rand() * w;
    const y = rand() * h;
    const len = 10 + rand() * 34;
    const thick = 1 + rand() * 3.2;
    const warm = rand() > 0.45;
    ctx.fillStyle = warm
      ? `rgba(255, 224, 182, ${(rand() * strength).toFixed(3)})`
      : `rgba(38, 30, 56, ${(rand() * strength * 1.15).toFixed(3)})`;
    ctx.fillRect(x, y, len, thick);
  }
  ctx.restore();
}

export class PainterlyTextureLibrary {
  private tracked: THREE.Texture[] = [];

  private track<T extends THREE.Texture>(tex: T): T {
    this.tracked.push(tex);
    return tex;
  }

  /**
   * Weathered railroad timber planks (albedo + bump + roughness).
   */
  public createTimberTexturePair(repeatX = 1, repeatY = 1, seed = 101): TexturePair {
    const W = 512;
    const H = 512;
    const rand = mulberry32(seed);
    const [cCol, ctx] = makeCanvas(W, H);
    const [cBump, bCtx] = makeCanvas(W, H);
    const [cRough, rCtx] = makeCanvas(W, H);

    // Base warm cedar-walnut wash
    ctx.fillStyle = '#6A4430';
    ctx.fillRect(0, 0, W, H);
    bCtx.fillStyle = '#888888';
    bCtx.fillRect(0, 0, W, H);
    rCtx.fillStyle = '#C8C8C8';
    rCtx.fillRect(0, 0, W, H);

    const plankCount = 4;
    const plankH = H / plankCount;
    const plankTones = ['#754A33', '#613C2A', '#815238', '#5B392B'];

    for (let p = 0; p < plankCount; p++) {
      const y0 = p * plankH;
      // Rich gouache plank base with slight warm-cool gradient
      const grad = ctx.createLinearGradient(0, y0, W, y0 + plankH);
      grad.addColorStop(0, plankTones[p % plankTones.length]);
      grad.addColorStop(0.5, '#7E5037');
      grad.addColorStop(1, '#54352A');
      ctx.fillStyle = grad;
      ctx.fillRect(0, y0, W, plankH);

      // Sweeping painted wood grain fibers
      for (let g = 0; g < 46; g++) {
        const gy = y0 + 5 + rand() * (plankH - 10);
        const dark = rand() > 0.35;
        ctx.strokeStyle = dark
          ? `rgba(42, 24, 22, ${(0.18 + rand() * 0.28).toFixed(2)})`
          : `rgba(196, 134, 86, ${(0.12 + rand() * 0.2).toFixed(2)})`;
        ctx.lineWidth = 1.2 + rand() * 3.0;
        ctx.beginPath();
        ctx.moveTo(0, gy);
        const wave = (rand() - 0.5) * 14;
        ctx.bezierCurveTo(W * 0.33, gy + wave, W * 0.66, gy - wave, W, gy + (rand() - 0.5) * 5);
        ctx.stroke();

        // Matching bump groove
        bCtx.strokeStyle = dark ? 'rgba(65,65,65,0.45)' : 'rgba(180,180,180,0.35)';
        bCtx.lineWidth = ctx.lineWidth;
        bCtx.beginPath();
        bCtx.moveTo(0, gy);
        bCtx.bezierCurveTo(W * 0.33, gy + wave, W * 0.66, gy - wave, W, gy);
        bCtx.stroke();
      }

      // Subtle dark ink cross-hatching at weathered plank ends
      ctx.strokeStyle = 'rgba(30, 20, 24, 0.32)';
      ctx.lineWidth = 1.4;
      for (let h = 0; h < 14; h++) {
        const hx = 10 + rand() * 68;
        const hy = y0 + 10 + rand() * (plankH - 20);
        ctx.beginPath();
        ctx.moveTo(hx, hy);
        ctx.lineTo(hx + 10, hy + 8);
        ctx.stroke();
      }

      // Plank seam gap (dark violet-umber ink line, never pure black)
      ctx.fillStyle = '#26181A';
      ctx.fillRect(0, y0, W, 5);
      // Sunlit beveled edge right under seam
      ctx.fillStyle = 'rgba(225, 168, 114, 0.28)';
      ctx.fillRect(0, y0 + 5, W, 3);

      bCtx.fillStyle = '#181818';
      bCtx.fillRect(0, y0, W, 6);
      rCtx.fillStyle = '#F2F2F2';
      rCtx.fillRect(0, y0, W, 6);

      // Hand-inked iron nail heads near plank joints
      for (const nx of [26, W - 28]) {
        for (const ny of [y0 + 22, y0 + plankH - 22]) {
          ctx.fillStyle = '#2B2228';
          ctx.beginPath();
          ctx.arc(nx, ny, 5.2, 0, Math.PI * 2);
          ctx.fill();
          ctx.fillStyle = 'rgba(235, 198, 152, 0.45)';
          ctx.beginPath();
          ctx.arc(nx - 1.5, ny - 1.5, 1.8, 0, Math.PI * 2);
          ctx.fill();
          bCtx.fillStyle = '#DCDCDC';
          bCtx.beginPath();
          bCtx.arc(nx, ny, 5, 0, Math.PI * 2);
          bCtx.fill();
        }
      }
    }

    addPainterlyTooth(ctx, W, H, rand, 0.08);

    return {
      map: this.track(configureTexture(cCol, true, repeatX, repeatY)),
      bumpMap: this.track(configureTexture(cBump, false, repeatX, repeatY)),
      roughnessMap: this.track(configureTexture(cRough, false, repeatX, repeatY)),
    };
  }

  /**
   * Stratified red-rock canyon sandstone with smooth layered oil/gouache strata,
   * warm sunlit ochre/coral brushwork, deep violet-plum shadow overhangs,
   * and hand-inked rock fracture accents (designed for smooth-shaded cliffs).
   */
  public createCanyonRockTexturePair(repeatX = 1, repeatY = 1, seed = 202): TexturePair {
    const W = 512;
    const H = 512;
    const rand = mulberry32(seed);
    const [cCol, ctx] = makeCanvas(W, H);
    const [cBump, bCtx] = makeCanvas(W, H);

    // Rich painterly vertical atmospheric sandstone gradient base
    const baseGrad = ctx.createLinearGradient(0, 0, 0, H);
    baseGrad.addColorStop(0.0, '#C66D42');
    baseGrad.addColorStop(0.4, '#A64D39');
    baseGrad.addColorStop(0.75, '#7D3B3F');
    baseGrad.addColorStop(1.0, '#553046');
    ctx.fillStyle = baseGrad;
    ctx.fillRect(0, 0, W, H);
    bCtx.fillStyle = '#808080';
    bCtx.fillRect(0, 0, W, H);

    // Painted horizontal geological strata bands with soft gouache edge glazing
    const bandPalette = [
      ['#DB8C4E', '#B85A3B'],
      ['#C2643E', '#8F3E37'],
      ['#E29D5C', '#B65E3D'],
      ['#98443C', '#5E3247'],
      ['#CA7446', '#91423A'],
      ['#783944', '#4B2B46'],
      ['#D6864C', '#9E4B39'],
    ];
    let y = 0;
    let idx = 0;
    while (y < H) {
      const bh = 22 + rand() * 44;
      const [topCol, botCol] = bandPalette[idx % bandPalette.length];
      const bGrad = ctx.createLinearGradient(0, y, 0, y + bh + 10);
      bGrad.addColorStop(0.0, topCol);
      bGrad.addColorStop(0.7, botCol);
      bGrad.addColorStop(1.0, '#4C2B42');
      ctx.fillStyle = bGrad;

      ctx.beginPath();
      ctx.moveTo(0, y);
      for (let x = 0; x <= W; x += 32) {
        const wave = Math.sin(x * 0.02 + idx * 1.3) * 6 + Math.cos(x * 0.045 - idx) * 3;
        ctx.lineTo(x, y + wave);
      }
      ctx.lineTo(W, y + bh + 10);
      ctx.lineTo(0, y + bh + 10);
      ctx.closePath();
      ctx.fill();

      // Sunlit painterly top ledge highlight stroke (gives carved hand-painted cliff ledges!)
      ctx.strokeStyle = `rgba(255, 206, 138, ${(0.24 + rand() * 0.18).toFixed(2)})`;
      ctx.lineWidth = 3.0 + rand() * 3.0;
      ctx.beginPath();
      ctx.moveTo(0, y + 3);
      for (let x = 32; x <= W; x += 32) {
        const wave = Math.sin(x * 0.02 + idx * 1.3) * 6 + Math.cos(x * 0.045 - idx) * 3;
        ctx.lineTo(x, y + wave + 3);
      }
      ctx.stroke();

      // Broad flat-bristle gouache paint dabs inside each stratum
      for (let s = 0; s < 32; s++) {
        const sx = rand() * W;
        const sy = y + rand() * bh;
        const sw = 28 + rand() * 82;
        const sh = 5 + rand() * 16;
        const lightDab = rand() > 0.44;
        ctx.fillStyle = lightDab
          ? `rgba(250, 192, 122, ${(0.12 + rand() * 0.18).toFixed(2)})`
          : `rgba(52, 30, 62, ${(0.14 + rand() * 0.22).toFixed(2)})`;
        ctx.save();
        ctx.translate(sx, sy);
        ctx.rotate((rand() - 0.5) * 0.16);
        ctx.beginPath();
        ctx.ellipse(0, 0, sw * 0.5, sh * 0.5, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.restore();

        bCtx.fillStyle = lightDab ? 'rgba(220,220,220,0.34)' : 'rgba(50,50,50,0.36)';
        bCtx.beginPath();
        bCtx.ellipse(sx, sy, sw * 0.48, sh * 0.48, 0, 0, Math.PI * 2);
        bCtx.fill();
      }

      // Soft recessed shadow overhang under each stratum shelf
      ctx.strokeStyle = 'rgba(42, 22, 46, 0.52)';
      ctx.lineWidth = 2.5 + rand() * 2.5;
      ctx.beginPath();
      ctx.moveTo(0, y);
      for (let x = 32; x <= W; x += 32) {
        const wave = Math.sin(x * 0.02 + idx * 1.3) * 6 + Math.cos(x * 0.045 - idx) * 3;
        ctx.lineTo(x, y + wave);
      }
      ctx.stroke();

      bCtx.strokeStyle = '#181818';
      bCtx.lineWidth = 5;
      bCtx.beginPath();
      bCtx.moveTo(0, y);
      bCtx.lineTo(W, y);
      bCtx.stroke();

      y += bh;
      idx++;
    }

    // Painterly vertical erosional flutes & hand-inked rock fissures
    for (let f = 0; f < 22; f++) {
      let fx = rand() * W;
      let fy = rand() * H;
      ctx.strokeStyle = 'rgba(40, 22, 44, 0.42)';
      ctx.lineWidth = 1.6 + rand() * 2.4;
      ctx.beginPath();
      ctx.moveTo(fx, fy);
      bCtx.strokeStyle = '#1C1C1C';
      bCtx.lineWidth = 3.5;
      bCtx.beginPath();
      bCtx.moveTo(fx, fy);
      for (let seg = 0; seg < 6; seg++) {
        fx += (rand() - 0.5) * 20;
        fy += 18 + rand() * 26;
        ctx.lineTo(fx, fy);
        bCtx.lineTo(fx, fy);
      }
      ctx.stroke();
      bCtx.stroke();
    }

    addPainterlyTooth(ctx, W, H, rand, 0.09);

    return {
      map: this.track(configureTexture(cCol, true, repeatX, repeatY)),
      bumpMap: this.track(configureTexture(cBump, false, repeatX, repeatY)),
    };
  }

  /**
   * Packed canyon earth & gravel rail ballast with warm clay brushwork and painted stones.
   */
  public createGroundTexturePair(repeatX = 6, repeatY = 12, seed = 303): TexturePair {
    const W = 512;
    const H = 512;
    const rand = mulberry32(seed);
    const [cCol, ctx] = makeCanvas(W, H);
    const [cBump, bCtx] = makeCanvas(W, H);

    ctx.fillStyle = '#86533D';
    ctx.fillRect(0, 0, W, H);
    bCtx.fillStyle = '#7E7E7E';
    bCtx.fillRect(0, 0, W, H);

    // Broad warm-ochre & twilight-umber painterly ground patches
    for (let i = 0; i < 180; i++) {
      const x = rand() * W;
      const y = rand() * H;
      const rx = 18 + rand() * 58;
      const ry = 10 + rand() * 34;
      const palette = ['#9D6344', '#72463B', '#B5784D', '#583A44', '#8D5840'];
      ctx.fillStyle = palette[Math.floor(rand() * palette.length)];
      ctx.globalAlpha = 0.25 + rand() * 0.28;
      ctx.beginPath();
      ctx.ellipse(x, y, rx, ry, rand() * Math.PI, 0, Math.PI * 2);
      ctx.fill();
    }
    ctx.globalAlpha = 1.0;

    // Painted gravel stones with crisp dark undersides & warm sunlit tops
    for (let p = 0; p < 340; p++) {
      const x = rand() * W;
      const y = rand() * H;
      const r = 2.2 + rand() * 6.5;
      // Colored shadow under pebble
      ctx.fillStyle = 'rgba(42, 28, 48, 0.45)';
      ctx.beginPath();
      ctx.ellipse(x + 1.5, y + 2, r * 1.1, r * 0.72, 0, 0, Math.PI * 2);
      ctx.fill();
      // Pebble body
      ctx.fillStyle = rand() > 0.5 ? '#B67D56' : '#6F4A44';
      ctx.beginPath();
      ctx.ellipse(x, y, r, r * 0.7, rand(), 0, Math.PI * 2);
      ctx.fill();

      bCtx.fillStyle = '#C8C8C8';
      bCtx.beginPath();
      bCtx.arc(x, y, r, 0, Math.PI * 2);
      bCtx.fill();
    }

    addPainterlyTooth(ctx, W, H, rand, 0.08);

    return {
      map: this.track(configureTexture(cCol, true, repeatX, repeatY)),
      bumpMap: this.track(configureTexture(cBump, false, repeatX, repeatY)),
    };
  }

  /**
   * Brushed & riveted forged railway steel with warm rust streaks and specular wear.
   */
  public createSteelMetalTexturePair(repeatX = 1, repeatY = 1, seed = 404): TexturePair {
    const W = 512;
    const H = 512;
    const rand = mulberry32(seed);
    const [cCol, ctx] = makeCanvas(W, H);
    const [cBump, bCtx] = makeCanvas(W, H);

    const grad = ctx.createLinearGradient(0, 0, W, H);
    grad.addColorStop(0, '#5A6273');
    grad.addColorStop(0.5, '#464D5E');
    grad.addColorStop(1, '#373B4E');
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, W, H);

    bCtx.fillStyle = '#808080';
    bCtx.fillRect(0, 0, W, H);

    // Directional brushed metal streaks
    for (let i = 0; i < 240; i++) {
      const y = rand() * H;
      ctx.strokeStyle =
        rand() > 0.45
          ? `rgba(195, 206, 224, ${(0.07 + rand() * 0.14).toFixed(2)})`
          : `rgba(28, 30, 44, ${(0.1 + rand() * 0.18).toFixed(2)})`;
      ctx.lineWidth = 1 + rand() * 2.5;
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(W, y + (rand() - 0.5) * 6);
      ctx.stroke();
    }

    // Warm rust & ochre wear patches
    for (let r = 0; r < 55; r++) {
      const x = rand() * W;
      const y = rand() * H;
      const w = 16 + rand() * 58;
      const h = 6 + rand() * 22;
      ctx.fillStyle = `rgba(154, 78, 42, ${(0.14 + rand() * 0.24).toFixed(2)})`;
      ctx.fillRect(x, y, w, h);
    }

    // Rivet rows along top and bottom seams
    for (const ry of [32, H - 32]) {
      ctx.strokeStyle = 'rgba(26, 22, 30, 0.65)';
      ctx.lineWidth = 3;
      ctx.beginPath();
      ctx.moveTo(0, ry + 18);
      ctx.lineTo(W, ry + 18);
      ctx.stroke();

      for (let rx = 32; rx < W; rx += 64) {
        ctx.fillStyle = '#252634';
        ctx.beginPath();
        ctx.arc(rx + 2, ry + 2, 7.5, 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = '#6C7488';
        ctx.beginPath();
        ctx.arc(rx, ry, 6.5, 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = '#D9DFE8';
        ctx.beginPath();
        ctx.arc(rx - 2, ry - 2, 2.2, 0, Math.PI * 2);
        ctx.fill();

        bCtx.fillStyle = '#F0F0F0';
        bCtx.beginPath();
        bCtx.arc(rx, ry, 7, 0, Math.PI * 2);
        bCtx.fill();
      }
    }

    return {
      map: this.track(configureTexture(cCol, true, repeatX, repeatY)),
      bumpMap: this.track(configureTexture(cBump, false, repeatX, repeatY)),
    };
  }

  /**
   * Hand-painted wooden supply crate face with slats, ink outlines, and stenciled number.
   */
  public createCrateTexturePair(seed = 505): TexturePair {
    const W = 512;
    const H = 512;
    const rand = mulberry32(seed);
    const [cCol, ctx] = makeCanvas(W, H);
    const [cBump, bCtx] = makeCanvas(W, H);

    ctx.fillStyle = '#8F5B39';
    ctx.fillRect(0, 0, W, H);
    bCtx.fillStyle = '#808080';
    bCtx.fillRect(0, 0, W, H);

    // 5 horizontal painted slats
    const slats = 5;
    const sh = H / slats;
    for (let i = 0; i < slats; i++) {
      const y = i * sh;
      ctx.fillStyle = i % 2 === 0 ? '#96603C' : '#855234';
      ctx.fillRect(0, y, W, sh);
      for (let g = 0; g < 24; g++) {
        const gy = y + 4 + rand() * (sh - 8);
        ctx.strokeStyle = `rgba(48, 28, 22, ${(0.15 + rand() * 0.22).toFixed(2)})`;
        ctx.lineWidth = 1.5 + rand() * 2;
        ctx.beginPath();
        ctx.moveTo(0, gy);
        ctx.lineTo(W, gy + (rand() - 0.5) * 4);
        ctx.stroke();
      }
      ctx.fillStyle = '#26181A';
      ctx.fillRect(0, y, W, 5);
      bCtx.fillStyle = '#141414';
      bCtx.fillRect(0, y, W, 6);
    }

    // Perimeter ink border & inner recessed panel shading
    ctx.strokeStyle = '#241818';
    ctx.lineWidth = 10;
    ctx.strokeRect(5, 5, W - 10, H - 10);

    // Subtle vintage railway stencil ink mark
    ctx.save();
    ctx.fillStyle = 'rgba(34, 24, 28, 0.52)';
    ctx.font = 'bold 54px "Georgia", serif';
    ctx.textAlign = 'center';
    ctx.fillText('RAILWAY', W / 2, H * 0.44);
    ctx.font = 'bold 42px "Courier New", monospace';
    ctx.fillText('BOLT #04', W / 2, H * 0.58);
    ctx.restore();

    addPainterlyTooth(ctx, W, H, rand, 0.08);

    return {
      map: this.track(configureTexture(cCol, true, 1, 1)),
      bumpMap: this.track(configureTexture(cBump, false, 1, 1)),
    };
  }

  /**
   * Painterly golden-hour canyon sunset sky dome (`1024x512`).
   * Deep twilight indigo zenith -> dusty plum -> warm coral -> luminous amber horizon,
   * with hand-painted stylized cumulus cloud banks.
   */
  public createSunsetSkyTexture(seed = 606): THREE.CanvasTexture {
    const W = 1024;
    const H = 512;
    const rand = mulberry32(seed);
    const [canvas, ctx] = makeCanvas(W, H);

    // Rich painterly sunset sky gradient
    const skyGrad = ctx.createLinearGradient(0, 0, 0, H);
    skyGrad.addColorStop(0.0, '#1E2246');
    skyGrad.addColorStop(0.22, '#34315B');
    skyGrad.addColorStop(0.42, '#6A4465');
    skyGrad.addColorStop(0.56, '#C45F4C');
    skyGrad.addColorStop(0.68, '#F29A58');
    skyGrad.addColorStop(0.78, '#FFD38A');
    skyGrad.addColorStop(1.0, '#453147');
    ctx.fillStyle = skyGrad;
    ctx.fillRect(0, 0, W, H);

    // Glowing low sunset sun disc + painterly halo on horizon (azimuth aligned with canyon vista)
    const sunX = W * 0.52;
    const sunY = H * 0.67;
    const sunGlow = ctx.createRadialGradient(sunX, sunY, 12, sunX, sunY, 260);
    sunGlow.addColorStop(0, 'rgba(255, 246, 214, 0.96)');
    sunGlow.addColorStop(0.2, 'rgba(255, 208, 128, 0.72)');
    sunGlow.addColorStop(0.55, 'rgba(244, 128, 76, 0.25)');
    sunGlow.addColorStop(1, 'rgba(244, 128, 76, 0.0)');
    ctx.fillStyle = sunGlow;
    ctx.fillRect(0, 0, W, H);

    // Sweeping oil-painted cloud ribbons with warm amber tops & violet undersides
    for (let c = 0; c < 34; c++) {
      const cx = rand() * W;
      const cy = H * (0.24 + rand() * 0.36);
      const cw = 90 + rand() * 190;
      const ch = 18 + rand() * 44;

      // Cool plum-indigo cloud underside
      ctx.fillStyle = `rgba(62, 42, 78, ${(0.35 + rand() * 0.35).toFixed(2)})`;
      ctx.beginPath();
      ctx.ellipse(cx, cy + ch * 0.25, cw * 0.55, ch * 0.52, 0, 0, Math.PI * 2);
      ctx.fill();

      // Coral mid-body
      ctx.fillStyle = `rgba(214, 108, 86, ${(0.3 + rand() * 0.35).toFixed(2)})`;
      ctx.beginPath();
      ctx.ellipse(cx - cw * 0.06, cy, cw * 0.5, ch * 0.45, 0, 0, Math.PI * 2);
      ctx.fill();

      // Golden lit top/rim stroke
      ctx.fillStyle = `rgba(255, 214, 138, ${(0.35 + rand() * 0.4).toFixed(2)})`;
      ctx.beginPath();
      ctx.ellipse(cx + cw * 0.04, cy - ch * 0.18, cw * 0.38, ch * 0.26, 0, 0, Math.PI * 2);
      ctx.fill();
    }

    // Subtle painterly horizontal brush glaze
    addPainterlyTooth(ctx, W, H, rand, 0.05);

    const tex = configureTexture(canvas, true, 1, 1);
    tex.wrapS = THREE.ClampToEdgeWrapping;
    tex.wrapT = THREE.ClampToEdgeWrapping;
    return this.track(tex);
  }

  public dispose(): void {
    for (const t of this.tracked) {
      t.dispose();
    }
    this.tracked = [];
  }
}
