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

  /**
   * Painterly cobblestone street texture (warm/cool stone blocks + violet mortar crevices).
   */
  public createCobblestoneTexturePair(repeatX = 5, repeatY = 10, seed = 701): TexturePair {
    const W = 512;
    const H = 512;
    const rand = mulberry32(seed);
    const [cCol, ctx] = makeCanvas(W, H);
    const [cBump, bCtx] = makeCanvas(W, H);

    ctx.fillStyle = '#322E44';
    ctx.fillRect(0, 0, W, H);
    bCtx.fillStyle = '#1E1E1E';
    bCtx.fillRect(0, 0, W, H);

    const rows = 8;
    const cols = 6;
    const rh = H / rows;
    const cw = W / cols;
    const tones = ['#6B6678', '#7D7482', '#5A586E', '#887A7C', '#625E74'];

    for (let r = 0; r < rows; r++) {
      const offset = (r % 2) * (cw * 0.5);
      for (let c = -1; c <= cols; c++) {
        const x = c * cw + offset + 4;
        const y = r * rh + 4;
        const w = cw - 8;
        const h = rh - 8;
        ctx.fillStyle = tones[Math.floor(rand() * tones.length)];
        ctx.beginPath();
        ctx.roundRect(x, y, w, h, 9);
        ctx.fill();
        // Warm specular wet glint on top edge of stone
        ctx.fillStyle = 'rgba(255, 224, 186, 0.22)';
        ctx.fillRect(x + 6, y + 4, w - 12, 6);
        bCtx.fillStyle = '#CCCCCC';
        bCtx.beginPath();
        bCtx.roundRect(x, y, w, h, 8);
        bCtx.fill();
      }
    }
    addPainterlyTooth(ctx, W, H, rand, 0.08);
    return {
      map: this.track(configureTexture(cCol, true, repeatX, repeatY)),
      bumpMap: this.track(configureTexture(cBump, false, repeatX, repeatY)),
    };
  }

  /**
   * Imperial palace veined marble & gold inlay tiles.
   */
  public createMarbleTexturePair(repeatX = 5, repeatY = 9, seed = 702): TexturePair {
    const W = 512;
    const H = 512;
    const rand = mulberry32(seed);
    const [cCol, ctx] = makeCanvas(W, H);
    const [cBump, bCtx] = makeCanvas(W, H);

    ctx.fillStyle = '#DDD0BE';
    ctx.fillRect(0, 0, W, H);
    bCtx.fillStyle = '#B8B8B8';
    bCtx.fillRect(0, 0, W, H);

    const tile = 128;
    for (let y = 0; y < H; y += tile) {
      for (let x = 0; x < W; x += tile) {
        ctx.fillStyle = ((x + y) / tile) % 2 === 0 ? '#E6D8C5' : '#CEBFA8';
        ctx.fillRect(x + 2, y + 2, tile - 4, tile - 4);
        ctx.strokeStyle = 'rgba(120, 88, 62, 0.45)';
        ctx.lineWidth = 3;
        ctx.strokeRect(x + 2, y + 2, tile - 4, tile - 4);
        bCtx.strokeStyle = '#383838';
        bCtx.lineWidth = 4;
        bCtx.strokeRect(x + 2, y + 2, tile - 4, tile - 4);
      }
    }
    // Delicate painted marble veins
    for (let v = 0; v < 28; v++) {
      ctx.strokeStyle = `rgba(110, 92, 108, ${(0.12 + rand() * 0.16).toFixed(2)})`;
      ctx.lineWidth = 1.5 + rand() * 2;
      ctx.beginPath();
      let vx = rand() * W;
      let vy = rand() * H;
      ctx.moveTo(vx, vy);
      for (let s = 0; s < 5; s++) {
        vx += (rand() - 0.5) * 90;
        vy += 20 + rand() * 55;
        ctx.lineTo(vx, vy);
      }
      ctx.stroke();
    }
    addPainterlyTooth(ctx, W, H, rand, 0.05);
    return {
      map: this.track(configureTexture(cCol, true, repeatX, repeatY)),
      bumpMap: this.track(configureTexture(cBump, false, repeatX, repeatY)),
    };
  }

  /**
   * Stylized sci-fi spaceship/laboratory deck plating with glowing cyan conduit lines.
   */
  public createSciFiDeckTexturePair(repeatX = 5, repeatY = 10, seed = 703): TexturePair {
    const W = 512;
    const H = 512;
    const rand = mulberry32(seed);
    const [cCol, ctx] = makeCanvas(W, H);
    const [cBump, bCtx] = makeCanvas(W, H);

    ctx.fillStyle = '#25314B';
    ctx.fillRect(0, 0, W, H);
    bCtx.fillStyle = '#7A7A7A';
    bCtx.fillRect(0, 0, W, H);

    for (let y = 0; y < H; y += 128) {
      for (let x = 0; x < W; x += 128) {
        ctx.fillStyle = ((x + y) / 128) % 2 === 0 ? '#2D3C5C' : '#263452';
        ctx.fillRect(x + 5, y + 5, 118, 118);
        ctx.strokeStyle = '#182136';
        ctx.lineWidth = 6;
        ctx.strokeRect(x + 4, y + 4, 120, 120);
        bCtx.strokeStyle = '#202020';
        bCtx.lineWidth = 8;
        bCtx.strokeRect(x + 4, y + 4, 120, 120);
      }
    }
    // Luminous cyan tech floor strips
    ctx.fillStyle = '#4CE8FF';
    ctx.fillRect(0, 250, W, 10);
    ctx.fillStyle = 'rgba(76, 232, 255, 0.24)';
    ctx.fillRect(0, 238, W, 34);
    addPainterlyTooth(ctx, W, H, rand, 0.06);
    return {
      map: this.track(configureTexture(cCol, true, repeatX, repeatY)),
      bumpMap: this.track(configureTexture(cBump, false, repeatX, repeatY)),
    };
  }

  /**
   * Painterly grassy hillside / meadow brushwork texture.
   */
  public createGrassTexturePair(repeatX = 6, repeatY = 10, seed = 704): TexturePair {
    const W = 512;
    const H = 512;
    const rand = mulberry32(seed);
    const [cCol, ctx] = makeCanvas(W, H);
    const [cBump, bCtx] = makeCanvas(W, H);

    ctx.fillStyle = '#476A3F';
    ctx.fillRect(0, 0, W, H);
    bCtx.fillStyle = '#787878';
    bCtx.fillRect(0, 0, W, H);

    const greens = ['#5C8547', '#3B593B', '#72944B', '#334C46', '#677E42'];
    for (let i = 0; i < 480; i++) {
      const x = rand() * W;
      const y = rand() * H;
      ctx.fillStyle = greens[Math.floor(rand() * greens.length)];
      ctx.globalAlpha = 0.36 + rand() * 0.34;
      ctx.beginPath();
      ctx.ellipse(x, y, 8 + rand() * 28, 3 + rand() * 10, (rand() - 0.5) * 0.7, 0, Math.PI * 2);
      ctx.fill();
      bCtx.fillStyle = rand() > 0.5 ? '#B8B8B8' : '#4E4E4E';
      bCtx.fillRect(x, y, 6, 12);
    }
    ctx.globalAlpha = 1.0;
    addPainterlyTooth(ctx, W, H, rand, 0.07);
    return {
      map: this.track(configureTexture(cCol, true, repeatX, repeatY)),
      bumpMap: this.track(configureTexture(cBump, false, repeatX, repeatY)),
    };
  }

  /**
   * Painterly river/harbor shimmering water surface texture.
   */
  public createWaterTexturePair(repeatX = 4, repeatY = 8, seed = 705): TexturePair {
    const W = 512;
    const H = 512;
    const rand = mulberry32(seed);
    const [cCol, ctx] = makeCanvas(W, H);
    const [cBump, bCtx] = makeCanvas(W, H);

    const grad = ctx.createLinearGradient(0, 0, 0, H);
    grad.addColorStop(0, '#224463');
    grad.addColorStop(0.5, '#2B5978');
    grad.addColorStop(1, '#1E3A5A');
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, W, H);
    bCtx.fillStyle = '#808080';
    bCtx.fillRect(0, 0, W, H);

    for (let i = 0; i < 240; i++) {
      const x = rand() * W;
      const y = rand() * H;
      const len = 24 + rand() * 76;
      ctx.strokeStyle =
        rand() > 0.45
          ? `rgba(255, 224, 172, ${(0.12 + rand() * 0.24).toFixed(2)})`
          : `rgba(24, 34, 66, ${(0.18 + rand() * 0.24).toFixed(2)})`;
      ctx.lineWidth = 2 + rand() * 3.5;
      ctx.beginPath();
      ctx.moveTo(x, y);
      ctx.quadraticCurveTo(x + len * 0.5, y + (rand() - 0.5) * 10, x + len, y);
      ctx.stroke();

      bCtx.strokeStyle = '#C8C8C8';
      bCtx.lineWidth = 3;
      bCtx.beginPath();
      bCtx.moveTo(x, y);
      bCtx.lineTo(x + len, y);
      bCtx.stroke();
    }
    return {
      map: this.track(configureTexture(cCol, true, repeatX, repeatY)),
      bumpMap: this.track(configureTexture(cBump, false, repeatX, repeatY)),
    };
  }

  /**
   * Painted architectural facade texture (lit skyscraper windows, palace lacquer, or lab bulkhead).
   */
  public createArchitecturalFacadeTexture(
    kind: 'city' | 'palace' | 'lab' | 'office',
    seed = 706
  ): THREE.CanvasTexture {
    const W = 512;
    const H = 512;
    const rand = mulberry32(seed);
    const [canvas, ctx] = makeCanvas(W, H);

    if (kind === 'city') {
      ctx.fillStyle = '#2B2E48';
      ctx.fillRect(0, 0, W, H);
      for (let r = 0; r < 10; r++) {
        for (let c = 0; c < 6; c++) {
          const lit = rand() > 0.36;
          ctx.fillStyle = lit
            ? rand() > 0.3
              ? '#FFD58A'
              : '#7CE0FF'
            : '#1F223A';
          ctx.fillRect(22 + c * 80, 18 + r * 48, 52, 30);
        }
      }
    } else if (kind === 'palace') {
      ctx.fillStyle = '#8F2D2A';
      ctx.fillRect(0, 0, W, H);
      ctx.strokeStyle = '#E8B854';
      ctx.lineWidth = 8;
      ctx.strokeRect(18, 18, W - 36, H - 36);
      ctx.strokeRect(42, 42, W - 84, H - 84);
      // Decorative lattice panels
      ctx.lineWidth = 4;
      for (let x = 64; x < W - 48; x += 64) {
        ctx.beginPath();
        ctx.moveTo(x, 42);
        ctx.lineTo(x, H - 42);
        ctx.stroke();
      }
    } else if (kind === 'lab') {
      ctx.fillStyle = '#2C3B58';
      ctx.fillRect(0, 0, W, H);
      ctx.strokeStyle = '#4DE6FF';
      ctx.lineWidth = 4;
      for (let y = 64; y < H; y += 128) {
        ctx.strokeRect(20, y - 40, W - 40, 88);
      }
    } else {
      // Corporate executive paneling + warm windows
      ctx.fillStyle = '#533B34';
      ctx.fillRect(0, 0, W, H);
      for (let x = 24; x < W; x += 96) {
        ctx.fillStyle = '#6A4C3E';
        ctx.fillRect(x, 24, 76, H - 48);
        ctx.strokeStyle = '#2D1E22';
        ctx.lineWidth = 5;
        ctx.strokeRect(x, 24, 76, H - 48);
      }
    }

    addPainterlyTooth(ctx, W, H, rand, 0.06);
    return this.track(configureTexture(canvas, true, 1, 1));
  }

  /**
   * Genre-aware painterly sky dome (`1024x512`) with clouds, nebula, stars, or sunset glow.
   */
  public createStyleSkyTexture(
    topHex: string,
    midHex: string,
    horizonHex: string,
    mood: 'sunset' | 'cosmos' | 'noir' | 'horror' | 'golden',
    seed = 777
  ): THREE.CanvasTexture {
    const W = 1024;
    const H = 512;
    const rand = mulberry32(seed);
    const [canvas, ctx] = makeCanvas(W, H);

    const grad = ctx.createLinearGradient(0, 0, 0, H);
    grad.addColorStop(0.0, topHex);
    grad.addColorStop(0.46, midHex);
    grad.addColorStop(0.76, horizonHex);
    grad.addColorStop(1.0, topHex);
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, W, H);

    if (mood === 'cosmos') {
      // Painterly swirling cyan & magenta cosmic nebula clouds + bright stars
      for (let n = 0; n < 24; n++) {
        const nx = rand() * W;
        const ny = H * (0.12 + rand() * 0.56);
        const nr = 70 + rand() * 140;
        const g = ctx.createRadialGradient(nx, ny, 8, nx, ny, nr);
        g.addColorStop(0, rand() > 0.5 ? 'rgba(84, 232, 255, 0.34)' : 'rgba(218, 92, 245, 0.28)');
        g.addColorStop(1, 'rgba(20, 20, 60, 0.0)');
        ctx.fillStyle = g;
        ctx.fillRect(nx - nr, ny - nr, nr * 2, nr * 2);
      }
      for (let s = 0; s < 320; s++) {
        ctx.fillStyle = rand() > 0.3 ? '#FFFDF5' : '#96EFFF';
        ctx.globalAlpha = 0.4 + rand() * 0.6;
        ctx.beginPath();
        ctx.arc(rand() * W, rand() * H * 0.78, 0.9 + rand() * 2.1, 0, Math.PI * 2);
        ctx.fill();
      }
      ctx.globalAlpha = 1.0;
    } else {
      // Glowing sun or moon orb on horizon vista
      const orbX = W * 0.52;
      const orbY = mood === 'horror' ? H * 0.38 : H * 0.64;
      const orbR = mood === 'horror' ? 180 : 250;
      const glow = ctx.createRadialGradient(orbX, orbY, 12, orbX, orbY, orbR);
      if (mood === 'horror') {
        glow.addColorStop(0, 'rgba(212, 255, 224, 0.92)');
        glow.addColorStop(0.25, 'rgba(110, 214, 168, 0.42)');
        glow.addColorStop(1, 'rgba(24, 52, 48, 0.0)');
      } else if (mood === 'noir') {
        glow.addColorStop(0, 'rgba(255, 214, 140, 0.72)');
        glow.addColorStop(0.4, 'rgba(110, 148, 210, 0.28)');
        glow.addColorStop(1, 'rgba(24, 34, 62, 0.0)');
      } else {
        glow.addColorStop(0, 'rgba(255, 246, 212, 0.94)');
        glow.addColorStop(0.25, 'rgba(255, 202, 122, 0.62)');
        glow.addColorStop(1, 'rgba(220, 110, 72, 0.0)');
      }
      ctx.fillStyle = glow;
      ctx.fillRect(0, 0, W, H);

      // Stylized painterly clouds
      for (let c = 0; c < 30; c++) {
        const cx = rand() * W;
        const cy = H * (0.2 + rand() * 0.4);
        const cw = 90 + rand() * 180;
        const ch = 18 + rand() * 42;
        ctx.fillStyle =
          mood === 'horror'
            ? 'rgba(30, 56, 54, 0.44)'
            : mood === 'noir'
              ? 'rgba(34, 42, 74, 0.48)'
              : 'rgba(66, 42, 78, 0.36)';
        ctx.beginPath();
        ctx.ellipse(cx, cy + 8, cw * 0.54, ch * 0.48, 0, 0, Math.PI * 2);
        ctx.fill();

        ctx.fillStyle =
          mood === 'horror'
            ? 'rgba(156, 226, 194, 0.28)'
            : mood === 'noir'
              ? 'rgba(232, 178, 120, 0.26)'
              : 'rgba(255, 212, 142, 0.36)';
        ctx.beginPath();
        ctx.ellipse(cx, cy - 5, cw * 0.4, ch * 0.26, 0, 0, Math.PI * 2);
        ctx.fill();
      }
    }

    addPainterlyTooth(ctx, W, H, rand, 0.04);
    const tex = configureTexture(canvas, true, 1, 1);
    tex.wrapS = THREE.ClampToEdgeWrapping;
    tex.wrapT = THREE.ClampToEdgeWrapping;
    return this.track(tex);
  }

  /**
   * Painterly procedural material map for Universal `custom3DBlocks` materials:
   * brick | plaster | ice | foliage | organic (wood/stone/metal/water reuse rich pairs above).
   */
  public createCustomMaterialTexturePair(
    materialKind: 'brick' | 'plaster' | 'ice' | 'foliage' | 'organic',
    baseHex = '#C48A64',
    seed = 810
  ): TexturePair {
    const W = 256;
    const H = 256;
    const rand = mulberry32(seed);
    const [cCol, ctx] = makeCanvas(W, H);
    const [cBump, bCtx] = makeCanvas(W, H);

    ctx.fillStyle = baseHex;
    ctx.fillRect(0, 0, W, H);
    bCtx.fillStyle = '#808080';
    bCtx.fillRect(0, 0, W, H);

    if (materialKind === 'brick') {
      ctx.fillStyle = 'rgba(42, 28, 38, 0.65)';
      ctx.fillRect(0, 0, W, H);
      const rows = 8;
      const cols = 4;
      const rh = H / rows;
      const cw = W / cols;
      for (let r = 0; r < rows; r++) {
        const off = (r % 2) * (cw * 0.5);
        for (let c = -1; c <= cols; c++) {
          ctx.fillStyle = baseHex;
          ctx.globalAlpha = 0.78 + rand() * 0.22;
          ctx.fillRect(c * cw + off + 3, r * rh + 3, cw - 6, rh - 6);
          bCtx.fillStyle = '#CFCFCF';
          bCtx.fillRect(c * cw + off + 3, r * rh + 3, cw - 6, rh - 6);
        }
      }
      ctx.globalAlpha = 1.0;
    } else if (materialKind === 'foliage') {
      for (let i = 0; i < 240; i++) {
        const x = rand() * W;
        const y = rand() * H;
        ctx.fillStyle = rand() > 0.45 ? 'rgba(220, 245, 165, 0.25)' : 'rgba(24, 52, 42, 0.34)';
        ctx.beginPath();
        ctx.ellipse(x, y, 8 + rand() * 18, 4 + rand() * 8, rand() * Math.PI, 0, Math.PI * 2);
        ctx.fill();
        bCtx.fillStyle = rand() > 0.5 ? '#C8C8C8' : '#4A4A4A';
        bCtx.beginPath();
        bCtx.arc(x, y, 6 + rand() * 8, 0, Math.PI * 2);
        bCtx.fill();
      }
    } else if (materialKind === 'organic') {
      // Painterly biological/cellular tissue striations (e.g., bloodstream vessel walls / red blood cells!)
      for (let i = 0; i < 160; i++) {
        const x = rand() * W;
        const y = rand() * H;
        ctx.fillStyle = rand() > 0.45 ? 'rgba(255, 196, 188, 0.24)' : 'rgba(72, 16, 44, 0.32)';
        ctx.beginPath();
        ctx.ellipse(x, y, 16 + rand() * 44, 8 + rand() * 18, (rand() - 0.5) * 0.6, 0, Math.PI * 2);
        ctx.fill();
        bCtx.fillStyle = rand() > 0.5 ? '#C4C4C4' : '#505050';
        bCtx.beginPath();
        bCtx.ellipse(x, y, 14 + rand() * 28, 7 + rand() * 12, 0, 0, Math.PI * 2);
        bCtx.fill();
      }
    } else if (materialKind === 'ice') {
      for (let i = 0; i < 45; i++) {
        ctx.strokeStyle = rand() > 0.5 ? 'rgba(255, 255, 255, 0.48)' : 'rgba(62, 118, 178, 0.38)';
        ctx.lineWidth = 1.5 + rand() * 3;
        ctx.beginPath();
        const sx = rand() * W;
        const sy = rand() * H;
        ctx.moveTo(sx, sy);
        ctx.lineTo(sx + (rand() - 0.5) * 90, sy + (rand() - 0.5) * 90);
        ctx.stroke();
      }
    } else {
      // Painted plaster / stucco brushwork
      for (let i = 0; i < 200; i++) {
        ctx.fillStyle = rand() > 0.5 ? 'rgba(255, 240, 212, 0.16)' : 'rgba(56, 42, 58, 0.16)';
        ctx.fillRect(rand() * W, rand() * H, 14 + rand() * 34, 6 + rand() * 14);
      }
    }

    addPainterlyTooth(ctx, W, H, rand, 0.08);
    return {
      map: this.track(configureTexture(cCol, true, 1, 1)),
      bumpMap: this.track(configureTexture(cBump, false, 1, 1)),
    };
  }

  public dispose(): void {
    for (const t of this.tracked) {
      t.dispose();
    }
    this.tracked = [];
  }
}
