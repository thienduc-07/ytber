import * as THREE from 'three';

/**
 * 2D Cutout Billboard Character System (`@RicksClips3000` Look — Phase A.5 Polish)
 *
 * Renders crisp high-resolution (`512x1024`) flat 2D ink-outlined cartoon characters
 * mounted on Y-axis camera-facing billboard planes (`THREE.Mesh`, `alphaTest: 0.5`,
 * `transparent: false`, `depthWrite: true`, `castShadow: true`) standing physically inside
 * the 3D world with grounded colored contact shadows underneath their feet.
 *
 * Phase A.5 Refinements:
 * - Organic sloped shoulders, tapered torsos, rounded cartoon joints, and fully overlapping
 *   fill paths eliminating all alpha/white armpit & hem seam gaps
 * - Expressive stylized oval neutral eyes with upper lid lash lines & warm catchlights
 * - Curved forged-iron rail spike/bolt & expressive curved pointing hand
 * - Soft curved painterly form-shading on the Boss's coat (no rigid 50/50 vertical split)
 * - Painted warm amber rim-light highlight (`#FFD08A`) along the light-facing silhouette edge
 *   (hat brim, cheek, ear, shoulder, sleeves) for seamless 3D room-light integration
 */

export type CharacterId = 'engineer' | 'boss';
export type CharacterPose =
  | 'neutral'
  | 'pointing'
  | 'shocked_sweat'
  | 'furious_purple_steam'
  | 'smug';
export type VisemeCode = 'rest' | 'A' | 'E' | 'I' | 'O' | 'U' | 'M' | 'F' | 'L';

const INK = '#1A1614';
const RIM_AMBER = '#FFD08A';
const TEX_W = 512;
const TEX_H = 1024;

function drawRoundedRect(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  w: number,
  h: number,
  r: number
): void {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.lineTo(x + w - r, y);
  ctx.quadraticCurveTo(x + w, y, x + w, y + r);
  ctx.lineTo(x + w, y + h - r);
  ctx.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
  ctx.lineTo(x + r, y + h);
  ctx.quadraticCurveTo(x, y + h, x, y + h - r);
  ctx.lineTo(x, y + r);
  ctx.quadraticCurveTo(x, y, x + r, y);
  ctx.closePath();
}

/**
 * Draws crisp comic ink hatching lines inside a clipped shadow region.
 */
function drawInkHatch(
  ctx: CanvasRenderingContext2D,
  x: number,
  y: number,
  w: number,
  h: number,
  spacing = 12,
  alpha = 0.24
): void {
  ctx.save();
  ctx.strokeStyle = `rgba(26, 22, 20, ${alpha})`;
  ctx.lineWidth = 2.3;
  ctx.beginPath();
  for (let d = -h; d < w + h; d += spacing) {
    ctx.moveTo(x + d, y);
    ctx.lineTo(x + d - h * 0.52, y + h);
  }
  ctx.stroke();
  ctx.restore();
}

/**
 * Draws expressive snappy cartoon mouth shapes driven by Vietnamese visemes + emotion.
 */
function drawCartoonMouth(
  ctx: CanvasRenderingContext2D,
  cx: number,
  cy: number,
  viseme: VisemeCode,
  mood: 'neutral' | 'smug' | 'furious' | 'shocked',
  scale = 1.0
): void {
  ctx.save();
  ctx.translate(cx, cy);
  ctx.scale(scale, scale);
  ctx.strokeStyle = INK;
  ctx.lineWidth = 5.5;
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';

  if (mood === 'furious') {
    const openH =
      viseme === 'A' || viseme === 'O' || viseme === 'E'
        ? 38
        : viseme === 'rest' || viseme === 'M'
          ? 24
          : 31;
    ctx.fillStyle = '#4B1228';
    drawRoundedRect(ctx, -36, -12, 72, openH, 10);
    ctx.fill();
    ctx.fillStyle = '#FFF9EE';
    ctx.fillRect(-31, -10, 62, 11);
    if (openH >= 30) {
      ctx.fillRect(-26, openH - 20, 52, 8);
    }
    ctx.fillStyle = '#D14862';
    ctx.beginPath();
    ctx.ellipse(0, openH - 18, 18, 7, 0, 0, Math.PI * 2);
    ctx.fill();
    drawRoundedRect(ctx, -36, -12, 72, openH, 10);
    ctx.stroke();
    ctx.lineWidth = 3;
    for (const tx of [-16, 0, 16]) {
      ctx.beginPath();
      ctx.moveTo(tx, -10);
      ctx.lineTo(tx, 1);
      ctx.stroke();
    }
    ctx.restore();
    return;
  }

  if (mood === 'shocked') {
    ctx.fillStyle = '#4A1826';
    ctx.beginPath();
    ctx.ellipse(0, 8, 18, 24, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
    ctx.restore();
    return;
  }

  if (viseme === 'rest' || viseme === 'M') {
    ctx.beginPath();
    if (mood === 'smug') {
      ctx.moveTo(-24, 5);
      ctx.quadraticCurveTo(4, 14, 28, -7);
    } else {
      ctx.moveTo(-19, 2);
      ctx.quadraticCurveTo(0, 8, 20, 1);
    }
    ctx.stroke();
  } else if (viseme === 'O' || viseme === 'U') {
    ctx.fillStyle = '#521B28';
    ctx.beginPath();
    ctx.ellipse(0, 4, viseme === 'O' ? 15 : 11, viseme === 'O' ? 18 : 13, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
  } else if (viseme === 'F') {
    ctx.fillStyle = '#FFF9EE';
    ctx.fillRect(-16, -2, 32, 9);
    ctx.strokeRect(-16, -2, 32, 9);
    ctx.beginPath();
    ctx.moveTo(-20, 9);
    ctx.quadraticCurveTo(0, 13, 20, 8);
    ctx.stroke();
  } else {
    const w = viseme === 'E' || viseme === 'I' ? 27 : 23;
    const h = viseme === 'A' ? 23 : 15;
    ctx.fillStyle = '#5A1B2A';
    ctx.beginPath();
    if (mood === 'smug') {
      ctx.moveTo(-w, 1);
      ctx.quadraticCurveTo(4, -4, w + 4, -7);
      ctx.quadraticCurveTo(w, h + 2, 0, h);
      ctx.quadraticCurveTo(-w, h - 2, -w, 1);
    } else {
      ctx.moveTo(-w, 0);
      ctx.quadraticCurveTo(0, -3, w, 0);
      ctx.quadraticCurveTo(w - 3, h + 1, 0, h + 1);
      ctx.quadraticCurveTo(-w + 3, h + 1, -w, 0);
    }
    ctx.closePath();
    ctx.fill();
    ctx.fillStyle = '#FFF9EE';
    ctx.fillRect(-w + 5, 1, (w - 5) * 2, 6);
    ctx.stroke();
  }

  ctx.restore();
}

/**
 * Draws Character A: Young Railroad Engineer (Organic sloped shoulders, tapered torso,
 * zero seam gaps, expressive oval eyes, curved forged iron bolt & pointing hand, warm amber rim).
 */
function renderEngineerCanvas(
  ctx: CanvasRenderingContext2D,
  pose: CharacterPose,
  viseme: VisemeCode
): void {
  ctx.clearRect(0, 0, TEX_W, TEX_H);
  ctx.save();
  ctx.lineJoin = 'round';
  ctx.lineCap = 'round';

  const isSmug = pose === 'smug' || pose === 'pointing';
  const isPointing = pose === 'pointing';
  const isShocked = pose === 'shocked_sweat';

  // --- 1. LEGS & BOOTS (Solid pelvis overlap underneath vest hem so ZERO seam gaps appear!) ---
  ctx.strokeStyle = INK;
  ctx.lineWidth = 6.5;

  // Pelvis / hip connector block under vest so vest hem never reveals alpha gaps
  ctx.fillStyle = '#7E6C56';
  ctx.beginPath();
  ctx.moveTo(186, 628);
  ctx.lineTo(326, 628);
  ctx.lineTo(322, 696);
  ctx.lineTo(190, 696);
  ctx.closePath();
  ctx.fill();

  // Left trouser leg (gently tapered)
  ctx.fillStyle = '#927F66';
  ctx.beginPath();
  ctx.moveTo(190, 646);
  ctx.quadraticCurveTo(182, 784, 178, 922);
  ctx.lineTo(234, 922);
  ctx.quadraticCurveTo(242, 790, 248, 668);
  ctx.closePath();
  ctx.fill();
  ctx.save();
  ctx.clip();
  // Soft inner shadow & warm left rim light on trouser
  ctx.fillStyle = 'rgba(72, 54, 62, 0.32)';
  ctx.fillRect(216, 650, 36, 275);
  ctx.strokeStyle = 'rgba(255, 208, 138, 0.72)';
  ctx.lineWidth = 8;
  ctx.beginPath();
  ctx.moveTo(190, 660);
  ctx.quadraticCurveTo(184, 785, 182, 916);
  ctx.stroke();
  ctx.restore();
  ctx.stroke();

  // Right trouser leg (gently tapered)
  ctx.fillStyle = '#87755E';
  ctx.beginPath();
  ctx.moveTo(262, 668);
  ctx.quadraticCurveTo(268, 790, 276, 922);
  ctx.lineTo(332, 922);
  ctx.quadraticCurveTo(328, 784, 320, 646);
  ctx.closePath();
  ctx.fill();
  ctx.save();
  ctx.clip();
  ctx.fillStyle = 'rgba(54, 42, 58, 0.28)';
  ctx.fillRect(298, 650, 38, 275);
  ctx.restore();
  ctx.stroke();

  // Heavy rounded leather work boots
  const drawBoot = (bx: number, flip: number) => {
    ctx.fillStyle = '#3B2B26';
    ctx.beginPath();
    ctx.moveTo(bx - 28 * flip, 908);
    ctx.lineTo(bx + 30 * flip, 908);
    ctx.quadraticCurveTo(bx + 36 * flip, 944, bx + 46 * flip, 974);
    ctx.quadraticCurveTo(bx + 48 * flip, 992, bx + 26 * flip, 992);
    ctx.lineTo(bx - 34 * flip, 992);
    ctx.quadraticCurveTo(bx - 36 * flip, 956, bx - 28 * flip, 908);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = '#251B1E';
    drawRoundedRect(ctx, bx - 33, 978, 70, 13, 4);
    ctx.fill();
    ctx.stroke();
  };
  drawBoot(204, -1);
  drawBoot(306, 1);

  // --- 2. ORGANIC BACK/LEFT ARM (Drawn BEFORE torso & extending solidly behind shoulder so ZERO armpit gap!) ---
  if (isPointing) {
    // Organic curved rolled-sleeve left arm holding the removed forged iron rail bolt
    ctx.save();
    // Outer ink stroke + inner cream fill for silky curved cartoon upper arm
    ctx.strokeStyle = INK;
    ctx.lineWidth = 58;
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    ctx.beginPath();
    ctx.moveTo(192, 426); // Deep inside torso shoulder!
    ctx.quadraticCurveTo(132, 466, 136, 514);
    ctx.stroke();
    ctx.strokeStyle = '#F4E7D2';
    ctx.lineWidth = 45;
    ctx.stroke();
    // Warm amber rim glow on outer left sleeve edge
    ctx.strokeStyle = 'rgba(255, 208, 138, 0.65)';
    ctx.lineWidth = 8;
    ctx.beginPath();
    ctx.moveTo(160, 420);
    ctx.quadraticCurveTo(116, 462, 118, 506);
    ctx.stroke();
    ctx.restore();

    // Rolled shirt cuff at elbow
    ctx.save();
    ctx.translate(136, 508);
    ctx.rotate(-0.32);
    ctx.fillStyle = '#E6D4B8';
    ctx.strokeStyle = INK;
    ctx.lineWidth = 5.5;
    drawRoundedRect(ctx, -26, -14, 52, 26, 8);
    ctx.fill();
    ctx.stroke();
    ctx.restore();

    // Curved forearm lifting up to hold the forged iron bolt
    ctx.save();
    ctx.strokeStyle = INK;
    ctx.lineWidth = 40;
    ctx.lineCap = 'round';
    ctx.beginPath();
    ctx.moveTo(134, 496);
    ctx.quadraticCurveTo(114, 456, 118, 412);
    ctx.stroke();
    ctx.strokeStyle = '#F2B98E';
    ctx.lineWidth = 28;
    ctx.stroke();
    ctx.restore();

    // Curved forged-iron rail spike / hex-head track bolt ("chốt sắt") — organic illustrated metal!
    ctx.save();
    ctx.translate(114, 386);
    ctx.rotate(-0.22);
    // Tapered forged iron shaft with subtle curve
    const shaftGrad = ctx.createLinearGradient(-12, 0, 14, 0);
    shaftGrad.addColorStop(0.0, '#FFF0CA'); // Warm lantern rim glint on left edge
    shaftGrad.addColorStop(0.32, '#B5C4D6');
    shaftGrad.addColorStop(0.75, '#6B7A90');
    shaftGrad.addColorStop(1.0, '#444E63');
    ctx.fillStyle = shaftGrad;
    ctx.strokeStyle = INK;
    ctx.lineWidth = 5.5;
    ctx.beginPath();
    ctx.moveTo(-10, -42);
    ctx.lineTo(10, -42);
    ctx.lineTo(8, 34);
    ctx.quadraticCurveTo(0, 46, -8, 34);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();

    // Diagonal bolt threads
    ctx.strokeStyle = '#3A4356';
    ctx.lineWidth = 3;
    for (const ty of [-24, -14, -4]) {
      ctx.beginPath();
      ctx.moveTo(-8, ty);
      ctx.lineTo(8, ty + 4);
      ctx.stroke();
    }

    // Chamfered hex-nut bolt head with bright top bevel
    ctx.fillStyle = '#D8E3F2';
    ctx.strokeStyle = INK;
    ctx.lineWidth = 5.5;
    ctx.beginPath();
    ctx.moveTo(-18, -64);
    ctx.quadraticCurveTo(0, -72, 18, -64);
    ctx.lineTo(22, -52);
    ctx.quadraticCurveTo(22, -40, 14, -39);
    ctx.lineTo(-14, -39);
    ctx.quadraticCurveTo(-22, -40, -22, -52);
    ctx.closePath();
    ctx.fill();
    // Facet dividers on hex head
    ctx.fillStyle = '#8999B0';
    ctx.beginPath();
    ctx.moveTo(6, -65);
    ctx.lineTo(18, -64);
    ctx.lineTo(22, -52);
    ctx.lineTo(16, -40);
    ctx.lineTo(6, -40);
    ctx.closePath();
    ctx.fill();
    // Re-stroke head outline
    ctx.beginPath();
    ctx.moveTo(-18, -64);
    ctx.quadraticCurveTo(0, -72, 18, -64);
    ctx.lineTo(22, -52);
    ctx.quadraticCurveTo(22, -40, 14, -39);
    ctx.lineTo(-14, -39);
    ctx.quadraticCurveTo(-22, -40, -22, -52);
    ctx.closePath();
    ctx.stroke();
    // Crisp golden gleam sparkles
    ctx.strokeStyle = RIM_AMBER;
    ctx.lineWidth = 4.2;
    ctx.beginPath();
    ctx.moveTo(-30, -58);
    ctx.lineTo(-42, -70);
    ctx.moveTo(28, -58);
    ctx.lineTo(40, -68);
    ctx.moveTo(-2, -78);
    ctx.lineTo(-2, -90);
    ctx.stroke();
    ctx.restore();

    // Expressive gripping cartoon hand (curved palm + wrapped thumb + 3 curled fingers)
    ctx.fillStyle = '#F4BE94';
    ctx.strokeStyle = INK;
    ctx.lineWidth = 5.5;
    ctx.beginPath();
    ctx.ellipse(119, 412, 23, 21, -0.15, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
    // Curled fingers wrapping bolt shaft
    for (let i = 0; i < 3; i++) {
      ctx.beginPath();
      ctx.ellipse(134, 400 + i * 11, 12, 6.5, -0.15, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    }
    // Thumb pressing opposite side
    ctx.beginPath();
    ctx.ellipse(101, 403, 12, 7.5, 0.45, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
  } else {
    // Organic curved left sleeve cradling blueprint (extends solidly inside shoulder)
    ctx.save();
    ctx.strokeStyle = INK;
    ctx.lineWidth = 58;
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    ctx.beginPath();
    ctx.moveTo(192, 424);
    ctx.quadraticCurveTo(134, 476, 152, 542);
    ctx.stroke();
    ctx.strokeStyle = '#EFE1C8';
    ctx.lineWidth = 45;
    ctx.stroke();
    // Warm amber rim light along outer left sleeve
    ctx.strokeStyle = 'rgba(255, 208, 138, 0.65)';
    ctx.lineWidth = 7;
    ctx.beginPath();
    ctx.moveTo(156, 434);
    ctx.quadraticCurveTo(126, 480, 136, 532);
    ctx.stroke();
    ctx.restore();
  }

  // --- 3. ORGANIC RIGHT ARM (Drawn smoothly behind/with shoulder so ZERO seam gaps!) ---
  if (isPointing) {
    // Curved expressive right arm extending cleanly outward
    ctx.save();
    ctx.strokeStyle = INK;
    ctx.lineWidth = 56;
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    ctx.beginPath();
    ctx.moveTo(318, 426); // Deep inside right shoulder!
    ctx.quadraticCurveTo(366, 456, 404, 458);
    ctx.stroke();
    ctx.strokeStyle = '#F2E5CF';
    ctx.lineWidth = 43;
    ctx.stroke();
    // Subtle cool underside sleeve shadow
    ctx.strokeStyle = 'rgba(78, 60, 74, 0.24)';
    ctx.lineWidth = 12;
    ctx.beginPath();
    ctx.moveTo(334, 444);
    ctx.quadraticCurveTo(368, 472, 398, 472);
    ctx.stroke();
    ctx.restore();

    // Rounded rolled sleeve cuff
    ctx.fillStyle = '#E4D3B6';
    ctx.strokeStyle = INK;
    ctx.lineWidth = 5.5;
    drawRoundedRect(ctx, 386, 430, 26, 56, 8);
    ctx.fill();
    ctx.stroke();

    // Expressive curved cartoon pointing hand (tapered index + raised thumb + curled lower fingers!)
    ctx.fillStyle = '#F4BE94';
    ctx.strokeStyle = INK;
    ctx.lineWidth = 5.5;
    // Main palm + extended tapered index finger
    ctx.beginPath();
    ctx.moveTo(408, 440);
    ctx.quadraticCurveTo(426, 422, 444, 424); // Raised thumb knuckle curve
    ctx.quadraticCurveTo(454, 428, 448, 438);
    ctx.lineTo(492, 438); // Top edge of pointing index finger
    ctx.quadraticCurveTo(506, 444, 496, 454); // Rounded fingertip
    ctx.lineTo(452, 458);
    ctx.quadraticCurveTo(456, 474, 444, 484); // Curled fingers base
    ctx.quadraticCurveTo(426, 492, 408, 482);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();

    // Curled middle/ring/pinky finger ovals for authentic cartoon hand silhouette
    for (let i = 0; i < 2; i++) {
      ctx.beginPath();
      ctx.ellipse(444 - i * 4, 466 + i * 11, 13, 6.5, 0.08, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    }

    // Crisp golden action emphasis ticks around pointing tip
    ctx.strokeStyle = RIM_AMBER;
    ctx.lineWidth = 4.5;
    ctx.beginPath();
    ctx.moveTo(476, 412);
    ctx.lineTo(494, 396);
    ctx.moveTo(490, 474);
    ctx.lineTo(504, 486);
    ctx.stroke();
  } else {
    // Organic curved right sleeve holding blueprint
    ctx.save();
    ctx.strokeStyle = INK;
    ctx.lineWidth = 56;
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';
    ctx.beginPath();
    ctx.moveTo(318, 424);
    ctx.quadraticCurveTo(376, 476, 354, 540);
    ctx.stroke();
    ctx.strokeStyle = '#F2E5CF';
    ctx.lineWidth = 43;
    ctx.stroke();
    ctx.restore();
  }

  // --- 4. ORGANIC SLOPED-SHOULDER TORSO & TAPERED WAISTCOAT (ZERO blocky 90-degree corners!) ---
  const traceTorso = () => {
    ctx.beginPath();
    ctx.moveTo(212, 384); // Left collar base
    ctx.quadraticCurveTo(176, 392, 168, 426); // Naturally sloped left shoulder!
    ctx.quadraticCurveTo(164, 514, 178, 650); // Gently tapered waist/torso left curve
    ctx.quadraticCurveTo(216, 676, 256, 682); // Soft pointed waistcoat hem
    ctx.quadraticCurveTo(296, 676, 334, 650); // Gently tapered waist/torso right curve
    ctx.quadraticCurveTo(348, 514, 344, 426); // Naturally sloped right shoulder!
    ctx.quadraticCurveTo(336, 392, 300, 384); // Right collar base
    ctx.closePath();
  };

  // Base cream shirt fill inside organic torso
  ctx.fillStyle = '#F6EAD5';
  traceTorso();
  ctx.fill();

  // Slate-brown waistcoat clipped cleanly inside torso contour
  ctx.save();
  traceTorso();
  ctx.clip();

  // Warm-to-cool curved painterly gradient across waistcoat (not flat grey or hard vertical split)
  const vestGrad = ctx.createLinearGradient(166, 400, 344, 660);
  vestGrad.addColorStop(0.0, '#624A42');
  vestGrad.addColorStop(0.55, '#4A393A');
  vestGrad.addColorStop(1.0, '#312532');
  ctx.fillStyle = vestGrad;
  ctx.beginPath();
  ctx.moveTo(162, 384);
  ctx.lineTo(256, 464);
  ctx.lineTo(350, 384);
  ctx.lineTo(350, 692);
  ctx.lineTo(162, 692);
  ctx.closePath();
  ctx.fill();

  // Subtle curved form-shadow sweep along right side of waistcoat
  ctx.fillStyle = 'rgba(34, 24, 44, 0.34)';
  ctx.beginPath();
  ctx.moveTo(292, 412);
  ctx.quadraticCurveTo(276, 540, 294, 686);
  ctx.lineTo(360, 686);
  ctx.lineTo(360, 400);
  ctx.closePath();
  ctx.fill();

  // Leather suspenders curving gently with the torso contour
  ctx.fillStyle = '#7E492D';
  ctx.strokeStyle = INK;
  ctx.lineWidth = 5;
  ctx.beginPath();
  ctx.moveTo(202, 382);
  ctx.quadraticCurveTo(192, 518, 198, 664);
  ctx.lineTo(220, 672);
  ctx.quadraticCurveTo(214, 518, 222, 384);
  ctx.closePath();
  ctx.fill();
  ctx.stroke();

  ctx.beginPath();
  ctx.moveTo(290, 384);
  ctx.quadraticCurveTo(298, 518, 292, 672);
  ctx.lineTo(314, 664);
  ctx.quadraticCurveTo(320, 518, 310, 382);
  ctx.closePath();
  ctx.fill();
  ctx.stroke();

  // Warm amber lantern rim-light glow painted right along left shoulder & vest contour!
  const rimGrad = ctx.createLinearGradient(164, 420, 206, 430);
  rimGrad.addColorStop(0.0, 'rgba(255, 208, 138, 0.85)');
  rimGrad.addColorStop(0.5, 'rgba(255, 196, 118, 0.25)');
  rimGrad.addColorStop(1.0, 'rgba(255, 196, 118, 0.0)');
  ctx.fillStyle = rimGrad;
  ctx.fillRect(160, 386, 48, 290);

  ctx.restore();

  // Crisp outer ink outline of organic torso + V-neck vest seam
  ctx.strokeStyle = INK;
  ctx.lineWidth = 6.5;
  traceTorso();
  ctx.stroke();

  ctx.beginPath();
  ctx.moveTo(206, 392);
  ctx.lineTo(256, 462);
  ctx.lineTo(306, 392);
  ctx.moveTo(256, 462);
  ctx.lineTo(256, 680);
  ctx.stroke();

  // Brass vest buttons
  for (const by of [498, 544, 590, 634]) {
    ctx.fillStyle = '#EBB85E';
    ctx.beginPath();
    ctx.arc(244, by, 7.5, 0, Math.PI * 2);
    ctx.fill();
    ctx.lineWidth = 3.5;
    ctx.stroke();
  }
  ctx.lineWidth = 6.5;

  // Warm terracotta neckerchief with soft drape fold
  ctx.fillStyle = '#CC5839';
  ctx.beginPath();
  ctx.moveTo(212, 378);
  ctx.quadraticCurveTo(256, 392, 300, 378);
  ctx.quadraticCurveTo(286, 424, 256, 460);
  ctx.quadraticCurveTo(226, 424, 212, 378);
  ctx.closePath();
  ctx.fill();
  ctx.stroke();

  // Rolled blueprint prop in front of torso for neutral / smug poses
  if (!isPointing) {
    ctx.save();
    ctx.translate(248, 554);
    ctx.rotate(-0.16);
    const bpGrad = ctx.createLinearGradient(0, -24, 0, 24);
    bpGrad.addColorStop(0.0, '#5BA1C4');
    bpGrad.addColorStop(0.55, '#3B7EA1');
    bpGrad.addColorStop(1.0, '#285673');
    ctx.fillStyle = bpGrad;
    drawRoundedRect(ctx, -124, -23, 248, 46, 14);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = '#FFF6E5';
    ctx.beginPath();
    ctx.ellipse(-118, 0, 14, 22, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = '#C94836';
    drawRoundedRect(ctx, -11, -23, 22, 46, 4);
    ctx.fill();
    ctx.stroke();
    // Warm amber top rim along rolled blueprint
    ctx.strokeStyle = 'rgba(255, 224, 168, 0.72)';
    ctx.lineWidth = 4;
    ctx.beginPath();
    ctx.moveTo(-102, -16);
    ctx.lineTo(106, -16);
    ctx.stroke();
    ctx.restore();

    // Soft rounded hands holding blueprint
    ctx.strokeStyle = INK;
    ctx.lineWidth = 5.8;
    for (const [hx, hy] of [
      [158, 552],
      [346, 538],
    ]) {
      ctx.fillStyle = '#F4BE94';
      ctx.beginPath();
      ctx.ellipse(hx, hy, 23, 19, -0.1, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    }
  }

  // --- 5. NECK & EXPRESSIVE HEAD WITH WARM AMBER RIM LIGHT ---
  ctx.fillStyle = '#E6A77D';
  ctx.strokeStyle = INK;
  ctx.lineWidth = 6.5;
  drawRoundedRect(ctx, 226, 326, 60, 62, 16);
  ctx.fill();
  ctx.stroke();

  // Ears (left ear catches warm amber lantern rim!)
  for (const [ex, isLit] of [
    [164, true],
    [348, false],
  ] as const) {
    ctx.fillStyle = isLit ? '#F6C296' : '#E2A37A';
    ctx.beginPath();
    ctx.ellipse(ex, 260, 18, 25, 0, 0, Math.PI * 2);
    ctx.fill();
    if (isLit) {
      ctx.strokeStyle = RIM_AMBER;
      ctx.lineWidth = 5;
      ctx.beginPath();
      ctx.arc(ex, 260, 14, Math.PI * 0.75, Math.PI * 1.4);
      ctx.stroke();
    }
    ctx.strokeStyle = INK;
    ctx.lineWidth = 6.2;
    ctx.beginPath();
    ctx.ellipse(ex, 260, 18, 25, 0, 0, Math.PI * 2);
    ctx.stroke();
  }

  // Head base contour
  const traceHead = () => {
    ctx.beginPath();
    ctx.moveTo(168, 224);
    ctx.quadraticCurveTo(168, 354, 256, 362);
    ctx.quadraticCurveTo(344, 354, 344, 224);
    ctx.quadraticCurveTo(344, 144, 256, 144);
    ctx.quadraticCurveTo(168, 144, 168, 224);
    ctx.closePath();
  };

  ctx.fillStyle = '#F8C69B';
  traceHead();
  ctx.fill();

  // Soft curved cel-shading + warm amber lantern rim highlight on left cheek!
  ctx.save();
  traceHead();
  ctx.clip();
  // Soft warm-violet curved shadow on right cheek
  const cheekShadow = ctx.createRadialGradient(348, 272, 18, 322, 268, 118);
  cheekShadow.addColorStop(0.0, 'rgba(116, 62, 86, 0.34)');
  cheekShadow.addColorStop(0.65, 'rgba(130, 72, 92, 0.16)');
  cheekShadow.addColorStop(1.0, 'rgba(130, 72, 92, 0.0)');
  ctx.fillStyle = cheekShadow;
  ctx.fillRect(160, 140, 200, 230);

  // Subtle rosy warmth on cheeks
  ctx.fillStyle = 'rgba(232, 126, 102, 0.16)';
  ctx.beginPath();
  ctx.ellipse(202, 294, 22, 11, 0, 0, Math.PI * 2);
  ctx.ellipse(310, 294, 22, 11, 0, 0, Math.PI * 2);
  ctx.fill();

  // Strong painterly warm amber rim-light crescent along left cheek & jaw!
  const faceRim = ctx.createLinearGradient(166, 260, 212, 265);
  faceRim.addColorStop(0.0, 'rgba(255, 226, 166, 0.92)');
  faceRim.addColorStop(0.45, 'rgba(255, 208, 138, 0.35)');
  faceRim.addColorStop(1.0, 'rgba(255, 208, 138, 0.0)');
  ctx.fillStyle = faceRim;
  ctx.fillRect(164, 175, 52, 190);
  ctx.restore();

  // Bold head ink outline
  ctx.strokeStyle = INK;
  ctx.lineWidth = 6.8;
  traceHead();
  ctx.stroke();

  // Tousled dark brown hair tufts under engineer cap
  ctx.fillStyle = '#3B2823';
  ctx.beginPath();
  ctx.moveTo(160, 214);
  ctx.lineTo(154, 254);
  ctx.lineTo(176, 238);
  ctx.lineTo(188, 208);
  ctx.lineTo(222, 220);
  ctx.lineTo(246, 198);
  ctx.lineTo(286, 214);
  ctx.lineTo(318, 204);
  ctx.lineTo(338, 242);
  ctx.lineTo(356, 246);
  ctx.lineTo(350, 194);
  ctx.closePath();
  ctx.fill();
  ctx.stroke();

  // --- 6. SURVEYOR / ENGINEER CAP WITH WARM AMBER RIM HIGHLIGHT ---
  ctx.fillStyle = '#BC8C56';
  ctx.beginPath();
  ctx.moveTo(148, 196);
  ctx.quadraticCurveTo(168, 102, 256, 98);
  ctx.quadraticCurveTo(346, 102, 364, 196);
  ctx.closePath();
  ctx.fill();
  ctx.save();
  ctx.clip();
  // Soft curved shading on right half of crown
  const capShade = ctx.createLinearGradient(150, 145, 362, 155);
  capShade.addColorStop(0.0, 'rgba(255, 218, 152, 0.55)');
  capShade.addColorStop(0.32, 'rgba(255, 208, 138, 0.0)');
  capShade.addColorStop(0.68, 'rgba(54, 34, 48, 0.14)');
  capShade.addColorStop(1.0, 'rgba(46, 30, 48, 0.42)');
  ctx.fillStyle = capShade;
  ctx.fillRect(140, 92, 230, 110);
  // Crisp warm amber rim stroke along left crown arc
  ctx.strokeStyle = RIM_AMBER;
  ctx.lineWidth = 8;
  ctx.beginPath();
  ctx.moveTo(154, 186);
  ctx.quadraticCurveTo(172, 110, 244, 104);
  ctx.stroke();
  ctx.restore();
  ctx.strokeStyle = INK;
  ctx.lineWidth = 6.5;
  ctx.beginPath();
  ctx.moveTo(148, 196);
  ctx.quadraticCurveTo(168, 102, 256, 98);
  ctx.quadraticCurveTo(346, 102, 364, 196);
  ctx.closePath();
  ctx.stroke();

  // Leather band + brass surveyor buckle
  ctx.fillStyle = '#4B2F26';
  ctx.fillRect(156, 174, 200, 24);
  ctx.strokeRect(156, 174, 200, 24);
  ctx.fillStyle = '#EBB95E';
  drawRoundedRect(ctx, 236, 173, 38, 26, 4);
  ctx.fill();
  ctx.stroke();

  // Sweeping brim with sunlit amber top-left rim edge
  ctx.fillStyle = '#92673C';
  ctx.beginPath();
  ctx.moveTo(116, 202);
  ctx.quadraticCurveTo(256, 178, 396, 206);
  ctx.quadraticCurveTo(256, 224, 116, 202);
  ctx.closePath();
  ctx.fill();
  ctx.save();
  ctx.clip();
  ctx.strokeStyle = RIM_AMBER;
  ctx.lineWidth = 7;
  ctx.beginPath();
  ctx.moveTo(122, 199);
  ctx.quadraticCurveTo(212, 184, 290, 189);
  ctx.stroke();
  ctx.restore();
  ctx.stroke();

  // --- 7. EXPRESSIVE STYLIZED OVAL EYES (Soft natural pupils & upper lash lines!) ---
  const drawExpressiveEye = (ex: number, ey: number, pupilDx: number, halfLid: boolean) => {
    const rx = 18.5;
    const ry = isShocked ? 24 : 21;

    // Soft cream sclera oval
    ctx.fillStyle = '#FFFDF8';
    ctx.strokeStyle = INK;
    ctx.lineWidth = 4.6;
    ctx.beginPath();
    ctx.ellipse(ex, ey, rx, ry, 0, 0, Math.PI * 2);
    ctx.fill();

    // Clip iris & upper eyelid shadow cleanly inside the eye oval
    ctx.save();
    ctx.beginPath();
    ctx.ellipse(ex, ey, rx, ry, 0, 0, Math.PI * 2);
    ctx.clip();

    // Subtle soft eyelid shadow along top of sclera
    ctx.fillStyle = 'rgba(130, 112, 134, 0.22)';
    ctx.fillRect(ex - rx - 2, ey - ry - 2, rx * 2 + 4, 10);

    // Rich warm espresso iris + deep dark pupil + dual specular catchlights
    const px = ex + pupilDx;
    const py = ey + 2;
    ctx.fillStyle = '#4B3228';
    ctx.beginPath();
    ctx.ellipse(px, py, isShocked ? 7.5 : 10.5, isShocked ? 9 : 12.5, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.fillStyle = '#191418';
    ctx.beginPath();
    ctx.ellipse(px, py + 0.5, isShocked ? 4.5 : 6.4, isShocked ? 5.5 : 7.8, 0, 0, Math.PI * 2);
    ctx.fill();
    // Primary bright catchlight + tiny lower reflection
    ctx.fillStyle = '#FFFDF5';
    ctx.beginPath();
    ctx.arc(px - 3.6, py - 4.2, 3.4, 0, Math.PI * 2);
    ctx.fill();
    ctx.beginPath();
    ctx.arc(px + 2.8, py + 4.4, 1.5, 0, Math.PI * 2);
    ctx.fill();

    // Relaxed natural upper lid (subtle in neutral, deeper in smug!)
    if (halfLid) {
      ctx.fillStyle = '#F2B88C';
      ctx.fillRect(ex - rx - 4, ey - ry - 4, rx * 2 + 8, 22);
      ctx.strokeStyle = INK;
      ctx.lineWidth = 5.8;
      ctx.beginPath();
      ctx.moveTo(ex - rx - 2, ey - 3);
      ctx.quadraticCurveTo(ex, ey - 1, ex + rx + 2, ey - 4);
      ctx.stroke();
    } else if (!isShocked) {
      // Gentle relaxed natural upper eyelid curve (prevents startled staring look!)
      ctx.fillStyle = '#F6C195';
      ctx.beginPath();
      ctx.rect(ex - rx - 4, ey - ry - 4, rx * 2 + 8, 10);
      ctx.fill();
      ctx.strokeStyle = INK;
      ctx.lineWidth = 6.2;
      ctx.beginPath();
      ctx.moveTo(ex - rx - 2, ey - 11);
      ctx.quadraticCurveTo(ex, ey - 17, ex + rx + 2, ey - 11);
      ctx.stroke();
    }
    ctx.restore();

    // Clean eye outline + thicker expressive upper lash arch
    ctx.strokeStyle = INK;
    ctx.lineWidth = 4.6;
    ctx.beginPath();
    ctx.ellipse(ex, ey, rx, ry, 0, 0, Math.PI * 2);
    ctx.stroke();
    // Soft upper eyelid crease line
    ctx.strokeStyle = 'rgba(72, 44, 38, 0.55)';
    ctx.lineWidth = 2.6;
    ctx.beginPath();
    ctx.moveTo(ex - 13, ey - ry - 4);
    ctx.quadraticCurveTo(ex, ey - ry - 8, ex + 13, ey - ry - 4);
    ctx.stroke();
  };

  const glance = isPointing ? 5.5 : isSmug ? 4 : 2.5;
  drawExpressiveEye(219, 258, glance, isSmug);
  drawExpressiveEye(293, 258, glance, isSmug);

  // Expressive eyebrows
  ctx.strokeStyle = '#2B1D1A';
  ctx.lineWidth = 8.2;
  ctx.beginPath();
  if (isSmug) {
    ctx.moveTo(194, 226);
    ctx.quadraticCurveTo(219, 225, 243, 229);
    ctx.moveTo(268, 223);
    ctx.quadraticCurveTo(294, 206, 322, 221);
  } else if (isShocked) {
    ctx.moveTo(194, 220);
    ctx.quadraticCurveTo(220, 206, 244, 218);
    ctx.moveTo(268, 218);
    ctx.quadraticCurveTo(294, 206, 320, 220);
  } else {
    ctx.moveTo(196, 228);
    ctx.quadraticCurveTo(219, 219, 242, 226);
    ctx.moveTo(270, 226);
    ctx.quadraticCurveTo(293, 219, 318, 228);
  }
  ctx.stroke();

  // Stylized cartoon nose
  ctx.strokeStyle = INK;
  ctx.lineWidth = 4.8;
  ctx.beginPath();
  ctx.moveTo(256, 268);
  ctx.quadraticCurveTo(265, 286, 262, 293);
  ctx.quadraticCurveTo(254, 296, 248, 293);
  ctx.stroke();

  // Snappy viseme mouth
  drawCartoonMouth(
    ctx,
    256,
    319,
    viseme,
    isShocked ? 'shocked' : isSmug ? 'smug' : 'neutral',
    1.0
  );

  if (isShocked) {
    ctx.fillStyle = '#8AD8FF';
    ctx.strokeStyle = INK;
    ctx.lineWidth = 5;
    ctx.beginPath();
    ctx.moveTo(356, 212);
    ctx.quadraticCurveTo(376, 248, 356, 258);
    ctx.quadraticCurveTo(336, 248, 356, 212);
    ctx.fill();
    ctx.stroke();
  }

  ctx.restore();
}

/**
 * Draws Character B: Angry Railroad Boss / Foreman
 * Phase A.5 Refinements:
 * - Soft curved painterly form-shading across his overcoat (eliminating the hard vertical 50/50 split)
 * - Painted warm amber rim-light (`#FFD08A`) along left bowler edge, cheek, sleeve, and coat contour
 * - Unified puffy comic steam clouds + rounded raised fists
 */
function renderBossCanvas(
  ctx: CanvasRenderingContext2D,
  pose: CharacterPose,
  viseme: VisemeCode
): void {
  ctx.clearRect(0, 0, TEX_W, TEX_H);
  ctx.save();
  ctx.lineJoin = 'round';
  ctx.lineCap = 'round';

  const isFurious = pose === 'furious_purple_steam';

  // --- 1. COMIC STEAM PUFFS & ANGER RAYS BEHIND HEAD ---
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
    drawSteamCloud(114, 244, -1);
    drawSteamCloud(398, 244, 1);

    ctx.strokeStyle = '#FFDF88';
    ctx.lineWidth = 6.5;
    const rays: Array<[number, number, number, number]> = [
      [88, 140, 48, 108],
      [424, 140, 464, 108],
      [118, 92, 92, 54],
      [394, 92, 420, 54],
    ];
    for (const [x1, y1, x2, y2] of rays) {
      ctx.beginPath();
      ctx.moveTo(x1, y1);
      ctx.lineTo(x2, y2);
      ctx.stroke();
    }
  }

  // --- 2. STURDY LEGS & HEAVY BOOTS (Solid overlap under coat hem) ---
  ctx.strokeStyle = INK;
  ctx.lineWidth = 6.8;
  ctx.fillStyle = '#332C38';
  ctx.fillRect(160, 680, 192, 72);

  ctx.beginPath();
  ctx.moveTo(164, 686);
  ctx.lineTo(156, 924);
  ctx.lineTo(234, 924);
  ctx.lineTo(246, 692);
  ctx.closePath();
  ctx.fill();
  ctx.stroke();

  ctx.beginPath();
  ctx.moveTo(264, 692);
  ctx.lineTo(276, 924);
  ctx.lineTo(354, 924);
  ctx.lineTo(348, 686);
  ctx.closePath();
  ctx.fill();
  ctx.stroke();

  for (const [bx, dir] of [
    [192, -1],
    [318, 1],
  ]) {
    ctx.fillStyle = '#251D26';
    ctx.beginPath();
    ctx.moveTo(bx - 36 * dir, 912);
    ctx.lineTo(bx + 36 * dir, 912);
    ctx.lineTo(bx + 54 * dir, 982);
    ctx.lineTo(bx - 42 * dir, 982);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
  }

  // --- 3. BROAD BARREL-CHESTED OVERCOAT WITH CURVED PAINTERLY FORM SHADING (NO 50/50 SPLIT!) ---
  const shoulderLift = isFurious ? -16 : 0;
  const traceCoat = () => {
    ctx.beginPath();
    ctx.moveTo(132, 412 + shoulderLift);
    ctx.quadraticCurveTo(256, 362 + shoulderLift, 380, 412 + shoulderLift);
    ctx.quadraticCurveTo(398, 434 + shoulderLift, 388, 530);
    ctx.quadraticCurveTo(384, 650, 392, 742);
    ctx.quadraticCurveTo(256, 756, 120, 742);
    ctx.quadraticCurveTo(128, 650, 124, 530);
    ctx.quadraticCurveTo(114, 434 + shoulderLift, 132, 412 + shoulderLift);
    ctx.closePath();
  };

  // Smooth curved painterly form-gradient across the barrel chest (warm burgundy left -> deep plum right)
  const coatGrad = ctx.createRadialGradient(196, 488, 28, 256, 560, 220);
  coatGrad.addColorStop(0.0, '#623845');
  coatGrad.addColorStop(0.55, '#4A2B38');
  coatGrad.addColorStop(1.0, '#2E1B2B');
  ctx.fillStyle = coatGrad;
  traceCoat();
  ctx.fill();

  ctx.save();
  traceCoat();
  ctx.clip();

  // Curved organic cast shadow tucked under right lapel & right coat flank (follows 3D volume!)
  const rightCurveShade = ctx.createLinearGradient(296, 480, 396, 560);
  rightCurveShade.addColorStop(0.0, 'rgba(34, 18, 38, 0.0)');
  rightCurveShade.addColorStop(0.55, 'rgba(34, 18, 38, 0.28)');
  rightCurveShade.addColorStop(1.0, 'rgba(28, 16, 36, 0.56)');
  ctx.fillStyle = rightCurveShade;
  ctx.beginPath();
  ctx.moveTo(310, 380);
  ctx.quadraticCurveTo(290, 560, 326, 758);
  ctx.lineTo(410, 758);
  ctx.lineTo(410, 380);
  ctx.closePath();
  ctx.fill();

  // Subtle curved under-chest belly shadow fold
  ctx.fillStyle = 'rgba(34, 18, 36, 0.22)';
  ctx.beginPath();
  ctx.ellipse(256, 718, 155, 58, 0, 0, Math.PI * 2);
  ctx.fill();

  // Gentle painterly ink hatching ONLY in the curved outer-right shadow margin
  drawInkHatch(ctx, 308, 440, 88, 300, 15, 0.18);

  // Strong warm golden sunset rim-light wrap along left coat contour & shoulder!
  const leftRim = ctx.createLinearGradient(118, 520, 168, 520);
  leftRim.addColorStop(0.0, 'rgba(255, 208, 138, 0.88)');
  leftRim.addColorStop(0.45, 'rgba(255, 194, 114, 0.28)');
  leftRim.addColorStop(1.0, 'rgba(255, 194, 114, 0.0)');
  ctx.fillStyle = leftRim;
  ctx.fillRect(114, 384, 60, 370);

  ctx.restore();

  // Re-stroke bold coat silhouette
  ctx.strokeStyle = INK;
  ctx.lineWidth = 7;
  traceCoat();
  ctx.stroke();

  // Crisp white shirt triangle + crimson cravat
  ctx.fillStyle = '#F7EFE2';
  ctx.beginPath();
  ctx.moveTo(210, 386 + shoulderLift);
  ctx.lineTo(302, 386 + shoulderLift);
  ctx.lineTo(256, 492 + shoulderLift);
  ctx.closePath();
  ctx.fill();
  ctx.stroke();

  ctx.fillStyle = '#C83232';
  ctx.beginPath();
  ctx.moveTo(238, 392 + shoulderLift);
  ctx.lineTo(274, 392 + shoulderLift);
  ctx.lineTo(266, 474 + shoulderLift);
  ctx.lineTo(246, 474 + shoulderLift);
  ctx.closePath();
  ctx.fill();
  ctx.stroke();

  // Broad curved overcoat lapels with subtle form shadow underneath
  ctx.fillStyle = 'rgba(28, 16, 30, 0.34)';
  ctx.beginPath();
  ctx.moveTo(164, 434 + shoulderLift);
  ctx.lineTo(206, 524 + shoulderLift);
  ctx.lineTo(256, 504 + shoulderLift);
  ctx.lineTo(306, 524 + shoulderLift);
  ctx.lineTo(348, 434 + shoulderLift);
  ctx.lineTo(256, 492 + shoulderLift);
  ctx.closePath();
  ctx.fill();

  // Left lapel (warmly lit)
  ctx.fillStyle = '#6E3E4B';
  ctx.beginPath();
  ctx.moveTo(210, 388 + shoulderLift);
  ctx.quadraticCurveTo(182, 404 + shoulderLift, 164, 424 + shoulderLift);
  ctx.quadraticCurveTo(184, 474 + shoulderLift, 206, 514 + shoulderLift);
  ctx.lineTo(254, 496 + shoulderLift);
  ctx.closePath();
  ctx.fill();
  ctx.stroke();

  // Right lapel (slightly deeper burgundy-plum)
  ctx.fillStyle = '#562F3E';
  ctx.beginPath();
  ctx.moveTo(302, 388 + shoulderLift);
  ctx.quadraticCurveTo(330, 404 + shoulderLift, 348, 424 + shoulderLift);
  ctx.quadraticCurveTo(328, 474 + shoulderLift, 306, 514 + shoulderLift);
  ctx.lineTo(258, 496 + shoulderLift);
  ctx.closePath();
  ctx.fill();
  ctx.stroke();

  // Subtle vertical lapel-closure seam (soft, curved, NOT a harsh light/dark split!)
  ctx.strokeStyle = 'rgba(26, 22, 20, 0.42)';
  ctx.lineWidth = 3.5;
  ctx.beginPath();
  ctx.moveTo(256, 496 + shoulderLift);
  ctx.quadraticCurveTo(258, 616, 256, 742);
  ctx.stroke();

  // Double-breasted brass buttons & gold pocket-watch chain
  ctx.strokeStyle = INK;
  for (const by of [536, 594, 652]) {
    for (const bx of [214, 298]) {
      ctx.fillStyle = '#EBB852';
      ctx.beginPath();
      ctx.arc(bx, by, 9, 0, Math.PI * 2);
      ctx.fill();
      ctx.lineWidth = 3.8;
      ctx.stroke();
    }
  }
  ctx.strokeStyle = '#F0C05A';
  ctx.lineWidth = 5;
  ctx.beginPath();
  ctx.moveTo(256, 578);
  ctx.quadraticCurveTo(304, 622, 344, 596);
  ctx.stroke();
  ctx.strokeStyle = INK;
  ctx.lineWidth = 6.8;

  // --- 4. ORGANIC CURVED ARMS & RAISED FISTS WITH WARM LEFT RIM ---
  if (isFurious) {
    for (const sgn of [-1, 1]) {
      const shoulderX = 256 + sgn * 124;
      const elbowX = 256 + sgn * 184;
      const fistX = 256 + sgn * 180;

      ctx.save();
      ctx.strokeStyle = INK;
      ctx.lineWidth = 60;
      ctx.lineCap = 'round';
      ctx.lineJoin = 'round';
      ctx.beginPath();
      ctx.moveTo(shoulderX, 428);
      ctx.quadraticCurveTo(elbowX + sgn * 6, 466, fistX, 376);
      ctx.stroke();
      ctx.strokeStyle = sgn < 0 ? '#55323F' : '#402533';
      ctx.lineWidth = 46;
      ctx.stroke();
      // Warm amber sunset rim along left outer arm
      if (sgn < 0) {
        ctx.strokeStyle = 'rgba(255, 208, 138, 0.78)';
        ctx.lineWidth = 7;
        ctx.beginPath();
        ctx.moveTo(fistX - 18, 378);
        ctx.quadraticCurveTo(elbowX - 24, 460, shoulderX - 10, 444);
        ctx.stroke();
      }
      ctx.restore();

      // White shirt cuff ring
      ctx.fillStyle = '#F7EFE2';
      ctx.strokeStyle = INK;
      ctx.lineWidth = 5.5;
      drawRoundedRect(ctx, fistX - 24, 364, 48, 16, 5);
      ctx.fill();
      ctx.stroke();

      // Clenched angry fist
      ctx.fillStyle = '#E47E7A';
      drawRoundedRect(ctx, fistX - 28, 318, 56, 52, 16);
      ctx.fill();
      if (sgn < 0) {
        ctx.strokeStyle = RIM_AMBER;
        ctx.lineWidth = 5;
        ctx.beginPath();
        ctx.moveTo(fistX - 22, 328);
        ctx.lineTo(fistX - 22, 360);
        ctx.stroke();
      }
      ctx.strokeStyle = INK;
      ctx.lineWidth = 5.8;
      drawRoundedRect(ctx, fistX - 28, 318, 56, 52, 16);
      ctx.stroke();

      ctx.lineWidth = 4;
      for (const kx of [-12, 0, 12]) {
        ctx.beginPath();
        ctx.moveTo(fistX + kx, 328);
        ctx.lineTo(fistX + kx, 348);
        ctx.stroke();
      }
      ctx.lineWidth = 6.8;
    }
  } else {
    ctx.fillStyle = '#4A2B38';
    drawRoundedRect(ctx, 114, 466, 284, 72, 28);
    ctx.fill();
    ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(254, 468);
    ctx.lineTo(230, 536);
    ctx.stroke();
    ctx.fillStyle = '#E8AD86';
    ctx.beginPath();
    ctx.arc(146, 502, 24, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
    ctx.beginPath();
    ctx.arc(366, 502, 24, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
  }

  // --- 5. BROAD SQUARE JAW HEAD WITH WARM AMBER RIM LIGHT ---
  const headY = isFurious ? -10 : 0;
  for (const [ex, isLit] of [
    [146, true],
    [366, false],
  ] as const) {
    ctx.fillStyle = isFurious ? (isLit ? '#C84266' : '#963054') : isLit ? '#EBB08A' : '#D49472';
    ctx.beginPath();
    ctx.ellipse(ex, 264 + headY, 22, 28, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
  }

  const traceBossHead = () => {
    ctx.beginPath();
    ctx.moveTo(154, 212 + headY);
    ctx.lineTo(148, 326 + headY);
    ctx.quadraticCurveTo(158, 386 + headY, 256, 388 + headY);
    ctx.quadraticCurveTo(354, 386 + headY, 364, 326 + headY);
    ctx.lineTo(358, 212 + headY);
    ctx.quadraticCurveTo(354, 154 + headY, 256, 154 + headY);
    ctx.quadraticCurveTo(158, 154 + headY, 154, 212 + headY);
    ctx.closePath();
  };

  if (isFurious) {
    const furyGrad = ctx.createLinearGradient(0, 145 + headY, 0, 390 + headY);
    furyGrad.addColorStop(0.0, '#6F2A84');
    furyGrad.addColorStop(0.45, '#B83358');
    furyGrad.addColorStop(1.0, '#DE5E54');
    ctx.fillStyle = furyGrad;
  } else {
    ctx.fillStyle = '#EAB088';
  }
  traceBossHead();
  ctx.fill();

  // Warm amber sunset rim crescent on left cheek & jaw!
  ctx.save();
  traceBossHead();
  ctx.clip();
  const bossFaceRim = ctx.createLinearGradient(148, 260 + headY, 198, 260 + headY);
  bossFaceRim.addColorStop(0.0, 'rgba(255, 214, 146, 0.85)');
  bossFaceRim.addColorStop(0.45, 'rgba(255, 196, 120, 0.25)');
  bossFaceRim.addColorStop(1.0, 'rgba(255, 196, 120, 0.0)');
  ctx.fillStyle = bossFaceRim;
  ctx.fillRect(144, 150 + headY, 58, 245);
  ctx.restore();

  ctx.strokeStyle = INK;
  ctx.lineWidth = 6.8;
  traceBossHead();
  ctx.stroke();

  if (isFurious) {
    ctx.strokeStyle = '#FFD5E5';
    ctx.lineWidth = 5;
    const vx = 314;
    const vy = 196 + headY;
    for (const [dx1, dy1, dx2, dy2] of [
      [-12, -16, -4, -4],
      [12, -16, 4, -4],
      [-12, 16, -4, 4],
      [12, 16, 4, 4],
    ]) {
      ctx.beginPath();
      ctx.moveTo(vx + dx1, vy + dy1);
      ctx.quadraticCurveTo(vx + dx2 * 0.6, vy + dy2 * 0.6, vx + dx2, vy + dy2);
      ctx.stroke();
    }
    ctx.strokeStyle = INK;
    ctx.lineWidth = 6.8;
  }

  // --- 6. BOWLER HAT WITH WARM AMBER SUNSET RIM ---
  const hatLift = isFurious ? -44 : 0;
  const hatTilt = isFurious ? -0.09 : 0.03;
  ctx.save();
  ctx.translate(256, 166 + headY + hatLift);
  ctx.rotate(hatTilt);
  ctx.fillStyle = '#2B2532';
  ctx.beginPath();
  ctx.arc(0, -10, 92, Math.PI, 0);
  ctx.lineTo(94, 16);
  ctx.lineTo(-94, 16);
  ctx.closePath();
  ctx.fill();
  ctx.save();
  ctx.clip();
  // Warm amber sunset rim along left curve of bowler dome!
  ctx.strokeStyle = 'rgba(255, 208, 138, 0.78)';
  ctx.lineWidth = 9;
  ctx.beginPath();
  ctx.arc(0, -10, 88, Math.PI * 0.98, Math.PI * 1.42);
  ctx.stroke();
  ctx.fillStyle = 'rgba(255, 212, 168, 0.22)';
  ctx.beginPath();
  ctx.ellipse(-36, -46, 26, 11, -0.5, 0, Math.PI * 2);
  ctx.fill();
  ctx.restore();
  ctx.stroke();

  ctx.fillStyle = '#8C2D3E';
  ctx.fillRect(-93, -2, 186, 20);
  ctx.strokeRect(-93, -2, 186, 20);

  ctx.fillStyle = '#241F2A';
  ctx.beginPath();
  ctx.moveTo(-124, 14);
  ctx.quadraticCurveTo(0, 32, 124, 14);
  ctx.quadraticCurveTo(132, 26, 114, 30);
  ctx.quadraticCurveTo(0, 44, -114, 30);
  ctx.quadraticCurveTo(-132, 26, -124, 14);
  ctx.closePath();
  ctx.fill();
  // Warm rim glint on left edge of bowler brim
  ctx.strokeStyle = 'rgba(255, 208, 138, 0.68)';
  ctx.lineWidth = 4;
  ctx.beginPath();
  ctx.moveTo(-118, 18);
  ctx.quadraticCurveTo(-72, 26, -24, 26);
  ctx.stroke();
  ctx.strokeStyle = INK;
  ctx.lineWidth = 6.5;
  ctx.stroke();
  ctx.restore();

  // --- 7. ANGRY EYES, BROWS, NOSE, MUSTACHE & ROARING MOUTH ---
  const drawBossEye = (ex: number, ey: number) => {
    ctx.fillStyle = isFurious ? '#FFF7D6' : '#FFFDF8';
    ctx.beginPath();
    ctx.ellipse(ex, ey, isFurious ? 25 : 19, isFurious ? 24 : 16, 0, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = '#1A1418';
    ctx.beginPath();
    ctx.arc(ex, ey + 1, isFurious ? 6.5 : 8.5, 0, Math.PI * 2);
    ctx.fill();
  };
  drawBossEye(212, 248 + headY);
  drawBossEye(300, 248 + headY);

  ctx.fillStyle = '#2B2024';
  const browDip = isFurious ? 28 : 14;
  ctx.beginPath();
  ctx.moveTo(166, 214 + headY);
  ctx.lineTo(246, 224 + headY + browDip);
  ctx.lineTo(242, 244 + headY + browDip * 0.7);
  ctx.lineTo(166, 232 + headY);
  ctx.closePath();
  ctx.fill();
  ctx.stroke();

  ctx.beginPath();
  ctx.moveTo(346, 214 + headY);
  ctx.lineTo(266, 224 + headY + browDip);
  ctx.lineTo(270, 244 + headY + browDip * 0.7);
  ctx.lineTo(346, 232 + headY);
  ctx.closePath();
  ctx.fill();
  ctx.stroke();

  ctx.fillStyle = isFurious ? '#A8264A' : '#D98E6C';
  ctx.beginPath();
  ctx.ellipse(256, 282 + headY, 20, 16, 0, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();

  drawCartoonMouth(
    ctx,
    256,
    330 + headY,
    viseme,
    isFurious ? 'furious' : 'neutral',
    isFurious ? 1.18 : 0.95
  );

  ctx.fillStyle = '#2B2024';
  ctx.beginPath();
  ctx.moveTo(256, 294 + headY);
  ctx.quadraticCurveTo(212, 286 + headY, 166, 314 + headY);
  ctx.quadraticCurveTo(192, 336 + headY, 256, 318 + headY);
  ctx.quadraticCurveTo(320, 336 + headY, 346, 314 + headY);
  ctx.quadraticCurveTo(300, 286 + headY, 256, 294 + headY);
  ctx.closePath();
  ctx.fill();
  ctx.stroke();

  ctx.restore();
}

export class CutoutBillboardCharacter {
  public readonly id: CharacterId;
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
  private dirty = true;

  private readonly baseWidth: number;
  private readonly baseHeight: number;
  private poseSwapTime = -99;

  constructor(id: CharacterId, anchorPos: THREE.Vector3, heightMeters = 1.92) {
    this.id = id;
    this.baseHeight = heightMeters;
    this.baseWidth = heightMeters * (TEX_W / TEX_H);

    this.group = new THREE.Group();
    this.group.name = `CutoutCharacter_${id}`;
    this.group.position.copy(anchorPos);

    this.canvas = document.createElement('canvas');
    this.canvas.width = TEX_W;
    this.canvas.height = TEX_H;
    this.ctx = this.canvas.getContext('2d')!;

    this.texture = new THREE.CanvasTexture(this.canvas);
    this.texture.colorSpace = THREE.SRGBColorSpace;
    this.texture.minFilter = THREE.LinearMipmapLinearFilter;
    this.texture.magFilter = THREE.LinearFilter;
    this.texture.anisotropy = 4;

    this.material = new THREE.MeshBasicMaterial({
      map: this.texture,
      alphaTest: 0.5,
      transparent: false,
      depthWrite: true,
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

  public setState(pose: CharacterPose, viseme: VisemeCode, timeSec: number): void {
    if (pose !== this.currentPose) {
      this.currentPose = pose;
      this.poseSwapTime = timeSec;
      this.dirty = true;
    }
    if (viseme !== this.currentViseme) {
      this.currentViseme = viseme;
      this.dirty = true;
    }
    this.redrawIfDirty();

    const dt = timeSec - this.poseSwapTime;
    if (dt >= 0 && dt < 0.1) {
      const pop = 1.0 + 0.048 * Math.sin((dt / 0.1) * Math.PI);
      this.billboardMesh.scale.set(pop, pop, 1);
    } else {
      this.billboardMesh.scale.set(1, 1, 1);
    }
  }

  public updateBillboardAndLight(cameraPos: THREE.Vector3, lightTint: THREE.Color): void {
    const dx = cameraPos.x - this.group.position.x;
    const dz = cameraPos.z - this.group.position.z;
    this.billboardMesh.rotation.y = Math.atan2(dx, dz);
    this.material.color.copy(lightTint);
  }

  private redrawIfDirty(): void {
    if (!this.dirty) return;
    if (this.id === 'engineer') {
      renderEngineerCanvas(this.ctx, this.currentPose, this.currentViseme);
    } else {
      renderBossCanvas(this.ctx, this.currentPose, this.currentViseme);
    }
    this.texture.needsUpdate = true;
    this.dirty = false;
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
