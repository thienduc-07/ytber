import * as THREE from 'three';
import { Muxer, ArrayBufferTarget } from 'mp4-muxer';
import { CutoutBillboardCharacter } from './cutoutCharacter';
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
import type {
  ActionActorSpec,
  CameraMoveType,
  CharacterDNASpec,
  CharacterPose,
  PacingMode,
  Scene25DSpec,
  ShotType,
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
  actionShake?: CameraShakeOffset | null
): void {
  const isSlowDread = pacingMode === 'slow_dread';
  // Slow eerie creeping progression in `slow_dread` horror mode!
  const u = Math.max(0, Math.min(1, isSlowDread && shotType === 'character_beat' ? progress * 0.72 + 0.14 : progress));
  const eu = easeInOutQuad(u);
  const flip = seed % 2 === 0 ? 1 : -1;
  const angleBias = ((seed % 5) - 2) * 0.14;
  const eerieLowY = isSlowDread ? -0.14 : 0;

  const target = new THREE.Vector3(primaryAnchor.x + 0.1, 1.38, primaryAnchor.z);
  const pos = new THREE.Vector3();
  let fov = 40;

  if (shotType === 'establishing_wide') {
    // Sweeping panoramic vista introducing the 3D location (high-to-medium cinematic glide)
    const center = focusTargetOverride ?? new THREE.Vector3(0, 1.45, -3.2);
    const sweepAng = (-0.34 + 0.68 * eu) * flip;
    const radius = 9.4 - 2.1 * eu;
    pos.set(
      center.x + Math.sin(sweepAng) * radius,
      3.85 - 1.15 * eu,
      center.z + Math.cos(sweepAng) * radius + 1.8
    );
    target.copy(center);
    fov = 46.5 - 3.2 * eu;
  } else if (shotType === 'macro_insert') {
    // Extreme close-up on an animated story detail (rail joint, clock face, creaking hinge)
    const center = focusTargetOverride ?? new THREE.Vector3(0, 0.35, 0);
    const ang = (-0.42 + 0.56 * eu) * flip;
    const radius = 1.92 - 0.44 * eu;
    pos.set(
      center.x + Math.sin(ang) * radius,
      center.y + 0.88 - 0.24 * eu,
      center.z + Math.cos(ang) * radius
    );
    target.copy(center);
    fov = 35.5 - 3.0 * eu;
  } else if (shotType === 'action_sequence') {
    // Heroic 3/4 diagonal dynamic tracking shot framed generously for 9:16 vertical Shorts
    const center = focusTargetOverride ?? new THREE.Vector3(0, 1.05, 0.2);
    const ang = (0.58 - 0.44 * eu) * flip;
    const radius = 7.45 - 1.15 * eu;
    pos.set(
      center.x + Math.sin(ang) * radius,
      center.y + 1.55 - 0.28 * eu,
      center.z + Math.cos(ang) * radius
    );
    target.set(center.x, center.y + 0.18, center.z);
    fov = 46.0 - 2.2 * eu;
  } else if (move === 'orbit') {
    const a0 = (-0.36 + angleBias) * flip;
    const a1 = (0.42 + angleBias) * flip;
    const ang = a0 + (a1 - a0) * eu;
    const radius = 3.25 - 0.58 * eu;
    pos.set(
      primaryAnchor.x + Math.sin(ang) * radius,
      1.52 + eerieLowY - 0.08 * eu,
      primaryAnchor.z + Math.cos(ang) * radius
    );
    target.set(primaryAnchor.x + 0.06 * flip, 1.38, primaryAnchor.z);
    fov = 39.5 - 2.2 * eu;
  } else if (move === 'dolly_in') {
    const a0 = (-0.28 + angleBias) * flip;
    const a1 = (0.14 + angleBias) * flip;
    const ang = a0 + (a1 - a0) * eu;
    const radius = 3.95 - 1.55 * eu;
    pos.set(
      primaryAnchor.x + Math.sin(ang) * radius,
      1.58 + eerieLowY - 0.12 * eu,
      primaryAnchor.z + Math.cos(ang) * radius
    );
    target.set(primaryAnchor.x + 0.05, 1.4, primaryAnchor.z);
    fov = 41 - 3.5 * eu;
  } else if (move === 'depth_reveal' && hasSecondary) {
    const focusBlend = easeInOutQuad(Math.min(1, Math.max(0, (u - 0.1) / 0.38)));
    pos.set(
      0.38 + 0.42 * flip * eu,
      1.54 + eerieLowY - 0.04 * eu,
      4.85 - 3.25 * eu
    );
    target.set(
      primaryAnchor.x * (1 - focusBlend) + secondaryAnchor.x * focusBlend,
      1.38 + 0.06 * focusBlend,
      primaryAnchor.z * (1 - focusBlend) + secondaryAnchor.z * focusBlend
    );
    fov = 40.5 - 2.2 * eu;
  } else if (move === 'glide_past_foreground') {
    pos.set(
      primaryAnchor.x + 1.35 * flip - 1.45 * flip * eu,
      1.62 + eerieLowY - 0.08 * eu,
      primaryAnchor.z + 4.25 - 1.35 * eu
    );
    target.set(primaryAnchor.x + 0.08 * flip, 1.36, primaryAnchor.z);
    fov = 41.5 - 1.8 * eu;
  } else {
    const ang = (0.28 + angleBias) * flip * (1 - eu * 0.55);
    const radius = 3.6 - 0.75 * eu;
    pos.set(
      primaryAnchor.x + Math.sin(ang) * radius,
      2.48 + eerieLowY - 1.02 * eu,
      primaryAnchor.z + Math.cos(ang) * radius
    );
    target.set(primaryAnchor.x + 0.12, 1.32 + 0.08 * eu, primaryAnchor.z);
    fov = 41 - 2.0 * eu;
  }

  if (focusTargetOverride && shotType === 'character_beat') {
    target.copy(focusTargetOverride);
  }

  // Creeping micro-drift (+ subtle shock shake on horror reveal + physical impact shake on action events!)
  const driftFreq = isSlowDread ? 0.75 : 1.4;
  const driftScale = shotType === 'macro_insert' ? 0.45 : 1.0;
  const driftX = (isSlowDread ? 0.022 : 0.016) * driftScale * Math.sin(localSec * driftFreq + seed);
  const driftY = (isSlowDread ? 0.018 : 0.012) * driftScale * Math.cos(localSec * (driftFreq * 0.82) + seed * 0.7);
  let shockX = 0;
  let shockY = 0;
  if (isSlowDread && shockTriggerSec != null && localSec >= shockTriggerSec && localSec < shockTriggerSec + 0.42) {
    const dt = localSec - shockTriggerSec;
    const damp = Math.exp(-dt * 9.0);
    shockX = Math.sin(dt * 48.0) * 0.048 * damp;
    shockY = Math.cos(dt * 42.0) * 0.036 * damp;
  }
  const actX = actionShake?.x ?? 0;
  const actY = actionShake?.y ?? 0;

  pos.x += driftX + shockX + actX;
  pos.y += driftY + shockY + actY;
  target.x += driftX * 0.4 + shockX * 0.65 + actX * 0.7;
  target.y += driftY * 0.4 + shockY * 0.65 + actY * 0.7;

  camera.position.copy(pos);
  camera.fov = fov;
  camera.updateProjectionMatrix();
  camera.lookAt(target);
  if (actionShake && Math.abs(actionShake.roll) > 0.0005) {
    camera.rotation.z += actionShake.roll;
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

  private activeSceneKey: string | null = null;
  private activeWorld: AssembledWorldHandle | null = null;
  private activeCharacters: Map<string, CutoutBillboardCharacter> = new Map();
  private activeActors: Map<string, { spec: ActionActorSpec; handle: ActionPrefabHandle }> = new Map();
  private activeParticles: ParticleEmitterHandle[] = [];
  private customTextureCache: Map<string, THREE.CanvasTexture> = new Map();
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
  }

  private sampleMemoryMb(): number {
    const perfAny = performance as any;
    if (perfAny?.memory?.usedJSHeapSize) {
      return Math.round((perfAny.memory.usedJSHeapSize / (1024 * 1024)) * 10) / 10;
    }
    return 0;
  }

  /**
   * Explicitly disposes active 3D world + cutout characters between scenes
   * to keep M3 8GB Unified RAM completely flat across 60s (1,800-frame) exports.
   */
  public clearActiveScene(): void {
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
    if (this.activeWorld) {
      this.activeWorld.dispose();
      this.activeWorld = null;
    }
    this.renderer.renderLists.dispose();
    this.activeSceneKey = null;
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

    for (let i = 0; i < (sc.customSvgSceneryLayers?.length ?? 0) && i < 3; i++) {
      const layer = sc.customSvgSceneryLayers![i];
      const lKey = this.getSceneryLayerKey(sc, i, layer.svg);
      if (lKey && !this.customTextureCache.has(lKey)) {
        const lTex = await rasterizeSvgToCanvasTexture(layer.svg);
        if (lTex) this.customTextureCache.set(lKey, lTex);
      }
    }

    for (const act of sc.actionActors ?? []) {
      if (act.customSvg) {
        const aKey = this.getActorSvgKey(sc, act.id, act.customSvg);
        if (aKey && !this.customTextureCache.has(aKey)) {
          const aTex = await rasterizeSvgToCanvasTexture(act.customSvg);
          if (aTex) this.customTextureCache.set(aKey, aTex);
        }
      }
    }
  }

  public async prepareAllCustomProps(manifest: Story25DManifest): Promise<void> {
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
    const shotType: ShotType = sc.shotType ?? 'character_beat';
    const actorSig = (sc.actionActors ?? []).map((a) => `${a.id}:${a.prefab}`).join(',');
    const blockCount = sc.custom3DBlocks?.length ?? 0;
    const layerCount = sc.customSvgSceneryLayers?.length ?? 0;
    const sceneKey = `${manifest.storyId}_${sc.sceneIndex}_${shotType}_${sc.cameraSeed}_${sc.worldSpec.terrain}_${sc.worldSpec.backdrop}_${sc.worldSpec.stylePalette}_${sc.propSpec?.headline ?? ''}_${customKey ?? ''}_${bgKey ?? ''}_${actorSig}_${blockCount}_${layerCount}`;
    if (this.activeSceneKey === sceneKey && this.activeWorld) {
      return;
    }

    this.clearActiveScene();

    const propTex = this.cloneCachedTexture(customKey);
    const backdropTex = this.cloneCachedTexture(bgKey);
    const sceneryLayers: SceneryLayerInput[] = [];
    for (let i = 0; i < (sc.customSvgSceneryLayers?.length ?? 0) && i < 3; i++) {
      const layer = sc.customSvgSceneryLayers![i];
      const tex = this.cloneCachedTexture(this.getSceneryLayerKey(sc, i, layer.svg));
      if (tex) sceneryLayers.push({ spec: layer, texture: tex });
    }

    const hasBucklingTrack = (sc.actionActors ?? []).some(
      (a) => a.prefab === 'buckling_rail_track'
    );
    const suppressFraming =
      shotType === 'establishing_wide' ||
      shotType === 'macro_insert' ||
      shotType === 'action_sequence';

    const world = assembleDynamic3DWorld(
      this.scene,
      sc.worldSpec,
      shotType === 'character_beat' ? sc.propSpec : null,
      manifest.pacingMode ?? 'fast_viral',
      propTex,
      {
        custom3DBlocks: sc.custom3DBlocks,
        customSvgSceneryLayers: sceneryLayers,
        customBackdropTexture: backdropTex,
        suppressStaticCanyonTrack: hasBucklingTrack,
        suppressForegroundFraming: suppressFraming,
      }
    );
    this.activeWorld = world;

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

  private resolveCharacterPose(sc: Scene25DSpec, charId: string, localSec: number, fps: number): CharacterPose {
    let pose: CharacterPose = 'neutral';
    for (const cue of sc.actingCues || []) {
      if (cue.characterId !== charId) continue;
      // Trigger pose 2 frames BEFORE key spoken word (default leadFrames = 2)!
      const leadSec = (cue.leadFrames ?? 2) / Math.max(1, fps);
      if (localSec >= cue.triggerSec - leadSec) {
        pose = cue.pose;
      }
    }
    return pose;
  }

  private resolveViseme(sc: Scene25DSpec, charId: string, globalSec: number, localSec: number): VisemeCode {
    for (const v of sc.visemes || []) {
      if (v.speakerId && v.speakerId !== charId) continue;
      const inRange =
        (globalSec >= v.startSec && globalSec <= v.endSec) ||
        (localSec >= v.startSec && localSec <= v.endSec && v.endSec <= sc.durationSec + 0.15);
      if (inRange) return v.viseme;
    }
    return 'rest';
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
        heroActionTarget = new THREE.Vector3(
          entry.handle.group.position.x,
          entry.handle.group.position.y + 0.95,
          entry.handle.group.position.z
        );
      }
    }

    if (!heroActionTarget && this.activeActors.size > 0) {
      const first = this.activeActors.values().next().value!;
      heroActionTarget = new THREE.Vector3(
        first.handle.group.position.x,
        first.handle.group.position.y + 0.32,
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

    // 3. Position cinematic camera for the active shotType + apply impact shake
    const focusOverride = sc.cameraTargetOverride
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
      shockCue ? shockCue.triggerSec : sc.sfxCue?.offsetSec ?? null,
      focusOverride,
      totalShake
    );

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

    const charTint = new THREE.Color(world.palette.characterTintHex);
    for (const [cid, ch] of this.activeCharacters.entries()) {
      const pose = this.resolveCharacterPose(sc, cid, localSec, fps);
      const viseme = this.resolveViseme(sc, cid, globalSec, localSec);
      ch.setState(pose, viseme, globalSec);
      ch.updateBillboardAndLight(this.camera.position, charTint);
    }

    this.renderer.render(this.scene, this.camera);

    // Composite WebGL output + colored cinema vignette + crisp Vietnamese Shorts captions
    this.outCtx.drawImage(this.webglCanvas, 0, 0, this.width, this.height);
    this.drawVignette(world.palette.vignetteRgba);
    this.drawActiveCaption(sc, globalSec, localSec);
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

  private drawVignette(edgeRgba: string): void {
    const ctx = this.outCtx;
    const cx = this.width * 0.5;
    const cy = this.height * 0.45;
    const grad = ctx.createRadialGradient(cx, cy, this.width * 0.34, cx, cy, this.height * 0.68);
    grad.addColorStop(0.0, 'rgba(255, 224, 175, 0.02)');
    grad.addColorStop(0.6, 'rgba(32, 26, 56, 0.0)');
    grad.addColorStop(1.0, edgeRgba);
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, this.width, this.height);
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
    const x = this.width * 0.5;
    const y = this.height * 0.805;

    ctx.save();
    ctx.translate(x, y);
    ctx.scale(popScale, popScale);
    ctx.font = '900 80px "Montserrat", "Inter", "SF Pro Display", "Helvetica Neue", Arial, sans-serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';

    ctx.fillStyle = 'rgba(28, 22, 46, 0.72)';
    ctx.fillText(text, 0, 10, this.width - 110);

    ctx.strokeStyle = '#1A1614';
    ctx.lineWidth = 21;
    ctx.strokeText(text, 0, 0, this.width - 110);

    ctx.fillStyle = activeCue.emphasis ? '#FFD862' : '#FFFFFF';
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
    };
  }

  public dispose(): void {
    if (this.disposed) return;
    this.disposed = true;
    this.clearActiveScene();
    this.disposeCustomTextureCache();
    this.renderer.dispose();
  }
}
