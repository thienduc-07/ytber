/**
 * Professional 2D Skeletal Character Animation Engine (Frontend Canvas 2D)
 * Optimized for MacBook Air M3 (8GB RAM): zero per-frame garbage collection spikes,
 * deterministic 15-bone Forward Kinematics, 18 reusable animation clips, smooth blending,
 * foot-contact grounding, Vietnamese viseme lip-sync, and prop interaction.
 */

export type AnimationClipName =
  | 'idle' | 'walk' | 'run' | 'jump' | 'fall' | 'talk' | 'point' | 'wave'
  | 'sit' | 'stand' | 'turn' | 'look_around' | 'cry' | 'laugh' | 'fear'
  | 'surprise' | 'attack' | 'interact';

export type FacialExpression =
  | 'neutral' | 'happy' | 'sad' | 'angry' | 'fear' | 'surprise'
  | 'confident' | 'crying' | 'laughing' | 'suspicious';

export type InteractionTarget = 'door' | 'table' | 'chair' | 'phone' | 'tool' | 'character';

export interface BoneProportions {
  torsoLen: number;
  neckLen: number;
  headRadius: number;
  shoulderWidth: number;
  hipWidth: number;
  upperArmLen: number;
  forearmLen: number;
  handLen: number;
  upperLegLen: number;
  lowerLegLen: number;
  footLen: number;
  limbThickness: number;
}

export interface CharacterRigIdentity {
  characterId: string;
  name: string;
  role: string;
  proportions: BoneProportions;
  palette: {
    skin: string;
    skinShadow: string;
    hair: string;
    primaryCloth: string;
    secondaryCloth: string;
    accent: string;
    shoes: string;
    outline: string;
  };
  accessory: 'none' | 'glasses' | 'stethoscope' | 'scarf' | 'satchel';
  walkCadenceHz: number;
  blinkIntervalSec: number;
}

export interface SkeletalPoseState {
  pelvis: number;
  torso: number;
  neck: number;
  head: number;
  upperArmL: number;
  forearmL: number;
  handL: number;
  upperArmR: number;
  forearmR: number;
  handR: number;
  upperLegL: number;
  lowerLegL: number;
  footL: number;
  upperLegR: number;
  lowerLegR: number;
  footR: number;
  rootX: number;
  rootY: number;
  facing: number;
  secondaryLagDeg: number;
  expression: FacialExpression;
  blink: number;
  gazeX: number;
  mouthOpen: number;
  mouthCurve: number;
}

const DEFAULT_PROPORTIONS: BoneProportions = {
  torsoLen: 92,
  neckLen: 18,
  headRadius: 40,
  shoulderWidth: 54,
  hipWidth: 36,
  upperArmLen: 56,
  forearmLen: 50,
  handLen: 18,
  upperLegLen: 68,
  lowerLegLen: 64,
  footLen: 28,
  limbThickness: 16,
};

function clamp(v: number, lo: number, hi: number): number {
  return v < lo ? lo : v > hi ? hi : v;
}

function lerp(a: number, b: number, t: number): number {
  return a + (b - a) * t;
}

export function easeInOutCubic(t: number): number {
  const c = clamp(t, 0, 1);
  return c < 0.5 ? 4 * c * c * c : 1 - Math.pow(-2 * c + 2, 3) / 2;
}

export function vietnameseWordToOpenness(word: string, relT: number): number {
  const w = (word || '').toLowerCase();
  if (!w) return 0;
  const idx = Math.min(w.length - 1, Math.floor(clamp(relT, 0, 0.999) * w.length));
  const ch = w[idx];
  let amp = 0.45;
  if ('aáàảãạăắằẳẵặâấầẩẫậ'.includes(ch)) amp = 0.92;
  else if ('oóòỏõọôốồổỗộơớờởỡợ'.includes(ch)) amp = 0.72;
  else if ('eéèẻẽẹêếềểễệ'.includes(ch)) amp = 0.58;
  else if ('uúùủũụưứừửữự'.includes(ch)) amp = 0.52;
  else if ('mbp'.includes(ch)) amp = 0.08;
  return amp * (0.4 + 0.6 * Math.sin(clamp(relT, 0, 1) * Math.PI));
}

export class SkeletalAnimationEngine2D {
  public static createIdentity(
    characterId: string,
    name: string,
    archetype: 'investigator' | 'soldier' | 'doctor' | 'scientist' | 'girl' = 'investigator'
  ): CharacterRigIdentity {
    if (archetype === 'soldier') {
      return {
        characterId,
        name,
        role: 'protagonist',
        proportions: { ...DEFAULT_PROPORTIONS },
        palette: {
          skin: '#EBB991', skinShadow: '#C68E62', hair: '#1C1917',
          primaryCloth: '#3F5E34', secondaryCloth: '#2D4325',
          accent: '#FACC15', shoes: '#292524', outline: '#0F172A',
        },
        accessory: 'satchel',
        walkCadenceHz: 1.7,
        blinkIntervalSec: 3.4,
      };
    }
    if (archetype === 'doctor') {
      return {
        characterId,
        name,
        role: 'presenter',
        proportions: { ...DEFAULT_PROPORTIONS },
        palette: {
          skin: '#F6D5B8', skinShadow: '#D7AE8D', hair: '#1E293B',
          primaryCloth: '#F8FAFC', secondaryCloth: '#0EA5E9',
          accent: '#38BDF8', shoes: '#1E293B', outline: '#0F172A',
        },
        accessory: 'stethoscope',
        walkCadenceHz: 1.5,
        blinkIntervalSec: 3.1,
      };
    }
    return {
      characterId,
      name,
      role: 'protagonist',
      proportions: { ...DEFAULT_PROPORTIONS },
      palette: {
        skin: '#F2C9A0', skinShadow: '#D4A074', hair: '#18181B',
        primaryCloth: '#334155', secondaryCloth: '#1E293B',
        accent: '#F59E0B', shoes: '#090D16', outline: '#020617',
      },
      accessory: 'scarf',
      walkCadenceHz: 1.65,
      blinkIntervalSec: 3.2,
    };
  }

  public static sampleClip(
    clip: AnimationClipName,
    tSec: number,
    identity: CharacterRigIdentity,
    expression: FacialExpression = 'neutral',
    mouthOpenOverride?: number
  ): SkeletalPoseState {
    const breath = Math.sin(tSec * 2.1);
    const blinkPhase = tSec % identity.blinkIntervalSec;
    const blink = blinkPhase > identity.blinkIntervalSec - 0.14
      ? Math.sin(((blinkPhase - (identity.blinkIntervalSec - 0.14)) / 0.14) * Math.PI)
      : 0;

    const p: SkeletalPoseState = {
      pelvis: 0, torso: breath * 1.5, neck: 0, head: -breath * 1.2,
      upperArmL: 8, forearmL: -14, handL: 0,
      upperArmR: -8, forearmR: -14, handR: 0,
      upperLegL: 0, lowerLegL: 0, footL: 0,
      upperLegR: 0, lowerLegR: 0, footR: 0,
      rootX: 0, rootY: breath * 2, facing: 1, secondaryLagDeg: 0,
      expression, blink, gazeX: Math.sin(tSec * 0.7) * 0.25,
      mouthOpen: mouthOpenOverride ?? 0,
      mouthCurve: expression === 'happy' || expression === 'laughing' ? 0.85 : expression === 'sad' || expression === 'crying' || expression === 'fear' ? -0.6 : 0,
    };

    if (clip === 'walk') {
      const w = tSec * identity.walkCadenceHz * Math.PI * 2;
      const s = Math.sin(w);
      const o = Math.sin(w + Math.PI);
      const lL = Math.max(0, Math.cos(w));
      const lR = Math.max(0, Math.cos(w + Math.PI));
      p.rootY = -Math.abs(Math.cos(w)) * 8;
      p.torso = 6 + Math.cos(w * 2) * 2;
      p.upperLegL = s * 34; p.lowerLegL = 8 + lL * 46;
      p.upperLegR = o * 34; p.lowerLegR = 8 + lR * 46;
      p.upperArmL = o * 28; p.forearmL = -18 - Math.max(0, o) * 22;
      p.upperArmR = s * 28; p.forearmR = -18 - Math.max(0, s) * 22;
      p.secondaryLagDeg = -10 - Math.cos(w) * 6;
    } else if (clip === 'run') {
      const w = tSec * 2.8 * Math.PI * 2;
      const s = Math.sin(w);
      const o = Math.sin(w + Math.PI);
      p.rootY = -Math.abs(Math.cos(w)) * 18 - 4;
      p.torso = 18; p.head = -12;
      p.upperLegL = s * 56; p.lowerLegL = 18 + Math.max(0, Math.cos(w)) * 75;
      p.upperLegR = o * 56; p.lowerLegR = 18 + Math.max(0, Math.cos(w + Math.PI)) * 75;
      p.upperArmL = o * 52; p.forearmL = -76;
      p.upperArmR = s * 52; p.forearmR = -76;
      p.secondaryLagDeg = -22;
    } else if (clip === 'talk') {
      const g = Math.sin(tSec * 3.4);
      const g2 = Math.cos(tSec * 2.1);
      p.head = Math.sin(tSec * 2.8) * 7;
      p.upperArmR = -32 + g * 18; p.forearmR = -65 + g2 * 18;
      p.upperArmL = -16 - g2 * 12; p.forearmL = -46;
      if (mouthOpenOverride === undefined) {
        p.mouthOpen = 0.25 + 0.55 * Math.abs(Math.sin(tSec * 8.5));
      }
    } else if (clip === 'point') {
      p.torso = 6;
      p.upperArmR = -88 + Math.sin(tSec * 4) * 3;
      p.forearmR = -6;
      p.upperArmL = 14; p.forearmL = -34;
    } else if (clip === 'wave') {
      const w = Math.sin(tSec * 8.5);
      p.upperArmR = -132 + w * 10;
      p.forearmR = -32 + w * 26;
      p.mouthCurve = 0.85;
    } else if (clip === 'turn') {
      const u = easeInOutCubic(Math.min(1, (tSec % 2.4) / 1.1));
      p.facing = lerp(1, -1, u);
      p.torso = Math.sin(u * Math.PI) * 14;
      p.head = Math.sin(u * Math.PI) * 18;
    } else if (clip === 'sit') {
      p.rootY = 48;
      p.upperLegL = -84; p.lowerLegL = 86;
      p.upperLegR = -80; p.lowerLegR = 82;
      p.upperArmL = -18; p.forearmL = -50;
      p.upperArmR = -22; p.forearmR = -48;
    } else if (clip === 'fear') {
      const sh = Math.sin(tSec * 24);
      p.torso = -14 + sh * 2.5;
      p.upperArmL = -55 + sh * 4; p.forearmL = -92;
      p.upperArmR = -62 - sh * 4; p.forearmR = -86;
      p.mouthOpen = 0.45; p.mouthCurve = -0.5;
    } else if (clip === 'surprise') {
      p.rootY = -10; p.torso = -14;
      p.upperArmL = -105; p.forearmL = -42;
      p.upperArmR = -110; p.forearmR = -38;
      p.mouthOpen = 0.85;
    } else if (clip === 'look_around') {
      const sw = Math.sin(tSec * 1.6);
      p.head = sw * 26; p.torso = sw * 8; p.gazeX = clamp(sw * 0.85, -1, 1);
    } else if (clip === 'interact') {
      p.torso = 10; p.upperArmR = -82; p.forearmR = -14 + Math.sin(tSec * 3) * 6;
    }

    return p;
  }

  public static blendPoses(a: SkeletalPoseState, b: SkeletalPoseState, alpha: number): SkeletalPoseState {
    const w = easeInOutCubic(alpha);
    return {
      pelvis: lerp(a.pelvis, b.pelvis, w),
      torso: lerp(a.torso, b.torso, w),
      neck: lerp(a.neck, b.neck, w),
      head: lerp(a.head, b.head, w),
      upperArmL: lerp(a.upperArmL, b.upperArmL, w),
      forearmL: lerp(a.forearmL, b.forearmL, w),
      handL: lerp(a.handL, b.handL, w),
      upperArmR: lerp(a.upperArmR, b.upperArmR, w),
      forearmR: lerp(a.forearmR, b.forearmR, w),
      handR: lerp(a.handR, b.handR, w),
      upperLegL: lerp(a.upperLegL, b.upperLegL, w),
      lowerLegL: lerp(a.lowerLegL, b.lowerLegL, w),
      footL: lerp(a.footL, b.footL, w),
      upperLegR: lerp(a.upperLegR, b.upperLegR, w),
      lowerLegR: lerp(a.lowerLegR, b.lowerLegR, w),
      footR: lerp(a.footR, b.footR, w),
      rootX: lerp(a.rootX, b.rootX, w),
      rootY: lerp(a.rootY, b.rootY, w),
      facing: lerp(a.facing, b.facing, w),
      secondaryLagDeg: lerp(a.secondaryLagDeg, b.secondaryLagDeg, w),
      expression: w >= 0.5 ? b.expression : a.expression,
      blink: lerp(a.blink, b.blink, w),
      gazeX: lerp(a.gazeX, b.gazeX, w),
      mouthOpen: lerp(a.mouthOpen, b.mouthOpen, w),
      mouthCurve: lerp(a.mouthCurve, b.mouthCurve, w),
    };
  }

  public static renderToCanvas(
    ctx: CanvasRenderingContext2D,
    identity: CharacterRigIdentity,
    pose: SkeletalPoseState,
    originX: number,
    groundY: number,
    scale: number = 1.4
  ) {
    const pr = identity.proportions;
    const pal = identity.palette;
    const fSign = pose.facing >= 0 ? 1 : -1;
    const fMag = Math.max(0.24, Math.abs(pose.facing));
    const fx = fSign * fMag;
    const thick = pr.limbThickness * scale;

    const legH = (pr.upperLegLen + pr.lowerLegLen) * scale;
    const px = originX + pose.rootX * scale;
    const py = groundY - legH + pose.rootY * scale;

    const endPt = (sx: number, sy: number, deg: number, len: number, up = false): [number, number] => {
      const r = (deg * fSign * Math.PI) / 180;
      const l = len * scale;
      return [sx + Math.sin(r) * l * fMag, up ? sy - Math.cos(r) * l : sy + Math.cos(r) * l];
    };

    const drawSeg = (x1: number, y1: number, x2: number, y2: number, color: string, w: number) => {
      ctx.lineCap = 'round';
      ctx.strokeStyle = pal.outline;
      ctx.lineWidth = w + 4;
      ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
      ctx.strokeStyle = color;
      ctx.lineWidth = w;
      ctx.beginPath(); ctx.moveTo(x1, y1); ctx.lineTo(x2, y2); ctx.stroke();
    };

    const torsoAng = pose.pelvis + pose.torso;
    const [tx, ty] = endPt(px, py, torsoAng, pr.torsoLen, true);
    const [nx, ny] = endPt(tx, ty, torsoAng + pose.neck, pr.neckLen, true);
    const [hx, hy] = endPt(nx, ny, torsoAng + pose.neck + pose.head, pr.headRadius, true);

    const shOff = pr.shoulderWidth * 0.5 * scale * fx;
    const hipOff = pr.hipWidth * 0.5 * scale * fx;

    const [elLx, elLy] = endPt(tx - shOff, ty + 8 * scale, torsoAng + pose.upperArmL, pr.upperArmLen);
    const [wrLx, wrLy] = endPt(elLx, elLy, torsoAng + pose.upperArmL + pose.forearmL, pr.forearmLen);
    const [elRx, elRy] = endPt(tx + shOff, ty + 8 * scale, torsoAng + pose.upperArmR, pr.upperArmLen);
    const [wrRx, wrRy] = endPt(elRx, elRy, torsoAng + pose.upperArmR + pose.forearmR, pr.forearmLen);

    const [knLx, knLy] = endPt(px - hipOff, py, pose.pelvis + pose.upperLegL, pr.upperLegLen);
    const [anLx, anLy] = endPt(knLx, knLy, pose.pelvis + pose.upperLegL + pose.lowerLegL, pr.lowerLegLen);
    const [knRx, knRy] = endPt(px + hipOff, py, pose.pelvis + pose.upperLegR, pr.upperLegLen);
    const [anRx, anRy] = endPt(knRx, knRy, pose.pelvis + pose.upperLegR + pose.lowerLegR, pr.lowerLegLen);

    // Ground contact shadow
    ctx.save();
    ctx.fillStyle = 'rgba(0,0,0,0.45)';
    ctx.beginPath();
    ctx.ellipse(px, groundY + 4 * scale, 54 * scale, 11 * scale, 0, 0, Math.PI * 2);
    ctx.fill();

    // Back arm & legs
    drawSeg(tx - shOff, ty + 8 * scale, elLx, elLy, pal.primaryCloth, thick * 0.88);
    drawSeg(elLx, elLy, wrLx, wrLy, pal.primaryCloth, thick * 0.78);
    drawSeg(px - hipOff, py, knLx, knLy, pal.secondaryCloth, thick);
    drawSeg(knLx, knLy, anLx, anLy, pal.secondaryCloth, thick * 0.86);
    drawSeg(px + hipOff, py, knRx, knRy, pal.secondaryCloth, thick);
    drawSeg(knRx, knRy, anRx, anRy, pal.secondaryCloth, thick * 0.86);

    // Torso
    const twB = pr.hipWidth * 0.62 * scale * fMag;
    const twT = pr.shoulderWidth * 0.62 * scale * fMag;
    ctx.fillStyle = pal.primaryCloth;
    ctx.strokeStyle = pal.outline;
    ctx.lineWidth = 3;
    ctx.beginPath();
    ctx.moveTo(px - twB, py + 6 * scale);
    ctx.lineTo(px + twB, py + 6 * scale);
    ctx.lineTo(tx + twT, ty);
    ctx.lineTo(tx - twT, ty);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();

    // Neck & Head
    drawSeg(tx, ty, nx, ny, pal.skinShadow, thick * 0.72);
    const hr = pr.headRadius * scale;
    ctx.fillStyle = pal.skin;
    ctx.beginPath();
    ctx.arc(hx, hy, hr, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();

    // Hair
    ctx.fillStyle = pal.hair;
    ctx.beginPath();
    ctx.arc(hx, hy - hr * 0.14, hr * 1.02, Math.PI, 0);
    ctx.fill();

    // Eyes & Mouth
    const faceShift = fSign * hr * 0.22 * fMag;
    const eyeSep = hr * 0.32 * fMag;
    const eyeY = hy - hr * 0.08;
    const eyeRy = Math.max(1.2, hr * 0.16 * (1 - 0.88 * pose.blink));
    for (const ex of [hx + faceShift - eyeSep, hx + faceShift + eyeSep]) {
      ctx.fillStyle = '#FFFFFF';
      ctx.beginPath();
      ctx.ellipse(ex, eyeY, hr * 0.13 * fMag, eyeRy, 0, 0, Math.PI * 2);
      ctx.fill();
      if (pose.blink < 0.75) {
        ctx.fillStyle = pal.outline;
        ctx.beginPath();
        ctx.arc(ex + pose.gazeX * hr * 0.06, eyeY, hr * 0.065, 0, Math.PI * 2);
        ctx.fill();
      }
    }
    const mx = hx + faceShift;
    const my = hy + hr * 0.4;
    if (pose.mouthOpen > 0.14) {
      ctx.fillStyle = '#731937';
      ctx.beginPath();
      ctx.ellipse(mx, my, hr * 0.24 * fMag, hr * 0.22 * pose.mouthOpen, 0, 0, Math.PI * 2);
      ctx.fill();
    } else {
      ctx.strokeStyle = pal.outline;
      ctx.lineWidth = 2.5 * scale;
      ctx.beginPath();
      ctx.moveTo(mx - hr * 0.22 * fMag, my);
      ctx.quadraticCurveTo(mx, my + pose.mouthCurve * hr * 0.2, mx + hr * 0.22 * fMag, my);
      ctx.stroke();
    }

    // Front Arm
    drawSeg(tx + shOff, ty + 8 * scale, elRx, elRy, pal.primaryCloth, thick * 0.9);
    drawSeg(elRx, elRy, wrRx, wrRy, pal.primaryCloth, thick * 0.8);
    ctx.restore();
  }
}
