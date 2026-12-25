/**
 * Expressive 2D-in-3D Cartoon Character Rig (`frontend/src/engine3d/CharacterRigV7.ts`).
 *
 * Phase 4A modular rig:
 *   - Explicit deterministic layers: legs, torso, head, eyes, brows, mouth, arms.
 *   - Uniform Phase 3A ink `#141418` (`RIG_INK_HEX`) across every rig outline/shape.
 *   - Seeded asymmetric blink, subtle breathing / center-of-gravity bob, and smooth
 *     speech-rhythm head nod/tilt (ZERO `Math.random()`, ZERO jitter).
 *   - Strict lip-sync gate with smooth speaking-window envelope and distinct mouth shapes
 *     (`closed`, `small`, `open`, `wide`, `o`); clean closed mouth when silent.
 *   - Mood-Pose Guard via `characterRigPerformanceV7` / `moodPoseGuardV7`: blocks smiling
 *     and happy gestures during tense/horror/sad/angry beats and safely maps unknown moods.
 *   - Backward-compatible with all 7 existing two-hand prop actions and legacy storyboards.
 */

import * as THREE from 'three';
import type { CastMemberV7, CharacterStagingV7, ExpressionV7, FaceTintV7 } from './typesV7';
import { DisposableBag } from './toonMaterials';
import {
  RIG_INK_HEX,
  hashSeedV7,
  resolveBlinkAmountV7,
  resolveCanonicalActingV7,
  resolveIdleMotionV7,
  resolveMouthStateV7,
  resolveSpeechHeadMotionV7,
  type MouthStateV7,
  type SpeakingWindowV7,
} from './characterRigPerformanceV7';

export interface CharacterRenderParamsV7 {
  staging: CharacterStagingV7;
  beatNorm: number;
  timeSec: number;
  isSpeaking: boolean;
  rmsAmplitude: number;
  closeNeighbor: boolean;
  svgCache?: Map<string, HTMLImageElement>;
  /** Phase 4A optional acting context (all optional for backward compatibility). */
  bgmMood?: string | null;
  moodPreset?: string | null;
  energy?: string | null;
  speechText?: string | null;
  speakingWindow?: SpeakingWindowV7 | null;
  beatId?: string | number;
}

const FACE_TINT_COLORS: Record<FaceTintV7, string | null> = {
  normal: null,
  pale_blue: '#C7E2F7',
  sick_green: '#A7D88F',
  blush_red: '#F6A5A5',
};

export class CharacterRigV7 {
  readonly id: string;
  readonly spec: CastMemberV7;
  readonly root: THREE.Group;

  private readonly canvas: HTMLCanvasElement;
  private readonly ctx: CanvasRenderingContext2D;
  private readonly texture: THREE.CanvasTexture;
  private readonly plane: THREE.Mesh;
  private readonly contactShadow: THREE.Mesh;
  private readonly transitionCanvas: HTMLCanvasElement;
  private lastBeatId: string | null = null;
  private transitionStartSec = -Infinity;

  constructor(spec: CastMemberV7, bag: DisposableBag) {
    this.id = spec.id;
    this.spec = spec;
    this.root = new THREE.Group();
    this.root.name = `char_v7_${spec.id}`;

    this.canvas = document.createElement('canvas');
    this.canvas.width = 768;
    this.canvas.height = 1024;
    this.ctx = this.canvas.getContext('2d')!;
    this.transitionCanvas = document.createElement('canvas');
    this.transitionCanvas.width = 768;
    this.transitionCanvas.height = 1024;

    this.texture = bag.trackTexture(new THREE.CanvasTexture(this.canvas));
    this.texture.colorSpace = THREE.SRGBColorSpace;
    this.texture.minFilter = THREE.LinearFilter;
    this.texture.magFilter = THREE.LinearFilter;

    // 1.95m wide x 2.60m tall 2D-in-3D cutout plane anchored cleanly at feet (`y = 0`)
    const planeGeo = bag.trackGeometry(new THREE.PlaneGeometry(1.95, 2.6));
    const planeMat = bag.trackMaterial(
      new THREE.MeshBasicMaterial({
        map: this.texture,
        transparent: true,
        alphaTest: 0.12,
        side: THREE.DoubleSide,
      })
    );
    this.plane = new THREE.Mesh(planeGeo, planeMat);
    this.plane.position.y = 1.3;
    this.plane.castShadow = true;
    this.root.add(this.plane);

    // Soft radial contact shadow: the transparent edge prevents a hard oval stamp.
    const shadowSize = 128;
    const shadowCanvas = document.createElement('canvas');
    shadowCanvas.width = shadowSize;
    shadowCanvas.height = shadowSize;
    const shadowContext = shadowCanvas.getContext('2d');
    if (shadowContext) {
      const gradient = shadowContext.createRadialGradient(
        shadowSize / 2, shadowSize / 2, shadowSize * 0.04,
        shadowSize / 2, shadowSize / 2, shadowSize * 0.5,
      );
      gradient.addColorStop(0, 'rgba(255,255,255,0.62)');
      gradient.addColorStop(0.35, 'rgba(255,255,255,0.38)');
      gradient.addColorStop(0.72, 'rgba(255,255,255,0.10)');
      gradient.addColorStop(1, 'rgba(255,255,255,0)');
      shadowContext.fillStyle = gradient;
      shadowContext.fillRect(0, 0, shadowSize, shadowSize);
    }
    const shadowTexture = bag.trackTexture(new THREE.CanvasTexture(shadowCanvas));
    shadowTexture.colorSpace = THREE.SRGBColorSpace;
    const shadowGeo = bag.trackGeometry(new THREE.CircleGeometry(0.54, 32));
    const shadowMat = bag.trackMaterial(
      new THREE.MeshBasicMaterial({
        map: shadowTexture,
        color: 0x0f172a,
        transparent: true,
        opacity: 0.2,
        depthWrite: false,
        toneMapped: false,
      })
    );
    this.contactShadow = new THREE.Mesh(shadowGeo, shadowMat);
    this.contactShadow.rotation.x = -Math.PI / 2;
    this.contactShadow.position.y = 0.015;
    this.contactShadow.scale.set(1.0, 0.58, 1.0);
    this.root.add(this.contactShadow);
  }

  /**
   * Keeps character cutout facing camera cleanly around Y axis without tilting upward/downward.
   */
  faceCamera(cameraPos: THREE.Vector3): void {
    const dx = cameraPos.x - this.root.position.x;
    const dz = cameraPos.z - this.root.position.z;
    this.root.rotation.y = Math.atan2(dx, dz);
  }

  /**
   * Deterministically redraws the layered expressive cartoon rig for the exact frame state.
   */
  renderFrame(params: CharacterRenderParamsV7): void {
    const {
      staging,
      beatNorm,
      timeSec,
      isSpeaking,
      rmsAmplitude,
      closeNeighbor,
      svgCache,
      bgmMood,
      moodPreset,
      energy,
      speechText,
      speakingWindow,
      beatId,
    } = params;
    const ctx = this.ctx;
    const W = 768;
    const H = 1024;
    const currentBeatId = String(beatId ?? '');
    if (currentBeatId && this.lastBeatId && currentBeatId !== this.lastBeatId) {
      const transitionCtx = this.transitionCanvas.getContext('2d');
      transitionCtx?.clearRect(0, 0, W, H);
      transitionCtx?.drawImage(this.canvas, 0, 0);
      this.transitionStartSec = timeSec;
    }
    if (currentBeatId) this.lastBeatId = currentBeatId;
    ctx.clearRect(0, 0, W, H);

    const cx = W / 2;
    const seed = hashSeedV7(`${this.id}|${this.spec.name || 'actor'}`);
    const isSeated = staging.attachSlot === 'seated';
    const primary = String(staging.appearanceOverride?.primaryColor || this.spec.primaryColor || '#1D4ED8');
    const secondary = this.spec.secondaryColor || '#F8FAFC';
    const accent = this.spec.accentColor || '#FACC15';
    const tintOverride = FACE_TINT_COLORS[staging.faceTint || 'normal'];
    const skin = tintOverride || this.spec.skinTone || '#F4C9A8';
    const hairColor = this.spec.hairColor || '#1E1B18';
    const hair = (this.spec.hairStyle || 'short').toLowerCase();
    const outfit = String(staging.appearanceOverride?.outfitStyle || this.spec.outfitStyle || 'casual_street').toLowerCase();

    // Mood-Pose Guard + canonical pose resolver (blocks happy acting on negative beats).
    const acting = resolveCanonicalActingV7({
      staging,
      bgmMood,
      moodPreset,
      energy,
      twoHandActionKind: staging.twoHandAction?.kind,
    });
    const expr: ExpressionV7 = acting.expression;
    const negativeMood = /fear|tense|tension|worried|cautious|sad|horror|dread|panic|nervous/.test(
      `${String(bgmMood || '')} ${String(moodPreset || '')} ${String(energy || '')} ${String(staging.expression || '')} ${String(staging.faceEffect || '')}`.toLowerCase()
    );
    const requestedPose = String(staging.pose || '').toLowerCase();
    const positivePose = new Set(['still', 'point_up', 'deep_breath', 'idle_confident', 'wave', 'celebrate', 'cheer']);
    const pose = negativeMood && (positivePose.has(requestedPose) || positivePose.has(String(acting.pose).toLowerCase()))
      ? 'tense_guard'
      : acting.pose;

    const isFalling = pose === 'panic_fall';
    const isRunning = pose === 'run_crouch';
    const isCrouching = pose === 'cover_ears' || pose === 'shield_head' || pose === 'fear_crouch' || pose === 'tense_guard';
    const isBreathRelief = pose === 'deep_breath';
    const isPointingUp = pose === 'point_up';

    // Smooth strict-gated lip-sync + deterministic idle/speech performance.
    const mouthState = resolveMouthStateV7({
      isSpeaking,
      timeSec,
      rmsAmplitude,
      speakingWindow,
      speechText,
      seed,
    });
    const idle = resolveIdleMotionV7(timeSec, seed);
    const speechHead = resolveSpeechHeadMotionV7(
      timeSec,
      Boolean(isSpeaking && mouthState.windowActive),
      mouthState.energy,
      seed
    );

    // Expressive body motion driven by physical action/pose + subtle idle breathing bob.
    let actionBounce =
      staging.twoHandAction && staging.twoHandAction.kind !== 'none' && acting.guard.allowTwoHandAction
        ? Math.sin(beatNorm * Math.PI * 2) * 5
        : isSpeaking
        ? Math.sin(timeSec * 7.5) * 2.2
        : 0;
    let bodyTilt = 0;
    if (isCrouching) {
      actionBounce += (pose === 'fear_crouch' ? 48 : pose === 'tense_guard' ? 16 : 28) + Math.sin(timeSec * 4.2) * 1.5;
      bodyTilt = pose === 'shield_head' ? -0.07 : pose === 'fear_crouch' ? 0.10 : pose === 'tense_guard' ? -0.025 : Math.sin(timeSec * 4.2) * 0.012;
    } else if (isRunning) {
      actionBounce += Math.sin(timeSec * 16) * 11;
      bodyTilt = 0.17;
    } else if (isFalling) {
      actionBounce -= 38 + Math.sin(timeSec * 14) * 14;
      bodyTilt = Math.sin(timeSec * 7.5) * 0.24;
    } else if (isBreathRelief) {
      actionBounce -= 14 + Math.sin(beatNorm * Math.PI) * 14;
      bodyTilt = -0.04;
    } else if (isPointingUp) {
      actionBounce -= 6;
      bodyTilt = -0.05;
    } else if (pose === 'sad_slump') {
      actionBounce += 8 + idle.breathLift * 0.45;
      bodyTilt = 0.045;
    } else if (pose === 'angry_clench') {
      actionBounce += 5;
      bodyTilt = 0.02;
    } else if (pose === 'explain_gesture') {
      actionBounce -= 2 + idle.breathLift * 0.2;
      bodyTilt = -0.012;
    }

    ctx.save();
    ctx.translate(cx + idle.swayX, H * 0.52);
    if (Math.abs(bodyTilt) > 0.001) ctx.rotate(bodyTilt);
    ctx.translate(-cx, -H * 0.52);
    ctx.translate(0, actionBounce + idle.bobY);
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';

    const footY = 968;
    const hipY = isSeated ? 790 : 736;
    const shoulderY = isSeated ? 548 : 504;
    const baseHeadY = isSeated ? 364 : isCrouching ? 340 : 322;
    const headDrawY = baseHeadY + idle.headSettleY + speechHead.nodY;
    const headR = 132;

    // MODULAR LAYER 1: LEGS & SHOES
    this.drawLegsLayer(ctx, cx, hipY, footY, isSeated, isFalling, isRunning, timeSec);

    // MODULAR LAYER 2: TORSO / OUTFIT
    this.drawTorsoLayer(
      ctx,
      cx,
      shoulderY,
      hipY,
      outfit,
      primary,
      secondary,
      accent,
      staging,
      svgCache,
      idle.breathLift
    );

    // MODULAR LAYERS 3-7: HEAD, EYES, BROWS, MOUTH, FACE FX, HEADGEAR
    ctx.save();
    const headPivotY = shoulderY - 12;
    ctx.translate(cx, headPivotY);
    ctx.rotate(speechHead.tiltRad);
    ctx.translate(-cx, -headPivotY);

    this.drawHeadLayer(ctx, cx, headDrawY, headR, shoulderY, skin, hair, hairColor, staging);

    let gazeX = 0;
    let gazeY = 0;
    if (staging.gazeTarget === 'up' || pose === 'point_up' || pose === 'deep_breath') gazeY = -10;
    else if (staging.gazeTarget === 'down' || staging.gazeTarget === 'prop' || pose === 'hold_tablet' || pose === 'sad_slump') gazeY = 9;
    else if (staging.gazeTarget === 'left') gazeX = -9;
    else if (staging.gazeTarget === 'right') gazeX = 9;
    if (pose === 'sad_slump') gazeY = 10;

    const suppressBlink = expr === 'wide_shock' || expr === 'shocked' || expr === 'open_gasp' || expr === 'panic' || expr === 'pain';
    const blinkAmount = resolveBlinkAmountV7(timeSec, seed, suppressBlink);
    this.drawEyesLayer(ctx, cx, headDrawY, expr, gazeX, gazeY, blinkAmount, timeSec, skin);
    this.drawBrowsLayer(ctx, cx, headDrawY, expr, pose);
    this.drawMouthLayer(ctx, cx, headDrawY + 58, mouthState, expr, pose, skin);
    this.drawFaceEffectsLayer(ctx, cx, headDrawY, expr, staging);
    this.drawHeadgearLayer(ctx, cx, headDrawY, headR, primary, accent, svgCache);

    ctx.restore();

    // MODULAR LAYER 8: ARMS / TWO-HAND PROP ACTIONS (mood-guard aware)
    const sleeveColor = outfit === 'lab_coat' ? '#F8FAFC' : primary;
    this.drawArmsLayer(
      ctx,
      cx,
      shoulderY,
      hipY,
      headDrawY,
      headR,
      sleeveColor,
      skin,
      pose,
      closeNeighbor,
      timeSec,
      beatNorm,
      staging,
      acting.guard.allowTwoHandAction,
      svgCache
    );

    ctx.restore();
    const transitionProgress = Math.max(0, Math.min(1, (timeSec - this.transitionStartSec) / 0.42));
    if (transitionProgress < 1) {
      ctx.save();
      ctx.globalAlpha = 1 - transitionProgress;
      ctx.drawImage(this.transitionCanvas, 0, 0);
      ctx.restore();
    }
    this.texture.needsUpdate = true;
  }

  /** Layer 1: legs, trousers, and rounded shoes (grounded stance/run/fall). */
  private drawLegsLayer(
    ctx: CanvasRenderingContext2D,
    cx: number,
    hipY: number,
    footY: number,
    isSeated: boolean,
    isFalling: boolean,
    isRunning: boolean,
    timeSec: number
  ): void {
    ctx.strokeStyle = RIG_INK_HEX;
    ctx.lineWidth = 10;
    const legSpread = isSeated ? 54 : isFalling ? 72 : 44;
    const shoeY = isSeated ? 905 : footY;
    for (const side of [-1, 1]) {
      const lx = cx + side * legSpread;
      const kickOffY = isFalling
        ? side < 0
          ? -36 + Math.sin(timeSec * 18) * 18
          : -18 - Math.sin(timeSec * 18) * 18
        : 0;
      const runSwing = isRunning ? Math.sin(timeSec * 16 + side * Math.PI) : 0;
      const runOffset = isRunning ? runSwing * 36 : 0;
      const kickRot = isFalling
        ? side * (0.28 + Math.sin(timeSec * 16) * 0.14)
        : isRunning
        ? runSwing * 0.24
        : 0;
      ctx.save();
      if (kickRot !== 0) {
        ctx.translate(lx, hipY);
        ctx.rotate(kickRot);
        ctx.translate(-lx, -hipY);
      }
      ctx.fillStyle = '#1E293B';
      ctx.beginPath();
      ctx.roundRect(lx - 22, hipY - 12, 44, shoeY + kickOffY + runOffset - hipY + 10, 18);
      ctx.fill();
      ctx.stroke();

      // Clean cartoon rounded shoe
      ctx.fillStyle = '#334155';
      ctx.beginPath();
      ctx.ellipse(lx + side * 12, shoeY + kickOffY + runOffset, 38, 18, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
      ctx.restore();
    }
  }

  /** Layer 2: outfit torso, collar/details, badge, and optional seatbelt. */
  private drawTorsoLayer(
    ctx: CanvasRenderingContext2D,
    cx: number,
    shoulderY: number,
    hipY: number,
    outfit: string,
    primary: string,
    secondary: string,
    accent: string,
    staging: CharacterStagingV7,
    svgCache: Map<string, HTMLImageElement> | undefined,
    breathLift: number
  ): void {
    const isAoDai = outfit === 'ao_dai';
    const isGuardUniform = outfit === 'guard_uniform';
    const isHistorical = outfit === 'historical_tunic' || outfit === 'armor_uniform';
    const torsoColor = outfit === 'lab_coat' ? '#F8FAFC' : primary;
    const breathe = breathLift * 0.35;
    ctx.fillStyle = torsoColor;
    ctx.strokeStyle = RIG_INK_HEX;
    ctx.lineWidth = 10;
    ctx.beginPath();
    ctx.roundRect(
      cx - 104,
      shoulderY - 14 - breathe,
      208,
      hipY - shoulderY + (outfit === 'lab_coat' ? 56 : 34) + breathe,
      62
    );
    ctx.fill();
    ctx.stroke();

    if (isHistorical) {
      // Historical Vietnamese tunic / warrior armor sash + golden lapel trim
      const robeBottom = Math.min(968 - 110, hipY + 110);
      ctx.fillStyle = primary;
      ctx.strokeStyle = RIG_INK_HEX;
      ctx.lineWidth = 9;
      ctx.beginPath();
      ctx.moveTo(cx - 88, hipY - 8);
      ctx.lineTo(cx - 102, robeBottom);
      ctx.lineTo(cx + 102, robeBottom);
      ctx.lineTo(cx + 88, hipY - 8);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
      // Diagonal historical collar + gold belt sash
      ctx.fillStyle = accent || '#FACC15';
      ctx.beginPath();
      ctx.roundRect(cx - 98, hipY - 18, 196, 26, 10);
      ctx.fill();
      ctx.stroke();
      ctx.strokeStyle = accent || '#FACC15';
      ctx.lineWidth = 10;
      ctx.beginPath();
      ctx.moveTo(cx - 32, shoulderY - 8);
      ctx.lineTo(cx + 18, shoulderY + 76);
      ctx.stroke();
      ctx.strokeStyle = RIG_INK_HEX;
      ctx.lineWidth = 10;
    } else if (isAoDai) {
      // Traditional long tunic with two split front panels over visible trousers.
      const robeBottom = Math.min(968 - 118, hipY + 122);
      ctx.fillStyle = primary;
      ctx.strokeStyle = RIG_INK_HEX;
      ctx.lineWidth = 9;
      for (const side of [-1, 1]) {
        ctx.beginPath();
        ctx.moveTo(cx + side * 70, hipY - 4);
        ctx.lineTo(cx + side * 94, hipY + 42);
        ctx.lineTo(cx + side * 82, robeBottom);
        ctx.lineTo(cx + side * 28, robeBottom - 9);
        ctx.lineTo(cx + side * 34, hipY + 28);
        ctx.closePath();
        ctx.fill();
        ctx.stroke();
      }
      ctx.fillStyle = secondary || '#F8FAFC';
      ctx.beginPath();
      ctx.moveTo(cx - 26, shoulderY - 10);
      ctx.lineTo(cx + 26, shoulderY - 10);
      ctx.lineTo(cx + 18, shoulderY + 56);
      ctx.lineTo(cx, shoulderY + 74);
      ctx.lineTo(cx - 18, shoulderY + 56);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    }

    // Outfit detail: shirt collar / lapel / lab coat pockets / worker vest stripes / tie
    if (isGuardUniform) {
      // Pale-blue security shirt with shoulder boards, chest pocket, and simple badge.
      ctx.fillStyle = secondary || '#EAF5FA';
      ctx.strokeStyle = RIG_INK_HEX;
      ctx.lineWidth = 7;
      for (const side of [-1, 1]) {
        ctx.beginPath();
        ctx.roundRect(cx + side * 54 - 28, shoulderY + 4, 56, 20, 6);
        ctx.fill();
        ctx.stroke();
      }
      ctx.strokeStyle = accent;
      ctx.lineWidth = 6;
      ctx.strokeRect(cx + 28, shoulderY + 58, 44, 42);
      ctx.fillStyle = accent;
      ctx.beginPath();
      ctx.arc(cx + 50, shoulderY + 79, 8, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = secondary || '#EAF5FA';
      ctx.strokeStyle = RIG_INK_HEX;
      ctx.lineWidth = 5;
      ctx.beginPath();
      ctx.moveTo(cx - 18, shoulderY - 8);
      ctx.lineTo(cx, shoulderY + 28);
      ctx.lineTo(cx + 18, shoulderY - 8);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = '#1E3A5F';
      ctx.beginPath();
      ctx.arc(cx, shoulderY + 108, 8, 0, Math.PI * 2);
      ctx.arc(cx, shoulderY + 148, 8, 0, Math.PI * 2);
      ctx.fill();
    } else if (outfit === 'worker_vest') {
      ctx.fillStyle = accent;
      ctx.fillRect(cx - 72, shoulderY + 30, 26, hipY - shoulderY - 24);
      ctx.fillRect(cx + 46, shoulderY + 30, 26, hipY - shoulderY - 24);
      ctx.strokeRect(cx - 72, shoulderY + 30, 26, hipY - shoulderY - 24);
      ctx.strokeRect(cx + 46, shoulderY + 30, 26, hipY - shoulderY - 24);
    } else if (outfit === 'lab_coat') {
      // Inner dress shirt & tie + white lab coat lapels, center button line & pocket + pen!
      ctx.fillStyle = secondary || '#1E3A8A';
      ctx.beginPath();
      ctx.moveTo(cx - 38, shoulderY - 8);
      ctx.lineTo(cx + 38, shoulderY - 8);
      ctx.lineTo(cx, shoulderY + 108);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();

      ctx.fillStyle = accent || '#0284C7';
      ctx.beginPath();
      ctx.moveTo(cx - 10, shoulderY + 4);
      ctx.lineTo(cx + 10, shoulderY + 4);
      ctx.lineTo(cx + 14, shoulderY + 94);
      ctx.lineTo(cx, shoulderY + 108);
      ctx.lineTo(cx - 14, shoulderY + 94);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();

      // Center coat split + chest pocket with blue pen
      ctx.strokeStyle = RIG_INK_HEX;
      ctx.lineWidth = 7;
      ctx.beginPath();
      ctx.moveTo(cx, shoulderY + 108);
      ctx.lineTo(cx, hipY + 38);
      ctx.stroke();
      ctx.fillStyle = '#E2E8F0';
      ctx.strokeRect(cx + 28, shoulderY + 72, 46, 36);
      ctx.strokeStyle = '#0284C7';
      ctx.lineWidth = 6;
      ctx.beginPath();
      ctx.moveTo(cx + 44, shoulderY + 72);
      ctx.lineTo(cx + 44, shoulderY + 52);
      ctx.stroke();
      ctx.strokeStyle = RIG_INK_HEX;
      ctx.lineWidth = 10;
    } else if (outfit === 'modern_suit') {
      ctx.fillStyle = secondary;
      ctx.beginPath();
      ctx.moveTo(cx - 34, shoulderY - 8);
      ctx.lineTo(cx + 34, shoulderY - 8);
      ctx.lineTo(cx, shoulderY + 95);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();

      ctx.fillStyle = accent;
      ctx.beginPath();
      ctx.moveTo(cx - 10, shoulderY + 4);
      ctx.lineTo(cx + 10, shoulderY + 4);
      ctx.lineTo(cx + 14, shoulderY + 86);
      ctx.lineTo(cx, shoulderY + 102);
      ctx.lineTo(cx - 14, shoulderY + 86);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    } else {
      ctx.fillStyle = secondary;
      ctx.beginPath();
      ctx.arc(cx, shoulderY - 8, 34, 0, Math.PI);
      ctx.fill();
      ctx.stroke();
    }

    // Optional Custom Chest Badge SVG
    if (this.spec.customBadgeSvg && svgCache?.has(this.spec.customBadgeSvg)) {
      ctx.drawImage(svgCache.get(this.spec.customBadgeSvg)!, cx + 22, shoulderY + 36, 56, 56);
    }

    // Seated diagonal seatbelt strap (`seatbelt: true`)
    if (staging.seatbelt) {
      ctx.strokeStyle = '#334155';
      ctx.lineWidth = 26;
      ctx.beginPath();
      ctx.moveTo(cx - 86, shoulderY - 2);
      ctx.lineTo(cx + 88, hipY - 12);
      ctx.stroke();
      ctx.strokeStyle = RIG_INK_HEX;
      ctx.lineWidth = 6;
      ctx.beginPath();
      ctx.moveTo(cx - 94, shoulderY + 8);
      ctx.lineTo(cx + 78, hipY - 2);
      ctx.moveTo(cx - 78, shoulderY - 12);
      ctx.lineTo(cx + 96, hipY - 22);
      ctx.stroke();
    }
  }

  /** Layer 3: neck, back hair, ears, round head, tinted cheeks, and bangs. */
  private drawHeadLayer(
    ctx: CanvasRenderingContext2D,
    cx: number,
    headY: number,
    headR: number,
    shoulderY: number,
    skin: string,
    hair: string,
    hairColor: string,
    staging: CharacterStagingV7
  ): void {
    // NECK connecting torso -> head with zero floating gap
    ctx.fillStyle = skin;
    ctx.strokeStyle = RIG_INK_HEX;
    ctx.lineWidth = 10;
    ctx.beginPath();
    ctx.roundRect(cx - 26, headY + headR - 26, 52, shoulderY - (headY + headR) + 46, 16);
    ctx.fill();
    ctx.stroke();

    // Back hair layer for long hair
    if (hair === 'long' || hair === 'braid') {
      ctx.fillStyle = hairColor;
      ctx.beginPath();
      ctx.roundRect(cx - headR - 14, headY - 35, (headR + 14) * 2, headR * 2 + 54, 72);
      ctx.fill();
      ctx.stroke();
    } else if (hair === 'bun') {
      ctx.fillStyle = hairColor;
      ctx.beginPath();
      ctx.arc(cx, headY - headR - 14, 44, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    }

    // Ears
    for (const side of [-1, 1]) {
      ctx.fillStyle = skin;
      ctx.beginPath();
      ctx.arc(cx + side * (headR - 2), headY + 12, 22, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    }

    // Round Head circle
    ctx.fillStyle = skin;
    ctx.beginPath();
    ctx.arc(cx, headY, headR, 0, Math.PI * 2);
    ctx.fill();
    ctx.stroke();

    // Match cheek color to the current face tint; fear removes the warm blush.
    ctx.fillStyle =
      staging.faceTint === 'sick_green'
        ? 'rgba(101, 163, 13, 0.35)'
        : staging.faceTint === 'pale_blue'
        ? 'rgba(96, 165, 250, 0.20)'
        : staging.faceTint === 'normal'
        ? 'rgba(244, 114, 182, 0.42)'
        : 'rgba(244, 114, 182, 0.18)';
    ctx.beginPath();
    ctx.ellipse(cx - 64, headY + 34, 24, 14, 0, 0, Math.PI * 2);
    ctx.ellipse(cx + 64, headY + 34, 24, 14, 0, 0, Math.PI * 2);
    ctx.fill();

    // Top hair bangs
    if (hair !== 'bald') {
      ctx.fillStyle = hairColor;
      ctx.beginPath();
      ctx.arc(cx, headY - 12, headR + 4, Math.PI * 1.06, Math.PI * 1.94);
      ctx.quadraticCurveTo(cx + 42, headY - 62, cx, headY - 76);
      ctx.quadraticCurveTo(cx - 48, headY - 60, cx - headR, headY - 26);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    }
  }

  /** Layer 4: expressive eyes, gaze pupils, smug lids, and seeded asymmetric blink. */
  private drawEyesLayer(
    ctx: CanvasRenderingContext2D,
    cx: number,
    headY: number,
    expr: ExpressionV7,
    gazeX: number,
    gazeY: number,
    blinkAmount: number,
    timeSec: number,
    skin: string
  ): void {
    const isShockExpr = expr === 'wide_shock' || expr === 'shocked' || expr === 'open_gasp' || expr === 'panic';
    const isPainExpr = expr === 'pain';
    const isSmugExpr = expr === 'smug' || expr === 'smug_half_lid';
    const isRelievedExpr = expr === 'relieved' || expr === 'happy_arc';
    const eyeY = headY - 2;

    for (const side of [-1, 1]) {
      const ex = cx + side * 44;
      if (isPainExpr) {
        // Squeezed tight `> <` cartoon pain eyes!
        ctx.strokeStyle = RIG_INK_HEX;
        ctx.lineWidth = 10;
        ctx.beginPath();
        if (side < 0) {
          ctx.moveTo(ex - 22, eyeY - 16);
          ctx.lineTo(ex + 16, eyeY);
          ctx.lineTo(ex - 22, eyeY + 16);
        } else {
          ctx.moveTo(ex + 22, eyeY - 16);
          ctx.lineTo(ex - 16, eyeY);
          ctx.lineTo(ex + 22, eyeY + 16);
        }
        ctx.stroke();
      } else if (isRelievedExpr || blinkAmount > 0.62) {
        ctx.strokeStyle = RIG_INK_HEX;
        ctx.lineWidth = 9;
        ctx.beginPath();
        if (isRelievedExpr) {
          ctx.arc(ex, eyeY + 10, 23, Math.PI * 1.15, Math.PI * 1.85);
        } else {
          ctx.moveTo(ex - 20, eyeY + 2);
          ctx.lineTo(ex + 20, eyeY + 2);
        }
        ctx.stroke();
      } else {
        const rx = isShockExpr ? 29 : 23;
        const baseRy = isShockExpr ? 33 : 27;
        const ry = Math.max(4, baseRy * (1 - blinkAmount * 0.55));
        ctx.fillStyle = '#FFFFFF';
        ctx.strokeStyle = RIG_INK_HEX;
        ctx.lineWidth = 8;
        ctx.beginPath();
        ctx.ellipse(ex, eyeY, rx, ry, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();

        // Crisp dark pupil + white specular catchlight (tiny shaking pupil on panic only)
        const pr = expr === 'panic' ? 6.5 : isShockExpr ? 8 : 11;
        const jitterX = expr === 'panic' ? Math.sin(timeSec * 36) * 2.5 : 0;
        ctx.fillStyle = RIG_INK_HEX;
        ctx.beginPath();
        ctx.arc(ex + gazeX + jitterX, eyeY + gazeY, pr, 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = '#FFFFFF';
        ctx.beginPath();
        ctx.arc(ex + gazeX + jitterX - 3, eyeY + gazeY - 4, 3.5, 0, Math.PI * 2);
        ctx.fill();

        if (isSmugExpr) {
          ctx.fillStyle = skin;
          ctx.fillRect(ex - 26, eyeY - 30, 52, 22);
          ctx.strokeStyle = RIG_INK_HEX;
          ctx.lineWidth = 7;
          ctx.beginPath();
          ctx.moveTo(ex - 24, eyeY - 8);
          ctx.lineTo(ex + 24, eyeY - 8);
          ctx.stroke();
        }
      }
    }
  }

  /** Layer 5: expressive eyebrows. */
  private drawBrowsLayer(
    ctx: CanvasRenderingContext2D,
    cx: number,
    headY: number,
    expr: ExpressionV7,
    pose: string
  ): void {
    const isShockExpr = expr === 'wide_shock' || expr === 'shocked' || expr === 'open_gasp' || expr === 'panic';
    const isPainExpr = expr === 'pain';
    const isSmugExpr = expr === 'smug' || expr === 'smug_half_lid';
    const isSeriousExpr = expr === 'serious' || expr === 'angry_brow';
    const eyeY = headY - 2;
    const browY = eyeY - 42;

    for (const side of [-1, 1]) {
      const ex = cx + side * 44;
      ctx.strokeStyle = RIG_INK_HEX;
      ctx.lineWidth = 9;
      ctx.beginPath();
      if (pose === 'sad_slump' && !isShockExpr && !isPainExpr) {
        // Worried/downcast sad brows: inner ends lifted, outer ends dropped.
        ctx.moveTo(ex - side * 22, browY + 10);
        ctx.lineTo(ex + side * 22, browY - 8);
      } else if (isSeriousExpr || isPainExpr) {
        ctx.moveTo(ex - side * 24, browY + 14);
        ctx.lineTo(ex + side * 24, browY - 12);
      } else if (expr === 'nervous_wavy' || isShockExpr) {
        ctx.moveTo(ex - side * 22, browY - 14);
        ctx.lineTo(ex + side * 22, browY + 6);
      } else if (isSmugExpr) {
        if (side > 0) {
          ctx.moveTo(ex - 22, browY - 4);
          ctx.quadraticCurveTo(ex, browY - 22, ex + 22, browY - 6);
        } else {
          ctx.moveTo(ex - 22, browY + 4);
          ctx.lineTo(ex + 22, browY - 2);
        }
      } else {
        ctx.moveTo(ex - 20, browY);
        ctx.quadraticCurveTo(ex, browY - 8, ex + 20, browY);
      }
      ctx.stroke();
    }
  }

  /** Layer 6: strict-gated lip-sync mouth shapes + clean expression-closed mouth. */
  private drawMouthLayer(
    ctx: CanvasRenderingContext2D,
    cx: number,
    mouthY: number,
    mouthState: MouthStateV7,
    expr: ExpressionV7,
    pose: string,
    skin: string
  ): void {
    ctx.strokeStyle = RIG_INK_HEX;
    ctx.lineWidth = 8;

    if (mouthState.active) {
      const e = mouthState.energy;
      ctx.fillStyle = '#7F1D1D';
      if (mouthState.shape === 'small') {
        ctx.beginPath();
        ctx.ellipse(cx, mouthY + 2, 13 + e * 4, 8 + e * 4, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
      } else if (mouthState.shape === 'open') {
        const rx = 19 + e * 5;
        const ry = 14 + e * 8;
        ctx.beginPath();
        ctx.ellipse(cx, mouthY + 4, rx, ry, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
        ctx.fillStyle = '#F472B6';
        ctx.beginPath();
        ctx.ellipse(cx, mouthY + 4 + ry * 0.38, rx * 0.58, ry * 0.34, 0, 0, Math.PI * 2);
        ctx.fill();
      } else if (mouthState.shape === 'wide') {
        const rx = 27 + e * 4;
        const ry = 17 + e * 7;
        ctx.beginPath();
        ctx.roundRect(cx - rx, mouthY + 2 - ry * 0.6, rx * 2, ry * 1.5, ry * 0.7);
        ctx.fill();
        ctx.stroke();
        ctx.fillStyle = '#FFFFFF';
        ctx.beginPath();
        ctx.roundRect(cx - rx * 0.7, mouthY + 2 - ry * 0.55, rx * 1.4, 6, 3);
        ctx.fill();
        ctx.fillStyle = '#F472B6';
        ctx.beginPath();
        ctx.ellipse(cx, mouthY + 4 + ry * 0.42, rx * 0.55, ry * 0.28, 0, 0, Math.PI * 2);
        ctx.fill();
      } else {
        // `o` shape: taller narrow rounded vowel
        const rx = 15 + e * 3;
        const ry = 22 + e * 6;
        ctx.beginPath();
        ctx.ellipse(cx, mouthY + 6, rx, ry, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
        ctx.fillStyle = '#F472B6';
        ctx.beginPath();
        ctx.ellipse(cx, mouthY + 6 + ry * 0.45, rx * 0.55, ry * 0.26, 0, 0, Math.PI * 2);
        ctx.fill();
      }
      return;
    }

    // Silent / non-speaking: clean CLOSED mouth (no dark open cavity).
    const isPainExpr = expr === 'pain';
    const isShockExpr = expr === 'wide_shock' || expr === 'shocked' || expr === 'open_gasp' || expr === 'panic';
    const isSmugExpr = expr === 'smug' || expr === 'smug_half_lid';
    const isSeriousExpr = expr === 'serious' || expr === 'angry_brow';
    const isRelievedExpr = expr === 'relieved' || expr === 'happy_arc';
    const isSmilingExpr = expr === 'calm_smile' || isRelievedExpr;

    if (expr === 'panic') {
      // Tight closed trembling mouth line (no open scream cavity while silent).
      ctx.beginPath();
      ctx.roundRect(cx - 20, mouthY - 4, 40, 16, 8);
      ctx.fillStyle = skin;
      ctx.fill();
      ctx.stroke();
      ctx.lineWidth = 5;
      ctx.beginPath();
      ctx.moveTo(cx - 10, mouthY + 4);
      ctx.lineTo(cx + 10, mouthY + 4);
      ctx.stroke();
      ctx.lineWidth = 8;
    } else if (isPainExpr) {
      // Clenched grimacing teeth pain mouth (closed jaw).
      ctx.fillStyle = '#FFFFFF';
      ctx.beginPath();
      ctx.roundRect(cx - 34, mouthY - 4, 68, 24, 10);
      ctx.fill();
      ctx.stroke();
      ctx.lineWidth = 5;
      ctx.beginPath();
      ctx.moveTo(cx - 34, mouthY + 8);
      ctx.lineTo(cx + 34, mouthY + 8);
      ctx.moveTo(cx - 12, mouthY - 4);
      ctx.lineTo(cx - 12, mouthY + 20);
      ctx.moveTo(cx + 12, mouthY - 4);
      ctx.lineTo(cx + 12, mouthY + 20);
      ctx.stroke();
      ctx.lineWidth = 8;
    } else if (isShockExpr) {
      // Closed small gasp oval (skin-filled, stroke only).
      ctx.fillStyle = skin;
      ctx.beginPath();
      ctx.ellipse(cx, mouthY + 8, 16, 20, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    } else if (expr === 'nervous_wavy') {
      ctx.beginPath();
      ctx.moveTo(cx - 28, mouthY + 6);
      ctx.quadraticCurveTo(cx - 14, mouthY - 6, cx, mouthY + 6);
      ctx.quadraticCurveTo(cx + 14, mouthY + 18, cx + 28, mouthY + 6);
      ctx.stroke();
    } else if (isSeriousExpr) {
      ctx.beginPath();
      if (expr === 'angry_brow' || pose === 'sad_slump') {
        ctx.arc(cx, mouthY + 24, 24, Math.PI * 1.2, Math.PI * 1.8);
      } else {
        ctx.moveTo(cx - 26, mouthY + 6);
        ctx.lineTo(cx + 26, mouthY + 4);
      }
      ctx.stroke();
    } else if (isSmugExpr) {
      // Asymmetrical cocky smirk.
      ctx.beginPath();
      ctx.moveTo(cx - 20, mouthY + 10);
      ctx.quadraticCurveTo(cx + 12, mouthY + 14, cx + 34, mouthY - 6);
      ctx.stroke();
    } else if (isRelievedExpr) {
      // Radiant closed smile
      ctx.fillStyle = '#FFFFFF';
      ctx.beginPath();
      ctx.arc(cx, mouthY - 4, 30, Math.PI * 0.08, Math.PI * 0.92);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    } else {
      // `calm_smile` / `speaking` / default: gentle closed smile line.
      ctx.beginPath();
      ctx.arc(cx, mouthY - 8, isSmilingExpr ? 26 : 18, Math.PI * 0.18, Math.PI * 0.82);
      ctx.stroke();
    }
  }

  /** Layer 6b: optional non-sticky face effect (sweat drops, pain stress marks). */
  private drawFaceEffectsLayer(
    ctx: CanvasRenderingContext2D,
    cx: number,
    headY: number,
    expr: ExpressionV7,
    staging: CharacterStagingV7
  ): void {
    if (staging.faceEffect === 'sweat_drop' || expr === 'nervous_wavy' || expr === 'panic') {
      const dropSides = expr === 'panic' ? [-1, 1] : [1];
      for (const ds of dropSides) {
        ctx.fillStyle = '#38BDF8';
        ctx.strokeStyle = RIG_INK_HEX;
        ctx.lineWidth = 6;
        ctx.beginPath();
        ctx.moveTo(cx + ds * 98, headY - 48);
        ctx.quadraticCurveTo(cx + ds * 116, headY - 12, cx + ds * 98, headY - 2);
        ctx.quadraticCurveTo(cx + ds * 80, headY - 12, cx + ds * 98, headY - 48);
        ctx.fill();
        ctx.stroke();
      }
    }
    if (expr === 'pain') {
      ctx.strokeStyle = '#EF4444';
      ctx.lineWidth = 7;
      for (const ds of [-1, 1]) {
        ctx.beginPath();
        ctx.moveTo(cx + ds * 150, headY - 56);
        ctx.lineTo(cx + ds * 182, headY - 76);
        ctx.moveTo(cx + ds * 158, headY - 24);
        ctx.lineTo(cx + ds * 194, headY - 30);
        ctx.stroke();
      }
    }
  }

  /** Layer 7: headgear (cap synced to palette + custom SVG override). */
  private drawHeadgearLayer(
    ctx: CanvasRenderingContext2D,
    cx: number,
    headY: number,
    headR: number,
    primary: string,
    accent: string,
    svgCache: Map<string, HTMLImageElement> | undefined
  ): void {
    const hg = (this.spec.headgear || 'none').toLowerCase();
    const eyeY = headY - 2;
    if (this.spec.customHeadgearSvg && svgCache?.has(this.spec.customHeadgearSvg)) {
      ctx.drawImage(svgCache.get(this.spec.customHeadgearSvg)!, cx - 125, headY - headR - 95, 250, 150);
    } else if (hg === 'cap') {
      ctx.fillStyle = primary;
      ctx.strokeStyle = RIG_INK_HEX;
      ctx.lineWidth = 9;
      ctx.beginPath();
      ctx.arc(cx, headY - 42, headR - 4, Math.PI, Math.PI * 2);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
      ctx.beginPath();
      ctx.ellipse(cx + 42, headY - 42, 92, 22, 0.08, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = accent;
      ctx.beginPath();
      ctx.arc(cx, headY - 94, 18, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    } else if (hg === 'hard_hat') {
      ctx.fillStyle = accent;
      ctx.strokeStyle = RIG_INK_HEX;
      ctx.lineWidth = 9;
      ctx.beginPath();
      ctx.arc(cx, headY - 38, headR + 4, Math.PI, Math.PI * 2);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
      ctx.beginPath();
      ctx.roundRect(cx - headR - 22, headY - 52, (headR + 22) * 2, 26, 12);
      ctx.fill();
      ctx.stroke();
    } else if (hg === 'crown' || hg === 'crown_turban' || hg === 'turban') {
      ctx.fillStyle = hg === 'crown' ? '#FACC15' : primary;
      ctx.strokeStyle = RIG_INK_HEX;
      ctx.lineWidth = 8;
      if (hg === 'crown') {
        ctx.beginPath();
        ctx.moveTo(cx - 92, headY - 56);
        ctx.lineTo(cx - 72, headY - 118);
        ctx.lineTo(cx - 32, headY - 80);
        ctx.lineTo(cx, headY - 134);
        ctx.lineTo(cx + 32, headY - 80);
        ctx.lineTo(cx + 72, headY - 118);
        ctx.lineTo(cx + 92, headY - 56);
        ctx.closePath();
        ctx.fill();
        ctx.stroke();
      } else {
        ctx.beginPath();
        ctx.ellipse(cx, headY - 68, 108, 36, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
      }
    } else if (hg === 'conical_hat') {
      ctx.fillStyle = '#FDE68A';
      ctx.strokeStyle = RIG_INK_HEX;
      ctx.lineWidth = 8;
      ctx.beginPath();
      ctx.moveTo(cx - 154, headY - 46);
      ctx.lineTo(cx, headY - 144);
      ctx.lineTo(cx + 154, headY - 46);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    } else if (hg === 'bowler_hat') {
      ctx.fillStyle = '#1E1B18';
      ctx.strokeStyle = RIG_INK_HEX;
      ctx.lineWidth = 9;
      ctx.beginPath();
      ctx.arc(cx, headY - 62, 96, Math.PI, Math.PI * 2);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
      ctx.beginPath();
      ctx.ellipse(cx, headY - 56, 146, 22, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    } else if (hg === 'glasses') {
      ctx.strokeStyle = RIG_INK_HEX;
      ctx.lineWidth = 8;
      ctx.strokeRect(cx - 78, eyeY - 26, 62, 48);
      ctx.strokeRect(cx + 16, eyeY - 26, 62, 48);
      ctx.beginPath();
      ctx.moveTo(cx - 16, eyeY - 4);
      ctx.lineTo(cx + 16, eyeY - 4);
      ctx.stroke();
    }
  }

  /** Layer 8: arms / expressive poses / two-hand prop actions (mood-guard aware). */
  private drawArmsLayer(
    ctx: CanvasRenderingContext2D,
    cx: number,
    shoulderY: number,
    hipY: number,
    headY: number,
    headR: number,
    sleeveColor: string,
    skin: string,
    pose: string,
    closeNeighbor: boolean,
    timeSec: number,
    beatNorm: number,
    staging: CharacterStagingV7,
    allowTwoHandAction: boolean,
    svgCache: Map<string, HTMLImageElement> | undefined
  ): void {
    const tha = staging.twoHandAction;
    const authoredPropSvg = tha?.propSvg || this.spec.heldPropSvg || null;
    const hasAuthoredProp = Boolean(authoredPropSvg && svgCache?.has(authoredPropSvg));
    const canDrawTwoHandAction = Boolean(
      tha &&
      tha.kind &&
      tha.kind !== 'none' &&
      (tha.kind === 'count_fingers' || hasAuthoredProp) &&
      allowTwoHandAction
    );
    if (tha && canDrawTwoHandAction) {
      this.drawTwoHandPropAction(ctx, cx, shoulderY, skin, tha, beatNorm, timeSec, svgCache);
    } else {
      this.drawExpressivePoseArms(
        ctx,
        cx,
        shoulderY,
        hipY,
        headY,
        headR,
        sleeveColor,
        skin,
        pose,
        closeNeighbor,
        timeSec,
        beatNorm
      );
    }
  }

  /**
   * Renders distinct articulated body poses (`idle_confident`, `point_up`, `shield_head`,
   * `cover_ears`, `panic_fall`, `hold_tablet`, `deep_breath`, mood-guard poses) + relaxed default.
   */
  private drawExpressivePoseArms(
    ctx: CanvasRenderingContext2D,
    cx: number,
    shoulderY: number,
    hipY: number,
    headY: number,
    headR: number,
    sleeveColor: string,
    skin: string,
    pose: string,
    closeNeighbor: boolean,
    timeSec: number,
    beatNorm: number
  ): void {
    const drawArmPath = (
      sx: number,
      sy: number,
      ex: number,
      ey: number,
      hx: number,
      hy: number,
      handRadius = 26
    ) => {
      ctx.strokeStyle = RIG_INK_HEX;
      ctx.lineWidth = 44;
      ctx.beginPath();
      ctx.moveTo(sx, sy);
      ctx.lineTo(ex, ey);
      ctx.lineTo(hx, hy);
      ctx.stroke();

      ctx.strokeStyle = sleeveColor;
      ctx.lineWidth = 26;
      ctx.beginPath();
      ctx.moveTo(sx, sy);
      ctx.lineTo(ex, ey);
      ctx.lineTo(hx, hy);
      ctx.stroke();

      ctx.fillStyle = skin;
      ctx.strokeStyle = RIG_INK_HEX;
      ctx.lineWidth = 9;
      ctx.beginPath();
      ctx.arc(hx, hy, handRadius, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    };

    if (pose === 'cover_ears') {
      // BOTH elbows flared wide out, BOTH hands clamped firmly over left & right ears!
      const tremble = Math.sin(timeSec * 32) * 4;
      for (const side of [-1, 1]) {
        const sx = cx + side * 96;
        const sy = shoulderY + 34;
        const ex = cx + side * 218;
        const ey = headY + 96 + tremble;
        const hx = cx + side * (headR + 8);
        const hy = headY + 14 + tremble;
        drawArmPath(sx, sy, ex, ey, hx, hy, 30);
      }
      return;
    }

    if (pose === 'shield_head') {
      // BOTH arms raised & bent sharply above skull forming a protective shield!
      for (const side of [-1, 1]) {
        const sx = cx + side * 94;
        const sy = shoulderY + 26;
        const ex = cx + side * 196;
        const ey = headY - 38;
        const hx = cx + side * 44;
        const hy = headY - headR - 18;
        drawArmPath(sx, sy, ex, ey, hx, hy, 28);
      }
      return;
    }

    if (pose === 'tense_guard') {
      // Guarded defensive stance: elbows tucked, forearms/hands raised across chest.
      const brace = Math.sin(timeSec * 3.4) * 3.2;
      for (const side of [-1, 1]) {
        drawArmPath(
          cx + side * 96,
          shoulderY + 34,
          cx + side * 134,
          shoulderY + 104,
          cx + side * 44,
          shoulderY + 82 + brace,
          26
        );
      }
      return;
    }

    if (pose === 'fear_crouch') {
      const tremble = Math.sin(timeSec * 8) * 3;
      drawArmPath(cx - 96, shoulderY + 34, cx - 82, shoulderY + 118, cx - 36, shoulderY + 146 + tremble, 25);
      drawArmPath(cx + 96, shoulderY + 34, cx + 82, shoulderY + 118, cx + 36, shoulderY + 146 - tremble, 25);
      return;
    }

    if (pose === 'sad_slump') {
      // Heavy drooping arms hanging low, hands drifting toward knees with slow sigh.
      const sigh = Math.sin(timeSec * 1.8) * 3;
      for (const side of [-1, 1]) {
        drawArmPath(
          cx + side * 96,
          shoulderY + 38,
          cx + side * 92,
          shoulderY + 148 + sigh,
          cx + side * 64,
          hipY + 56 + sigh,
          25
        );
      }
      return;
    }

    if (pose === 'angry_clench') {
      // Confrontational planted stance: elbows flared, both fists clenched at sides.
      for (const side of [-1, 1]) {
        const hx = cx + side * 150;
        const hy = shoulderY + 142;
        drawArmPath(cx + side * 96, shoulderY + 32, cx + side * 188, shoulderY + 88, hx, hy, 27);
        ctx.strokeStyle = RIG_INK_HEX;
        ctx.lineWidth = 5;
        ctx.beginPath();
        ctx.moveTo(hx - 12, hy - 4);
        ctx.lineTo(hx + 12, hy - 4);
        ctx.moveTo(hx - 10, hy + 6);
        ctx.lineTo(hx + 10, hy + 6);
        ctx.stroke();
      }
      return;
    }

    if (pose === 'explain_gesture') {
      // Calm neutral/explainer presenter: right hand open at chest height, left relaxed.
      const float = Math.sin(timeSec * 2.0) * 4;
      drawArmPath(
        cx - 96,
        shoulderY + 38,
        cx - 88 + float * 0.2,
        (shoulderY + hipY) * 0.54,
        cx - 88,
        hipY - 12,
        25
      );
      const hx = cx + 146 + float;
      const hy = shoulderY + 108 - float * 0.4;
      drawArmPath(cx + 96, shoulderY + 34, cx + 154, shoulderY + 52, hx, hy, 25);
      // Open presenting palm detail
      ctx.fillStyle = skin;
      ctx.strokeStyle = RIG_INK_HEX;
      ctx.lineWidth = 7;
      ctx.beginPath();
      ctx.ellipse(hx + 8, hy - 4, 15, 23, -0.18, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
      return;
    }

    if (pose === 'run_crouch') {
      const swing = Math.sin(timeSec * 16) * 30;
      drawArmPath(cx - 96, shoulderY + 30, cx - 156, shoulderY + 88 - swing, cx - 128, shoulderY + 138 - swing, 25);
      drawArmPath(cx + 96, shoulderY + 30, cx + 156, shoulderY + 88 + swing, cx + 128, shoulderY + 138 + swing, 25);
      return;
    }

    if (pose === 'hold_flashlight') {
      const hx = cx + 198;
      const hy = shoulderY + 66;
      drawArmPath(cx + 96, shoulderY + 34, cx + 158, shoulderY + 56, hx, hy, 24);
      ctx.save();
      ctx.globalAlpha = 0.24;
      ctx.fillStyle = '#FDE68A';
      ctx.beginPath();
      ctx.moveTo(hx + 14, hy - 14);
      ctx.lineTo(hx + 172, hy - 70);
      ctx.lineTo(hx + 172, hy + 70);
      ctx.lineTo(hx + 14, hy + 14);
      ctx.closePath();
      ctx.fill();
      ctx.restore();
      ctx.fillStyle = '#334155';
      ctx.strokeStyle = RIG_INK_HEX;
      ctx.lineWidth = 8;
      ctx.beginPath();
      ctx.roundRect(hx - 22, hy - 14, 78, 28, 10);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = '#FDE68A';
      ctx.beginPath();
      ctx.roundRect(hx + 42, hy - 10, 16, 20, 5);
      ctx.fill();
      ctx.stroke();
      return;
    }

    if (pose === 'hold_doll') {
      const dollY = shoulderY + 156;
      drawArmPath(cx - 96, shoulderY + 34, cx - 130, shoulderY + 114, cx - 66, dollY + 8, 25);
      drawArmPath(cx + 96, shoulderY + 34, cx + 130, shoulderY + 114, cx + 66, dollY + 8, 25);
      ctx.fillStyle = '#F1C7A5';
      ctx.strokeStyle = RIG_INK_HEX;
      ctx.lineWidth = 7;
      ctx.beginPath();
      ctx.arc(cx, dollY - 22, 31, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = this.spec.accentColor || '#FACC15';
      ctx.beginPath();
      ctx.roundRect(cx - 30, dollY + 8, 60, 78, 18);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = RIG_INK_HEX;
      ctx.beginPath();
      ctx.arc(cx - 10, dollY - 25, 3.5, 0, Math.PI * 2);
      ctx.arc(cx + 10, dollY - 25, 3.5, 0, Math.PI * 2);
      ctx.fill();
      return;
    }

    if (pose === 'point_up') {
      // Left hand confidently on hip; Right arm extended HIGH pointing up toward sky!
      drawArmPath(cx - 96, shoulderY + 36, cx - 178, (shoulderY + hipY) * 0.54, cx - 100, hipY - 12, 26);
      const lift = Math.sin(beatNorm * Math.PI) * 14;
      const hx = cx + 152;
      const hy = headY - 108 - lift;
      drawArmPath(cx + 96, shoulderY + 28, cx + 156, shoulderY - 70, hx, hy, 24);
      ctx.fillStyle = skin;
      ctx.strokeStyle = RIG_INK_HEX;
      ctx.lineWidth = 8;
      ctx.beginPath();
      ctx.roundRect(hx - 10, hy - 54, 20, 44, 10);
      ctx.fill();
      ctx.stroke();
      return;
    }

    if (pose === 'idle_confident') {
      // Proud hands-on-hips (akimbo) superhero/presenter stance!
      for (const side of [-1, 1]) {
        drawArmPath(
          cx + side * 96,
          shoulderY + 36,
          cx + side * 184,
          (shoulderY + hipY) * 0.54,
          cx + side * 102,
          hipY - 14,
          26
        );
      }
      return;
    }

    if (pose === 'panic_fall') {
      // Both arms flailing wildly upward & outward in free-fall!
      for (const side of [-1, 1]) {
        const flail = Math.sin(timeSec * 18 + side) * 28;
        drawArmPath(
          cx + side * 94,
          shoulderY + 24,
          cx + side * 196,
          shoulderY - 56 + flail,
          cx + side * 244,
          headY - 82 - flail,
          27
        );
      }
      return;
    }

    if (pose === 'deep_breath') {
      // Both arms flung wide & upward in joyful relief!
      const open = Math.sin(Math.min(1, beatNorm * 1.4) * Math.PI * 0.5) * 32;
      for (const side of [-1, 1]) {
        drawArmPath(
          cx + side * 96,
          shoulderY + 30,
          cx + side * (186 + open * 0.5),
          shoulderY - 24 - open * 0.4,
          cx + side * (242 + open),
          headY + 12 - open,
          27
        );
      }
      return;
    }

    if (pose === 'hold_tablet') {
      // Both hands holding a sleek glowing science tablet cleanly in front of chest!
      const tabX = cx;
      const tabY = shoulderY + 132;
      for (const side of [-1, 1]) {
        drawArmPath(
          cx + side * 96,
          shoulderY + 36,
          cx + side * 158,
          shoulderY + 114,
          tabX + side * 92,
          tabY,
          24
        );
      }
      ctx.fillStyle = '#1E293B';
      ctx.strokeStyle = RIG_INK_HEX;
      ctx.lineWidth = 8;
      ctx.beginPath();
      ctx.roundRect(tabX - 96, tabY - 66, 192, 132, 16);
      ctx.fill();
      ctx.stroke();

      ctx.fillStyle = '#0F172A';
      ctx.beginPath();
      ctx.roundRect(tabX - 82, tabY - 52, 164, 104, 10);
      ctx.fill();
      ctx.strokeStyle = '#38BDF8';
      ctx.lineWidth = 6;
      ctx.beginPath();
      ctx.moveTo(tabX - 66, tabY + 24);
      ctx.lineTo(tabX - 30, tabY - 8);
      ctx.lineTo(tabX + 4, tabY + 10);
      ctx.lineTo(tabX + 46, tabY - 28);
      ctx.lineTo(tabX + 68, tabY - 14);
      ctx.stroke();
      for (const side of [-1, 1]) {
        ctx.fillStyle = skin;
        ctx.strokeStyle = RIG_INK_HEX;
        ctx.lineWidth = 8;
        ctx.beginPath();
        ctx.arc(tabX + side * 94, tabY + 4, 22, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();
      }
      return;
    }

    // Default relaxed curved arms along sides
    const flare = closeNeighbor ? 18 : 42;
    for (const side of [-1, 1]) {
      const sx = cx + side * 94;
      const sy = shoulderY + 38;
      const hx = cx + side * (86 + flare * 0.52);
      const hy = hipY - 10;
      ctx.strokeStyle = RIG_INK_HEX;
      ctx.lineWidth = 44;
      ctx.beginPath();
      ctx.moveTo(sx, sy);
      ctx.quadraticCurveTo(sx + side * flare, (sy + hy) * 0.5, hx, hy);
      ctx.stroke();
      ctx.strokeStyle = sleeveColor;
      ctx.lineWidth = 26;
      ctx.beginPath();
      ctx.moveTo(sx, sy);
      ctx.quadraticCurveTo(sx + side * flare, (sy + hy) * 0.5, hx, hy);
      ctx.stroke();

      ctx.fillStyle = skin;
      ctx.strokeStyle = RIG_INK_HEX;
      ctx.lineWidth = 9;
      ctx.beginPath();
      ctx.arc(hx, hy + 8, 25, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    }
  }

  private drawTwoHandPropAction(
    ctx: CanvasRenderingContext2D,
    cx: number,
    shoulderY: number,
    skin: string,
    tha: NonNullable<CharacterStagingV7['twoHandAction']>,
    beatNorm: number,
    timeSec: number,
    svgCache?: Map<string, HTMLImageElement>
  ): void {
    const trig = tha.triggerNorm ?? 0.25;
    const dur = Math.max(0.1, tha.durationNorm ?? 0.55);
    const p = Math.max(0, Math.min(1, (beatNorm - trig) / dur));
    const propY = shoulderY + 128;
    const propAccent = tha.propColor || this.spec.accentColor || this.spec.primaryColor || '#1D4ED8';
    const resolvedPropSvg = tha.propSvg || this.spec.heldPropSvg || null;
    const propImg = resolvedPropSvg && svgCache?.has(resolvedPropSvg) ? svgCache.get(resolvedPropSvg)! : null;

    // Arm anchor coordinates for left & right round hands
    let lhX = cx - 96;
    let lhY = propY;
    let rhX = cx + 96;
    let rhY = propY;

    if (tha.kind === 'pass_to_character') {
      const shiftX = p * 230;
      lhX = cx - 40 + shiftX;
      rhX = cx + 60 + shiftX;
    } else if (tha.kind === 'hold_and_squeeze') {
      const sq = Math.sin(p * Math.PI) * 38;
      lhX = cx - 102 + sq;
      rhX = cx + 102 - sq;
    } else if (tha.kind === 'snap_in_half' && p >= 0.48) {
      const sep = (p - 0.48) / 0.52;
      lhX = cx - 96 - sep * 42;
      rhX = cx + 96 + sep * 42;
      lhY = propY - sep * 26;
      rhY = propY - sep * 26;
    }

    // Draw bent curved arms connecting shoulders -> hands (outer ink contour + inner sleeve fill!)
    for (const [side, hx, hy] of [
      [-1, lhX, lhY],
      [1, rhX, rhY],
    ] as const) {
      const sx = cx + side * 96;
      const sy = shoulderY + 38;
      ctx.strokeStyle = RIG_INK_HEX;
      ctx.lineWidth = 42;
      ctx.beginPath();
      ctx.moveTo(sx, sy);
      ctx.quadraticCurveTo(sx + side * 46, sy + 72, hx, hy);
      ctx.stroke();
      ctx.strokeStyle = this.spec.primaryColor || '#1D4ED8';
      ctx.lineWidth = 24;
      ctx.beginPath();
      ctx.moveTo(sx, sy);
      ctx.quadraticCurveTo(sx + side * 46, sy + 72, hx, hy);
      ctx.stroke();
    }

    // Draw the authored scene prop right between both hands (never invent a fake prop if
    // the scene did not provide propSvg / heldPropSvg).
    ctx.save();
    if (tha.kind === 'snap_in_half' && propImg) {
      if (p < 0.48) {
        // Bending under tension right before snap — use the authored prop artwork
        const bend = (p / 0.48) * 32;
        ctx.save();
        ctx.translate(cx, propY + 13);
        ctx.rotate(Math.sin((p / 0.48) * Math.PI * 2 + timeSec * 18) * 0.03);
        ctx.scale(1 + bend * 0.0015, 1 - bend * 0.004);
        ctx.drawImage(propImg, -125, -40, 250, 80);
        ctx.restore();
      } else {
        // SNAPPED IN TWO CLEAN HALVES from the authored prop artwork + impact crack burst
        const sep = (p - 0.48) / 0.52;
        for (const side of [-1, 1]) {
          ctx.save();
          ctx.translate(cx + side * (22 + sep * 48), propY - sep * 24);
          ctx.rotate(side * (0.28 + sep * 0.32));
          ctx.beginPath();
          if (side < 0) ctx.rect(-125, -40, 125, 80);
          else ctx.rect(0, -40, 125, 80);
          ctx.clip();
          ctx.drawImage(propImg, -125, -40, 250, 80);
          ctx.restore();
        }
        // Comic snap spark rays at center using the authored prop color
        ctx.strokeStyle = propAccent;
        ctx.lineWidth = 9;
        for (let r = 0; r < 6; r++) {
          const ang = (r / 6) * Math.PI * 2 + 0.3;
          ctx.beginPath();
          ctx.moveTo(cx + Math.cos(ang) * 16, propY - 12 + Math.sin(ang) * 16);
          ctx.lineTo(
            cx + Math.cos(ang) * (46 + sep * 22),
            propY - 12 + Math.sin(ang) * (46 + sep * 22)
          );
          ctx.stroke();
        }
      }
    } else if (tha.kind === 'bend_and_snap_back' && propImg) {
      const bend =
        p < 0.6
          ? Math.sin((p / 0.6) * Math.PI * 0.5) * 52
          : Math.cos(((p - 0.6) / 0.4) * Math.PI * 2.5) * 28 * (1 - p);
      ctx.save();
      ctx.translate(cx, propY + 24);
      ctx.rotate((bend / 52) * 0.16);
      ctx.drawImage(propImg, -130, -38, 260, 76);
      ctx.restore();
    } else if (tha.kind === 'present_board') {
      // Never float a bare `propLabel` when the authored board artwork is missing.
      if (propImg) {
        ctx.fillStyle = '#FFFFFF';
        ctx.strokeStyle = RIG_INK_HEX;
        ctx.lineWidth = 10;
        ctx.beginPath();
        ctx.roundRect(cx - 155, propY - 82, 310, 175, 22);
        ctx.fill();
        ctx.stroke();
        ctx.drawImage(propImg, cx - 120, propY - 62, 240, 135);
      }
    } else if (tha.kind === 'count_fingers') {
      const count = Math.max(1, Math.min(tha.countMax ?? 3, Math.ceil(beatNorm * (tha.countMax ?? 3))));
      ctx.fillStyle = propAccent;
      ctx.strokeStyle = RIG_INK_HEX;
      ctx.lineWidth = 9;
      ctx.beginPath();
      ctx.arc(cx, propY - 16, 48, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = RIG_INK_HEX;
      ctx.font = '900 56px "Arial Rounded MT Bold", Arial, sans-serif';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText(String(count), cx, propY - 12);
    } else if (propImg) {
      // `twirl_prop` | `hold_and_squeeze` | `pass_to_character`
      const midX = (lhX + rhX) / 2;
      const midY = (lhY + rhY) / 2;
      ctx.translate(midX, midY);
      if (tha.kind === 'twirl_prop') {
        ctx.rotate(timeSec * 5.2);
      } else if (tha.kind === 'hold_and_squeeze') {
        const s = 1 - Math.sin(p * Math.PI) * 0.28;
        ctx.scale(s, 1 + (1 - s) * 0.6);
      }
      ctx.drawImage(propImg, -120, -45, 240, 90);
    }
    ctx.restore();

    // Round cartoon hands grasping the prop cleanly in front!
    for (const [hx, hy] of [
      [lhX, lhY],
      [rhX, rhY],
    ]) {
      ctx.fillStyle = skin;
      ctx.strokeStyle = RIG_INK_HEX;
      ctx.lineWidth = 9;
      ctx.beginPath();
      ctx.arc(hx, hy, 28, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    }
  }
}
