import * as THREE from 'three';
import { Muxer, ArrayBufferTarget } from 'mp4-muxer';
import { CutoutBillboardCharacter, type ActingToneMode } from './cutoutCharacter';
import {
  assembleDynamic3DWorld,
  type AssembledWorldHandle,
  type SceneryLayerInput,
} from './worldAssembler';
import {
  rasterizeBackdropUrlToCanvasTexture,
  rasterizePngUrlToCanvasTexture,
  rasterizeSvgToCanvasTexture,
} from './propBuilder';
import { createActionPrefab, type ActionPrefabHandle } from './actionPrefabs';
import {
  computeDeterministicEndState,
  evaluateActionActorFrame,
  orientBillboardActor,
  type ActorContinuityState,
  type CameraShakeOffset,
} from './actionMotion';
import {
  createDeterministicParticleEmitter,
  type ParticleEmitterHandle,
} from './particleSystem';
import { CinemaPostProcessor } from './postProcessing';
import type {
  ActionActorSpec,
  CameraMoveType,
  CharacterDNASpec,
  CharacterPose,
  FramingPreset,
  GazeTarget,
  LocationSpec,
  PacingMode,
  Scene25DSpec,
  ShotType,
  SpeechSegmentSpec,
  Story25DManifest,
  VisemeCode,
} from './types25d';

/**
 * Dynamic Multi-Scene 2.5D Story Renderer & WebCodecs Exporter (`Story25DEngine.ts`)
 *
 * M3 8GB RAM Discipline:
 * - Mounts ONE scene's 3D world & cutout cast at a time and calls `.dispose()` +
 *   `renderer.renderLists.dispose()` whenever transitioning between scenes.
 * - Closes every `VideoFrame` and `AudioData` immediately after encoding.
 * - Supports 1-frame WebGL thumbnail generation for the Storyboard Grid AND full
 *   55–70s (1,650–2,100 frame) 1080x1920@30fps H.264/AAC MP4 exports.
 */

export interface StoryRenderProgress {
  frame: number;
  totalFrames: number;
  sceneIndex: number;
  totalScenes: number;
  percent: number;
  effectiveFps: number;
  memoryMb: number;
  statusText: string;
}

export interface StoryExportResult {
  blob: Blob;
  totalFrames: number;
  durationSec: number;
  fileSizeBytes: number;
  codecUsed: string;
  renderSeconds: number;
  peakMemoryMb: number;
  totalShots: number;
  locationBuilds: number;
}

function easeInOutQuad(u: number): number {
  const t = Math.max(0, Math.min(1, u));
  return t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2;
}

function computeSceneCamera(
  camera: THREE.PerspectiveCamera,
  shotType: ShotType,
  move: CameraMoveType,
  seed: number,
  progress: number, // 0..1 within scene
  localSec: number,
  primaryAnchor: THREE.Vector3,
  secondaryAnchor: THREE.Vector3,
  hasSecondary: boolean,
  pacingMode: PacingMode = 'fast_viral',
  shockTriggerSec?: number | null,
  focusTargetOverride?: THREE.Vector3 | null,
  actionShake?: CameraShakeOffset | null,
  hasCameraLensMask = false,
  cameraPunchAtSec?: number | null,
  framingPreset?: FramingPreset | null,
  extraFovPunchDeg = 0,
  primaryEyeY = 1.42
): void {
  const isSlowDread = pacingMode === 'slow_dread';
  const u = Math.max(0, Math.min(1, isSlowDread && shotType === 'character_beat' ? progress * 0.72 + 0.14 : progress));
  const eu = easeInOutQuad(u);
  const flip = seed % 2 === 0 ? 1 : -1;
  const angleBias = ((seed % 3) - 1) * 0.08;
  const eerieLowY = isSlowDread ? -0.1 : 0;

  const target = new THREE.Vector3(primaryAnchor.x, 1.38, primaryAnchor.z);
  const pos = new THREE.Vector3();
  let fov = 40;
  let dutchRoll = 0;

  // Phase E.2: Explicit high-density `framingPreset` takes crisp cinematic priority!
  if (framingPreset === 'wide_establishing' || (!framingPreset && shotType === 'establishing_wide')) {
    const center = focusTargetOverride ?? new THREE.Vector3(0, 3.3, -6.5);
    const sweepAng = (-0.16 + 0.32 * eu) * flip;
    const radius = 12.6 - 1.6 * eu;
    pos.set(
      center.x + Math.sin(sweepAng) * radius,
      3.8 - 0.65 * eu,
      center.z + Math.cos(sweepAng) * radius + 1.4
    );
    target.copy(center);
    fov = 50.0 - 2.2 * eu;
  } else if (framingPreset === 'macro_prop' || (!framingPreset && shotType === 'macro_insert')) {
    const center = focusTargetOverride ?? new THREE.Vector3(0, 0.75, 0);
    if (hasCameraLensMask) {
      const radius = 2.05 - 0.38 * eu;
      pos.set(center.x, center.y, center.z + radius);
      target.copy(center);
      fov = 38.0 - 3.5 * eu;
    } else {
      const ang = (-0.18 + 0.32 * eu) * flip;
      const radius = 3.85 - 0.38 * eu;
      pos.set(
        center.x + Math.sin(ang) * radius,
        center.y + 0.52 - 0.14 * eu,
        center.z + Math.cos(ang) * radius
      );
      target.set(center.x, center.y - 0.04, center.z);
      fov = 44.0 - 2.2 * eu;
    }
  } else if (framingPreset === 'medium_chest') {
    // Classic @RicksClips3000 chest-up storytelling framing (head + shoulders comfortably above captions!)
    const a0 = (hasSecondary ? -0.11 : -0.16 + angleBias * 0.6) * flip;
    const a1 = (hasSecondary ? 0.13 : 0.18 + angleBias * 0.6) * flip;
    const ang = a0 + (a1 - a0) * eu;
    const radius = (hasSecondary ? 3.35 : 2.32) - 0.24 * eu;
    const fx = hasSecondary ? primaryAnchor.x * 0.58 + secondaryAnchor.x * 0.42 : primaryAnchor.x;
    const fz = hasSecondary ? primaryAnchor.z * 0.68 + secondaryAnchor.z * 0.32 : primaryAnchor.z;
    const chestY = primaryEyeY - 0.20;
    pos.set(fx + Math.sin(ang) * radius, chestY + 0.06 + eerieLowY * 0.3 - 0.04 * eu, fz + Math.cos(ang) * radius);
    target.set(fx, chestY, fz);
    fov = (hasSecondary ? 40.0 : 37.0) - 1.8 * eu;
  } else if (framingPreset === 'closeup_face') {
    // Tight face & shoulder emotional cut — full face & mouth centered cleanly ABOVE lower caption safe zone!
    const ang = (-0.09 + 0.18 * eu) * flip;
    const radius = 1.62 - 0.16 * eu;
    const faceY = primaryEyeY - 0.14;
    pos.set(
      primaryAnchor.x + Math.sin(ang) * radius,
      faceY + 0.04 - 0.02 * eu,
      primaryAnchor.z + Math.cos(ang) * radius
    );
    target.set(primaryAnchor.x, faceY, primaryAnchor.z);
    fov = 34.5 - 1.8 * eu;
  } else if (framingPreset === 'extreme_eyes') {
    // Intense ultra-tight eyes & brows horror/drama cut locked straight onto `primaryEyeY`!
    const ang = (-0.04 + 0.08 * eu) * flip;
    const radius = 1.04 - 0.10 * eu;
    const eyesY = primaryEyeY - 0.02;
    pos.set(
      primaryAnchor.x + Math.sin(ang) * radius,
      eyesY,
      primaryAnchor.z + Math.cos(ang) * radius
    );
    target.set(primaryAnchor.x, eyesY, primaryAnchor.z);
    fov = 29.5 - 1.6 * eu;
  } else if (framingPreset === 'over_shoulder') {
    // Authentic unobstructed 2-character OTS/depth shot: foreground on LEFT, midground clearly visible on RIGHT (ZERO face occlusion!)
    if (hasSecondary) {
      const midY = primaryEyeY - 0.16;
      const midX = primaryAnchor.x * 0.44 + secondaryAnchor.x * 0.56;
      pos.set(
        primaryAnchor.x + 0.52 + 0.16 * eu,
        midY + 0.08 - 0.03 * eu,
        primaryAnchor.z + 2.95 - 0.24 * eu
      );
      target.set(midX, midY, secondaryAnchor.z * 0.5 + primaryAnchor.z * 0.5);
      fov = 42.0 - 1.8 * eu;
    } else {
      const ang = (0.34 - 0.18 * eu) * flip;
      const radius = 2.48 - 0.28 * eu;
      pos.set(
        primaryAnchor.x + Math.sin(ang) * radius,
        primaryEyeY - 0.10,
        primaryAnchor.z + Math.cos(ang) * radius
      );
      target.set(primaryAnchor.x, primaryEyeY - 0.14, primaryAnchor.z);
      fov = 37.5 - 1.8 * eu;
    }
  } else if (framingPreset === 'low_angle_hero') {
    // Dramatic low upward angle looking up at the character!
    const ang = (-0.12 + 0.22 * eu) * flip;
    const radius = (hasSecondary ? 3.45 : 2.38) - 0.25 * eu;
    const fx = hasSecondary ? primaryAnchor.x * 0.65 + secondaryAnchor.x * 0.35 : primaryAnchor.x;
    const fz = hasSecondary ? primaryAnchor.z * 0.7 + secondaryAnchor.z * 0.3 : primaryAnchor.z;
    pos.set(fx + Math.sin(ang) * radius, 0.76 + 0.08 * eu, fz + Math.cos(ang) * radius);
    target.set(fx, primaryEyeY - 0.06, fz);
    fov = 40.5 - 2.0 * eu;
  } else if (framingPreset === 'dutch_tilt') {
    // Tilted horizon (`±8°`) for horror dread, shock, or dramatic tension!
    dutchRoll = (seed % 2 === 0 ? 1 : -1) * (0.12 + 0.03 * eu);
    if (shotType === 'action_sequence' && focusTargetOverride) {
      const ang = (0.38 - 0.28 * eu) * flip;
      const radius = 5.6 - 0.8 * eu;
      pos.set(
        focusTargetOverride.x + Math.sin(ang) * radius,
        focusTargetOverride.y + 1.25 - 0.2 * eu,
        focusTargetOverride.z + Math.cos(ang) * radius
      );
      target.copy(focusTargetOverride);
      fov = 43.0 - 2.2 * eu;
    } else {
      const ang = (-0.14 + 0.26 * eu) * flip;
      const radius = (hasSecondary ? 3.35 : 2.22) - 0.28 * eu;
      const fx = hasSecondary ? primaryAnchor.x * 0.6 + secondaryAnchor.x * 0.4 : primaryAnchor.x;
      const fz = hasSecondary ? primaryAnchor.z * 0.7 + secondaryAnchor.z * 0.3 : primaryAnchor.z;
      pos.set(fx + Math.sin(ang) * radius, primaryEyeY - 0.14 - 0.05 * eu, fz + Math.cos(ang) * radius);
      target.set(fx, primaryEyeY - 0.16, fz);
      fov = 38.0 - 2.2 * eu;
    }
  } else if (shotType === 'action_sequence') {
    // Heroic 3/4 diagonal dynamic tracking shot framed generously for 9:16 vertical Shorts
    const center = focusTargetOverride ?? new THREE.Vector3(0, 1.05, 0.2);
    const ang = (0.48 - 0.36 * eu) * flip;
    const radius = 6.8 - 1.05 * eu;
    pos.set(
      center.x + Math.sin(ang) * radius,
      center.y + 1.48 - 0.26 * eu,
      center.z + Math.cos(ang) * radius
    );
    target.set(center.x, center.y + 0.16, center.z);
    fov = 45.5 - 2.2 * eu;
  } else if (move === 'orbit') {
    // Auto-safe character orbit: keeps featured character (and secondary listener when present!) inside central 65-75% of 9:16 frame!
    const a0 = (hasSecondary ? -0.14 : -0.24 + angleBias) * flip;
    const a1 = (hasSecondary ? 0.16 : 0.28 + angleBias) * flip;
    const ang = a0 + (a1 - a0) * eu;
    const radius = (hasSecondary ? 4.15 : 3.25) - 0.42 * eu;
    const fx = hasSecondary ? primaryAnchor.x * 0.55 + secondaryAnchor.x * 0.45 : primaryAnchor.x;
    const fz = hasSecondary ? primaryAnchor.z * 0.65 + secondaryAnchor.z * 0.35 : primaryAnchor.z;
    pos.set(
      fx + Math.sin(ang) * radius,
      1.5 + eerieLowY - 0.06 * eu,
      fz + Math.cos(ang) * radius
    );
    target.set(fx, 1.32, fz);
    fov = (hasSecondary ? 42.0 : 39.5) - 2.0 * eu;
  } else if (move === 'dolly_in') {
    const a0 = (hasSecondary ? -0.1 : -0.18 + angleBias) * flip;
    const a1 = (hasSecondary ? 0.08 : 0.12 + angleBias) * flip;
    const ang = a0 + (a1 - a0) * eu;
    const radius = (hasSecondary ? 4.35 : 3.75) - (hasSecondary ? 0.72 : 1.15) * eu;
    const fx = hasSecondary ? primaryAnchor.x * 0.55 + secondaryAnchor.x * 0.45 : primaryAnchor.x;
    const fz = hasSecondary ? primaryAnchor.z * 0.65 + secondaryAnchor.z * 0.35 : primaryAnchor.z;
    pos.set(
      fx + Math.sin(ang) * radius,
      1.54 + eerieLowY - 0.1 * eu,
      fz + Math.cos(ang) * radius
    );
    target.set(fx, 1.34, fz);
    fov = (hasSecondary ? 42.5 : 40.5) - 2.6 * eu;
  } else if (move === 'depth_reveal' && hasSecondary) {
    const focusBlend = easeInOutQuad(Math.min(1, Math.max(0, (u - 0.12) / 0.42)));
    const focusX = primaryAnchor.x * (0.68 - 0.25 * focusBlend) + secondaryAnchor.x * (0.32 + 0.25 * focusBlend);
    const focusZ = primaryAnchor.z * (0.72 - 0.22 * focusBlend) + secondaryAnchor.z * (0.28 + 0.22 * focusBlend);
    pos.set(
      focusX + 0.24 * flip * (1 - eu * 0.5),
      1.52 + eerieLowY - 0.04 * eu,
      focusZ + 4.15 - 0.42 * eu
    );
    target.set(focusX, 1.34 + 0.04 * focusBlend, focusZ);
    fov = 42.0 - 2.0 * eu;
  } else if (move === 'glide_past_foreground') {
    // Gentle lateral glide while ALWAYS keeping camera target locked squarely on featured character(s)!
    const latX = (hasSecondary ? 0.42 - 0.65 * eu : 0.72 - 1.05 * eu) * flip;
    const fx = hasSecondary ? primaryAnchor.x * 0.55 + secondaryAnchor.x * 0.45 : primaryAnchor.x;
    const fz = hasSecondary ? primaryAnchor.z * 0.65 + secondaryAnchor.z * 0.35 : primaryAnchor.z;
    pos.set(
      fx + latX,
      1.56 + eerieLowY - 0.06 * eu,
      fz + (hasSecondary ? 4.25 : 3.65) - 0.65 * eu
    );
    target.set(fx, 1.32, fz);
    fov = (hasSecondary ? 42.5 : 40.5) - 1.6 * eu;
  } else {
    const ang = (hasSecondary ? 0.12 : 0.2 + angleBias) * flip * (1 - eu * 0.55);
    const radius = (hasSecondary ? 4.25 : 3.55) - 0.55 * eu;
    const fx = hasSecondary ? primaryAnchor.x * 0.55 + secondaryAnchor.x * 0.45 : primaryAnchor.x;
    const fz = hasSecondary ? primaryAnchor.z * 0.65 + secondaryAnchor.z * 0.35 : primaryAnchor.z;
    pos.set(
      fx + Math.sin(ang) * radius,
      2.22 + eerieLowY - 0.76 * eu,
      fz + Math.cos(ang) * radius
    );
    target.set(fx, 1.32 + 0.04 * eu, fz);
    fov = (hasSecondary ? 42.5 : 40.5) - 1.8 * eu;
  }

  if (focusTargetOverride && shotType === 'character_beat') {
    target.copy(focusTargetOverride);
  }

  // Creeping micro-drift (+ subtle shock shake on horror reveal + physical impact shake on action events!)
  const driftFreq = isSlowDread ? 0.75 : 1.4;
  const driftScale = shotType === 'macro_insert' ? (hasCameraLensMask ? 0.25 : 0.45) : 1.0;
  const driftX = (isSlowDread ? 0.018 : 0.014) * driftScale * Math.sin(localSec * driftFreq + seed);
  const driftY = (isSlowDread ? 0.014 : 0.01) * driftScale * Math.cos(localSec * (driftFreq * 0.82) + seed * 0.7);
  let shockX = 0;
  let shockY = 0;
  if (isSlowDread && shockTriggerSec != null && localSec >= shockTriggerSec && localSec < shockTriggerSec + 0.42) {
    const dt = localSec - shockTriggerSec;
    const damp = Math.exp(-dt * 9.0);
    shockX = Math.sin(dt * 48.0) * 0.042 * damp;
    shockY = Math.cos(dt * 42.0) * 0.032 * damp;
  }
  const actX = actionShake?.x ?? 0;
  const actY = actionShake?.y ?? 0;

  pos.x += driftX + shockX + actX;
  pos.y += driftY + shockY + actY;
  target.x += driftX * 0.35 + shockX * 0.55 + actX * 0.65;
  target.y += driftY * 0.35 + shockY * 0.55 + actY * 0.65;

  // Snappy Ricks-Clips 2.0 `cameraPunch` micro-zoom on dramatic beats/reveals + in-shot microBeats!
  if (cameraPunchAtSec != null && localSec >= cameraPunchAtSec && localSec < cameraPunchAtSec + 0.34) {
    const dtPunch = localSec - cameraPunchAtSec;
    const punchEnv =
      dtPunch < 0.08
        ? dtPunch / 0.08
        : Math.exp(-((dtPunch - 0.08) / 0.14));
    fov -= 2.8 * punchEnv;
  }
  if (extraFovPunchDeg > 0.01) {
    fov = Math.max(22, fov - extraFovPunchDeg);
  }

  camera.position.copy(pos);
  camera.fov = fov;
  camera.updateProjectionMatrix();
  camera.lookAt(target);
  const totalRoll = dutchRoll + (actionShake && Math.abs(actionShake.roll) > 0.0005 ? actionShake.roll : 0);
  if (Math.abs(totalRoll) > 0.0005) {
    camera.rotation.z += totalRoll;
  }
}

export class Story25DEngine {
  public readonly width: number;
  public readonly height: number;
  public readonly outputCanvas: HTMLCanvasElement;
  private readonly outCtx: CanvasRenderingContext2D;

  private readonly webglCanvas: HTMLCanvasElement;
  private readonly renderer: THREE.WebGLRenderer;
  private readonly scene: THREE.Scene;
  private readonly camera: THREE.PerspectiveCamera;
  private readonly postProcessor: CinemaPostProcessor;

  private activeSceneKey: string | null = null;
  private activeLocationKey: string | null = null;
  private locationBuildCount = 0;
  private activeWorld: AssembledWorldHandle | null = null;
  private activeCharacters: Map<string, CutoutBillboardCharacter> = new Map();
  private activeActors: Map<string, { spec: ActionActorSpec; handle: ActionPrefabHandle }> = new Map();
  private activeParticles: ParticleEmitterHandle[] = [];
  private cameraOverlayDisposables: Array<{ mesh: THREE.Mesh; geo: THREE.BufferGeometry; mat: THREE.Material; tex: THREE.Texture }> = [];
  private customTextureCache: Map<string, THREE.CanvasTexture> = new Map();
  private showCaptions = true;
  private disposed = false;

  constructor(targetCanvas?: HTMLCanvasElement, width = 1080, height = 1920) {
    this.width = width;
    this.height = height;

    this.outputCanvas = targetCanvas ?? document.createElement('canvas');
    this.outputCanvas.width = width;
    this.outputCanvas.height = height;
    this.outCtx = this.outputCanvas.getContext('2d', { alpha: false })!;

    this.webglCanvas = document.createElement('canvas');
    this.webglCanvas.width = width;
    this.webglCanvas.height = height;

    this.renderer = new THREE.WebGLRenderer({
      canvas: this.webglCanvas,
      antialias: true,
      alpha: false,
      powerPreference: 'high-performance',
      preserveDrawingBuffer: true,
    });
    this.renderer.setPixelRatio(1);
    this.renderer.setSize(width, height, false);
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.08;
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;

    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(40, width / height, 0.12, 140);
    // Add camera to scene so camera-attached screen-space masks (keyhole/vignette frames) render cleanly!
    this.scene.add(this.camera);
    this.postProcessor = new CinemaPostProcessor(this.renderer, this.scene, this.camera, width, height);
  }

  public setShowCaptions(enabled: boolean): void {
    this.showCaptions = enabled;
  }

  public getShowCaptions(): boolean {
    return this.showCaptions;
  }

  private sampleMemoryMb(): number {
    const perfAny = performance as any;
    if (perfAny?.memory?.usedJSHeapSize) {
      return Math.round((perfAny.memory.usedJSHeapSize / (1024 * 1024)) * 10) / 10;
    }
    return 0;
  }

  /** Disposes ONLY per-shot overlays/characters/actors while keeping the reusable 3D Location mounted! */
  private clearActiveShotOverlays(): void {
    for (const ch of this.activeCharacters.values()) {
      this.scene.remove(ch.group);
      ch.dispose();
    }
    this.activeCharacters.clear();
    for (const act of this.activeActors.values()) {
      this.scene.remove(act.handle.group);
      act.handle.dispose();
    }
    this.activeActors.clear();
    for (const pt of this.activeParticles) {
      this.scene.remove(pt.group);
      pt.dispose();
    }
    this.activeParticles = [];
    for (const ov of this.cameraOverlayDisposables) {
      this.camera.remove(ov.mesh);
      ov.geo.dispose();
      ov.mat.dispose();
      ov.tex.dispose();
    }
    this.cameraOverlayDisposables = [];
    this.activeSceneKey = null;
  }

  /**
   * Explicitly disposes active 3D location world + cutout characters between location changes
   * to keep M3 8GB Unified RAM completely flat across 60s (1,800-frame) exports.
   */
  public clearActiveScene(): void {
    this.clearActiveShotOverlays();
    if (this.activeWorld) {
      this.activeWorld.dispose();
      this.activeWorld = null;
    }
    this.renderer.renderLists.dispose();
    this.activeLocationKey = null;
  }

  private cloneCachedTexture(key: string | null): THREE.CanvasTexture | null {
    if (!key || !this.customTextureCache.has(key)) return null;
    const baseTex = this.customTextureCache.get(key)!;
    const cloned = new THREE.CanvasTexture(baseTex.image as HTMLCanvasElement);
    cloned.colorSpace = THREE.SRGBColorSpace;
    cloned.anisotropy = 4;
    cloned.needsUpdate = true;
    return cloned;
  }

  /**
   * Async pre-rasterizer for per-scene `customPngUrl`, `customSvgProp`,
   * `customBackdropUrl`, `customSvgSceneryLayers`, and `actionActors[*].customSvg`.
   */
  public async prepareSceneCustomProp(sc: Scene25DSpec): Promise<void> {
    const customKey = this.getCustomPropKey(sc);
    if (customKey && !this.customTextureCache.has(customKey)) {
      let tex: THREE.CanvasTexture | null = null;
      if (sc.customPngUrl) {
        tex = await rasterizePngUrlToCanvasTexture(sc.customPngUrl);
      } else if (sc.customSvgProp) {
        tex = await rasterizeSvgToCanvasTexture(sc.customSvgProp);
      }
      if (tex) this.customTextureCache.set(customKey, tex);
    }

    if (sc.customBackdropUrl) {
      const bgKey = this.getBackdropKey(sc);
      if (bgKey && !this.customTextureCache.has(bgKey)) {
        const bgTex = await rasterizeBackdropUrlToCanvasTexture(sc.customBackdropUrl);
        if (bgTex) this.customTextureCache.set(bgKey, bgTex);
      }
    }

    if (sc.customForegroundUrl) {
      const fgKey = this.getForegroundKey(sc);
      if (fgKey && !this.customTextureCache.has(fgKey)) {
        const fgTex = await rasterizePngUrlToCanvasTexture(sc.customForegroundUrl);
        if (fgTex) this.customTextureCache.set(fgKey, fgTex);
      }
    }

    for (let i = 0; i < (sc.customSvgSceneryLayers?.length ?? 0) && i < 3; i++) {
      const layer = sc.customSvgSceneryLayers![i];
      const lKey = this.getSceneryLayerKey(sc, i, layer.svg);
      if (lKey && !this.customTextureCache.has(lKey)) {
        const isLensMask =
          (sc.shotType === 'macro_insert' || sc.framingPreset === 'macro_prop') &&
          layer.depth === 'foreground';
        const lTex = await rasterizeSvgToCanvasTexture(layer.svg, { painterlyPass: !isLensMask });
        if (lTex) this.customTextureCache.set(lKey, lTex);
      }
    }

    for (const act of sc.actionActors ?? []) {
      if (act.customSvg) {
        const aKey = this.getActorSvgKey(sc, act.id, act.customSvg);
        if (aKey && !this.customTextureCache.has(aKey)) {
          const aTex = await rasterizeSvgToCanvasTexture(act.customSvg, { painterlyPass: true });
          if (aTex) this.customTextureCache.set(aKey, aTex);
        }
      }
    }
  }

  public async prepareLocationIllustratedLayers(loc: LocationSpec): Promise<void> {
    const layers = loc.illustratedLayers;
    if (!layers) return;
    if (layers.backgroundUrl) {
      const k = `locbg:${loc.id}:${layers.backgroundUrl}`;
      if (!this.customTextureCache.has(k)) {
        const tex = await rasterizeBackdropUrlToCanvasTexture(layers.backgroundUrl);
        if (tex) this.customTextureCache.set(k, tex);
      }
    }
    if (layers.midgroundUrl) {
      const k = `locmg:${loc.id}:${layers.midgroundUrl}`;
      if (!this.customTextureCache.has(k)) {
        const tex = await rasterizePngUrlToCanvasTexture(layers.midgroundUrl);
        if (tex) this.customTextureCache.set(k, tex);
      }
    }
    if (layers.foregroundUrl) {
      const k = `locfg:${loc.id}:${layers.foregroundUrl}`;
      if (!this.customTextureCache.has(k)) {
        const tex = await rasterizePngUrlToCanvasTexture(layers.foregroundUrl);
        if (tex) this.customTextureCache.set(k, tex);
      }
    }
  }

  public async prepareAllCustomProps(manifest: Story25DManifest): Promise<void> {
    for (const loc of manifest.locations ?? []) {
      await this.prepareLocationIllustratedLayers(loc);
    }
    for (const sc of manifest.scenes) {
      await this.prepareSceneCustomProp(sc);
    }
  }

  private getCustomPropKey(sc: Scene25DSpec): string | null {
    if (sc.customPngUrl) return `png:${sc.sceneIndex}:${sc.customPngUrl}`;
    if (sc.customSvgProp) return `svg:${sc.sceneIndex}:${sc.customSvgProp.length}:${sc.customSvgProp.slice(0, 64)}`;
    return null;
  }

  private getBackdropKey(sc: Scene25DSpec): string | null {
    if (!sc.customBackdropUrl) return null;
    return `bg:${sc.sceneIndex}:${sc.customBackdropUrl}`;
  }

  private getForegroundKey(sc: Scene25DSpec): string | null {
    if (!sc.customForegroundUrl) return null;
    return `fg:${sc.sceneIndex}:${sc.customForegroundUrl}`;
  }

  private getSceneryLayerKey(sc: Scene25DSpec, idx: number, svg: string): string | null {
    if (!svg) return null;
    return `scenery:${sc.sceneIndex}:${idx}:${svg.length}:${svg.slice(0, 48)}`;
  }

  private getActorSvgKey(sc: Scene25DSpec, actorId: string, svg: string): string | null {
    if (!svg) return null;
    return `actor:${sc.sceneIndex}:${actorId}:${svg.length}:${svg.slice(0, 48)}`;
  }

  public disposeCustomTextureCache(): void {
    for (const t of this.customTextureCache.values()) {
      t.dispose();
    }
    this.customTextureCache.clear();
  }

  private computeContinuityMapForScene(
    manifest: Story25DManifest,
    targetSceneIndex: number
  ): Map<string, ActorContinuityState> {
    const states = new Map<string, ActorContinuityState>();
    for (const sc of manifest.scenes) {
      if (sc.sceneIndex >= targetSceneIndex) break;
      const carry = sc.continuity === 'continue_from_prev';
      const nextStates = new Map<string, ActorContinuityState>();
      for (const act of sc.actionActors ?? []) {
        const prev = carry ? states.get(act.id) : null;
        nextStates.set(act.id, computeDeterministicEndState(act, prev));
      }
      states.clear();
      for (const [k, v] of nextStates.entries()) states.set(k, v);
    }
    return states;
  }

  private ensureSceneMounted(manifest: Story25DManifest, sc: Scene25DSpec): void {
    const customKey = this.getCustomPropKey(sc);
    const bgKey = this.getBackdropKey(sc);
    const fgKey = this.getForegroundKey(sc);
    const shotType: ShotType = sc.shotType ?? 'character_beat';
    const framingPreset: FramingPreset | null = sc.framingPreset ?? null;
    const actorSig = (sc.actionActors ?? []).map((a) => `${a.id}:${a.prefab}`).join(',');
    const blockCount = sc.custom3DBlocks?.length ?? 0;
    const layerCount = sc.customSvgSceneryLayers?.length ?? 0;

    // Resolve optional Phase E.2 reusable LocationSpec
    const locObj: LocationSpec | null = sc.locationId
      ? (manifest.locations || []).find((l) => l.id === sc.locationId) ?? null
      : null;

    const hasBucklingTrack = (sc.actionActors ?? []).some(
      (a) => a.prefab === 'buckling_rail_track'
    );
    const hasGhostInScene = [sc.featuredCharacterId, sc.secondaryCharacterId].some((id) => {
      const c = manifest.cast.find((x) => x.id === id);
      return c?.entityType === 'ghost_apparition' || c?.entityType === 'shadow_entity';
    });
    const resolvedDioramaMode =
      locObj?.dioramaMode && locObj.dioramaMode !== 'auto'
        ? locObj.dioramaMode
        : hasGhostInScene && sc.worldSpec.terrain === 'wooden_hall'
          ? ('enclosed_moonlight_room' as const)
          : ('auto' as const);

    const suppressFraming =
      shotType === 'establishing_wide' ||
      shotType === 'macro_insert' ||
      shotType === 'action_sequence' ||
      framingPreset === 'wide_establishing' ||
      framingPreset === 'macro_prop' ||
      framingPreset === 'extreme_eyes';

    // Suppress generic text pedestal on tight close-ups & 2-character shots so frames stay clean!
    const shouldMountGenericProp =
      !sc.locationId &&
      shotType === 'character_beat' &&
      !sc.secondaryCharacterId &&
      framingPreset !== 'closeup_face' &&
      framingPreset !== 'extreme_eyes' &&
      framingPreset !== 'over_shoulder';

    const locBgKey = locObj?.illustratedLayers?.backgroundUrl
      ? `locbg:${locObj.id}:${locObj.illustratedLayers.backgroundUrl}`
      : null;
    const locMgKey = locObj?.illustratedLayers?.midgroundUrl
      ? `locmg:${locObj.id}:${locObj.illustratedLayers.midgroundUrl}`
      : null;
    const locFgKey = locObj?.illustratedLayers?.foregroundUrl
      ? `locfg:${locObj.id}:${locObj.illustratedLayers.foregroundUrl}`
      : null;

    const effectiveBgKey = bgKey ?? locBgKey;
    const effectiveFgKey = fgKey ?? locFgKey;

    const hasCustomSvgActor = (sc.actionActors ?? []).some((a) => a.prefab === 'custom_svg_actor');
    const isMacroShot = shotType === 'macro_insert' || framingPreset === 'macro_prop';

    const sceneryLayers: SceneryLayerInput[] = [];
    const cameraMaskLayers: SceneryLayerInput[] = [];

    for (let i = 0; i < (sc.customSvgSceneryLayers?.length ?? 0) && i < 3; i++) {
      const layer = sc.customSvgSceneryLayers![i];
      const tex = this.cloneCachedTexture(this.getSceneryLayerKey(sc, i, layer.svg));
      if (!tex) continue;
      if (isMacroShot && layer.depth === 'foreground') {
        cameraMaskLayers.push({ spec: layer, texture: tex });
      } else {
        sceneryLayers.push({ spec: layer, texture: tex });
      }
    }

    // Mount grounded painterly wooden tabletop + velvet mat + paneled backdrop behind custom SVG macro props
    // whenever no camera lens mask (like keyhole) owns the framing — guarantees ZERO pitch-black voids!
    const useMacroStage =
      isMacroShot &&
      hasCustomSvgActor &&
      cameraMaskLayers.length === 0 &&
      (locObj ? locObj.worldSpec.terrain : sc.worldSpec.terrain) !== 'open_ocean';

    // Phase E.2 ZERO-REBUILD LOCATION CACHING:
    // When consecutive shots share the same `locationId` (and no per-shot custom prop/backdrop changes),
    // KEEP `this.activeWorld` mounted in GPU memory without disposing & rebuilding the 3D set!
    const locationKey = sc.locationId
      ? `${manifest.storyId}_loc_${sc.locationId}_${resolvedDioramaMode}_${hasBucklingTrack}_${useMacroStage}_${customKey ?? ''}_${effectiveBgKey ?? ''}_${locMgKey ?? ''}_${blockCount}_${layerCount}`
      : `${manifest.storyId}_sc_${sc.sceneIndex}_${sc.worldSpec.terrain}_${sc.worldSpec.backdrop}_${sc.worldSpec.stylePalette}_${sc.propSpec?.headline ?? ''}_${customKey ?? ''}_${effectiveBgKey ?? ''}_${blockCount}_${layerCount}_${resolvedDioramaMode}_${useMacroStage}`;

    const sceneKey = `${locationKey}__shot_${sc.sceneIndex}_${shotType}_${framingPreset ?? ''}_${sc.cameraSeed}_${effectiveFgKey ?? ''}_${actorSig}`;
    if (this.activeSceneKey === sceneKey && this.activeWorld) {
      for (const sl of sceneryLayers) sl.texture.dispose();
      for (const cm of cameraMaskLayers) cm.texture.dispose();
      return;
    }

    const needLocationRebuild = this.activeLocationKey !== locationKey || !this.activeWorld;
    const fgPngTex = this.cloneCachedTexture(effectiveFgKey);

    let world: AssembledWorldHandle;
    if (needLocationRebuild) {
      this.clearActiveScene();
      const propTex = this.cloneCachedTexture(customKey);
      const backdropTex = this.cloneCachedTexture(effectiveBgKey);
      const midPlateTex = this.cloneCachedTexture(locMgKey);
      const effectiveWorldSpec = locObj ? locObj.worldSpec : sc.worldSpec;
      const effectiveBlocks =
        (sc.custom3DBlocks && sc.custom3DBlocks.length > 0 ? sc.custom3DBlocks : locObj?.custom3DBlocks) ?? [];

      world = assembleDynamic3DWorld(
        this.scene,
        effectiveWorldSpec,
        shouldMountGenericProp ? sc.propSpec : null,
        manifest.pacingMode ?? 'fast_viral',
        propTex,
        {
          custom3DBlocks: effectiveBlocks,
          customSvgSceneryLayers: sceneryLayers,
          customBackdropTexture: backdropTex,
          illustratedMidgroundTexture: midPlateTex,
          suppressStaticCanyonTrack: hasBucklingTrack,
          suppressForegroundFraming: suppressFraming,
          detachForegroundSvgToCamera: cameraMaskLayers.length > 0,
          dioramaMode: resolvedDioramaMode,
          foregroundFrameStyle: locObj?.foregroundFrameStyle ?? 'none',
          macroStageMode: useMacroStage,
        }
      );
      this.activeWorld = world;
      this.activeLocationKey = locationKey;
      this.locationBuildCount += 1;
    } else {
      // Cache HIT! Keep 3D room/set mounted in GPU memory — only swap per-shot overlays/cast/actors!
      this.clearActiveShotOverlays();
      for (const sl of sceneryLayers) sl.texture.dispose();
      world = this.activeWorld!;
    }

    // Mount any macro `foreground` SVG lens mask (e.g., brass-rimmed keyhole!) OR uploaded foreground PNG
    // directly onto `this.camera` so it ALWAYS frames the exact center of the 9:16 lens!
    const mountCameraMask = (tex: THREE.CanvasTexture, isLensMask: boolean) => {
      const geo = new THREE.PlaneGeometry(1, 1);
      const mat = new THREE.MeshBasicMaterial({
        map: tex,
        transparent: true,
        depthTest: false,
        depthWrite: false,
        fog: false,
        color: isLensMask ? 0xffffff : new THREE.Color(world.palette.characterTintHex),
      });
      const mesh = new THREE.Mesh(geo, mat);
      mesh.position.set(0, 0, -0.45);
      mesh.renderOrder = isLensMask ? 999 : 950;
      this.camera.add(mesh);
      this.cameraOverlayDisposables.push({ mesh, geo, mat, tex });
    };
    for (const cm of cameraMaskLayers) {
      mountCameraMask(cm.texture, true);
    }
    if (fgPngTex) {
      mountCameraMask(fgPngTex, false);
    }

    // Mount 2D cutout characters ONLY on `character_beat` (or on `action_sequence` if explicitly named)
    const shouldMountCharacters =
      shotType === 'character_beat' ||
      (shotType === 'action_sequence' && Boolean(sc.featuredCharacterId));

    if (shouldMountCharacters) {
      const findDna = (id: string | null | undefined): CharacterDNASpec | undefined =>
        manifest.cast.find((c) => c.id === id);

      const primaryDna =
        findDna(sc.featuredCharacterId) ??
        (shotType === 'character_beat' ? manifest.cast[0] : undefined);
      if (primaryDna) {
        const tintedDna: CharacterDNASpec = {
          ...primaryDna,
          rimLightColor: primaryDna.rimLightColor || world.palette.characterRimHex,
        };
        const ch = new CutoutBillboardCharacter(tintedDna, world.primaryAnchor);
        this.scene.add(ch.group);
        this.activeCharacters.set(primaryDna.id, ch);
      }

      const secId = sc.secondaryCharacterId;
      if (secId && secId !== primaryDna?.id) {
        const secDna = findDna(secId);
        if (secDna) {
          const tintedSec: CharacterDNASpec = {
            ...secDna,
            rimLightColor: secDna.rimLightColor || world.palette.characterRimHex,
          };
          const ch2 = new CutoutBillboardCharacter(tintedSec, world.secondaryAnchor);
          this.scene.add(ch2.group);
          this.activeCharacters.set(secDna.id, ch2);
        }
      }
    }

    // Mount Phase C 3D Action Prefabs & Animated Custom SVG Actors
    for (const act of sc.actionActors ?? []) {
      const actorSvgTex = act.customSvg
        ? this.cloneCachedTexture(this.getActorSvgKey(sc, act.id, act.customSvg))
        : null;
      const handle = createActionPrefab(act.prefab, world.texLib, {
        colorTint: act.colorTint,
        customSvgTexture: actorSvgTex,
      });
      this.scene.add(handle.group);
      this.activeActors.set(act.id, { spec: act, handle });
    }

    // Mount Phase C Deterministic Pooled Particle Emitters
    for (const pSpec of sc.particles ?? []) {
      const emitter = createDeterministicParticleEmitter(pSpec);
      this.scene.add(emitter.group);
      this.activeParticles.push(emitter);
    }

    this.activeSceneKey = sceneKey;
  }

  private resolveCharacterCue(
    sc: Scene25DSpec,
    charId: string,
    localSec: number,
    fps: number
  ): { pose: CharacterPose; gazeTarget: GazeTarget } {
    let pose: CharacterPose = 'neutral';
    let gazeTarget: GazeTarget = 'camera';
    for (const cue of sc.actingCues || []) {
      if (cue.characterId !== charId) continue;
      // Trigger pose 2 frames BEFORE key spoken word (default leadFrames = 2)!
      const leadSec = (cue.leadFrames ?? 2) / Math.max(1, fps);
      if (localSec >= cue.triggerSec - leadSec) {
        pose = cue.pose;
        if (cue.gazeTarget) gazeTarget = cue.gazeTarget;
      }
    }
    return { pose, gazeTarget };
  }

  /**
   * Resolves the active `SpeechSegmentSpec` (`narrator` vs `dialogue`) at the current timestamp.
   * Returns null only if the scene has no `speechSegments` array at all.
   */
  private resolveActiveSpeechSegment(
    sc: Scene25DSpec,
    globalSec: number,
    localSec: number
  ): SpeechSegmentSpec | null {
    const segs = sc.speechSegments;
    if (!Array.isArray(segs) || segs.length === 0) return null;
    for (const seg of segs) {
      if (seg.startSec == null || seg.endSec == null) continue;
      const inGlobal = globalSec >= seg.startSec - 0.02 && globalSec <= seg.endSec + 0.04;
      const inLocal =
        sc.startSec > 0.2 &&
        seg.endSec <= sc.durationSec + 0.15 &&
        localSec >= seg.startSec - 0.02 &&
        localSec <= seg.endSec + 0.04;
      if (inGlobal || inLocal) return seg;
    }
    // Outside timed speech window (e.g., inter-segment pause) -> silent narrator pause!
    return { kind: 'narrator', speakerCharacterId: null, text: '' };
  }

  private resolveDialogueLipSync(
    sc: Scene25DSpec,
    charId: string,
    globalSec: number,
    localSec: number,
    activeSeg: SpeechSegmentSpec | null
  ): { isSpeakingDialogue: boolean; viseme: VisemeCode } {
    // HARD LIP-SYNC GATE:
    // 1. If `speechSegments` exists on this scene:
    //    - During `kind === 'narrator'` (or inter-segment silence): ALL characters stay 100% CLOSED-MOUTH!
    //    - During `kind === 'dialogue'`: ONLY `speakerCharacterId === charId` animates visemes!
    if (activeSeg !== null) {
      if (activeSeg.kind !== 'dialogue' || activeSeg.speakerCharacterId !== charId) {
        return { isSpeakingDialogue: false, viseme: 'rest' };
      }
      for (const v of sc.visemes || []) {
        if (v.speakerId && v.speakerId !== charId) continue;
        const inRange =
          (globalSec >= v.startSec && globalSec <= v.endSec) ||
          (localSec >= v.startSec && localSec <= v.endSec && v.endSec <= sc.durationSec + 0.15);
        if (inRange) {
          return { isSpeakingDialogue: true, viseme: v.viseme };
        }
      }
      // Deterministic syllable fallback inside an active dialogue segment if viseme gap occurs
      const segStart = activeSeg.startSec ?? sc.startSec;
      const elapsed = Math.max(0, globalSec - segStart);
      const cycle: VisemeCode[] = ['A', 'E', 'O', 'M', 'A', 'E'];
      return { isSpeakingDialogue: true, viseme: cycle[Math.floor(elapsed * 9) % cycle.length] };
    }

    // Legacy manifest without `speechSegments`: keep closed unless viseme explicitly matches speakerId
    for (const v of sc.visemes || []) {
      if (v.speakerId && v.speakerId !== charId) continue;
      const inRange =
        (globalSec >= v.startSec && globalSec <= v.endSec) ||
        (localSec >= v.startSec && localSec <= v.endSec && v.endSec <= sc.durationSec + 0.15);
      if (inRange && v.viseme !== 'rest') {
        return { isSpeakingDialogue: true, viseme: v.viseme };
      }
    }
    return { isSpeakingDialogue: false, viseme: 'rest' };
  }

  public renderSceneAtTime(manifest: Story25DManifest, sc: Scene25DSpec, localSec: number): void {
    if (this.disposed) throw new Error('Story25DEngine has been disposed');
    this.ensureSceneMounted(manifest, sc);
    const world = this.activeWorld!;
    const fps = manifest.fps || 30;
    const globalSec = sc.startSec + localSec;
    const progress = sc.durationSec > 0 ? Math.max(0, Math.min(1, localSec / sc.durationSec)) : 0;
    const shotType: ShotType = sc.shotType ?? 'character_beat';

    world.updateForTime(globalSec);

    // 1. Evaluate all Phase C Action Actors deterministically + accumulate synchronized camera shake!
    const prevStates =
      sc.continuity === 'continue_from_prev'
        ? this.computeContinuityMapForScene(manifest, sc.sceneIndex)
        : null;
    const totalShake: CameraShakeOffset = { x: 0, y: 0, roll: 0 };
    let heroActionTarget: THREE.Vector3 | null = null;

    for (const [id, entry] of this.activeActors.entries()) {
      const prev = prevStates?.get(id) ?? null;
      const { shake } = evaluateActionActorFrame(
        entry.spec,
        entry.handle,
        progress,
        localSec,
        sc.durationSec,
        prev
      );
      totalShake.x += shake.x;
      totalShake.y += shake.y;
      totalShake.roll += shake.roll;
      entry.handle.group.updateMatrixWorld(true);

      if (!heroActionTarget && entry.spec.prefab !== 'buckling_rail_track') {
        const yOff =
          entry.spec.prefab === 'custom_svg_actor'
            ? 0.68 * (entry.spec.scale ?? 1.0)
            : entry.spec.prefab === 'wooden_door_frame'
              ? 1.25 * (entry.spec.scale ?? 1.0)
              : entry.spec.prefab === 'animated_clock_dial'
                ? 1.1 * (entry.spec.scale ?? 1.0)
                : entry.spec.prefab === 'ocean_liner'
                  ? 1.15 * (entry.spec.scale ?? 1.0)
                  : entry.spec.prefab === 'iceberg_mass'
                    ? 1.1 * (entry.spec.scale ?? 1.0)
                    : 0.95 * (entry.spec.scale ?? 1.0);
        heroActionTarget = new THREE.Vector3(
          entry.handle.group.position.x,
          entry.handle.group.position.y + yOff,
          entry.handle.group.position.z
        );
      }
    }

    if (!heroActionTarget && this.activeActors.size > 0) {
      const first = this.activeActors.values().next().value!;
      heroActionTarget = new THREE.Vector3(
        first.handle.group.position.x,
        first.handle.group.position.y + 0.25,
        first.handle.group.position.z
      );
    }

    // 2. Update deterministic pooled particle emitters (bound to live actor emitter anchors when attached!)
    const tmpWorldPos = new THREE.Vector3();
    for (const emitter of this.activeParticles) {
      let anchorPos: THREE.Vector3 | null = null;
      if (emitter.spec.attachToActorId) {
        const targetActor = this.activeActors.get(emitter.spec.attachToActorId);
        if (targetActor) {
          targetActor.handle.emitterAnchor.getWorldPosition(tmpWorldPos);
          anchorPos = tmpWorldPos;
        }
      }
      emitter.updateForTime(localSec, sc.durationSec, anchorPos);
    }

    // 3. Position cinematic camera for the active shotType + apply impact shake + sync camera lens masks!
    const hasCameraLensMask = this.cameraOverlayDisposables.length > 0;
    const focusOverride =
      shotType === 'macro_insert' && heroActionTarget
        ? heroActionTarget
        : sc.cameraTargetOverride
          ? new THREE.Vector3(
              sc.cameraTargetOverride[0],
              sc.cameraTargetOverride[1],
              sc.cameraTargetOverride[2]
            )
          : shotType === 'action_sequence' || shotType === 'macro_insert'
            ? heroActionTarget
            : null;

    const shockCue = (sc.actingCues || []).find(
      (c) => c.pose === 'terrified_pale' || c.pose === 'shocked_sweat' || c.pose === 'furious_purple_steam'
    );
    const shockSec = shockCue ? shockCue.triggerSec : sc.sfxCue?.offsetSec ?? null;
    const punchAtSec =
      sc.cameraPunchAtSec !== undefined
        ? sc.cameraPunchAtSec
        : shockCue
          ? shockCue.triggerSec
          : null;

    // Evaluate Phase E.2 in-shot `microBeats[]` deterministically from shot `progress` (0..1)!
    let microFovPunch = 0;
    let microFlickerBoost = 0;
    let microPoseOverride: CharacterPose | null = null;
    let microGazeOverride: GazeTarget | null = null;
    let activeCallout: { text: string; elapsed: number } | null = null;

    for (const mb of sc.microBeats ?? []) {
      const trigSec = mb.triggerAt * sc.durationSec;
      const dtMb = localSec - trigSec;
      if (dtMb < 0) continue;
      const inten = mb.intensity ?? 1.0;
      if (mb.action === 'camera_punch' && dtMb < 0.30) {
        const env = dtMb < 0.07 ? dtMb / 0.07 : Math.exp(-((dtMb - 0.07) / 0.12));
        microFovPunch = Math.max(microFovPunch, 3.2 * inten * env);
      } else if (mb.action === 'light_flicker' && dtMb < 0.42) {
        microFlickerBoost = Math.max(
          microFlickerBoost,
          Math.abs(Math.sin(dtMb * 38.0)) * 0.24 * inten * Math.exp(-dtMb * 4.2)
        );
      } else if (mb.action === 'pose_snap' && mb.pose) {
        microPoseOverride = mb.pose;
      } else if (mb.action === 'gaze_shift' && mb.gazeTarget) {
        microGazeOverride = mb.gazeTarget;
      } else if (mb.action === 'callout_pop' && mb.calloutText && dtMb < 0.95) {
        activeCallout = { text: mb.calloutText, elapsed: dtMb };
      }
    }

    const primaryCharHandle =
      (sc.featuredCharacterId ? this.activeCharacters.get(sc.featuredCharacterId) : undefined) ??
      this.activeCharacters.values().next().value;
    const primaryEyeY = primaryCharHandle ? primaryCharHandle.getEyeHeightMeters() : 1.42;

    computeSceneCamera(
      this.camera,
      shotType,
      sc.cameraMove,
      sc.cameraSeed ?? sc.sceneIndex,
      progress,
      localSec,
      world.primaryAnchor,
      world.secondaryAnchor,
      this.activeCharacters.size > 1,
      manifest.pacingMode ?? 'fast_viral',
      shockSec,
      focusOverride,
      totalShake,
      hasCameraLensMask,
      punchAtSec,
      sc.framingPreset ?? null,
      microFovPunch,
      primaryEyeY
    );

    // Keep any camera-attached lens mask (e.g., keyhole overlay!) scaled to exact full 9:16 frustum coverage
    if (this.cameraOverlayDisposables.length > 0) {
      const dist = 0.45;
      const vH = 2.0 * Math.tan(THREE.MathUtils.degToRad(this.camera.fov * 0.5)) * dist;
      const vW = vH * this.camera.aspect;
      // Cover full vertical + horizontal lens cleanly (scale slightly >1 so micro-drift never exposes edges)
      const maskSize = Math.max(vW, vH) * 1.04;
      for (const ov of this.cameraOverlayDisposables) {
        ov.mesh.scale.set(vW * 1.04, vH * 1.04, 1);
        // For square 1:1 SVG lens masks like keyhole, keep aspect clean while covering entire 9:16 frame
        if (ov.mesh.renderOrder >= 999) {
          ov.mesh.scale.set(maskSize, maskSize, 1);
        }
      }
    }

    // Orient any billboarded custom SVG action actors cleanly toward camera on Y-axis
    for (const entry of this.activeActors.values()) {
      orientBillboardActor(entry.handle, this.camera.position);
    }

    // Keep custom SVG/PNG cutout billboard cleanly oriented toward camera on Y-axis!
    if (world.customPropGroup) {
      const dx = this.camera.position.x - world.customPropGroup.position.x;
      const dz = this.camera.position.z - world.customPropGroup.position.z;
      world.customPropGroup.rotation.y = Math.atan2(dx, dz);
    }

    // Genre-locked acting tone: NEVER cheerful smiles or comic thought bubbles in horror / noir!
    const isHorror =
      sc.worldSpec.stylePalette === 'horror_eerie' ||
      manifest.pacingMode === 'slow_dread' ||
      (manifest.genre || '').toLowerCase().includes('horror');
    const toneMode: ActingToneMode = isHorror
      ? 'horror'
      : sc.worldSpec.stylePalette === 'mystery_noir'
        ? 'noir'
        : 'normal';

    const charTint = new THREE.Color(world.palette.characterTintHex);
    const activeSeg = this.resolveActiveSpeechSegment(sc, globalSec, localSec);
    const activeDialogueSpeakerId =
      activeSeg && activeSeg.kind === 'dialogue' ? activeSeg.speakerCharacterId : null;
    const framingInkScale =
      sc.framingPreset === 'extreme_eyes'
        ? 0.78
        : sc.framingPreset === 'closeup_face'
          ? 0.86
          : sc.framingPreset === 'wide_establishing'
            ? 1.08
            : 1.0;

    for (const [cid, ch] of this.activeCharacters.entries()) {
      const { pose: cuePose, gazeTarget: cueGaze } = this.resolveCharacterCue(sc, cid, localSec, fps);
      const { isSpeakingDialogue, viseme } = this.resolveDialogueLipSync(
        sc,
        cid,
        globalSec,
        localSec,
        activeSeg
      );

      const finalPose: CharacterPose =
        cid === sc.featuredCharacterId && microPoseOverride ? microPoseOverride : cuePose;

      // Living silent acting gaze: microBeat gaze_shift > dialogue speaker/listener glance > actingCue gaze!
      let gazeTarget: GazeTarget =
        cid === sc.featuredCharacterId && microGazeOverride ? microGazeOverride : cueGaze;
      if (this.activeCharacters.size > 1 && activeDialogueSpeakerId && !microGazeOverride) {
        gazeTarget = cid === sc.featuredCharacterId ? 'right' : 'left';
      }

      ch.setState(finalPose, viseme, globalSec, {
        toneMode,
        isSpeakingDialogue,
        gazeTarget,
        inkScale: framingInkScale,
      });
      ch.updateBillboardAndLight(this.camera.position, charTint);
    }

    // Compute chromatic aberration burst on horror shock or physical crash impact!
    let chroma = isHorror ? 0.0014 : 0.0;
    const shakeMag = Math.hypot(totalShake.x, totalShake.y);
    if (shakeMag > 0.02) {
      chroma = Math.max(chroma, Math.min(0.016, shakeMag * 0.08));
    }
    if (isHorror && shockSec != null && localSec >= shockSec && localSec < shockSec + 0.65) {
      chroma = Math.max(chroma, 0.012 * Math.exp(-(localSec - shockSec) * 5.2));
    }

    // Render through Cinematic Post-Processing Pipeline (Phase F: strictly calibrated bloom <= 0.22, threshold >= 0.90!)
    this.postProcessor.render({
      timeSec: globalSec,
      bloomStrength: Math.min(
        0.22,
        (isHorror || sc.worldSpec.stylePalette === 'science_vibrant' ? 0.17 : 0.13) + microFlickerBoost * 0.25
      ),
      bloomThreshold: 0.92,
      chromaticAberration: chroma,
      vignetteStrength: hasCameraLensMask ? 0.10 : isHorror ? 0.36 : 0.28,
      shadowTintHex: isHorror ? '#0D1326' : '#1E1A36',
      highlightTintHex: world.palette.characterRimHex || '#FFD296',
      splitToneMix: isHorror ? 0.20 : 0.14,
      contrast: isHorror ? 1.08 + microFlickerBoost * 0.18 : 1.04,
    });

    // Composite WebGL post-processed output + optional callout_pop + toggleable Kinetic Vietnamese Captions
    this.outCtx.drawImage(this.webglCanvas, 0, 0, this.width, this.height);
    if (activeCallout) {
      this.drawCalloutPop(activeCallout.text, activeCallout.elapsed);
    }
    const captionsEnabled =
      manifest.showCaptions !== undefined ? manifest.showCaptions : this.showCaptions;
    if (captionsEnabled) {
      this.drawActiveCaption(sc, globalSec, localSec);
    }
  }

  private drawCalloutPop(text: string, elapsed: number): void {
    const ctx = this.outCtx;
    const popScale =
      elapsed < 0.09
        ? 0.55 + (elapsed / 0.09) * 0.57
        : elapsed < 0.16
          ? 1.12 - ((elapsed - 0.09) / 0.07) * 0.12
          : elapsed > 0.75
            ? Math.max(0, 1.0 - (elapsed - 0.75) / 0.2)
            : 1.0;
    if (popScale <= 0.05) return;

    ctx.save();
    ctx.translate(this.width * 0.5, this.height * 0.145);
    ctx.rotate(-0.045);
    ctx.scale(popScale, popScale);
    ctx.font = '900 54px "Montserrat", "Inter", "SF Pro Display", Arial, sans-serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    const w = Math.min(this.width - 180, ctx.measureText(text).width + 72);
    const h = 88;
    ctx.fillStyle = '#FFD45E';
    ctx.strokeStyle = '#1A1614';
    ctx.lineWidth = 10;
    ctx.beginPath();
    ctx.roundRect(-w * 0.5, -h * 0.5, w, h, 20);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = '#1A1614';
    ctx.fillText(text, 0, 2, w - 36);
    ctx.restore();
  }

  public renderGlobalFrame(manifest: Story25DManifest, frameIndex: number): {
    sceneIndex: number;
    timeSec: number;
  } {
    const fps = manifest.fps || 30;
    const clampedFrame = Math.max(0, Math.min(manifest.totalFrames - 1, Math.floor(frameIndex)));
    const timeSec = clampedFrame / fps;

    let activeScene = manifest.scenes[0];
    for (const sc of manifest.scenes) {
      if (timeSec >= sc.startSec && timeSec < sc.endSec) {
        activeScene = sc;
        break;
      }
      if (timeSec >= sc.startSec) activeScene = sc;
    }

    const localSec = Math.max(0, Math.min(activeScene.durationSec, timeSec - activeScene.startSec));
    this.renderSceneAtTime(manifest, activeScene, localSec);
    return { sceneIndex: activeScene.sceneIndex, timeSec };
  }

  /**
   * Renders a crisp 1-frame WebGL storyboard preview thumbnail (`360x640` JPEG)
   * for any scene in the manifest. Supports `'start'` vs `'peak'` (right at `eventAt` + peak action)
   * preview modes for action/macro scenes!
   */
  public renderSceneThumbnail(
    manifest: Story25DManifest,
    sceneIndex: number,
    mode: 'default' | 'start' | 'peak' = 'default'
  ): string {
    const sc = manifest.scenes[sceneIndex];
    if (!sc) return '';

    let sampleLocal = Math.min(sc.durationSec * 0.55, Math.max(0.4, sc.durationSec * 0.5));
    if (mode === 'start') {
      sampleLocal = Math.min(sc.durationSec * 0.12, 0.35);
    } else if (mode === 'peak') {
      const evActor = (sc.actionActors ?? []).find((a) => a.eventType && a.eventType !== 'none');
      const peakNorm = evActor?.eventAt != null ? Math.min(0.92, evActor.eventAt + 0.24) : 0.72;
      sampleLocal = sc.durationSec * peakNorm;
    }

    this.renderSceneAtTime(manifest, sc, sampleLocal);

    const thumb = document.createElement('canvas');
    thumb.width = 360;
    thumb.height = 640;
    const tctx = thumb.getContext('2d')!;
    tctx.drawImage(this.outputCanvas, 0, 0, this.width, this.height, 0, 0, 360, 640);
    return thumb.toDataURL('image/jpeg', 0.88);
  }

  private drawActiveCaption(sc: Scene25DSpec, globalSec: number, localSec: number): void {
    let activeCue = null;
    for (const cue of sc.captions || []) {
      const hitGlobal = globalSec >= cue.startSec && globalSec <= cue.endSec + 0.08;
      const hitLocal =
        cue.endSec <= sc.durationSec + 0.2 &&
        localSec >= cue.startSec &&
        localSec <= cue.endSec + 0.08 &&
        sc.startSec > 0.2;
      if (hitGlobal || hitLocal) {
        activeCue = cue;
        break;
      }
    }
    if (!activeCue) return;

    const ctx = this.outCtx;
    const refTime =
      globalSec >= activeCue.startSec && globalSec <= activeCue.endSec + 0.1
        ? globalSec
        : localSec;
    const elapsed = Math.max(0, refTime - activeCue.startSec);
    const popScale =
      elapsed < 0.08
        ? 0.88 + (elapsed / 0.08) * 0.16
        : elapsed < 0.14
          ? 1.04 - ((elapsed - 0.08) / 0.06) * 0.04
          : 1.0;

    const text = activeCue.text.toUpperCase();
    const isDialogue = activeCue.kind === 'dialogue';
    const speakerTag = isDialogue && activeCue.speakerName ? activeCue.speakerName.toUpperCase() : null;
    const x = this.width * 0.5;
    const y = this.height * 0.835; // Clean lower safe zone (never covers character faces or hero props!)

    ctx.save();
    ctx.translate(x, y);
    ctx.scale(popScale, popScale);
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';

    // Visually distinguish quoted Character Dialogue with speaker label pill above caption!
    if (speakerTag) {
      ctx.font = '800 34px "Montserrat", "Inter", "SF Pro Display", "Helvetica Neue", Arial, sans-serif';
      const pillW = Math.min(this.width - 200, ctx.measureText(speakerTag).width + 44);
      const pillH = 48;
      const pillY = -74;
      ctx.fillStyle = 'rgba(20, 16, 36, 0.88)';
      ctx.strokeStyle = '#7EE8FF';
      ctx.lineWidth = 4;
      ctx.beginPath();
      ctx.roundRect(-pillW * 0.5, pillY - pillH * 0.5, pillW, pillH, 24);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = '#8CF0FF';
      ctx.fillText(speakerTag, 0, pillY + 1, pillW - 24);
    }

    ctx.font = isDialogue
      ? 'italic 900 76px "Montserrat", "Inter", "SF Pro Display", "Helvetica Neue", Arial, sans-serif'
      : '900 78px "Montserrat", "Inter", "SF Pro Display", "Helvetica Neue", Arial, sans-serif';

    ctx.fillStyle = 'rgba(22, 18, 40, 0.78)';
    ctx.fillText(text, 0, 10, this.width - 110);

    ctx.strokeStyle = '#1A1614';
    ctx.lineWidth = 21;
    ctx.strokeText(text, 0, 0, this.width - 110);

    ctx.fillStyle = isDialogue ? '#98F5FF' : activeCue.emphasis ? '#FFD862' : '#FFFFFF';
    ctx.fillText(text, 0, 0, this.width - 110);
    ctx.restore();
  }

  /**
   * Exports the full 55–70s (1,650–2,100 frame) 1080x1920@30fps H.264/AAC MP4
   * via Three.js WebGL + WebCodecs (`VideoEncoder` + `AudioEncoder` + `mp4-muxer`).
   */
  public async exportStoryMP4(
    manifest: Story25DManifest,
    onProgress?: (ev: StoryRenderProgress) => void
  ): Promise<StoryExportResult> {
    const VideoEncoderCtor = (window as any).VideoEncoder;
    const VideoFrameCtor = (window as any).VideoFrame;
    const AudioEncoderCtor = (window as any).AudioEncoder;
    const AudioDataCtor = (window as any).AudioData;

    if (!VideoEncoderCtor || !VideoFrameCtor) {
      throw new Error('WebCodecs VideoEncoder is not available in this browser');
    }

    const tStart = performance.now();
    this.clearActiveScene();
    this.locationBuildCount = 0;
    await this.prepareAllCustomProps(manifest);
    const fps = manifest.fps || 30;
    const totalFrames = manifest.totalFrames;
    let peakMemoryMb = this.sampleMemoryMb();

    // Decode mastered Vietnamese 4-bus audio if provided
    let decodedAudio: AudioBuffer | null = null;
    if (manifest.audioUrl && AudioEncoderCtor && AudioDataCtor) {
      onProgress?.({
        frame: 0,
        totalFrames,
        sceneIndex: 0,
        totalScenes: manifest.scenes.length,
        percent: 0,
        effectiveFps: 0,
        memoryMb: peakMemoryMb,
        statusText: 'Đang giải mã âm thanh tiếng Việt đã master (-14 LUFS)...',
      });
      const res = await fetch(manifest.audioUrl);
      if (res.ok) {
        const buf = await res.arrayBuffer();
        const actx = new AudioContext({ sampleRate: 48000 });
        decodedAudio = await actx.decodeAudioData(buf.slice(0));
        await actx.close();
      }
    }

    const sampleRate = decodedAudio?.sampleRate ?? 48000;
    const channels = decodedAudio ? Math.min(2, decodedAudio.numberOfChannels) : 2;
    const includeAudio = Boolean(decodedAudio && AudioEncoderCtor && AudioDataCtor);

    const target = new ArrayBufferTarget();
    const muxer = new Muxer({
      target,
      video: { codec: 'avc', width: this.width, height: this.height },
      audio: includeAudio
        ? { codec: 'aac', numberOfChannels: channels, sampleRate }
        : undefined,
      fastStart: 'in-memory',
      firstTimestampBehavior: 'offset',
    });

    const bitrate = 7_500_000;
    const candidates = [
      {
        codec: 'avc1.64002a',
        width: this.width,
        height: this.height,
        bitrate,
        framerate: fps,
        hardwareAcceleration: 'prefer-hardware' as const,
      },
      {
        codec: 'avc1.4d002a',
        width: this.width,
        height: this.height,
        bitrate,
        framerate: fps,
        hardwareAcceleration: 'prefer-hardware' as const,
      },
      {
        codec: 'avc1.4d002a',
        width: this.width,
        height: this.height,
        bitrate,
        framerate: fps,
        hardwareAcceleration: 'prefer-software' as const,
      },
    ];
    let chosenCfg = candidates[0];
    if (typeof VideoEncoderCtor.isConfigSupported === 'function') {
      for (const cfg of candidates) {
        try {
          const sup = await VideoEncoderCtor.isConfigSupported(cfg);
          if (sup?.supported) {
            chosenCfg = cfg;
            break;
          }
        } catch {
          // next
        }
      }
    }

    let encoderError: Error | null = null;
    const videoEncoder = new VideoEncoderCtor({
      output: (chunk: any, meta: any) => muxer.addVideoChunk(chunk, meta),
      error: (err: any) => {
        encoderError = err instanceof Error ? err : new Error(String(err));
      },
    });
    videoEncoder.configure(chosenCfg);

    const frameDurationUs = Math.round(1_000_000 / fps);

    for (let f = 0; f < totalFrames; f++) {
      if (encoderError) throw encoderError;

      while (videoEncoder.encodeQueueSize > 8) {
        await new Promise((r) => setTimeout(r, 4));
      }

      const { sceneIndex } = this.renderGlobalFrame(manifest, f);

      const vf = new VideoFrameCtor(this.outputCanvas, {
        timestamp: f * frameDurationUs,
        duration: frameDurationUs,
      });
      videoEncoder.encode(vf, { keyFrame: f % fps === 0 });
      vf.close(); // Immediate GPU/RAM disposal per frame!

      if (f % 30 === 0 || f === totalFrames - 1) {
        const mem = this.sampleMemoryMb();
        if (mem > peakMemoryMb) peakMemoryMb = mem;
        const elapsedSec = Math.max(0.01, (performance.now() - tStart) / 1000);
        onProgress?.({
          frame: f + 1,
          totalFrames,
          sceneIndex,
          totalScenes: manifest.scenes.length,
          percent: Math.round(((f + 1) / totalFrames) * 95),
          effectiveFps: Math.round(((f + 1) / elapsedSec) * 10) / 10,
          memoryMb: mem,
          statusText: `Cảnh ${sceneIndex + 1}/${manifest.scenes.length} · Frame ${f + 1}/${totalFrames}`,
        });
        await new Promise((r) => setTimeout(r, 0));
      }
    }

    await videoEncoder.flush();
    videoEncoder.close();
    if (encoderError) throw encoderError;

    // Encode mastered 48kHz stereo AAC audio stream
    if (includeAudio && decodedAudio) {
      onProgress?.({
        frame: totalFrames,
        totalFrames,
        sceneIndex: manifest.scenes.length - 1,
        totalScenes: manifest.scenes.length,
        percent: 97,
        effectiveFps: Math.round((totalFrames / Math.max(0.01, (performance.now() - tStart) / 1000)) * 10) / 10,
        memoryMb: this.sampleMemoryMb(),
        statusText: 'Đang ghép kênh âm thanh 48kHz Stereo AAC...',
      });

      const audioEncoder = new AudioEncoderCtor({
        output: (chunk: any, meta: any) => muxer.addAudioChunk(chunk, meta),
        error: (err: any) => {
          encoderError = err instanceof Error ? err : new Error(String(err));
        },
      });
      audioEncoder.configure({
        codec: 'mp4a.40.2',
        numberOfChannels: channels,
        sampleRate,
        bitrate: 192_000,
      });

      const targetSamples = Math.min(
        decodedAudio.length,
        Math.round((totalFrames / fps) * sampleRate)
      );
      const ch0 = decodedAudio.getChannelData(0);
      const ch1 = channels > 1 ? decodedAudio.getChannelData(1) : ch0;
      const chunkFrames = 1024;

      for (let offset = 0; offset < targetSamples; offset += chunkFrames) {
        if (encoderError) throw encoderError;
        const count = Math.min(chunkFrames, targetSamples - offset);
        const planar = new Float32Array(count * channels);
        planar.set(ch0.subarray(offset, offset + count), 0);
        if (channels > 1) planar.set(ch1.subarray(offset, offset + count), count);

        const ad = new AudioDataCtor({
          format: 'f32-planar',
          sampleRate,
          numberOfFrames: count,
          numberOfChannels: channels,
          timestamp: Math.round((offset / sampleRate) * 1_000_000),
          data: planar,
        });
        while (audioEncoder.encodeQueueSize > 16) {
          await new Promise((r) => setTimeout(r, 2));
        }
        audioEncoder.encode(ad);
        ad.close();
      }

      await audioEncoder.flush();
      audioEncoder.close();
      if (encoderError) throw encoderError;
    }

    muxer.finalize();
    const blob = new Blob([target.buffer], { type: 'video/mp4' });
    const renderSeconds = Math.round(((performance.now() - tStart) / 1000) * 100) / 100;

    return {
      blob,
      totalFrames,
      durationSec: totalFrames / fps,
      fileSizeBytes: blob.size,
      codecUsed: chosenCfg.codec,
      renderSeconds,
      peakMemoryMb,
      totalShots: manifest.scenes.length,
      locationBuilds: this.locationBuildCount,
    };
  }

  public dispose(): void {
    if (this.disposed) return;
    this.disposed = true;
    this.clearActiveScene();
    this.disposeCustomTextureCache();
    this.postProcessor.dispose();
    this.renderer.dispose();
  }
}
