/**
 * Expressive 2D-in-3D Cartoon Character Rig (`frontend/src/engine3d/CharacterRigV7.ts`).
 *
 * Authentic `video_1.mp4` style:
 *   - High-res `768×1024` transparent RGBA Canvas2D vector character on a 3D plane
 *     casting real directional shadows + soft floor contact shadow disc!
 *   - Round head, soft rosy cheeks, uniform `#18181D` ink outline, directional gaze pupils,
 *     non-sticky `faceTint` (`normal`, `pale_blue`, `sick_green`, `blush_red`).
 *   - STRICT Lip-Sync Gate: mouth ONLY opens when `isSpeaking === true` (`lipSyncTargetId === id`).
 *   - ALL 7 Two-Hand Prop Actions (`twirl_prop`, `bend_and_snap_back`, `snap_in_half`,
 *     `hold_and_squeeze`, `present_board`, `pass_to_character`, `count_fingers`).
 *   - Cap synced 100% to `primaryColor` + `accentColor` badge, with no injected channel text,
 *     `customHeadgearSvg`, `customBadgeSvg`, and `attachSlot: "seated"` + `seatbelt`.
 */

import * as THREE from 'three';
import type { CastMemberV7, CharacterStagingV7, ExpressionV7, FaceTintV7 } from './typesV7';
import { DisposableBag, INK_HEX } from './toonMaterials';

export interface CharacterRenderParamsV7 {
  staging: CharacterStagingV7;
  beatNorm: number;
  timeSec: number;
  isSpeaking: boolean;
  rmsAmplitude: number;
  closeNeighbor: boolean;
  svgCache?: Map<string, HTMLImageElement>;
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

  constructor(spec: CastMemberV7, bag: DisposableBag) {
    this.id = spec.id;
    this.spec = spec;
    this.root = new THREE.Group();
    this.root.name = `char_v7_${spec.id}`;

    this.canvas = document.createElement('canvas');
    this.canvas.width = 768;
    this.canvas.height = 1024;
    this.ctx = this.canvas.getContext('2d')!;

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

    // Grounded elliptical contact shadow disc on floor (`y = 0.015`)
    const shadowGeo = bag.trackGeometry(new THREE.CircleGeometry(0.54, 24));
    const shadowMat = bag.trackMaterial(
      new THREE.MeshBasicMaterial({
        color: 0x0f172a,
        transparent: true,
        opacity: 0.26,
        depthWrite: false,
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
   * Deterministically redraws the 2D expressive cartoon rig for the exact frame state.
   */
  renderFrame(params: CharacterRenderParamsV7): void {
    const { staging, beatNorm, timeSec, isSpeaking, rmsAmplitude, closeNeighbor, svgCache } = params;
    const ctx = this.ctx;
    const W = 768;
    const H = 1024;
    ctx.clearRect(0, 0, W, H);

    const cx = W / 2;
    const isSeated = staging.attachSlot === 'seated';
    const primary = String(staging.appearanceOverride?.primaryColor || this.spec.primaryColor || '#1D4ED8');
    const secondary = this.spec.secondaryColor || '#F8FAFC';
    const accent = this.spec.accentColor || '#FACC15';
    const tintOverride = FACE_TINT_COLORS[staging.faceTint || 'normal'];
    const skin = tintOverride || this.spec.skinTone || '#F4C9A8';
    const hairColor = this.spec.hairColor || '#1E1B18';

    const expr: ExpressionV7 = staging.expression || 'calm_smile';
    // Canonical Pose Resolver: handles ALL English/Vietnamese pose synonyms & never lets `'neutral'` mask `action`!
    const rawPose = String(staging.pose || '').toLowerCase().trim();
    const rawAct = String(staging.action || '').toLowerCase().trim();
    const combinedPose = `${rawPose !== 'neutral' && rawPose !== 'idle' ? rawPose : ''} ${rawAct !== 'neutral' && rawAct !== 'idle' ? rawAct : ''}`.trim();
    let pose = 'neutral';
    if (/(cover_ear|covering_ear|hands_on_ear|hold_ear|ear|ôm tai|bịt tai)/.test(combinedPose)) {
      pose = 'cover_ears';
    } else if (/(shield_head|shielding|protect_head|hands_on_head|cover_head|duck|cower|che đầu)/.test(combinedPose)) {
      pose = 'shield_head';
    } else if (/(panic_fall|falling|free_fall|fall|flail|arms_up|rơi|ngã)/.test(combinedPose)) {
      pose = 'panic_fall';
    } else if (/(point_up|pointing_up|point_sky|pointing|point|look_up|chỉ lên|chỉ tay)/.test(combinedPose)) {
      pose = 'point_up';
    } else if (/(hold_tablet|holding_tablet|tablet|clipboard|hold_prop|present|máy tính bảng)/.test(combinedPose)) {
      pose = 'hold_tablet';
    } else if (/(hold_flashlight|flashlight|đèn pin)/.test(combinedPose)) {
      pose = 'hold_flashlight';
    } else if (/(hold_doll|ôm búp bê|búp bê|cradle_doll)/.test(combinedPose)) {
      pose = 'hold_doll';
    } else if (/(run_crouch|running|chạy|quay đầu chạy)/.test(combinedPose)) {
      pose = 'run_crouch';
    } else if (/(fear_crouch|khụy gối|khuỵu gối|co rúm)/.test(combinedPose)) {
      pose = 'fear_crouch';
    } else if (/(deep_breath|breathing|inhale|relieved|relief|celebrat|arms_wide|thở phào|hít sâu)/.test(combinedPose)) {
      pose = 'deep_breath';
    } else if (/(idle_confident|confident|hands_on_hips|akimbo|tự tin|chống nạnh)/.test(combinedPose)) {
      pose = 'idle_confident';
    } else if (expr === 'pain') {
      pose = 'cover_ears';
    } else if (expr === 'panic') {
      pose = 'panic_fall';
    } else if (expr === 'relieved' || expr === 'happy_arc') {
      pose = 'deep_breath';
    } else if (expr === 'smug' || expr === 'smug_half_lid') {
      pose = 'idle_confident';
    }

    const isFalling = pose === 'panic_fall';
    const isRunning = pose === 'run_crouch';
    const isCrouching = pose === 'cover_ears' || pose === 'shield_head' || pose === 'fear_crouch';
    const isBreathRelief = pose === 'deep_breath';
    const isPointingUp = pose === 'point_up';

    // Expressive body motion strictly driven by physical action/pose (ZERO idle sinusoidal wobble!)
    let actionBounce =
      staging.twoHandAction && staging.twoHandAction.kind !== 'none'
        ? Math.sin(beatNorm * Math.PI * 2) * 5
        : isSpeaking
        ? Math.sin(timeSec * 12) * 3
        : 0;
    let bodyTilt = 0;
    if (isCrouching) {
      actionBounce += (pose === 'fear_crouch' ? 48 : 28) + Math.sin(timeSec * 8) * 2.2;
      bodyTilt = pose === 'shield_head' ? -0.07 : pose === 'fear_crouch' ? 0.10 : Math.sin(timeSec * 8) * 0.015;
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
    }

    ctx.save();
    if (Math.abs(bodyTilt) > 0.001) {
      ctx.translate(cx, H * 0.52);
      ctx.rotate(bodyTilt);
      ctx.translate(-cx, -H * 0.52);
    }
    ctx.translate(0, actionBounce);
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';

    const footY = 968;
    const hipY = isSeated ? 790 : 736;
    const shoulderY = isSeated ? 548 : 504;
    const headY = isSeated ? 364 : (isCrouching ? 340 : 322);
    const headR = 132;

    // 1. LEGS & SHOES (clean under-hem connection; flailing asymmetric legs during `panic_fall`!)
    ctx.strokeStyle = INK_HEX;
    ctx.lineWidth = 10;
    const legSpread = isSeated ? 54 : (isFalling ? 72 : 44);
    const shoeY = isSeated ? 905 : footY;
    for (const side of [-1, 1]) {
      const lx = cx + side * legSpread;
      const kickOffY = isFalling ? (side < 0 ? -36 + Math.sin(timeSec * 18) * 18 : -18 - Math.sin(timeSec * 18) * 18) : 0;
      const runSwing = isRunning ? Math.sin(timeSec * 16 + side * Math.PI) : 0;
      const runOffset = isRunning ? runSwing * 36 : 0;
      const kickRot = isFalling ? side * (0.28 + Math.sin(timeSec * 16) * 0.14) : isRunning ? runSwing * 0.24 : 0;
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

    // 2. TORSO (outfit is derived from the cast description and stays consistent across beats)
    const outfit = String(staging.appearanceOverride?.outfitStyle || this.spec.outfitStyle || 'casual_street').toLowerCase();
    const isAoDai = outfit === 'ao_dai';
    const isGuardUniform = outfit === 'guard_uniform';
    const isHistorical = outfit === 'historical_tunic' || outfit === 'armor_uniform';
    const torsoColor = outfit === 'lab_coat' ? '#F8FAFC' : primary;
    ctx.fillStyle = torsoColor;
    ctx.strokeStyle = INK_HEX;
    ctx.lineWidth = 10;
    ctx.beginPath();
    ctx.roundRect(cx - 104, shoulderY - 14, 208, hipY - shoulderY + (outfit === 'lab_coat' ? 56 : 34), 62);
    ctx.fill();
    ctx.stroke();

    if (isHistorical) {
      // Historical Vietnamese tunic / warrior armor sash + golden lapel trim
      const robeBottom = Math.min(footY - 110, hipY + 110);
      ctx.fillStyle = primary;
      ctx.strokeStyle = INK_HEX;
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
      ctx.strokeStyle = INK_HEX;
      ctx.lineWidth = 10;
    } else if (isAoDai) {
      // Traditional long tunic with two split front panels over visible trousers.
      const robeBottom = Math.min(footY - 118, hipY + 122);
      ctx.fillStyle = primary;
      ctx.strokeStyle = INK_HEX;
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
      ctx.strokeStyle = INK_HEX;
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
      ctx.strokeStyle = INK_HEX;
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
      ctx.strokeStyle = INK_HEX;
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
      ctx.strokeStyle = INK_HEX;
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
      ctx.strokeStyle = INK_HEX;
      ctx.lineWidth = 6;
      ctx.beginPath();
      ctx.moveTo(cx - 94, shoulderY + 8);
      ctx.lineTo(cx + 78, hipY - 2);
      ctx.moveTo(cx - 78, shoulderY - 12);
      ctx.lineTo(cx + 96, hipY - 22);
      ctx.stroke();
    }

    // 3. NECK (drawn seamlessly connecting torso -> head with zero floating gap!)
    ctx.fillStyle = skin;
    ctx.strokeStyle = INK_HEX;
    ctx.lineWidth = 10;
    ctx.beginPath();
    ctx.roundRect(cx - 26, headY + headR - 26, 52, shoulderY - (headY + headR) + 46, 16);
    ctx.fill();
    ctx.stroke();

    // Back hair layer for long hair
    const hair = (this.spec.hairStyle || 'short').toLowerCase();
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

    // Match cheek color to the current expression tint; fear removes the warm blush.
    ctx.fillStyle = staging.faceTint === 'sick_green'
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

    // 4. EXPRESSIVE EYES, BROWS & DIRECTIONAL GAZE
    const isShockExpr = expr === 'wide_shock' || expr === 'shocked' || expr === 'open_gasp' || expr === 'panic';
    const isPainExpr = expr === 'pain';
    const isSmugExpr = expr === 'smug' || expr === 'smug_half_lid';
    const isSeriousExpr = expr === 'serious' || expr === 'angry_brow';
    const isRelievedExpr = expr === 'relieved' || expr === 'happy_arc';
    const blinkCycle = (timeSec + this.id.length * 0.73) % 3.4;
    const isBlinking = blinkCycle > 3.24 && !isShockExpr && !isPainExpr;

    let gazeX = 0;
    let gazeY = 0;
    if (staging.gazeTarget === 'up' || pose === 'point_up' || pose === 'deep_breath') gazeY = -10;
    else if (staging.gazeTarget === 'down' || staging.gazeTarget === 'prop' || pose === 'hold_tablet') gazeY = 9;
    else if (staging.gazeTarget === 'left') gazeX = -9;
    else if (staging.gazeTarget === 'right') gazeX = 9;

    const eyeY = headY - 2;
    for (const side of [-1, 1]) {
      const ex = cx + side * 44;
      if (isPainExpr) {
        // Squeezed tight `> <` cartoon pain eyes!
        ctx.strokeStyle = INK_HEX;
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
      } else if (isBlinking || isRelievedExpr) {
        ctx.strokeStyle = INK_HEX;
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
        const ry = isShockExpr ? 33 : 27;
        ctx.fillStyle = '#FFFFFF';
        ctx.strokeStyle = INK_HEX;
        ctx.lineWidth = 8;
        ctx.beginPath();
        ctx.ellipse(ex, eyeY, rx, ry, 0, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();

        // Crisp dark pupil + white specular catchlight (tiny shaking pupil on shock/panic!)
        const pr = expr === 'panic' ? 6.5 : isShockExpr ? 8 : 11;
        const jitterX = expr === 'panic' ? Math.sin(timeSec * 36) * 2.5 : 0;
        ctx.fillStyle = INK_HEX;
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
          ctx.strokeStyle = INK_HEX;
          ctx.lineWidth = 7;
          ctx.beginPath();
          ctx.moveTo(ex - 24, eyeY - 8);
          ctx.lineTo(ex + 24, eyeY - 8);
          ctx.stroke();
        }
      }

      // Expressive Eyebrows
      ctx.strokeStyle = INK_HEX;
      ctx.lineWidth = 9;
      ctx.beginPath();
      const browY = eyeY - 42;
      if (isSeriousExpr || isPainExpr) {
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

    // 5. MOUTH — STRICT LIP-SYNC GATE!
    // Mouth animates ONLY if `isSpeaking === true` (`lipSyncTargetId === id`), NEVER on narrator!
    const mouthY = headY + 58;
    ctx.strokeStyle = INK_HEX;
    ctx.lineWidth = 8;
    if (isSpeaking && rmsAmplitude > 0.03) {
      const openH = Math.min(34, 10 + rmsAmplitude * 48);
      const openW = 20 + Math.sin(timeSec * 22) * 8;
      ctx.fillStyle = '#991B1B';
      ctx.beginPath();
      ctx.ellipse(cx, mouthY + 4, openW, openH * 0.55, 0, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = '#F472B6';
      ctx.beginPath();
      ctx.ellipse(cx, mouthY + openH * 0.25, openW * 0.55, openH * 0.22, 0, 0, Math.PI * 2);
      ctx.fill();
    } else {
      // Static non-lip-sync expression mouth (matches beat emotion!)
      if (expr === 'panic') {
        // Wide screaming panic mouth with teeth + tongue!
        ctx.fillStyle = '#7F1D1D';
        ctx.beginPath();
        ctx.roundRect(cx - 32, mouthY - 12, 64, 42, 18);
        ctx.fill();
        ctx.stroke();
        ctx.fillStyle = '#FFFFFF';
        ctx.fillRect(cx - 24, mouthY - 8, 48, 10);
        ctx.fillStyle = '#F472B6';
        ctx.beginPath();
        ctx.ellipse(cx, mouthY + 20, 20, 9, 0, 0, Math.PI * 2);
        ctx.fill();
      } else if (isPainExpr) {
        // Clenched grimacing teeth pain mouth!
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
        // Classic cartoon shocked O-mouth!
        ctx.fillStyle = '#7F1D1D';
        ctx.beginPath();
        ctx.ellipse(cx, mouthY + 8, 20, 25, 0, 0, Math.PI * 2);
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
        if (expr === 'angry_brow') {
          ctx.arc(cx, mouthY + 24, 24, Math.PI * 1.2, Math.PI * 1.8);
        } else {
          ctx.moveTo(cx - 26, mouthY + 6);
          ctx.lineTo(cx + 26, mouthY + 4);
        }
        ctx.stroke();
      } else if (isSmugExpr) {
        // Asymmetrical cocky smirk!
        ctx.beginPath();
        ctx.moveTo(cx - 20, mouthY + 10);
        ctx.quadraticCurveTo(cx + 12, mouthY + 14, cx + 34, mouthY - 6);
        ctx.stroke();
      } else if (isRelievedExpr) {
        // Radiant open-hearted smile
        ctx.fillStyle = '#FFFFFF';
        ctx.beginPath();
        ctx.arc(cx, mouthY - 4, 30, Math.PI * 0.08, Math.PI * 0.92);
        ctx.closePath();
        ctx.fill();
        ctx.stroke();
      } else {
        ctx.beginPath();
        ctx.arc(cx, mouthY - 8, 26, Math.PI * 0.18, Math.PI * 0.82);
        ctx.stroke();
      }
    }

    // Optional Non-Sticky Face Effect (`sweat_drop`, `panic` sweat drops, `pain` stress marks!)
    if (staging.faceEffect === 'sweat_drop' || expr === 'nervous_wavy' || expr === 'panic') {
      const dropSides = expr === 'panic' ? [-1, 1] : [1];
      for (const ds of dropSides) {
        ctx.fillStyle = '#38BDF8';
        ctx.strokeStyle = INK_HEX;
        ctx.lineWidth = 6;
        ctx.beginPath();
        ctx.moveTo(cx + ds * 98, headY - 48);
        ctx.quadraticCurveTo(cx + ds * 116, headY - 12, cx + ds * 98, headY - 2);
        ctx.quadraticCurveTo(cx + ds * 80, headY - 12, cx + ds * 98, headY - 48);
        ctx.fill();
        ctx.stroke();
      }
    }
    if (isPainExpr) {
      // Sharp stress/pain shock lines framing head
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

    // 6. HEADGEAR (Zero-Regression Rule 7.5: `cap` synced 100% to `primaryColor` + `accentColor` badge!)
    const hg = (this.spec.headgear || 'none').toLowerCase();
    if (this.spec.customHeadgearSvg && svgCache?.has(this.spec.customHeadgearSvg)) {
      ctx.drawImage(svgCache.get(this.spec.customHeadgearSvg)!, cx - 125, headY - headR - 95, 250, 150);
    } else if (hg === 'cap') {
      ctx.fillStyle = primary;
      ctx.strokeStyle = INK_HEX;
      ctx.lineWidth = 9;
      ctx.beginPath();
      ctx.arc(cx, headY - 42, headR - 4, Math.PI, Math.PI * 2);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
      // Visor brim
      ctx.beginPath();
      ctx.ellipse(cx + 42, headY - 42, 92, 22, 0.08, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
      // Accent badge
      ctx.fillStyle = accent;
      ctx.beginPath();
      ctx.arc(cx, headY - 94, 18, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    } else if (hg === 'hard_hat') {
      ctx.fillStyle = accent;
      ctx.strokeStyle = INK_HEX;
      ctx.lineWidth = 9;
      ctx.beginPath();
      ctx.arc(cx, headY - 38, headR + 4, Math.PI, Math.PI * 2);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
      // Hard hat brim & center rib
      ctx.beginPath();
      ctx.roundRect(cx - headR - 22, headY - 52, (headR + 22) * 2, 26, 12);
      ctx.fill();
      ctx.stroke();
    } else if (hg === 'crown' || hg === 'crown_turban' || hg === 'turban') {
      ctx.fillStyle = hg === 'crown' ? '#FACC15' : primary;
      ctx.strokeStyle = INK_HEX;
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
      ctx.strokeStyle = INK_HEX;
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
      ctx.strokeStyle = INK_HEX;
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
      ctx.strokeStyle = INK_HEX;
      ctx.lineWidth = 8;
      ctx.strokeRect(cx - 78, eyeY - 26, 62, 48);
      ctx.strokeRect(cx + 16, eyeY - 26, 62, 48);
      ctx.beginPath();
      ctx.moveTo(cx - 16, eyeY - 4);
      ctx.lineTo(cx + 16, eyeY - 4);
      ctx.stroke();
    }

    // 7. ARMS + EXPRESSIVE BODY POSES + ALL 7 TWO-HAND PROP ACTIONS (`twoHandAction`)
    const tha = staging.twoHandAction;
    const sleeveColor = outfit === 'lab_coat' ? '#F8FAFC' : primary;
    if (tha && tha.kind && tha.kind !== 'none') {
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

    ctx.restore();
    this.texture.needsUpdate = true;
  }

  /**
   * Renders 7 distinct, unmistakable articulated body poses (`idle_confident`, `point_up`,
   * `shield_head`, `cover_ears`, `panic_fall`, `hold_tablet`, `deep_breath`) + relaxed default!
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
      ctx.strokeStyle = INK_HEX;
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
      ctx.strokeStyle = INK_HEX;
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
      // BOTH arms raised & bent sharply above skull forming a protective UV/debris shield!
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

    if (pose === 'fear_crouch') {
      const tremble = Math.sin(timeSec * 8) * 3;
      drawArmPath(cx - 96, shoulderY + 34, cx - 82, shoulderY + 118, cx - 36, shoulderY + 146 + tremble, 25);
      drawArmPath(cx + 96, shoulderY + 34, cx + 82, shoulderY + 118, cx + 36, shoulderY + 146 - tremble, 25);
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
      ctx.strokeStyle = INK_HEX;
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
      ctx.strokeStyle = INK_HEX;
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
      ctx.fillStyle = INK_HEX;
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
      // Distinct upward pointing cartoon index finger!
      ctx.fillStyle = skin;
      ctx.strokeStyle = INK_HEX;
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
      // Crisp illustrated cartoon science tablet
      ctx.fillStyle = '#1E293B';
      ctx.strokeStyle = INK_HEX;
      ctx.lineWidth = 8;
      ctx.beginPath();
      ctx.roundRect(tabX - 96, tabY - 66, 192, 132, 16);
      ctx.fill();
      ctx.stroke();

      ctx.fillStyle = '#0F172A';
      ctx.beginPath();
      ctx.roundRect(tabX - 82, tabY - 52, 164, 104, 10);
      ctx.fill();
      // Glowing cyan chart line on tablet screen
      ctx.strokeStyle = '#38BDF8';
      ctx.lineWidth = 6;
      ctx.beginPath();
      ctx.moveTo(tabX - 66, tabY + 24);
      ctx.lineTo(tabX - 30, tabY - 8);
      ctx.lineTo(tabX + 4, tabY + 10);
      ctx.lineTo(tabX + 46, tabY - 28);
      ctx.lineTo(tabX + 68, tabY - 14);
      ctx.stroke();
      // Re-draw rounded thumbs gripping tablet edges
      for (const side of [-1, 1]) {
        ctx.fillStyle = skin;
        ctx.strokeStyle = INK_HEX;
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
      ctx.strokeStyle = INK_HEX;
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
      ctx.strokeStyle = INK_HEX;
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
    const propColor = tha.propColor || '#FACC15';
    const propImg = tha.propSvg && svgCache?.has(tha.propSvg) ? svgCache.get(tha.propSvg)! : null;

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
      ctx.strokeStyle = INK_HEX;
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

    // Draw the interactive prop right between both hands!
    ctx.save();
    if (tha.kind === 'snap_in_half') {
      if (p < 0.48) {
        // Bending under tension right before snap
        const bend = (p / 0.48) * 32;
        ctx.strokeStyle = INK_HEX;
        ctx.lineWidth = 10;
        ctx.fillStyle = propColor;
        ctx.beginPath();
        ctx.moveTo(cx - 125, propY + bend * 0.4);
        ctx.quadraticCurveTo(cx, propY - bend, cx + 125, propY + bend * 0.4);
        ctx.lineTo(cx + 125, propY + 26 + bend * 0.4);
        ctx.quadraticCurveTo(cx, propY + 26 - bend, cx - 125, propY + 26 + bend * 0.4);
        ctx.closePath();
        ctx.fill();
        ctx.stroke();
      } else {
        // SNAPPED IN TWO CLEAN HALVES + yellow impact crack burst!
        const sep = (p - 0.48) / 0.52;
        for (const side of [-1, 1]) {
          ctx.save();
          ctx.translate(cx + side * (22 + sep * 48), propY - sep * 24);
          ctx.rotate(side * (0.28 + sep * 0.32));
          ctx.fillStyle = propColor;
          ctx.strokeStyle = INK_HEX;
          ctx.lineWidth = 9;
          ctx.beginPath();
          ctx.roundRect(side < 0 ? -115 : 0, -14, 115, 28, 6);
          ctx.fill();
          ctx.stroke();
          ctx.restore();
        }
        // Comic yellow snap spark rays at center!
        ctx.strokeStyle = '#FACC15';
        ctx.lineWidth = 9;
        for (let r = 0; r < 6; r++) {
          const ang = (r / 6) * Math.PI * 2 + 0.3;
          ctx.beginPath();
          ctx.moveTo(cx + Math.cos(ang) * 16, propY - 12 + Math.sin(ang) * 16);
          ctx.lineTo(cx + Math.cos(ang) * (46 + sep * 22), propY - 12 + Math.sin(ang) * (46 + sep * 22));
          ctx.stroke();
        }
      }
    } else if (tha.kind === 'bend_and_snap_back') {
      const bend = p < 0.6 ? Math.sin((p / 0.6) * Math.PI * 0.5) * 52 : Math.cos(((p - 0.6) / 0.4) * Math.PI * 2.5) * 28 * (1 - p);
      ctx.strokeStyle = INK_HEX;
      ctx.lineWidth = 10;
      ctx.fillStyle = propColor;
      ctx.beginPath();
      ctx.moveTo(cx - 130, propY + 12);
      ctx.quadraticCurveTo(cx, propY - bend, cx + 130, propY + 12);
      ctx.lineTo(cx + 130, propY + 38);
      ctx.quadraticCurveTo(cx, propY + 26 - bend, cx - 130, propY + 38);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    } else if (tha.kind === 'present_board') {
      ctx.fillStyle = '#FFFFFF';
      ctx.strokeStyle = INK_HEX;
      ctx.lineWidth = 10;
      ctx.beginPath();
      ctx.roundRect(cx - 155, propY - 82, 310, 175, 22);
      ctx.fill();
      ctx.stroke();
      if (propImg) {
        ctx.drawImage(propImg, cx - 120, propY - 62, 240, 135);
      } else {
        ctx.strokeStyle = '#94A3B8';
        ctx.lineWidth = 8;
        ctx.beginPath();
        ctx.moveTo(cx - 96, propY - 28);
        ctx.lineTo(cx + 72, propY - 28);
        ctx.moveTo(cx - 96, propY + 8);
        ctx.lineTo(cx + 48, propY + 8);
        ctx.moveTo(cx - 96, propY + 44);
        ctx.lineTo(cx + 88, propY + 44);
        ctx.stroke();
      }
    } else if (tha.kind === 'count_fingers') {
      const count = Math.max(1, Math.min(tha.countMax ?? 3, Math.ceil(beatNorm * (tha.countMax ?? 3))));
      ctx.fillStyle = '#FACC15';
      ctx.strokeStyle = INK_HEX;
      ctx.lineWidth = 9;
      ctx.beginPath();
      ctx.arc(cx, propY - 16, 48, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = INK_HEX;
      ctx.font = '900 56px "Arial Rounded MT Bold", Arial, sans-serif';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText(String(count), cx, propY - 12);
    } else {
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
      if (propImg) {
        ctx.drawImage(propImg, -120, -45, 240, 90);
      } else {
        ctx.fillStyle = propColor;
        ctx.strokeStyle = INK_HEX;
        ctx.lineWidth = 9;
        ctx.beginPath();
        ctx.roundRect(-115, -22, 230, 44, 14);
        ctx.fill();
        ctx.stroke();
      }
    }
    ctx.restore();

    // Round cartoon hands grasping the prop cleanly in front!
    for (const [hx, hy] of [
      [lhX, lhY],
      [rhX, rhY],
    ]) {
      ctx.fillStyle = skin;
      ctx.strokeStyle = INK_HEX;
      ctx.lineWidth = 9;
      ctx.beginPath();
      ctx.arc(hx, hy, 28, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    }
  }
}
