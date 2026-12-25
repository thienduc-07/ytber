/**
 * Engine V7 Master Runtime (`frontend/src/engine3d/EngineV7Runtime.ts`).
 *
 * Orchestrates Three.js WebGL Cel-Shaded 3D World + 2D-in-3D Character Rigs +
 * 5 Universal Modifiers + 2D HUD Composite Canvas (`#v7-output-canvas`):
 *   - Active Zone Isolation 100% (ONLY active beat's zone visible; zero bleed!)
 *   - Strict Single-Instance Character Lock (no ghost clones, non-sticky faceTint/faceEffect!)
 *   - Clean 2–4 word `video_1.mp4` subtitles (`y ≈ 75%`, `#18181D` stroke, NO heavy dark box)
 *   - Script-authored top pill (`topPillLabel`) in the active zone palette
 *   - `split_screen_vs` dual-view composite only for explicit, distinct A-vs-B comparison entities
 *   - Real `iris_wipe` circular close over last `0.65s` + `0.20s` pure black hold
 *   - Full `.dispose()` discipline for M3 8GB RAM!
 */

import * as THREE from 'three';
import type {
  BeatV7,
  DebugStateV7,
  StoryboardV7,
  ZoneV7,
} from './typesV7';
import { CameraDirectorV7, resolveCharacterStagingPositions } from './CameraDirectorV7';
import { CharacterRigV7 } from './CharacterRigV7';
import { ActiveModifierHandleV7, buildZoneModifiersV7 } from './modifiers3d';
import { assembleObject3DV7, AssembledObjectV7 } from './objectAssembler';
import { V7AssetLoader } from './assetLoaderV7';
import {
  drawCinematicColorGradeLayer,
  drawBeatEntryTransitionOverlay,
  drawExplainerOverlaysLayer,
  chunkKineticCaptionWords,
  drawKineticSubtitlesLayer,
  drawLookDevMoodPostLayer,
  drawSubtleMoodVfxLayer,
  OverlayAvoidRectV7,
} from './overlaysAndMoodV7';
import {
  DisposableBag,
  INK_HEX,
  LOOK_DEV_PALETTES,
  LOOK_DEV_STYLE,
  preloadSvgImage,
  resolveLookDevMood,
  setInkOutlineViewportHeight,
  type LookDevMoodV7,
} from './toonMaterials';
import { buildZoneTopologyV7, BuiltTopologyV7 } from './topologyBuilder';

export type V7AspectRatioV7 = '9:16' | '16:9' | '1:1';

export function getV7FrameDimensions(aspectRatio: V7AspectRatioV7 = '9:16', preview = false): { width: number; height: number } {
  const finalSize = aspectRatio === '16:9'
    ? { width: 1920, height: 1080 }
    : aspectRatio === '1:1'
      ? { width: 1080, height: 1080 }
      : { width: 1080, height: 1920 };
  const divisor = preview ? 2 : 1;
  return { width: finalSize.width / divisor, height: finalSize.height / divisor };
}

interface MountedZoneV7 {
  spec: ZoneV7;
  root: THREE.Group;
  topology: BuiltTopologyV7;
  objects: Map<string, AssembledObjectV7>;
  modifiers: Map<string, ActiveModifierHandleV7>;
  neutralStage: THREE.Group | null;
  shadowCatcher: THREE.Mesh;
}

export function hasExplicitSplitScreenContrast(beat: BeatV7): boolean {
  if (beat.camera?.shotType !== 'split_screen_vs') return false;
  const left = beat.comparison?.left;
  const right = beat.comparison?.right;
  const leftId = String(left?.entityId || '').trim();
  const rightId = String(right?.entityId || '').trim();
  const leftLabel = String(left?.label || '').trim().toLocaleLowerCase();
  const rightLabel = String(right?.label || '').trim().toLocaleLowerCase();
  return Boolean(leftId && rightId && leftId !== rightId && leftLabel && rightLabel && leftLabel !== rightLabel);
}

function projectObjectRect(
  object: THREE.Object3D,
  camera: THREE.Camera,
  width: number,
  height: number,
): OverlayAvoidRectV7 | null {
  const bounds = new THREE.Box3().setFromObject(object);
  if (bounds.isEmpty()) return null;
  const points = [
    new THREE.Vector3(bounds.min.x, bounds.min.y, bounds.min.z),
    new THREE.Vector3(bounds.min.x, bounds.min.y, bounds.max.z),
    new THREE.Vector3(bounds.min.x, bounds.max.y, bounds.min.z),
    new THREE.Vector3(bounds.min.x, bounds.max.y, bounds.max.z),
    new THREE.Vector3(bounds.max.x, bounds.min.y, bounds.min.z),
    new THREE.Vector3(bounds.max.x, bounds.min.y, bounds.max.z),
    new THREE.Vector3(bounds.max.x, bounds.max.y, bounds.min.z),
    new THREE.Vector3(bounds.max.x, bounds.max.y, bounds.max.z),
  ].map((point) => point.project(camera));
  const xs = points.map((point) => (point.x * 0.5 + 0.5) * width);
  const ys = points.map((point) => (-point.y * 0.5 + 0.5) * height);
  const x = Math.max(0, Math.min(...xs));
  const y = Math.max(0, Math.min(...ys));
  const right = Math.min(width, Math.max(...xs));
  const bottom = Math.min(height, Math.max(...ys));
  if (right <= x || bottom <= y) return null;
  return { x, y, width: right - x, height: bottom - y };
}

export class EngineV7Runtime {
  private readonly outputCanvas: HTMLCanvasElement;
  private readonly outCtx: CanvasRenderingContext2D;
  private readonly webglCanvas: HTMLCanvasElement;
  private readonly renderer: THREE.WebGLRenderer;
  private readonly scene: THREE.Scene;
  private readonly camera: THREE.PerspectiveCamera;
  private readonly ambientLight = new THREE.AmbientLight(0xffffff, 1.0);
  private readonly keyLight = new THREE.DirectionalLight(0xfff0d7, 1.8);
  private readonly cameraDirector = new CameraDirectorV7();

  private bag = new DisposableBag();
  private svgCache = new Map<string, HTMLImageElement>();
  private storyboard: StoryboardV7 | null = null;
  private mountedZones = new Map<string, MountedZoneV7>();
  private assetLoader: V7AssetLoader | null = null;
  private characterRigs = new Map<string, CharacterRigV7>();
  private characterGroup = new THREE.Group();
  private width: number;
  private height: number;
  private rendererLabel = 'unknown';
  private readonly bloomCanvas: HTMLCanvasElement;
  private readonly bloomCtx: CanvasRenderingContext2D;
  private readonly fogTmpColor = new THREE.Color();
  private readonly paletteShadowTmp = new THREE.Color();
  private readonly assetFocusTmp = new THREE.Vector3();

  constructor(outputCanvas: HTMLCanvasElement, width = 1080, height = 1920) {
    this.outputCanvas = outputCanvas;
    this.width = width;
    this.height = height;
    this.outputCanvas.width = width;
    this.outputCanvas.height = height;
    this.outCtx = this.outputCanvas.getContext('2d')!;

    this.webglCanvas = document.createElement('canvas');
    this.webglCanvas.width = width;
    this.webglCanvas.height = height;

    this.renderer = new THREE.WebGLRenderer({
      canvas: this.webglCanvas,
      antialias: false,
      alpha: false,
      preserveDrawingBuffer: false,
      powerPreference: 'low-power',
    });
    this.renderer.setSize(width, height, false);
    this.renderer.setPixelRatio(1);
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.06;
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    setInkOutlineViewportHeight(height);

    try {
      const gl = this.renderer.getContext();
      const dbg = gl.getExtension('WEBGL_debug_renderer_info');
      this.rendererLabel = dbg
        ? String(gl.getParameter(dbg.UNMASKED_RENDERER_WEBGL))
        : String(gl.getParameter(gl.RENDERER));
    } catch {
      this.rendererLabel = 'webgl';
    }

    this.bloomCanvas = document.createElement('canvas');
    this.bloomCanvas.width = Math.max(96, Math.round(width / 4));
    this.bloomCanvas.height = Math.max(96, Math.round(height / 4));
    this.bloomCtx = this.bloomCanvas.getContext('2d')!;

    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color('#28313A');
    this.scene.add(this.ambientLight);
    this.keyLight.position.set(-4, 8, 6);
    this.scene.add(this.keyLight);
    this.camera = new THREE.PerspectiveCamera(44, width / height, 0.1, 220);
    this.characterGroup.name = '__v7_characters';
    this.scene.add(this.characterGroup);
  }

  getRendererInfo(): string {
    return this.rendererLabel;
  }

  private clearMountedScene(): void {
    if (this.assetLoader) {
      this.assetLoader.dispose();
      this.assetLoader = null;
    }
    for (const mz of this.mountedZones.values()) {
      this.scene.remove(mz.root);
    }
    this.mountedZones.clear();

    for (const rig of this.characterRigs.values()) {
      this.characterGroup.remove(rig.root);
    }
    this.characterRigs.clear();

    this.bag.disposeAll();
    this.bag = new DisposableBag();
    this.svgCache.clear();
  }

  async loadStoryboard(sb: StoryboardV7): Promise<{ ok: boolean; renderer: string; zones: number; beats: number }> {
    this.clearMountedScene();
    this.storyboard = sb;

    // 1. Collect & pre-decode EVERY declarative SVG into `svgCache` so frame stepping is 100% synchronous!
    const svgStrings = new Set<string>();
    for (const z of sb.world?.zones || []) {
      for (const surf of [z.topology?.floorSurface, z.topology?.wallSurface, z.topology?.ceilingSurface]) {
        if (surf?.svgMarkup) svgStrings.add(surf.svgMarkup);
        if (surf?.decalSvg) svgStrings.add(surf.decalSvg);
      }
      for (const obj of z.objects3D || []) {
        if (obj.svgMarkup) svgStrings.add(obj.svgMarkup);
        if (obj.svgStates) {
          for (const v of Object.values(obj.svgStates)) {
            if (v) svgStrings.add(v);
          }
        }
        for (const p of obj.parts || []) {
          if (p.svgMarkup) svgStrings.add(p.svgMarkup);
          if (p.surface?.svgMarkup) svgStrings.add(p.surface.svgMarkup);
          if (p.surface?.decalSvg) svgStrings.add(p.surface.decalSvg);
        }
      }
      for (const modifier of z.modifiers || []) {
        if (modifier.screenSvg) svgStrings.add(modifier.screenSvg);
      }
    }
    for (const c of sb.cast || []) {
      if (c.customHeadgearSvg) svgStrings.add(c.customHeadgearSvg);
      if (c.customBadgeSvg) svgStrings.add(c.customBadgeSvg);
      if (c.heldPropSvg) svgStrings.add(c.heldPropSvg);
    }
    for (const b of sb.beats || []) {
      for (const override of b.modifierOverrides || []) {
        const screenSvg = typeof override.screenSvg === 'string' ? override.screenSvg : '';
        if (screenSvg) svgStrings.add(screenSvg);
      }
      for (const st of b.staging || []) {
        if (st.twoHandAction?.propSvg) svgStrings.add(st.twoHandAction.propSvg);
      }
    }

    await Promise.all(
      Array.from(svgStrings).map(async (raw) => {
        const img = await preloadSvgImage(raw);
        if (img) this.svgCache.set(raw, img);
      })
    );

    // 2. Build all zones up-front (isolated via `zone.root.visible = false` except active zone!)
    for (const z of sb.world?.zones || []) {
      const zRoot = new THREE.Group();
      zRoot.name = `zone_root_${z.id}`;
      zRoot.visible = false;

      const topology = buildZoneTopologyV7(z, this.bag, this.svgCache);
      const backdropShadowCatcher = new THREE.Mesh(
        this.bag.trackGeometry(new THREE.PlaneGeometry(60, 60)),
        this.bag.trackMaterial(new THREE.ShadowMaterial({ color: 0x18212b, opacity: 0.2 })),
      );
      backdropShadowCatcher.name = `__v7_bg_plate_shadow_catcher_${z.id}`;
      backdropShadowCatcher.userData.v7BackdropShadowCatcher = true;
      backdropShadowCatcher.rotation.x = -Math.PI / 2;
      backdropShadowCatcher.position.y = -0.015;
      backdropShadowCatcher.receiveShadow = true;
      backdropShadowCatcher.visible = false;
      topology.group.add(backdropShadowCatcher);
      topology.setBackdropMode(false);
      zRoot.add(topology.group);
      const isStreetZone = /street|road|avenue|highway|roadside|boulevard/i.test(z.id || '');
      let neutralStage: THREE.Group | null = null;
      if (!isStreetZone) {
        neutralStage = new THREE.Group();
        neutralStage.name = `__v7_neutral_stage_${z.id}`;
        neutralStage.visible = false;
        const floorMaterial = this.bag.trackMaterial(new THREE.MeshBasicMaterial({
          color: 0x303941, toneMapped: false,
        }));
        const wallMaterial = this.bag.trackMaterial(new THREE.MeshBasicMaterial({
          color: 0x252E38, toneMapped: false,
        }));
        const floor = new THREE.Mesh(this.bag.trackGeometry(new THREE.PlaneGeometry(40, 40)), floorMaterial);
        floor.name = '__v7_neutral_stage_floor';
        floor.rotation.x = -Math.PI / 2;
        floor.position.y = -0.035;
        floor.receiveShadow = true;
        const wall = new THREE.Mesh(this.bag.trackGeometry(new THREE.PlaneGeometry(40, 18)), wallMaterial);
        wall.name = '__v7_neutral_stage_backdrop';
        wall.position.set(0, 8.5, -14);
        neutralStage.add(floor, wall);
        zRoot.add(neutralStage);
      }

      const objects = new Map<string, AssembledObjectV7>();
      for (const objSpec of z.objects3D || []) {
        const assembled = assembleObject3DV7(objSpec, this.bag, this.svgCache, z.palette?.accent);
        zRoot.add(assembled.root);
        objects.set(objSpec.id, assembled);
      }

      const modifiers = buildZoneModifiersV7(z.modifiers || [], objects, this.bag, this.svgCache, z.palette?.accent);
      for (const handle of modifiers.values()) {
        // Attach to the real target object when the modifier provides one so it
        // inherits target transforms/visibility; otherwise mount at zone root.
        (handle.attachTo ?? zRoot).add(handle.group);
      }

      this.scene.add(zRoot);
      this.mountedZones.set(z.id, {
        spec: z,
        root: zRoot,
        topology,
        objects,
        modifiers,
        neutralStage,
        shadowCatcher: backdropShadowCatcher,
      });
    }

    // 3. Build single-instance Character Rigs for every cast member
    for (const cm of sb.cast || []) {
      const rig = new CharacterRigV7(cm, this.bag);
      rig.root.visible = false;
      this.characterGroup.add(rig.root);
      this.characterRigs.set(cm.id, rig);
    }

    // 3.5. Load optional Phase 3B URL assets (bg_plate / prop_25d / hero_glb) over HTTP.
    // Failures keep clean empty slots and never fabricate yellow fallback geometry.
    const assetLoader = new V7AssetLoader();
    this.assetLoader = assetLoader;
    this.scene.add(assetLoader.root);
    await assetLoader.mountStoryboard(sb);
    if (this.assetLoader !== assetLoader || this.storyboard !== sb) {
      // Storyboard was replaced or runtime disposed while assets were loading.
      assetLoader.dispose();
      return { ok: false, renderer: this.rendererLabel, zones: this.mountedZones.size, beats: 0 };
    }

    // Ensure beat timing fields exist even if loaded raw before backend audio pass
    let cursor = 0;
    for (let i = 0; i < (sb.beats || []).length; i++) {
      const b = sb.beats[i];
      if (typeof b.startSec !== 'number' || typeof b.endSec !== 'number' || b.endSec <= b.startSec) {
        const dur = Math.max(0.5, b.durationSec || 2.4);
        b.startSec = cursor;
        b.endSec = cursor + dur;
        cursor = b.endSec;
      } else {
        cursor = Math.max(cursor, b.endSec);
      }
    }
    if (!sb.totalDurationSec || sb.totalDurationSec <= 0) {
      sb.totalDurationSec = Math.max(1.0, cursor);
    }

    // Render frame 0 immediately
    this.seekAndRender(0);
    return {
      ok: true,
      renderer: this.rendererLabel,
      zones: this.mountedZones.size,
      beats: (sb.beats || []).length,
    };
  }

  private syncAssetLayer(
    timeSec: number,
    beat: BeatV7,
    lookDevMood: LookDevMoodV7,
    activeZoneId: string,
    activeZone: MountedZoneV7 | undefined,
    focusPosition?: THREE.Vector3
  ): void {
    const loader = this.assetLoader;
    if (!loader) return;
    loader.update({
      timeSec,
      beat,
      camera: this.camera,
      mood: lookDevMood,
      activeZoneId,
      focusPosition,
    });
    if (!activeZone) return;
    const hasActiveBgPlate = loader.hasActiveBgPlate(activeZoneId);
    const shadowCatcherMaterial = activeZone.shadowCatcher.material as THREE.ShadowMaterial;
    shadowCatcherMaterial.opacity = hasActiveBgPlate ? 0.075 : 0.2;
    shadowCatcherMaterial.color.set(hasActiveBgPlate ? 0x283444 : 0x18212b);
    if (activeZone.neutralStage) activeZone.neutralStage.visible = false;
    // Topology supplies the full 3D environment when there is no plate, and its
    // backdrop mode keeps only the authored foreground/floor when a plate is active.
    activeZone.topology.group.visible = true;
    activeZone.topology.setBackdropMode(hasActiveBgPlate);
    activeZone.topology.applyLookDevLighting({
      mood: hasActiveBgPlate ? 'day_dramatic' : lookDevMood,
      cameraPosition: this.camera.position,
    });
  }

  private findBeatAtTime(timeSec: number): { beat: BeatV7; prevBeat: BeatV7 | null; beatNorm: number; isLastBeat: boolean } {
    const beats = this.storyboard?.beats || [];
    if (beats.length === 0) {
      throw new Error('Storyboard V7 has no beats');
    }
    const clampedT = Math.max(0, timeSec);
    for (let i = 0; i < beats.length; i++) {
      const b = beats[i];
      if (clampedT >= b.startSec && (clampedT < b.endSec || i === beats.length - 1)) {
        const dur = Math.max(0.05, b.endSec - b.startSec);
        return {
          beat: b,
          prevBeat: i > 0 ? beats[i - 1] : null,
          beatNorm: Math.max(0, Math.min(1, (clampedT - b.startSec) / dur)),
          isLastBeat: i === beats.length - 1,
        };
      }
    }
    const last = beats[beats.length - 1];
    return { beat: last, prevBeat: beats.length > 1 ? beats[beats.length - 2] : null, beatNorm: 1.0, isLastBeat: true };
  }

  /**
   * Pure deterministic frame evaluation at exact timestamp `timeSec`.
   * Zero RAF drift — identical pixels for any given `timeSec`!
   */
  seekAndRender(timeSec: number): DebugStateV7 {
    if (!this.storyboard) {
      throw new Error('No V7 storyboard loaded');
    }

    const sb = this.storyboard;
    const { beat, prevBeat, beatNorm, isLastBeat } = this.findBeatAtTime(timeSec);
    // 1. ACTIVE ZONE ISOLATION 100% — ONLY `beat.zoneId` is visible!
    const visibleZoneIds: string[] = [];
    let activeZone: MountedZoneV7 | undefined;
    for (const [zid, mz] of this.mountedZones.entries()) {
      const isMatch = zid === beat.zoneId;
      mz.root.visible = isMatch;
      if (isMatch) {
        visibleZoneIds.push(zid);
        activeZone = mz;
      }
    }
    if (!activeZone && this.mountedZones.size > 0) {
      const firstEntry = this.mountedZones.entries().next().value;
      if (firstEntry) {
        firstEntry[1].root.visible = true;
        visibleZoneIds.push(firstEntry[0]);
        activeZone = firstEntry[1];
      }
    }
    const activeAssetZoneId = activeZone?.spec.id || beat.zoneId;
    const stagingWithPos = resolveCharacterStagingPositions(beat, beatNorm);
    const assetFocusPosition = stagingWithPos.length > 0
      ? this.assetFocusTmp.set(...stagingWithPos[0].pos)
      : undefined;

    // 2. Update active zone dynamic environment (smooth sky/starfield/lighting lerp!), topology, objects & modifiers
    const requestedLookDevMood: LookDevMoodV7 = resolveLookDevMood(beat.bgmMood, beat.moodPreset);
    const storyGenre = String((sb as unknown as { genre?: string }).genre || '');
    const stagingMood = JSON.stringify(beat.staging || []);
    const moodText = `${storyGenre} ${activeZone?.spec.id || ''} ${beat.bgmMood || ''} ${beat.moodPreset || ''} ${beat.energy || ''} ${stagingMood}`.toLowerCase();
    const isNegativeMood = /fear|tense|tension|worried|cautious|sad|horror|dread|panic|nervous/.test(moodText);
    const lookDevMood: LookDevMoodV7 = isNegativeMood ? 'night_noir' : requestedLookDevMood;
    this.assetLoader?.update({
      timeSec,
      beat,
      camera: this.camera,
      mood: lookDevMood,
      activeZoneId: activeAssetZoneId,
      focusPosition: assetFocusPosition,
    });
    const hasActiveBgPlate = Boolean(this.assetLoader?.hasActiveBgPlate(activeAssetZoneId));
    const activeModifierIds = new Set(beat.activeModifiers || []);
    if (activeZone) {
      const sameZonePrev = prevBeat && prevBeat.zoneId === beat.zoneId ? prevBeat.environment : null;
      const envT = sameZonePrev ? Math.max(0, Math.min(1, beatNorm / 0.32)) : 1.0;
      const envLerpT = envT * envT * (3 - 2 * envT);
      const appliedEnv = activeZone.topology.applyEnvironment(
        beat.environment || activeZone.spec.environment,
        sameZonePrev || activeZone.spec.environment,
        envLerpT,
        timeSec
      );
      const zoneLabel = `${activeZone.spec.id} ${beat.zoneId}`.toLowerCase();
      const isStreetZone = /street|road|avenue|highway|roadside|boulevard/.test(zoneLabel);
      const hasBackdrop = hasActiveBgPlate;
      const stageColor = isNegativeMood ? '#101827' : isStreetZone ? '#47525B' : '#303941';
      const isNightNoir = lookDevMood === 'night_noir';
      this.paletteShadowTmp.set(LOOK_DEV_PALETTES[lookDevMood].shadowHex);
      this.fogTmpColor
        .set(!hasBackdrop && !isStreetZone ? stageColor : (appliedEnv.bgColor || stageColor))
        .lerp(this.paletteShadowTmp, isNightNoir ? 0.26 : 0.035);
      this.scene.background = this.fogTmpColor.clone();
      this.ambientLight.color.set(isNegativeMood ? '#879BB8' : '#FFF3DE');
      this.ambientLight.intensity = isNegativeMood ? 0.28 : 0.92;
      this.keyLight.color.set(isNegativeMood ? '#7898C2' : '#FFF0D7');
      this.keyLight.intensity = isNegativeMood ? 0.82 : 2.15;
      if (activeZone.neutralStage?.visible) {
        activeZone.neutralStage.traverse((object) => {
          const mesh = object as THREE.Mesh;
          if (!mesh.isMesh || !mesh.material) return;
          const materialList = Array.isArray(mesh.material) ? mesh.material : [mesh.material];
          for (const material of materialList) {
            if (!('color' in material)) continue;
            const color = mesh.name.includes('backdrop')
              ? (isNegativeMood ? '#080F1A' : '#56636C')
              : (isNegativeMood ? '#101827' : '#727B80');
            (material as THREE.MeshBasicMaterial).color.set(color);
          }
        });
      }
      const fogDensity = isNegativeMood ? Math.max(0.026, appliedEnv.fogDensity) : appliedEnv.fogDensity;
      if (fogDensity > 0.0005) {
        this.fogTmpColor
          .set(isNegativeMood ? '#263449' : (appliedEnv.fogColor || '#667783'))
          .lerp(this.paletteShadowTmp, isNightNoir ? 0.34 : 0.06);
        this.scene.fog = new THREE.FogExp2(
          this.fogTmpColor,
          fogDensity * (isNightNoir ? 1.08 : 0.88)
        );
      } else {
        this.scene.fog = null;
      }

      activeZone.topology.update(timeSec, beatNorm);

      // Reset all objects to base, enforce strict per-beat `visibleBeatIds` (including split sub-beats), run animations
      for (const obj of activeZone.objects.values()) {
        obj.resetToBase();
        const allowedBeats = obj.spec.visibleBeatIds;
        if (allowedBeats && allowedBeats.length > 0) {
          const isAllowed = allowedBeats.some(
            (id) => id === beat.beatId || beat.beatId.startsWith(`${id}_`)
          );
          if (!isAllowed) {
            obj.root.visible = false;
          }
        }
        obj.updateAnimation(timeSec, beatNorm);
      }
      for (const ov of beat.propOverrides || []) {
        const target = activeZone.objects.get(ov.propId);
        if (target) {
          target.applyOverride(ov, beatNorm, this.svgCache);
        }
      }

      // Evaluate all modifiers (active ones animate; inactive ones stay reset)
      const overrideMap = new Map<string, Record<string, unknown>>();
      for (const mo of beat.modifierOverrides || []) {
        if (mo.id) overrideMap.set(String(mo.id), mo);
      }
      for (const [mid, handle] of activeZone.modifiers.entries()) {
        handle.update(activeModifierIds.has(mid), beatNorm, timeSec, overrideMap.get(mid));
      }
    }

    // 3. STRICT SINGLE-INSTANCE CHARACTER STAGING + NON-STICKY RESET + LIP-SYNC GATE!
    const setRigOpacity = (rig: CharacterRigV7, opacity: number) => {
      rig.root.traverse((object) => {
        const material = (object as THREE.Mesh).material;
        if (!material) return;
        for (const item of Array.isArray(material) ? material : [material]) {
          if ('opacity' in item) {
            item.transparent = true;
            item.opacity = Math.max(0, Math.min(1, opacity));
          }
        }
      });
    };
    for (const rig of this.characterRigs.values()) {
      rig.root.visible = false;
      setRigOpacity(rig, 1);
    }

    const renderedCharacterIds: string[] = [];
    const speechTiming = sb.audioTimeline?.find(
      (entry) => String(entry.beat_id) === String(beat.beatId)
    );
    const speechStart = speechTiming?.speech_start;
    const speechEnd = speechTiming?.speech_end;
    const actualSpeechActive = speechTiming
      ? timeSec >= speechTiming.speech_start && timeSec < speechTiming.speech_end
      : true;
    const speechNorm = speechTiming && speechTiming.speech_end > speechTiming.speech_start
      ? Math.max(0, Math.min(1, (timeSec - speechTiming.speech_start) / (speechTiming.speech_end - speechTiming.speech_start)))
      : beatNorm;
    // Narrator remains off-screen by default; only the explicitly marked host may lip-sync on narrator beats.
    const narratorHostId = beat.speech?.mode === 'narrator'
      ? sb.cast?.find((character) => character.isHost)?.id || null
      : null;
    const narratorHostOnScreen = Boolean(
      narratorHostId && (beat.staging || []).some((stage) => stage.characterId === narratorHostId)
    );
    // Actual audio timing controls RMS/lip-sync when available; older storyboards keep the old beat clock.
    const rmsArr = beat.rmsEnvelope || [];
    let rmsAmp = 0.0;
    if (rmsArr.length > 0 && actualSpeechActive) {
      const idx = Math.min(rmsArr.length - 1, Math.floor(speechNorm * rmsArr.length));
      rmsAmp = Number(rmsArr[idx] || 0);
    } else if (
      actualSpeechActive
      && (!speechTiming || rmsArr.length === 0)
      && (beat.speech?.mode === 'dialogue' || narratorHostOnScreen)
    ) {
      // Deterministic preview fallback only for the dialogue speaker or staged narrator host.
      rmsAmp = Math.max(0, 0.35 + 0.35 * Math.sin(timeSec * 16.0));
    }

    // Strict single-target lip-sync: dialogue speaker, or explicitly marked on-screen narrator host.
    const lipSyncTargetId = beat.speech?.mode === 'dialogue'
      ? beat.speech?.lipSyncTargetId || beat.speech?.speakerId || null
      : narratorHostId;

    // Position every staged character (enforcing `|dx| >= 0.58m` clearance!)
    // `stagingWithPos` and `assetFocusPosition` are prepared before the asset-layer update above.

    // 4. Camera evaluation + WebGL render (handles BOTH standard 3D & `split_screen_vs`!)
    const isSplitVs = hasExplicitSplitScreenContrast(beat);
    this.cameraDirector.applyToCamera(this.camera, beat, beatNorm, timeSec, undefined, prevBeat, activeZone?.spec.topology);
    if (hasActiveBgPlate) this.camera.rotateX(THREE.MathUtils.degToRad(1.6));
    // Phase 3B asset layer: camera-following parallax bg plate, billboard props, hero GLB.
    this.syncAssetLayer(timeSec, beat, lookDevMood, activeAssetZoneId, activeZone, assetFocusPosition);

    // Update character rigs & billboard cleanly toward camera
    for (let i = 0; i < stagingWithPos.length; i++) {
      const { st, pos } = stagingWithPos[i];
      const rig = this.characterRigs.get(st.characterId);
      if (!rig) continue;
      rig.root.visible = true;
      rig.root.position.set(pos[0], pos[1], pos[2]);
      rig.faceCamera(this.camera.position);

      const closeNeighbor = stagingWithPos.some(
        (other, oi) => oi !== i && Math.abs(other.pos[0] - pos[0]) < 1.15
      );
      // Phase 4A: pass beat mood / energy / speech context into the modular rig performance.
      const speechMeta = beat.speech as
        | (typeof beat.speech & { startSec?: number; endSec?: number })
        | undefined;
      const windowStart = Number.isFinite(speechStart)
        ? Number(speechStart)
        : Number.isFinite(speechMeta?.startSec)
        ? Number(speechMeta?.startSec)
        : Number.isFinite(beat.startSec)
        ? Number(beat.startSec)
        : 0;
      const windowEnd = Number.isFinite(speechEnd)
        ? Number(speechEnd)
        : Number.isFinite(speechMeta?.endSec)
        ? Number(speechMeta?.endSec)
        : Number.isFinite(beat.audioEndSec)
        ? Number(beat.audioEndSec)
        : windowStart + Math.max(0.1, Number(beat.durationSec) || 2.4);
      rig.renderFrame({
        staging: st,
        beatNorm,
        timeSec,
        isSpeaking: Boolean(lipSyncTargetId && lipSyncTargetId === st.characterId && actualSpeechActive),
        rmsAmplitude: rmsAmp,
        closeNeighbor,
        svgCache: this.svgCache,
        bgmMood: beat.bgmMood || null,
        moodPreset: beat.moodPreset || null,
        energy: beat.energy || null,
        speechText: beat.speech?.text || null,
        speakingWindow: { startSec: windowStart, endSec: windowEnd },
        beatId: beat.beatId,
      });
      setRigOpacity(rig, 1);
      renderedCharacterIds.push(st.characterId);
    }

    if (prevBeat && prevBeat.zoneId === beat.zoneId) {
      const currentStagedIds = new Set(stagingWithPos.map(({ st }) => st.characterId));
      const fadeProgress = Math.max(0, Math.min(1, (timeSec - (beat.startSec ?? timeSec)) / 0.42));
      for (const previousStage of prevBeat.staging || []) {
        if (currentStagedIds.has(previousStage.characterId)) continue;
        const previousRig = this.characterRigs.get(previousStage.characterId);
        if (!previousRig) continue;
        previousRig.root.visible = fadeProgress < 1;
        setRigOpacity(previousRig, 1 - fadeProgress);
      }
    }

    const ctx = this.outCtx;
    const W = this.width;
    const H = this.height;
    ctx.clearRect(0, 0, W, H);

    if (isSplitVs) {
      // Left split render
      this.cameraDirector.applyToCamera(this.camera, beat, beatNorm, timeSec, 'left', prevBeat, activeZone?.spec.topology);
      if (hasActiveBgPlate) this.camera.rotateX(THREE.MathUtils.degToRad(1.6));
      this.syncAssetLayer(timeSec, beat, lookDevMood, activeAssetZoneId, activeZone, assetFocusPosition);
      this.renderer.render(this.scene, this.camera);
      ctx.save();
      ctx.beginPath();
      ctx.moveTo(0, 0);
      ctx.lineTo(W * 0.54, 0);
      ctx.lineTo(W * 0.46, H);
      ctx.lineTo(0, H);
      ctx.closePath();
      ctx.clip();
      ctx.drawImage(this.webglCanvas, 0, 0, W, H);
      ctx.restore();

      // Right split render
      this.cameraDirector.applyToCamera(this.camera, beat, beatNorm, timeSec, 'right', prevBeat, activeZone?.spec.topology);
      if (hasActiveBgPlate) this.camera.rotateX(THREE.MathUtils.degToRad(1.6));
      this.syncAssetLayer(timeSec, beat, lookDevMood, activeAssetZoneId, activeZone, assetFocusPosition);
      this.renderer.render(this.scene, this.camera);
      ctx.save();
      ctx.beginPath();
      ctx.moveTo(W * 0.54, 0);
      ctx.lineTo(W, 0);
      ctx.lineTo(W, H);
      ctx.lineTo(W * 0.46, H);
      ctx.closePath();
      ctx.clip();
      ctx.drawImage(this.webglCanvas, 0, 0, W, H);
      ctx.restore();

      // Bold `#18181D` diagonal center slash + gold `VS` badge (Zero-Regression Rule 7.7!)
      ctx.strokeStyle = INK_HEX;
      ctx.lineWidth = Math.max(12, Math.round(W * 0.015));
      ctx.beginPath();
      ctx.moveTo(W * 0.54, 0);
      ctx.lineTo(W * 0.46, H);
      ctx.stroke();

      const badgeR = Math.round(W * 0.082);
      ctx.fillStyle = activeZone?.spec.palette?.accent || '#FACC15';
      ctx.strokeStyle = INK_HEX;
      ctx.lineWidth = Math.max(8, Math.round(W * 0.01));
      ctx.beginPath();
      ctx.arc(W * 0.5, H * 0.48, badgeR, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = INK_HEX;
      ctx.font = `900 ${Math.round(badgeR * 0.92)}px "Arial Rounded MT Bold", Arial, sans-serif`;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText('VS', W * 0.5, H * 0.48 + 4);
    } else {
      this.renderer.render(this.scene, this.camera);
      // Apply real geometric beat entry transitions (`whip_pan` slide, `zoom_through` punch!)
      const beatLocalSecDraw = Math.max(0, timeSec - (beat.startSec ?? 0));
      const trIn = String(beat.entryTransition || 'hard_cut').toLowerCase();
      if (trIn === 'whip_pan' && beatLocalSecDraw < 0.22) {
        const p = Math.min(1, beatLocalSecDraw / 0.22);
        const rem = 1 - (1 - Math.pow(1 - p, 3));
        const dx = Math.round(W * 0.22 * rem);
        ctx.drawImage(this.webglCanvas, dx, 0, W, H);
      } else if (trIn === 'zoom_through' && beatLocalSecDraw < 0.24) {
        const p = Math.min(1, beatLocalSecDraw / 0.24);
        const sc = 1.0 + 0.16 * (1 - (1 - Math.pow(1 - p, 3)));
        ctx.save();
        ctx.translate(W * 0.5, H * 0.5);
        ctx.scale(sc, sc);
        ctx.drawImage(this.webglCanvas, -W * 0.5, -H * 0.5, W, H);
        ctx.restore();
      } else {
        ctx.drawImage(this.webglCanvas, 0, 0, W, H);
      }
    }

    // 4.4 Look-Dev 2.5D lightweight highlight bloom (style bible: threshold 0.88 / strength 0.22 / radius 0.35)
    this.applyLookDevBloom(ctx, W, H);

    // 4.5 Real Dynamic Beat VFX (`uv_rays`, `sun_burn`, `pressure_wave`, `dust_crumble`, `vapor_rise`, `speed_lines_soft`, `freeze_desaturate`, `vignette_focus`)
    const beatLocalSec = Math.max(0, timeSec - (beat.startSec ?? 0));
    const gradeMood = isNegativeMood ? 'horror' : beat.bgmMood;
    drawCinematicColorGradeLayer(ctx, W, H, gradeMood, beat.moodPreset || undefined);
    drawLookDevMoodPostLayer(ctx, W, H, gradeMood, beat.moodPreset || undefined);
    drawSubtleMoodVfxLayer(ctx, W, H, beat.vfx, beatLocalSec, timeSec, beatNorm);
    const lightSweepX = W * (0.5 + 0.28 * Math.sin(timeSec * 0.72));
    const lightSweep = ctx.createRadialGradient(lightSweepX, H * 0.34, W * 0.04, lightSweepX, H * 0.34, H * 0.68);
    lightSweep.addColorStop(0, isNegativeMood ? 'rgba(126, 158, 204, 0.055)' : 'rgba(255, 242, 214, 0.045)');
    lightSweep.addColorStop(1, 'rgba(255, 255, 255, 0)');
    ctx.save();
    ctx.fillStyle = lightSweep;
    ctx.fillRect(0, 0, W, H * 0.78);
    ctx.restore();
    if (isNegativeMood) {
      const flickerAlpha = 0.012 + (0.5 + 0.5 * Math.sin(timeSec * 2.7)) * 0.018;
      ctx.save();
      ctx.fillStyle = `rgba(8, 18, 34, ${flickerAlpha.toFixed(3)})`;
      ctx.fillRect(0, 0, W, H);
      ctx.restore();
    }
    drawBeatEntryTransitionOverlay(ctx, W, H, beat.entryTransition, beatLocalSec);

    // 5. Optional script-authored top label, placed within the top safe area.
    if (beat.topPillLabel) {
      this.drawTopAccentPill(ctx, W, H, beat.topPillLabel, activeZone?.spec.palette?.accent);
    }

    // 5.5 Collision-aware overlay slots avoid projected character/screen bounds and reserve captions.
    if (!beat.explainerDisabled && beat.explainerOverlays?.length) {
      const accent = activeZone?.spec.palette?.accent;
      const avoidRects: OverlayAvoidRectV7[] = [];
      if (beat.topPillLabel) {
        avoidRects.push({ x: W * 0.11, y: H * 0.12, width: W * 0.78, height: H * 0.09 });
      }
      this.scene.updateMatrixWorld(true);
      for (const rig of this.characterRigs.values()) {
        if (!rig.root.visible) continue;
        const rect = projectObjectRect(rig.root, this.camera, W, H);
        if (rect) avoidRects.push(rect);
      }
      for (const modifier of activeZone?.modifiers.values() || []) {
        if (!modifier.group.visible || modifier.spec.kind !== 'diegetic_screen') continue;
        const rect = projectObjectRect(modifier.group, this.camera, W, H);
        if (rect) avoidRects.push(rect);
      }
      drawExplainerOverlaysLayer(
        ctx,
        W,
        H,
        beat.explainerOverlays.map((overlay) => ({ ...overlay, accentColor: overlay.accentColor || accent })),
        beatNorm,
        avoidRects,
      );
    }

    // 6. Safe Action Overlays (clamped strictly inside `[10%, 90%] x [12%, 34%]` above character heads!)
    if (beat.actionOverlays?.length) {
      this.drawSafeActionOverlays(ctx, W, H, beat.actionOverlays);
    }

    // 7. Ultra-Clean 2–4 Word Subtitles (`video_1.mp4` style, `y ≈ 75%`, NO dark box!)
    let activeSubtitleText = '';
    if (sb.showCaptions !== false) {
      activeSubtitleText = this.drawCleanSubtitles(ctx, W, H, beat, timeSec, beatNorm);
    }

    // 8. Iris transitions are for interior beats only; the final scene must remain visible.
    let irisAlpha = 0;
    if (beat.transitionType === 'iris_wipe' && !isLastBeat) {
      const remaining = beat.endSec - timeSec;
      if (remaining <= 0.85) {
        if (remaining <= 0.2) {
          ctx.fillStyle = '#000000';
          ctx.fillRect(0, 0, W, H);
          irisAlpha = 1;
        } else {
          const closeProgress = Math.max(0, Math.min(1, (0.85 - remaining) / 0.65));
          irisAlpha = closeProgress;
          const maxR = Math.hypot(W, H) * 0.58;
          const holeR = Math.max(0, maxR * (1 - closeProgress * closeProgress));
          ctx.save();
          ctx.fillStyle = '#000000';
          ctx.beginPath();
          ctx.rect(0, 0, W, H);
          ctx.arc(W * 0.5, H * 0.48, holeR, 0, Math.PI * 2, true);
          ctx.fill('evenodd');
          ctx.restore();
        }
      }
    }

    return {
      timeSec,
      activeBeatId: beat.beatId,
      activeZoneId: beat.zoneId,
      visibleZoneIds,
      renderedCharacterIds,
      activeModifierIds: Array.from(activeModifierIds),
      shotType: beat.camera?.shotType || 'crane_wide_3d',
      irisAlpha,
      splitScreenActive: isSplitVs,
      subtitleText: activeSubtitleText,
      topPillLabel: beat.topPillLabel || '',
    };
  }

  private drawTopAccentPill(ctx: CanvasRenderingContext2D, W: number, H: number, text: string, accentColor?: string): void {
    const label = text.trim().toUpperCase();
    if (!label) return;
    const fontSize = Math.round(W * 0.056);
    ctx.save();
    ctx.font = `900 ${fontSize}px "Arial Rounded MT Bold", "Helvetica Neue", Arial, sans-serif`;
    const metrics = ctx.measureText(label);
    const padX = Math.round(W * 0.055);
    const padY = Math.round(W * 0.028);
    const pillW = Math.min(W * 0.84, metrics.width + padX * 2);
    const pillH = fontSize + padY * 2;
    const x = (W - pillW) / 2;
    const y = Math.round(H * 0.14);

    // Offset ink drop shadow
    ctx.fillStyle = INK_HEX;
    ctx.beginPath();
    ctx.roundRect(x + 6, y + 8, pillW, pillH, pillH * 0.45);
    ctx.fill();

    // Palette-led accent pill + thick `#18181D` border.
    ctx.fillStyle = accentColor || '#FACC15';
    ctx.strokeStyle = INK_HEX;
    ctx.lineWidth = Math.max(6, Math.round(W * 0.008));
    ctx.beginPath();
    ctx.roundRect(x, y, pillW, pillH, pillH * 0.45);
    ctx.fill();
    ctx.stroke();

    ctx.fillStyle = INK_HEX;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.fillText(label, W / 2, y + pillH / 2 + 2);
    ctx.restore();
  }

  private drawSafeActionOverlays(
    ctx: CanvasRenderingContext2D,
    W: number,
    H: number,
    overlays: Array<Record<string, unknown>>
  ): void {
    for (let i = 0; i < Math.min(2, overlays.length); i++) {
      const ov = overlays[i];
      const text = String(ov.text || ov.label || '').trim();
      if (!text) continue;
      const fontSize = Math.round(W * 0.044);
      ctx.save();
      ctx.font = `900 ${fontSize}px "Arial Rounded MT Bold", Arial, sans-serif`;
      const tw = ctx.measureText(text).width;
      const bw = Math.min(W * 0.78, tw + 44);
      const bh = fontSize + 28;
      // Clamped safely inside `[10%, 90%] x [12%, 28%]` well above character head_bbox
      const x = Math.max(W * 0.1, Math.min(W * 0.9 - bw, (W - bw) / 2));
      const y = Math.round(H * (0.22 + i * 0.075));
      ctx.fillStyle = '#FFFFFF';
      ctx.strokeStyle = INK_HEX;
      ctx.lineWidth = 6;
      ctx.beginPath();
      ctx.roundRect(x, y, bw, bh, 18);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = INK_HEX;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText(text, x + bw / 2, y + bh / 2 + 2);
      ctx.restore();
    }
  }

  private drawCleanSubtitles(
    ctx: CanvasRenderingContext2D,
    W: number,
    H: number,
    beat: BeatV7,
    timeSec: number,
    beatNorm: number
  ): string {
    let words: string[] = [];
    let activeIdx = -1;
    let isDialogue = beat.speech?.mode === 'dialogue';
    let captionNorm = beatNorm;
    let opacity = 1;
    const audioTiming = this.storyboard?.audioTimeline?.find(
      (entry) => String(entry.beat_id) === String(beat.beatId)
    );
    if (audioTiming) {
      const speechStart = Math.max(0, audioTiming.speech_start);
      const speechEnd = Math.max(speechStart, audioTiming.speech_end);
      const pauseEnd = speechEnd + Math.max(0, audioTiming.pause_after);
      if (timeSec < speechStart || timeSec >= pauseEnd || speechEnd <= speechStart) return '';
      if (timeSec < speechEnd) {
        captionNorm = Math.max(0, Math.min(1, (timeSec - speechStart) / (speechEnd - speechStart)));
      } else {
        const pauseProgress = (timeSec - speechEnd) / Math.max(0.001, audioTiming.pause_after);
        opacity = Math.max(0, 1 - pauseProgress);
        captionNorm = 1;
      }
    }

    const caps = (beat.captions || []) as Array<any>;
    if (caps.length > 0 && typeof caps[0]?.word === 'string') {
      // Keep authored word timing when present; audioTimeline controls fallback and pause visibility.
      let activeCap = audioTiming
        ? caps[Math.min(caps.length - 1, Math.floor(captionNorm * caps.length))]
        : caps.find((c) => timeSec >= c.startSec && timeSec <= c.endSec);
      if (!activeCap) {
        activeCap = caps[Math.min(caps.length - 1, Math.floor(captionNorm * caps.length))];
      }
      const chunkIdx = activeCap?.chunkIndex ?? 0;
      const chunkCaps = caps.filter((c) => (c.chunkIndex ?? 0) === chunkIdx);
      words = chunkCaps.map((c) => String(c.word || '').trim()).filter(Boolean);
      activeIdx = Math.max(0, chunkCaps.indexOf(activeCap));
      isDialogue = Boolean(activeCap?.isDialogue || isDialogue);
    } else if (caps.length > 0) {
      const hit = audioTiming ? undefined : caps.find((c) => timeSec >= c.startSec && timeSec <= c.endSec);
      const chosen = hit || caps[Math.min(caps.length - 1, Math.floor(captionNorm * caps.length))];
      if (chosen) {
        words = String(chosen.text || '').trim().split(/\s+/).filter(Boolean);
        activeIdx = Math.min(words.length - 1, Math.floor(captionNorm * words.length));
        isDialogue = Boolean(chosen.isDialogue || isDialogue);
      }
    } else if (beat.speech?.text) {
      // Preserve source Unicode tokens verbatim, including all Vietnamese tone marks.
      const chunks = chunkKineticCaptionWords(beat.speech.text, 4);
      const totalChunks = Math.max(1, chunks.length);
      const ci = Math.min(totalChunks - 1, Math.floor(captionNorm * totalChunks));
      words = chunks[ci] || [];
      const localP = (captionNorm * totalChunks) - ci;
      activeIdx = Math.min(words.length - 1, Math.max(0, Math.floor(localP * words.length)));
    }

    if (words.length === 0) return '';
    const speakerId = beat.speech?.mode === 'dialogue'
      ? beat.speech.speakerId || beat.speech.lipSyncTargetId || null
      : null;
    const speakerLabel = speakerId
      ? this.storyboard?.cast?.find((character) => character.id === speakerId)?.name || speakerId
      : null;
    const accent = this.mountedZones.get(beat.zoneId)?.spec.palette?.accent || '#FACC15';
    this.scene.updateMatrixWorld(true);
    const avoidRects: OverlayAvoidRectV7[] = [];
    for (const rig of this.characterRigs.values()) {
      if (!rig.root.visible) continue;
      const projected = projectObjectRect(rig.root, this.camera, W, H);
      if (projected) avoidRects.push({ ...projected, height: projected.height * 0.56 });
    }
    drawKineticSubtitlesLayer(
      ctx, W, H, words, activeIdx, beat.highlightWords, isDialogue, speakerLabel, accent,
      { opacity, avoidRects },
    );
    return words.join(' ');
  }

  /**
   * Cheap screen-space bloom pass (no post-processing dependency, M3 8GB friendly):
   * downsample WebGL frame to 1/4 res, crush darks to approximate the 0.88 highlight threshold,
   * then screen-blend a blurred copy back at style-bible strength 0.22.
   */
  private applyLookDevBloom(ctx: CanvasRenderingContext2D, W: number, H: number): void {
    const bloom = LOOK_DEV_STYLE.bloom;
    const bw = Math.max(96, Math.round(W / 4));
    const bh = Math.max(96, Math.round(H / 4));
    if (this.bloomCanvas.width !== bw || this.bloomCanvas.height !== bh) {
      this.bloomCanvas.width = bw;
      this.bloomCanvas.height = bh;
    }
    const bctx = this.bloomCtx;
    bctx.clearRect(0, 0, bw, bh);
    bctx.save();
    // Contrast threshold approximation: only bright pixels survive the extraction pass.
    bctx.filter = `brightness(0.95) contrast(${(2.2 + (1 - bloom.threshold) * 4.5).toFixed(2)}) saturate(1.08)`;
    bctx.drawImage(this.webglCanvas, 0, 0, bw, bh);
    bctx.restore();

    ctx.save();
    ctx.globalCompositeOperation = 'screen';
    ctx.globalAlpha = Math.max(0.06, Math.min(0.14, bloom.strength));
    const blurPx = Math.max(1.5, W * 0.013 * (bloom.radius / 0.35));
    try {
      ctx.filter = `blur(${blurPx.toFixed(1)}px)`;
    } catch {
      // Older canvas implementations fall back to a crisp low-alpha screen blend.
    }
    ctx.drawImage(this.bloomCanvas, 0, 0, W, H);
    ctx.restore();
  }

  dispose(): void {
    this.clearMountedScene();
    this.bloomCanvas.width = 1;
    this.bloomCanvas.height = 1;
    this.renderer.dispose();
  }
}
