import * as THREE from 'three';
import type { StoryboardV2, VisualBeatV2 } from '../schema/storyboardV2';
import type { WorldBuilder } from './WorldBuilder';

/**
 * Engine V2 Continuous Multi-Zone Camera Director (`src/engine/CameraDirector.ts`)
 *
 * Delivers Rick Clips' signature continuous camera storytelling across a Persistent Shared 3D World:
 *  - `smooth_fly_pan`: Cubic Bezier spline flight linking the end of beat N-1 smoothly to beat N
 *    across spatial `worldOffset` zones (NEVER PowerPoint hard cuts!).
 *  - `dolly_through`: Accelerating forward push through doorways/windshields into interior zones.
 *  - `whip_pan`: Rapid S-curve rotational pan (`~0.24s`) outputting `whipBlurAmount` (`0..1`).
 *  - `tracking_follow`: Dynamic lateral/forward follow beside moving cars or walking characters.
 *  - `punch_zoom`: Snappy FOV punch + damped micro-shake at dramatic beats.
 *
 * Strictly calibrated for `9:16` vertical Shorts (`1080×1920`):
 *  - Characters & focal props stay safely inside central 65% width and upper-middle 60% height,
 *    leaving the lower caption safe zone (`y ≈ 80%`) completely clear of faces!
 */

export interface CameraPoseV2 {
  position: THREE.Vector3;
  target: THREE.Vector3;
  fov: number;
  roll: number;
}

export interface CameraEvalResultV2 {
  pose: CameraPoseV2;
  whipBlurAmount: number; // 0..1 during whip_pan transition
  panOffsetPx: { x: number; y: number }; // V4.6 Multi-layer parallax pan offset
  zoomFactor: number; // V4.2/V4.6 Parallax zoom factor (1.0..1.55)
  dofStrength: number; // V4.5 Depth of Field strength (0..1) on closeups / rack_focus
  activeShotStyle: string; // V5 Real Cinematic Shot Style (`spotlight_dramatic`, `split_screen_vs`, `freeze_intro`, `crash_zoom`, ...)
}

function easeInOutCubic(t: number): number {
  const u = Math.max(0, Math.min(1, t));
  return u < 0.5 ? 4 * u * u * u : 1 - Math.pow(-2 * u + 2, 3) / 2;
}

function easeOutCubic(t: number): number {
  const u = Math.max(0, Math.min(1, t));
  return 1 - Math.pow(1 - u, 3);
}

function easeOutBack(t: number): number {
  const u = Math.max(0, Math.min(1, t));
  const c1 = 1.45;
  const c3 = c1 + 1;
  return 1 + c3 * Math.pow(u - 1, 3) + c1 * Math.pow(u - 1, 2);
}

function easeOutQuart(t: number): number {
  const u = Math.max(0, Math.min(1, t));
  return 1 - Math.pow(1 - u, 4);
}

function evalCubicBezierVec3(
  p0: THREE.Vector3,
  p1: THREE.Vector3,
  p2: THREE.Vector3,
  p3: THREE.Vector3,
  t: number
): THREE.Vector3 {
  const u = 1 - t;
  const tt = t * t;
  const uu = u * u;
  const uuu = uu * u;
  const ttt = tt * t;
  return new THREE.Vector3(
    uuu * p0.x + 3 * uu * t * p1.x + 3 * u * tt * p2.x + ttt * p3.x,
    uuu * p0.y + 3 * uu * t * p1.y + 3 * u * tt * p2.y + ttt * p3.y,
    uuu * p0.z + 3 * uu * t * p1.z + 3 * u * tt * p2.z + ttt * p3.z
  );
}

export class CameraDirector {
  /**
   * Resolves the canonical hero focal point & character anchor for a beat inside its 3D spatial zone.
   */
  public resolveBeatFocusAnchor(
    beat: VisualBeatV2,
    world: WorldBuilder
  ): { primaryAnchor: THREE.Vector3; secondaryAnchor: THREE.Vector3 | null; isPropFocus: boolean } {
    const zOff = world.getZoneWorldOffset(beat.zoneId);
    const cam = beat.camera;
    const staging = beat.staging || [];
    const isDialogueBeat = beat.speech?.mode === 'dialogue' && Boolean(beat.speech?.lipSyncTargetId);
    const focusId = cam.focusTargetId ? String(cam.focusTargetId).trim() : '';

    const toCharAnchor = (st: (typeof staging)[number]): THREE.Vector3 => {
      const tr = world.getAttachmentTransform(beat.zoneId, st.attachedTo, st.attachSlot, st.localPos);
      const eyeYOffset =
        st.attachSlot === 'driver_seat' || st.attachSlot === 'passenger_seat'
          ? 1.18
          : st.attachSlot === 'sitting_chair' || st.action === 'sit'
            ? 1.32
            : 1.48;
      return new THREE.Vector3(tr.worldPos.x, tr.worldPos.y + eyeYOffset, tr.worldPos.z);
    };

    // 1. ENGINE V3 STRICT `camera.focusTargetId` LOCK:
    //    ALWAYS compute exact world coords of the explicitly named character OR prop first
    //    (NEVER silently fallback to `cast[0]` / `staging[0]` when another character or prop is targeted!).
    if (focusId) {
      const matchedChar = staging.find((st) => st.characterId === focusId);
      if (matchedChar) {
        const primary = toCharAnchor(matchedChar);
        const otherChar = staging.find((st) => st.characterId !== focusId);
        const secondary = otherChar ? toCharAnchor(otherChar) : null;
        return { primaryAnchor: primary, secondaryAnchor: secondary, isPropFocus: false };
      }

      // Check if `focusTargetId` points to ANY Zone Prop:
      // V5 Joint Auto-Framing Law: whenever the beat ALSO has staged character(s) AND `framing !== 'macro_prop'`,
      // ALWAYS frame BOTH the hero character(s) AND the focal prop together (NEVER push the main character off-screen!)
      const propPos = world.getPropWorldPosition(focusId);
      if (propPos && (cam.framing === 'macro_prop' || !isDialogueBeat)) {
        if (staging.length > 0 && cam.framing !== 'macro_prop') {
          const heroChar = toCharAnchor(staging[0]);
          const propDepth = world.getPropLayerDepth(focusId);
          const blend = propDepth === 'back' ? 0.34 : 0.44;
          const jointCenter = heroChar.clone().lerp(propPos, blend);
          return { primaryAnchor: jointCenter, secondaryAnchor: propPos, isPropFocus: false };
        }
        return { primaryAnchor: propPos, secondaryAnchor: null, isPropFocus: true };
      }
    }

    // 2. Character staging anchors (prefer active speaking character during dialogue!)
    if (staging.length > 0) {
      const ordered = isDialogueBeat
        ? [...staging].sort((a, b) =>
            a.characterId === beat.speech.lipSyncTargetId
              ? -1
              : b.characterId === beat.speech.lipSyncTargetId
                ? 1
                : 0
          )
        : staging;
      const primary = toCharAnchor(ordered[0]);
      const secondary = ordered.length > 1 ? toCharAnchor(ordered[1]) : null;
      return { primaryAnchor: primary, secondaryAnchor: secondary, isPropFocus: false };
    }

    // 3. Pure environmental wide establishing shot centered on the zone
    return {
      primaryAnchor: new THREE.Vector3(zOff.x, zOff.y + 1.65, zOff.z - 1.2),
      secondaryAnchor: null,
      isPropFocus: false,
    };
  }

  /**
   * Computes a beat's internal camera trajectory at normalized progress `u` in `[0..1]`,
   * strictly respecting `9:16` vertical framing safe zones.
   */
  public computeLocalBeatPose(
    beat: VisualBeatV2,
    u: number,
    world: WorldBuilder
  ): CameraPoseV2 {
    // V4.2 Nonlinear Ease-Out-Cubic for brisk decisive motion that settles smoothly!
    const eu = easeOutCubic(u);
    const cam = beat.camera;
    const framing = cam.framing || 'medium_chest';
    const move = cam.moveType || 'smooth_fly_pan';
    const shotStyle = cam.shotStyle || (move === 'crash_zoom' || move === 'rack_focus' || move === 'dramatic_reveal' || move === 'over_the_shoulder' ? move : 'standard');
    const flip = beat.beatIndex % 2 === 0 ? 1 : -1;

    const { primaryAnchor, secondaryAnchor, isPropFocus } = this.resolveBeatFocusAnchor(beat, world);
    const stagedList = beat.staging || [];
    const allCharAnchors = stagedList.map((st) => {
      const tr = world.getAttachmentTransform(beat.zoneId, st.attachedTo, st.attachSlot, st.localPos);
      return new THREE.Vector3(tr.worldPos.x, tr.worldPos.y + 1.48, tr.worldPos.z);
    });
    // Include V4.2 `crowdGroups` horizontal extent in Auto-Framing so full crowds stay inside 9:16 frame!
    if (beat.crowdGroups && beat.crowdGroups.length > 0 && framing !== 'closeup_face' && framing !== 'extreme_eyes') {
      const zOff = world.getZoneWorldOffset(beat.zoneId);
      for (const cg of beat.crowdGroups) {
        const ax = zOff.x + (cg.anchorPos?.[0] ?? 0.6);
        const az = zOff.z + (cg.anchorPos?.[2] ?? -0.4);
        const halfSpread = Math.min(1.45, Math.max(0.55, cg.count * 0.24));
        allCharAnchors.push(new THREE.Vector3(ax - halfSpread, zOff.y + 1.42, az));
        allCharAnchors.push(new THREE.Vector3(ax + halfSpread, zOff.y + 1.42, az));
      }
    }
    const hasTwo = allCharAnchors.length >= 2 || secondaryAnchor !== null;
    let minX = primaryAnchor.x;
    let maxX = primaryAnchor.x;
    let sumZ = primaryAnchor.z;
    if (allCharAnchors.length >= 2) {
      minX = Math.min(...allCharAnchors.map((a) => a.x));
      maxX = Math.max(...allCharAnchors.map((a) => a.x));
      sumZ = allCharAnchors.reduce((acc, a) => acc + a.z, 0) / allCharAnchors.length;
    } else if (secondaryAnchor) {
      minX = Math.min(primaryAnchor.x, secondaryAnchor.x);
      maxX = Math.max(primaryAnchor.x, secondaryAnchor.x);
      sumZ = primaryAnchor.z * 0.55 + secondaryAnchor.z * 0.45;
    }
    const groupSpanX = Math.max(0, maxX - minX);
    const midX = hasTwo ? (minX + maxX) * 0.5 : primaryAnchor.x;
    const midZ = hasTwo ? sumZ : primaryAnchor.z;
    const midY = primaryAnchor.y;

    // V4 Smart Auto-Framing helper: ensures ALL staged characters fit inside x ∈ [12%, 88%] of 9:16 frame!
    const computeSafeMultiCharRadius = (baseRadius: number, fovDeg: number): number => {
      if (!hasTwo || groupSpanX < 0.25) return baseRadius;
      const halfVFovRad = THREE.MathUtils.degToRad(fovDeg * 0.5);
      const halfHFovTan = Math.tan(halfVFovRad) * (9 / 16);
      // Add 0.48m shoulder margin per side and clamp within 76% usable frame width (12%..88%)
      const requiredHalfWorldW = groupSpanX * 0.5 + 0.52;
      const neededDist = requiredHalfWorldW / Math.max(0.12, halfHFovTan * 0.76);
      return Math.max(baseRadius, Math.min(7.8, neededDist));
    };

    const isDialogueBeat = beat.speech?.mode === 'dialogue' && Boolean(beat.speech?.lipSyncTargetId);
    const st0 =
      (cam.focusTargetId
        ? beat.staging?.find((s) => s.characterId === cam.focusTargetId)
        : undefined) || beat.staging?.[0];
    const isCarSeated = Boolean(st0 && (st0.attachSlot === 'driver_seat' || st0.attachSlot === 'passenger_seat'));
    const isBehindDesk = Boolean(st0 && st0.attachSlot === 'behind_desk');

    // Enforce diverse camera angles + V6 Intimate Dialogue Framing:
    // When `mode === 'dialogue'` with 2 staged characters, automatically favor intimate
    // `over_shoulder` / compact `medium_chest` framing biased toward the speaking character
    // instead of distant empty-stage wide shots!
    const angleVarietyBias = ((beat.beatIndex % 3) - 1) * 0.14;
    const effectiveFraming =
      isDialogueBeat && framing === 'wide_establishing'
        ? hasTwo
          ? 'over_shoulder'
          : 'medium_chest'
        : framing;

    const pos = new THREE.Vector3();
    const target = new THREE.Vector3();
    let fov = cam.fov ?? 42;
    let roll = THREE.MathUtils.degToRad(cam.dutchDeg ?? 0);

    if (isCarSeated && !isPropFocus && effectiveFraming !== 'wide_establishing') {
      // Unobstructed front-windshield framing for seated car characters:
      const isTight = effectiveFraming === 'extreme_eyes' || effectiveFraming === 'closeup_face' || isDialogueBeat;
      const ang = (isTight ? -0.04 + 0.08 * eu : -0.07 + 0.14 * eu) * flip;
      const radius = isTight ? 2.85 - 0.16 * eu : 3.45 - 0.24 * eu;
      pos.set(
        primaryAnchor.x + Math.sin(ang) * radius,
        primaryAnchor.y + (isTight ? 0.14 : 0.22) - 0.04 * eu,
        primaryAnchor.z + Math.cos(ang) * radius
      );
      target.set(primaryAnchor.x, primaryAnchor.y - (isTight ? 0.08 : 0.14), primaryAnchor.z);
      fov = effectiveFraming === 'extreme_eyes' ? 24.5 - 1.5 * eu : isTight ? 29.0 - 1.8 * eu : 36.5 - 1.8 * eu;
      if (effectiveFraming === 'dutch_tilt') {
        roll = (flip > 0 ? 1 : -1) * THREE.MathUtils.degToRad(6.0);
      }
    } else if (isPropFocus) {
      // Safe 9:16 macro framing
      const ang = (-0.09 + 0.18 * eu) * flip;
      const radius = 3.6 - 0.3 * eu;
      pos.set(
        primaryAnchor.x + Math.sin(ang) * radius,
        primaryAnchor.y + 0.18 - 0.06 * eu,
        primaryAnchor.z + Math.cos(ang) * radius
      );
      target.set(primaryAnchor.x, primaryAnchor.y - 0.04, primaryAnchor.z);
      fov = 42.0 - 1.8 * eu;
    } else if (effectiveFraming === 'wide_establishing') {
      const zOff = world.getZoneWorldOffset(beat.zoneId);
      const ang = (-0.14 + 0.28 * eu) * flip + angleVarietyBias * 0.45;
      fov = 47.0 - 1.8 * eu;
      const baseR = move === 'tracking_follow' ? 6.1 - 0.5 * eu : 6.7 - 0.7 * eu;
      const radius = computeSafeMultiCharRadius(baseR, fov);
      const anchorX = hasTwo ? midX * 0.5 + zOff.x * 0.5 : zOff.x;
      pos.set(
        anchorX + Math.sin(ang) * radius,
        zOff.y + 2.38 - 0.26 * eu,
        zOff.z + Math.cos(ang) * radius + 1.0
      );
      target.set(anchorX, zOff.y + 1.42, zOff.z - 1.0);
    } else if (effectiveFraming === 'extreme_eyes') {
      const ang = (-0.05 + 0.1 * eu) * flip;
      const radius = (isBehindDesk ? 2.55 : 1.78) - 0.12 * eu;
      pos.set(
        primaryAnchor.x + Math.sin(ang) * radius,
        primaryAnchor.y + (isBehindDesk ? 0.18 : 0.14),
        primaryAnchor.z + Math.cos(ang) * radius
      );
      target.set(primaryAnchor.x, primaryAnchor.y + 0.06, primaryAnchor.z);
      fov = (isBehindDesk ? 23.0 : 32.0) - 1.5 * eu;
    } else if (effectiveFraming === 'closeup_face') {
      // V4 Head-Shoulder Safe Close-Up: centered squarely on focusTargetId with full hat/crown headroom!
      const ang = (-0.07 + 0.14 * eu) * flip + angleVarietyBias * 0.35;
      const radius = (isBehindDesk ? 2.75 : 2.32) - 0.16 * eu;
      pos.set(
        primaryAnchor.x + Math.sin(ang) * radius,
        primaryAnchor.y + (isBehindDesk ? 0.16 : 0.10),
        primaryAnchor.z + Math.cos(ang) * radius
      );
      target.set(primaryAnchor.x, primaryAnchor.y - 0.04, primaryAnchor.z);
      fov = (isBehindDesk ? 31.5 : 38.5) - 1.6 * eu;
    } else if (effectiveFraming === 'over_shoulder' && hasTwo) {
      // V6 Dialogue Two-Shot / OTS: crisp close-medium framing biased toward active speaker!
      const focusBiasX = isDialogueBeat ? primaryAnchor.x * 0.65 + midX * 0.35 : midX;
      fov = (isDialogueBeat ? 37.5 : 41.5) - 1.5 * eu;
      const radius = computeSafeMultiCharRadius((isDialogueBeat ? 2.95 : 3.35) - 0.18 * eu, fov);
      pos.set(
        focusBiasX + (flip > 0 ? 0.34 : -0.34) + 0.10 * eu * flip,
        midY + 0.08 - 0.04 * eu,
        midZ + radius
      );
      target.set(focusBiasX, midY - 0.10, midZ);
    } else if (effectiveFraming === 'low_angle_hero') {
      const ang = (-0.10 + 0.20 * eu) * flip + angleVarietyBias * 0.45;
      fov = 42.0 - 1.8 * eu;
      const radius = computeSafeMultiCharRadius((hasTwo ? 3.85 : isBehindDesk ? 3.15 : 2.9) - 0.22 * eu, fov);
      pos.set(midX + Math.sin(ang) * radius, midY - (isBehindDesk ? 0.10 : 0.38), midZ + Math.cos(ang) * radius);
      target.set(midX, midY - 0.04, midZ);
    } else if (effectiveFraming === 'dutch_tilt') {
      roll = (flip > 0 ? 1 : -1) * THREE.MathUtils.degToRad(6.2);
      const ang = (-0.10 + 0.20 * eu) * flip + angleVarietyBias * 0.35;
      fov = 40.5 - 1.8 * eu;
      const radius = computeSafeMultiCharRadius((hasTwo ? 3.75 : 2.85) - 0.22 * eu, fov);
      pos.set(midX + Math.sin(ang) * radius, midY + (isBehindDesk ? 0.12 : 0.0), midZ + Math.cos(ang) * radius);
      target.set(midX, midY - 0.10, midZ);
    } else {
      // `medium_chest` with V4 Auto-Framing: ALL staged characters guaranteed inside x ∈ [12%, 88%]!
      const ang = (hasTwo ? -0.08 + 0.16 * eu : -0.11 + 0.22 * eu) * flip + angleVarietyBias * 0.7;
      fov = (hasTwo ? 43.0 : 39.5) - 1.6 * eu;
      const baseR = (hasTwo ? 3.75 : isBehindDesk ? 3.0 : 2.85) - 0.22 * eu;
      const radius = computeSafeMultiCharRadius(baseR, fov);
      pos.set(
        midX + Math.sin(ang) * radius,
        midY + (isBehindDesk ? 0.12 : 0.06) - 0.04 * eu,
        midZ + Math.cos(ang) * radius
      );
      target.set(midX, midY - 0.12, midZ);
    }

    // Honor optional explicit `camera.localOffset` nudge if provided
    if (cam.localOffset) {
      pos.x += cam.localOffset[0];
      pos.y += cam.localOffset[1];
      pos.z += cam.localOffset[2];
    }

    // Wall-Avoidance Clamp: keep camera safely inside the zone's horizontal bounds so it NEVER clips side walls!
    const zOffClamp = world.getZoneWorldOffset(beat.zoneId);
    pos.x = THREE.MathUtils.clamp(pos.x, zOffClamp.x - 4.4, zOffClamp.x + 4.4);
    pos.y = Math.max(zOffClamp.y + 0.72, pos.y);

    // Extra tracking lateral glide during `tracking_follow`
    if (move === 'tracking_follow') {
      pos.x += (eu - 0.5) * 0.85 * flip;
    }

    // V4.2 Special Shot Styles (`dramatic_reveal`, `over_the_shoulder`, `dutch_tension`)
    if (shotStyle === 'dramatic_reveal') {
      const rev = easeOutBack(Math.min(1, u * 1.15));
      pos.y += (1 - rev) * -0.42;
      pos.z += rev * 0.65;
      fov = Math.min(54, fov + rev * 4.5);
    } else if (shotStyle === 'over_the_shoulder') {
      pos.x += flip * 0.48;
      pos.y += 0.14;
      fov = Math.max(30, fov - 2.2);
    } else if (shotStyle === 'dutch_tension') {
      roll = (flip > 0 ? 1 : -1) * THREE.MathUtils.degToRad(7.4);
    }

    return { position: pos, target, fov, roll };
  }

  /**
   * Evaluates the continuous cross-beat camera pose at `(storyboard, activeBeat, beatLocalSec, globalSec)`,
   * smoothly interpolating from beat N-1's end pose into beat N using Bezier fly-pan, dolly-through, or whip-pan!
   */
  public evaluateCamera(
    storyboard: StoryboardV2,
    beat: VisualBeatV2,
    beatLocalSec: number,
    globalSec: number,
    world: WorldBuilder,
    camera: THREE.PerspectiveCamera
  ): CameraEvalResultV2 {
    const u = beat.durationSec > 0 ? Math.max(0, Math.min(1, beatLocalSec / beat.durationSec)) : 0;
    const currPose = this.computeLocalBeatPose(beat, u, world);
    const move = beat.camera.moveType || 'smooth_fly_pan';
    const transDur = Math.max(0.12, Math.min(beat.durationSec * 0.55, beat.camera.transitionDurationSec ?? 0.45));

    let finalPos = currPose.position.clone();
    let finalTarget = currPose.target.clone();
    let finalFov = currPose.fov;
    let finalRoll = currPose.roll;
    let whipBlurAmount = 0;

    // Seamless cross-beat camera transition WITH HARD ANTI-VOID GUARD!
    if (beat.beatIndex > 0) {
      const prevBeat = storyboard.beats[beat.beatIndex - 1];
      const prevEnd = this.computeLocalBeatPose(prevBeat, 1.0, world);
      const dist = prevEnd.position.distanceTo(currPose.position);
      const isSeparatedZoneCut = prevBeat.zoneId !== beat.zoneId || dist > 14.0;

      if (isSeparatedZoneCut) {
        // NEVER fly through empty void between separated spatial zones!
        // Execute a crisp 0.18s in-zone whip-pan match-cut (swivel out -> cut at blur peak -> settle in)!
        const whipDur = Math.min(0.18, beat.durationSec * 0.22);
        if (beatLocalSec < whipDur) {
          const rawT = beatLocalSec / Math.max(0.05, whipDur);
          whipBlurAmount = Math.sin(rawT * Math.PI) * 0.9;
          if (rawT < 0.5) {
            // First 90ms: stay inside prevZone and whip laterally out
            const outE = easeInOutCubic(rawT * 2);
            finalPos.copy(prevEnd.position);
            finalTarget.copy(prevEnd.target);
            finalTarget.x += outE * 2.4;
            finalFov = prevEnd.fov + outE * 4.5;
            finalRoll = prevEnd.roll;
          } else {
            // Second 90ms: match-cut cleanly inside new zone and whip-settle onto subject!
            const inE = easeOutQuart((rawT - 0.5) * 2);
            finalPos.copy(currPose.position);
            finalTarget.copy(currPose.target);
            finalTarget.x -= (1 - inE) * 2.2;
            finalFov = currPose.fov + (1 - inE) * 4.0;
            finalRoll = currPose.roll;
          }
        }
      } else if (beatLocalSec < transDur) {
        const rawT = beatLocalSec / transDur;
        if (move === 'whip_pan') {
          const wt = easeOutQuart(rawT);
          finalPos.lerpVectors(prevEnd.position, currPose.position, wt);
          finalTarget.lerpVectors(prevEnd.target, currPose.target, wt);
          finalFov = THREE.MathUtils.lerp(prevEnd.fov, currPose.fov, wt) + Math.sin(rawT * Math.PI) * 4.5;
          finalRoll = THREE.MathUtils.lerp(prevEnd.roll, currPose.roll, wt);
          whipBlurAmount = Math.sin(rawT * Math.PI) * (beat.camera.motionBlurStrength ?? 0.72);
        } else if (move === 'dolly_through') {
          const dt = easeInOutCubic(rawT);
          finalPos.lerpVectors(prevEnd.position, currPose.position, dt);
          finalTarget.lerpVectors(prevEnd.target, currPose.target, dt);
          finalFov = THREE.MathUtils.lerp(prevEnd.fov, currPose.fov, dt) - Math.sin(rawT * Math.PI) * 3.0;
          finalRoll = THREE.MathUtils.lerp(prevEnd.roll, currPose.roll, dt);
        } else {
          // Same-zone `smooth_fly_pan`: smooth Cubic Bezier arc strictly inside the active zone!
          const bt = easeInOutCubic(rawT);
          const arcLift = Math.min(1.4, dist * 0.1);
          const cp1 = prevEnd.position.clone().lerp(currPose.position, 0.33);
          cp1.y += arcLift;
          const cp2 = prevEnd.position.clone().lerp(currPose.position, 0.67);
          cp2.y += arcLift * 0.7;
          finalPos = evalCubicBezierVec3(prevEnd.position, cp1, cp2, currPose.position, bt);
          finalTarget.lerpVectors(prevEnd.target, currPose.target, bt);
          finalFov = THREE.MathUtils.lerp(prevEnd.fov, currPose.fov, bt);
          finalRoll = THREE.MathUtils.lerp(prevEnd.roll, currPose.roll, bt);
        }
      }
    }

    // V5 Crash Zoom (`1.0x -> 1.38x` rapid punch in 0.20s + damped shake + Speed Lines!)
    const shotStyle =
      beat.camera.shotStyle ||
      (move === 'crash_zoom' || move === 'rack_focus' || move === 'dramatic_reveal' || move === 'over_the_shoulder'
        ? move
        : 'standard');
    let parallaxZoom = 1.0;

    if (shotStyle === 'crash_zoom' || move === 'crash_zoom') {
      const czT = Math.min(1, beatLocalSec / 0.20);
      const czEase = easeOutBack(czT);
      parallaxZoom = 1.0 + 0.38 * Math.min(1.06, czEase);
      finalFov = Math.max(22, finalFov / (1.0 + 0.30 * Math.min(1.04, czEase)));
      const decay = Math.exp(-beatLocalSec / 0.22);
      const shk = Math.max(0.08, beat.camera.shakeIntensity ?? 0.11) * decay;
      finalPos.x += Math.sin(beatLocalSec * 78) * shk;
      finalPos.y += Math.cos(beatLocalSec * 68) * shk * 0.8;
    }

    // V4.5 Opening 2-Second Hook Punch (`beatIndex === 0`: brisk 0.0s–0.45s ease-out settle!)
    if (beat.beatIndex === 0 && beatLocalSec < 0.45) {
      const hEase = easeOutCubic(beatLocalSec / 0.45);
      finalFov += (1 - hEase) * 6.5;
      parallaxZoom *= 1.0 + (1 - hEase) * 0.08;
    }

    // Punch zoom & controlled camera impact shake
    const punchNorm = beat.camera.punchAtNorm;
    if (move === 'punch_zoom' || punchNorm != null) {
      const pStart = (punchNorm ?? 0.32) * beat.durationSec;
      const dtP = beatLocalSec - pStart;
      if (dtP >= 0 && dtP < 0.38) {
        const env = dtP < 0.08 ? dtP / 0.08 : Math.exp(-(dtP - 0.08) / 0.14);
        finalFov = Math.max(24, finalFov - 4.2 * env);
        parallaxZoom *= 1.0 + 0.14 * env;
        const shk = (beat.camera.shakeIntensity ?? 0.06) * env;
        finalPos.x += Math.sin(dtP * 54) * shk;
        finalPos.y += Math.cos(dtP * 48) * shk * 0.8;
      }
    }

    // Subtle living organic micro-drift (NEVER static frozen PowerPoint slide!)
    const driftX = 0.014 * Math.sin(globalSec * 1.15 + beat.beatIndex);
    const driftY = 0.010 * Math.cos(globalSec * 0.92 + beat.beatIndex * 0.7);
    finalPos.x += driftX;
    finalPos.y += driftY;
    finalTarget.x += driftX * 0.35;
    finalTarget.y += driftY * 0.35;

    camera.position.copy(finalPos);
    camera.fov = finalFov;
    camera.updateProjectionMatrix();
    camera.lookAt(finalTarget);
    if (Math.abs(finalRoll) > 0.0005) {
      camera.rotation.z += finalRoll;
    }

    // Compute V4.6 Multi-Layer Parallax Pan Signal & V4.5 Depth of Field strength
    const zOffBase = world.getZoneWorldOffset(beat.zoneId);
    const relX = finalPos.x - zOffBase.x;
    const relY = finalPos.y - (zOffBase.y + 1.6);
    const panOffsetPx = {
      x: THREE.MathUtils.clamp(relX * 58, -210, 210),
      y: THREE.MathUtils.clamp(-relY * 36, -90, 90),
    };
    const isCloseupDof =
      beat.camera.framing === 'closeup_face' ||
      beat.camera.framing === 'extreme_eyes' ||
      shotStyle === 'rack_focus';
    const dofStrength = shotStyle === 'rack_focus' ? easeOutCubic(Math.min(1, u * 1.5)) : isCloseupDof ? 1.0 : 0.0;

    return {
      pose: { position: finalPos, target: finalTarget, fov: finalFov, roll: finalRoll },
      whipBlurAmount,
      panOffsetPx,
      zoomFactor: parallaxZoom,
      dofStrength,
      activeShotStyle: shotStyle,
    };
  }
}
