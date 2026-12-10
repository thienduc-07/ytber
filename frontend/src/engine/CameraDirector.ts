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
}

function easeInOutCubic(t: number): number {
  const u = Math.max(0, Math.min(1, t));
  return u < 0.5 ? 4 * u * u * u : 1 - Math.pow(-2 * u + 2, 3) / 2;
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

    // 1. Macro prop focus (ONLY when NOT a direct dialogue beat so the speaking character's lip-sync is always on screen!)
    const isDialogueBeat = beat.speech?.mode === 'dialogue' && Boolean(beat.speech?.lipSyncTargetId);
    if (!isDialogueBeat && cam.framing === 'macro_prop' && cam.focusTargetId) {
      const propPos = world.getPropWorldPosition(cam.focusTargetId);
      if (propPos) {
        return { primaryAnchor: propPos, secondaryAnchor: null, isPropFocus: true };
      }
    }

    // 2. Character staging anchors (prefer active speaking character during dialogue!)
    const staging = beat.staging || [];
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
      const st0 = ordered[0];
      const tr0 = world.getAttachmentTransform(beat.zoneId, st0.attachedTo, st0.attachSlot, st0.localPos);
      // Lift look-at vertically to chest/head height (shifted slightly down so face sits above lower subtitles!)
      const eyeYOffset = st0.attachSlot === 'driver_seat' ? 1.18 : 1.48;
      const primary = new THREE.Vector3(tr0.worldPos.x, tr0.worldPos.y + eyeYOffset, tr0.worldPos.z);

      let secondary: THREE.Vector3 | null = null;
      if (ordered.length > 1) {
        const st1 = ordered[1];
        const tr1 = world.getAttachmentTransform(beat.zoneId, st1.attachedTo, st1.attachSlot, st1.localPos);
        secondary = new THREE.Vector3(tr1.worldPos.x, tr1.worldPos.y + 1.48, tr1.worldPos.z);
      }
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
    const eu = easeInOutCubic(u);
    const cam = beat.camera;
    const framing = cam.framing || 'medium_chest';
    const move = cam.moveType || 'smooth_fly_pan';
    const flip = beat.beatIndex % 2 === 0 ? 1 : -1;

    const { primaryAnchor, secondaryAnchor, isPropFocus } = this.resolveBeatFocusAnchor(beat, world);
    const hasTwo = secondaryAnchor !== null;
    const midX = hasTwo ? primaryAnchor.x * 0.54 + secondaryAnchor!.x * 0.46 : primaryAnchor.x;
    const midZ = hasTwo ? primaryAnchor.z * 0.62 + secondaryAnchor!.z * 0.38 : primaryAnchor.z;
    const midY = primaryAnchor.y;

    const st0 = beat.staging?.[0];
    const isCarSeated = Boolean(st0 && (st0.attachSlot === 'driver_seat' || st0.attachSlot === 'passenger_seat'));
    const isBehindDesk = Boolean(st0 && st0.attachSlot === 'behind_desk');

    const pos = new THREE.Vector3();
    const target = new THREE.Vector3();
    let fov = cam.fov ?? 42;
    let roll = THREE.MathUtils.degToRad(cam.dutchDeg ?? 0);

    if (isCarSeated && !isPropFocus && framing !== 'wide_establishing') {
      // Unobstructed front-windshield framing for seated car characters:
      // Always sits cleanly in front of the hood (radius >= 2.75) and centered between A-pillars (|ang| <= 0.08)!
      const isTight = framing === 'extreme_eyes' || framing === 'closeup_face';
      const ang = (isTight ? -0.04 + 0.08 * eu : -0.08 + 0.16 * eu) * flip;
      const radius = isTight ? 2.85 - 0.16 * eu : 3.45 - 0.24 * eu;
      pos.set(
        primaryAnchor.x + Math.sin(ang) * radius,
        primaryAnchor.y + (isTight ? 0.16 : 0.24) - 0.04 * eu,
        primaryAnchor.z + Math.cos(ang) * radius
      );
      target.set(primaryAnchor.x, primaryAnchor.y - (isTight ? 0.06 : 0.12), primaryAnchor.z);
      fov = framing === 'extreme_eyes' ? 24.5 - 1.5 * eu : isTight ? 29.5 - 1.8 * eu : 36.5 - 1.8 * eu;
      if (framing === 'dutch_tilt') {
        roll = (flip > 0 ? 1 : -1) * THREE.MathUtils.degToRad(6.0);
      }
    } else if (isPropFocus) {
      // Safe 9:16 macro framing: keeps entire flip counter / portrait / oil lamp cleanly inside frame!
      const ang = (-0.11 + 0.22 * eu) * flip;
      const radius = 3.55 - 0.34 * eu;
      pos.set(
        primaryAnchor.x + Math.sin(ang) * radius,
        primaryAnchor.y + 0.22 - 0.06 * eu,
        primaryAnchor.z + Math.cos(ang) * radius
      );
      target.set(primaryAnchor.x, primaryAnchor.y - 0.04, primaryAnchor.z);
      fov = 41.5 - 2.0 * eu;
    } else if (framing === 'wide_establishing') {
      const zOff = world.getZoneWorldOffset(beat.zoneId);
      const ang = (-0.18 + 0.36 * eu) * flip;
      const radius = move === 'tracking_follow' ? 6.2 - 0.55 * eu : 6.9 - 0.8 * eu;
      pos.set(
        zOff.x + Math.sin(ang) * radius,
        zOff.y + 2.45 - 0.32 * eu,
        zOff.z + Math.cos(ang) * radius + 1.2
      );
      target.set(zOff.x, zOff.y + 1.35, zOff.z - 1.2);
      fov = 47.5 - 2.2 * eu;
    } else if (framing === 'extreme_eyes') {
      const ang = (-0.05 + 0.1 * eu) * flip;
      const radius = (isBehindDesk ? 2.45 : 1.35) - 0.12 * eu;
      pos.set(
        primaryAnchor.x + Math.sin(ang) * radius,
        primaryAnchor.y + (isBehindDesk ? 0.18 : 0.14),
        primaryAnchor.z + Math.cos(ang) * radius
      );
      target.set(primaryAnchor.x, primaryAnchor.y + 0.06, primaryAnchor.z);
      fov = (isBehindDesk ? 22.0 : 30.0) - 1.6 * eu;
    } else if (framing === 'closeup_face') {
      const ang = (-0.08 + 0.16 * eu) * flip;
      const radius = (isBehindDesk ? 2.62 : 1.98) - 0.18 * eu;
      pos.set(
        primaryAnchor.x + Math.sin(ang) * radius,
        primaryAnchor.y + (isBehindDesk ? 0.14 : 0.06),
        primaryAnchor.z + Math.cos(ang) * radius
      );
      // Slight downward target bias lifts face comfortably ABOVE the lower kinetic subtitle zone!
      target.set(primaryAnchor.x, primaryAnchor.y - 0.12, primaryAnchor.z);
      fov = (isBehindDesk ? 29.5 : 36.5) - 1.8 * eu;
    } else if (framing === 'over_shoulder' && hasTwo) {
      // Unobstructed 2-character OTS depth composition (left foreground + right midground, ZERO face overlap!)
      pos.set(
        primaryAnchor.x + 0.42 + 0.14 * eu,
        midY + 0.10 - 0.04 * eu,
        primaryAnchor.z + 3.25 - 0.25 * eu
      );
      target.set(midX, midY - 0.14, secondaryAnchor!.z * 0.5 + primaryAnchor.z * 0.5);
      fov = 43.0 - 1.8 * eu;
    } else if (framing === 'low_angle_hero') {
      const ang = (-0.11 + 0.22 * eu) * flip;
      const radius = (hasTwo ? 3.65 : isBehindDesk ? 3.1 : 2.8) - 0.24 * eu;
      pos.set(midX + Math.sin(ang) * radius, midY - (isBehindDesk ? 0.12 : 0.48), midZ + Math.cos(ang) * radius);
      target.set(midX, midY - 0.06, midZ);
      fov = 41.5 - 2.0 * eu;
    } else if (framing === 'dutch_tilt') {
      roll = (flip > 0 ? 1 : -1) * THREE.MathUtils.degToRad(7.0);
      const ang = (-0.12 + 0.24 * eu) * flip;
      const radius = (hasTwo ? 3.5 : 2.68) - 0.26 * eu;
      pos.set(midX + Math.sin(ang) * radius, midY + (isBehindDesk ? 0.12 : -0.02), midZ + Math.cos(ang) * radius);
      target.set(midX, midY - 0.14, midZ);
      fov = 39.5 - 2.2 * eu;
    } else {
      // `medium_chest` (classic Rick Clips chest-up framing — head & upper torso safely above subtitles!)
      const ang = (hasTwo ? -0.09 + 0.18 * eu : -0.13 + 0.26 * eu) * flip;
      const radius = (hasTwo ? 3.55 : isBehindDesk ? 2.95 : 2.75) - 0.24 * eu;
      pos.set(
        midX + Math.sin(ang) * radius,
        midY + (isBehindDesk ? 0.12 : 0.04) - 0.04 * eu,
        midZ + Math.cos(ang) * radius
      );
      target.set(midX, midY - 0.16, midZ);
      fov = (hasTwo ? 42.5 : 39.0) - 1.8 * eu;
    }

    // Extra tracking lateral glide during `tracking_follow`
    if (move === 'tracking_follow') {
      pos.x += (eu - 0.5) * 0.85 * flip;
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

    // Seamless cross-beat camera interpolation from previous beat's exact end pose!
    if (beat.beatIndex > 0 && beatLocalSec < transDur) {
      const prevBeat = storyboard.beats[beat.beatIndex - 1];
      const prevEnd = this.computeLocalBeatPose(prevBeat, 1.0, world);
      const rawT = beatLocalSec / transDur;

      if (move === 'whip_pan') {
        const wt = easeOutQuart(rawT);
        finalPos.lerpVectors(prevEnd.position, currPose.position, wt);
        finalTarget.lerpVectors(prevEnd.target, currPose.target, wt);
        finalFov = THREE.MathUtils.lerp(prevEnd.fov, currPose.fov, wt) + Math.sin(rawT * Math.PI) * 5.0;
        finalRoll = THREE.MathUtils.lerp(prevEnd.roll, currPose.roll, wt);
        whipBlurAmount = Math.sin(rawT * Math.PI) * (beat.camera.motionBlurStrength ?? 0.72);
      } else if (move === 'dolly_through') {
        // Straight accelerating forward push straight through doorway / windshield!
        const dt = easeInOutCubic(rawT);
        finalPos.lerpVectors(prevEnd.position, currPose.position, dt);
        finalTarget.lerpVectors(prevEnd.target, currPose.target, dt);
        finalFov = THREE.MathUtils.lerp(prevEnd.fov, currPose.fov, dt) - Math.sin(rawT * Math.PI) * 3.2;
        finalRoll = THREE.MathUtils.lerp(prevEnd.roll, currPose.roll, dt);
      } else {
        // `smooth_fly_pan` (default): elevated Cubic Bezier arc across spatial 3D zones!
        const bt = easeInOutCubic(rawT);
        const dist = prevEnd.position.distanceTo(currPose.position);
        const arcLift = Math.min(2.4, dist * 0.12);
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

    // Punch zoom & controlled camera impact shake
    const punchNorm = beat.camera.punchAtNorm;
    if (move === 'punch_zoom' || punchNorm != null) {
      const pStart = (punchNorm ?? 0.32) * beat.durationSec;
      const dtP = beatLocalSec - pStart;
      if (dtP >= 0 && dtP < 0.38) {
        const env = dtP < 0.08 ? dtP / 0.08 : Math.exp(-(dtP - 0.08) / 0.14);
        finalFov = Math.max(24, finalFov - 4.2 * env);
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

    return {
      pose: { position: finalPos, target: finalTarget, fov: finalFov, roll: finalRoll },
      whipBlurAmount,
    };
  }
}
