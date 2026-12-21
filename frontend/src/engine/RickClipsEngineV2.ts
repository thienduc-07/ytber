import * as THREE from 'three';
import { Muxer, ArrayBufferTarget } from 'mp4-muxer';
import { CinemaPostProcessor } from '../engine25d/postProcessing';
import type { StoryboardV2 } from '../schema/storyboardV2';
import { WorldBuilder } from './WorldBuilder';
import { CharacterRig25D } from './CharacterRig25D';
import { CrowdManager } from './CrowdManager';
import { CameraDirector } from './CameraDirector';
import { AudioSyncManager, drawKineticSubtitlesV2 } from './AudioSyncManager';
import {
  drawBeatEntryTransitionOverlay,
  drawExplainerOverlaysLayer,
  drawSubtleMoodVfxLayer,
  type ExplainerOverlaySpec,
  type MoodVfxSpec,
} from '../engine3d/overlaysAndMoodV7';
import { SceneryLayerCompositor, getZoneAmbientHex } from './SceneryLayerCompositor';
import {
  computeStickyAppearancesV3,
  getCachedSvgImageSync,
  rasterizeSvgToImageCached,
  type StickyCharacterAppearance,
} from './svgPropRenderer';
import {
  drawActionOverlaysV3,
  drawDocumentShowcaseOverlaysV51,
  type HeroScreenBox,
} from './actionOverlayRenderer';
import type { WatermarkConfig } from '../utils/safeFetch';

/**
 * Engine V2 Unified Rick Clips Renderer & WebCodecs MP4 Exporter (`src/engine/RickClipsEngineV2.ts`)
 *
 * Orchestrates:
 *  - `WorldBuilder` (Persistent Multi-Zone 3D World — built ONCE per storyboard, ZERO slide-cut rebuilds!)
 *  - `CharacterRig25D` pool (articulated 2.5D characters with exact pivots, `attachedTo` Z-depth occlusion,
 *    and render-level Narrator Lip-Sync Lock!)
 *  - `CameraDirector` (smooth_fly_pan, dolly_through, whip_pan, tracking_follow, punch_zoom)
 *  - `AudioSyncManager` + `drawKineticSubtitlesV2` (real 30fps RMS lip-sync + word-by-word viral captions)
 *  - `CinemaPostProcessor` (`EffectComposer`, restrained `UnrealBloomPass` threshold=0.92, vignette, grain)
 *  - Deterministic WebCodecs H.264/AAC `1080×1920@30fps` MP4 export with M3 8GB RAM discipline!
 */

export interface EngineV2ExportProgress {
  frame: number;
  totalFrames: number;
  percent: number;
  effectiveFps: number;
  memoryMb: number;
  statusText: string;
}

export interface EngineV2ExportResult {
  blob: Blob;
  fileSizeBytes: number;
  totalFrames: number;
  durationSec: number;
  audioDurationSec: number;
  codecUsed: string;
  renderSeconds: number;
  peakMemoryMb: number;
  totalBeats: number;
  zonesCount: number;
}

export class RickClipsEngineV2 {
  public readonly width: number;
  public readonly height: number;
  public readonly outputCanvas: HTMLCanvasElement;
  private readonly outCtx: CanvasRenderingContext2D;

  private readonly webglCanvas: HTMLCanvasElement;
  private readonly renderer: THREE.WebGLRenderer;
  private readonly scene: THREE.Scene;
  private readonly camera: THREE.PerspectiveCamera;
  private readonly postProcessor: CinemaPostProcessor;

  private readonly worldBuilder: WorldBuilder;
  private readonly crowdManager: CrowdManager;
  private readonly sceneryCompositor: SceneryLayerCompositor;
  private readonly cameraDirector: CameraDirector;
  public readonly audioSync: AudioSyncManager;
  private readonly rigs = new Map<string, CharacterRig25D>();
  private readonly fxMaskCanvas: HTMLCanvasElement;
  private readonly fxMaskCtx: CanvasRenderingContext2D;
  private readonly prevZoneSnapCanvas: HTMLCanvasElement;
  private readonly prevZoneSnapCtx: CanvasRenderingContext2D;
  private lastRenderedZoneId: string | null = null;
  private readonly propSideLocks = new Map<string, 'left' | 'right' | 'top'>();
  private loadedScenerySignature = '';

  private loadedStoryId: string | null = null;
  private stickyAppearances: Array<Map<string, StickyCharacterAppearance>> = [];
  private showCaptions = true;
  private watermarkConfig: WatermarkConfig | null = null;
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

    this.fxMaskCanvas = document.createElement('canvas');
    this.fxMaskCanvas.width = width;
    this.fxMaskCanvas.height = height;
    this.fxMaskCtx = this.fxMaskCanvas.getContext('2d')!;

    this.prevZoneSnapCanvas = document.createElement('canvas');
    this.prevZoneSnapCanvas.width = width;
    this.prevZoneSnapCanvas.height = height;
    this.prevZoneSnapCtx = this.prevZoneSnapCanvas.getContext('2d')!;

    this.renderer = new THREE.WebGLRenderer({
      canvas: this.webglCanvas,
      antialias: true,
      alpha: true,
      powerPreference: 'high-performance',
      preserveDrawingBuffer: true,
    });
    this.renderer.setPixelRatio(1);
    this.renderer.setSize(width, height, false);
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 0.96;
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;

    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(42, width / height, 0.12, 260);
    this.scene.add(this.camera);

    this.postProcessor = new CinemaPostProcessor(this.renderer, this.scene, this.camera, width, height);
    this.worldBuilder = new WorldBuilder(this.scene);
    this.crowdManager = new CrowdManager(this.scene);
    this.sceneryCompositor = new SceneryLayerCompositor();
    this.cameraDirector = new CameraDirector();
    this.audioSync = new AudioSyncManager();
  }

  public setShowCaptions(enabled: boolean): void {
    this.showCaptions = enabled;
  }

  public setWatermark(wm: WatermarkConfig | null): void {
    this.watermarkConfig = wm;
  }

  private drawWatermarkOverlay(): void {
    const wm = this.watermarkConfig;
    if (!wm || !wm.enabled || !wm.text?.trim()) return;
    const ctx = this.outCtx;
    const text = wm.text.trim().slice(0, 36);
    const fontSz = Math.max(18, Math.min(54, wm.fontSize || 30));
    const opacity = Math.max(0.15, Math.min(1.0, wm.opacity ?? 0.72));

    ctx.save();
    ctx.globalAlpha = opacity;
    ctx.font = `800 ${fontSz}px "Montserrat", "Be Vietnam Pro", Arial, sans-serif`;
    ctx.textBaseline = 'middle';
    const tw = ctx.measureText(text).width;
    const padX = wm.style === 'glass_pill' ? 22 : 8;
    const pillW = tw + padX * 2;
    const pillH = fontSz + 20;

    let x = 44;
    let y = 112;
    if (wm.position === 'top_right') {
      x = Math.max(44, this.width - pillW - 44);
      y = 112;
    } else if (wm.position === 'bottom_left') {
      // Strictly separated from y ≈ 77% subtitles -> sits cleanly near bottom safe margin (~90%)!
      x = 44;
      y = Math.max(112, this.height - pillH - 135);
    } else if (wm.position === 'bottom_right') {
      x = Math.max(44, this.width - pillW - 125);
      y = Math.max(112, this.height - pillH - 135);
    }

    if (wm.style === 'glass_pill') {
      ctx.fillStyle = 'rgba(15, 18, 28, 0.65)';
      ctx.strokeStyle = 'rgba(255, 255, 255, 0.45)';
      ctx.lineWidth = 2;
      ctx.beginPath();
      ctx.roundRect(x, y, pillW, pillH, pillH * 0.5);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = '#FFFFFF';
      ctx.textAlign = 'left';
      ctx.fillText(text, x + padX, y + pillH * 0.5);
    } else {
      ctx.fillStyle = 'rgba(0, 0, 0, 0.78)';
      ctx.textAlign = 'left';
      ctx.fillText(text, x + 2, y + pillH * 0.5 + 3);
      ctx.fillStyle = '#FFFFFF';
      ctx.fillText(text, x, y + pillH * 0.5);
    }
    ctx.restore();
  }

  private sampleMemoryMb(): number {
    const p = performance as any;
    return p?.memory?.usedJSHeapSize
      ? Math.round((p.memory.usedJSHeapSize / (1024 * 1024)) * 10) / 10
      : 0;
  }

  /**
   * Builds the Persistent Multi-Zone 3D World + articulated character rigs ONCE for the entire
   * Storyboard V2 (ZERO scene teardown between beats!).
   */
  private computeScenerySignature(storyboard: StoryboardV2): string {
    return (storyboard.world.zones || [])
      .map((z) => `${z.id}:${z.backdropImagePath || ''}:${z.backdropLayers?.far_bg?.length || 0}:${z.backdropLayers?.mid_bg?.length || 0}`)
      .join('|');
  }

  public async loadStoryboard(storyboard: StoryboardV2): Promise<void> {
    if (this.disposed) throw new Error('RickClipsEngineV2 has been disposed');
    const scenerySig = this.computeScenerySignature(storyboard);
    if (
      this.loadedStoryId === storyboard.storyId &&
      this.loadedScenerySignature === scenerySig &&
      this.rigs.size > 0
    ) {
      return;
    }

    // Dispose old rigs & pooled crowd cleanly
    for (const r of this.rigs.values()) {
      this.scene.remove(r.rootGroup);
      r.dispose();
    }
    this.rigs.clear();
    this.crowdManager.clear();
    this.propSideLocks.clear();
    this.lastRenderedZoneId = null;

    // Build unified multi-zone persistent 3D world + rasterize ALL SVG props, states, diorama layers, scenery layers & particles!
    this.worldBuilder.buildWorld(storyboard);
    await Promise.all([
      this.worldBuilder.prepareSvgAssets(),
      this.sceneryCompositor.prepareZones(storyboard.world.zones || []),
    ]);

    // Compute sticky `appearanceOverride` inheritance once across all beats
    this.stickyAppearances = computeStickyAppearancesV3(storyboard.cast, storyboard.beats);

    // Pre-decode all V3/V5.1 custom hair/accessory/callout & zone document SVGs into hash cache BEFORE frame 0!
    const svgImgPreload: Array<Promise<unknown>> = [];
    for (const z of storyboard.world.zones || []) {
      for (const p of z.props || []) {
        if (p.svgMarkup) svgImgPreload.push(rasterizeSvgToImageCached(p.svgMarkup));
        if (p.customSvg) svgImgPreload.push(rasterizeSvgToImageCached(p.customSvg));
        if (p.svgStates) {
          for (const stSvg of Object.values(p.svgStates)) {
            if (stSvg) svgImgPreload.push(rasterizeSvgToImageCached(stSvg));
          }
        }
      }
    }
    const heldSvgsByChar = new Map<string, string[]>();
    for (const beat of storyboard.beats || []) {
      for (const st of beat.staging || []) {
        const list = heldSvgsByChar.get(st.characterId) || [];
        if (st.heldPropSvg) list.push(st.heldPropSvg);
        if (st.customPropSvg) list.push(st.customPropSvg);
        if (st.appearanceOverride?.heldPropSvg) list.push(st.appearanceOverride.heldPropSvg);
        if (st.appearanceOverride?.customHairSvg) svgImgPreload.push(rasterizeSvgToImageCached(st.appearanceOverride.customHairSvg));
        if (st.appearanceOverride?.customAccessorySvg) svgImgPreload.push(rasterizeSvgToImageCached(st.appearanceOverride.customAccessorySvg));
        heldSvgsByChar.set(st.characterId, list);
      }
      for (const ov of beat.actionOverlays || []) {
        if (ov.kind === 'callout_bubble' && ov.svgMarkup) {
          svgImgPreload.push(rasterizeSvgToImageCached(ov.svgMarkup));
        }
      }
    }
    await Promise.all(svgImgPreload);

    // Build 1 persistent articulated `CharacterRig25D` per cast member + all dynamic SVG held props
    for (const member of storyboard.cast) {
      const rig = new CharacterRig25D(member);
      await rig.prepareCustomProp(heldSvgsByChar.get(member.id) || []);
      rig.rootGroup.visible = false;
      this.scene.add(rig.rootGroup);
      this.rigs.set(member.id, rig);
    }

    if (storyboard.audioUrl) {
      await this.audioSync.loadAudioForRmsAnalysis(storyboard.audioUrl);
    }
    this.loadedStoryId = storyboard.storyId;
    this.loadedScenerySignature = scenerySig;
  }

  public renderGlobalFrame(storyboard: StoryboardV2, frameIndex: number): void {
    if (this.disposed) throw new Error('RickClipsEngineV2 has been disposed');
    if (this.loadedStoryId !== storyboard.storyId) {
      // Synchronous fallback mount if caller scrubbed before async load
      this.worldBuilder.buildWorld(storyboard);
      for (const r of this.rigs.values()) {
        this.scene.remove(r.rootGroup);
        r.dispose();
      }
      this.rigs.clear();
      for (const member of storyboard.cast) {
        const rig = new CharacterRig25D(member);
        rig.rootGroup.visible = false;
        this.scene.add(rig.rootGroup);
        this.rigs.set(member.id, rig);
      }
      this.stickyAppearances = computeStickyAppearancesV3(storyboard.cast, storyboard.beats);
      this.loadedStoryId = storyboard.storyId;
    }

    const fps = storyboard.fps || 30;
    const clampedFrame = Math.max(0, Math.min(Math.max(0, storyboard.totalFrames - 1), frameIndex));
    const globalSec = clampedFrame / fps;

    // 1. Evaluate AudioSyncManager (Hard Narrator Lip-Sync Lock + RMS + Word-by-Word Subtitles!)
    const snap = this.audioSync.evaluateFrame(storyboard, globalSec);
    const { beat, beatLocalSec, beatProgress, lipSync, subtitle } = snap;

    // 2. Evaluate continuous cross-beat Rick Clips Camera Director (with strict V3 `focusTargetId` lock!)
    const camEval = this.cameraDirector.evaluateCamera(
      storyboard,
      beat,
      beatLocalSec,
      globalSec,
      this.worldBuilder,
      this.camera
    );

    // 3. Position & animate ONLY staged characters in the active beat + V4.2 Crowd Groups + V4.6 ambient tint!
    const activeZoneSpec = storyboard.world.zones.find((z) => z.id === beat.zoneId);
    const ambientHex = getZoneAmbientHex(activeZoneSpec);
    const stagedWorldPos = new Map<string, THREE.Vector3>();
    const activeHeadTopsWorld: THREE.Vector3[] = [];
    for (const rig of this.rigs.values()) {
      rig.rootGroup.visible = false;
    }
    const beatAppearances = this.stickyAppearances[beat.beatIndex];
    const prevBeat = beat.beatIndex > 0 ? storyboard.beats[beat.beatIndex - 1] : null;
    const isSameZoneAsPrev = Boolean(prevBeat && prevBeat.zoneId === beat.zoneId);
    const transDurChar = Math.max(0.12, Math.min(0.45, beat.camera.transitionDurationSec ?? 0.35));

    // V6 STRICT SINGLE-RENDER PER `characterId` (KILLS GHOST CLONE / DOUBLE-DRAW BUGS!):
    // Deduplicate `beat.staging[]` by `characterId` so NO character is EVER staged or drawn twice!
    const seenCharIds = new Set<string>();
    const stagingList: typeof beat.staging = [];
    for (const rawSt of beat.staging || []) {
      if (!rawSt?.characterId || seenCharIds.has(rawSt.characterId)) continue;
      seenCharIds.add(rawSt.characterId);
      stagingList.push(rawSt);
    }

    const prevStagingById = new Map<string, (typeof stagingList)[number]>();
    if (isSameZoneAsPrev && prevBeat) {
      for (const ps of prevBeat.staging || []) {
        if (ps?.characterId && !prevStagingById.has(ps.characterId)) {
          prevStagingById.set(ps.characterId, ps);
        }
      }
    }

    const heroScreenBoxes: HeroScreenBox[] = [];
    const stagedLocalXs: number[] = stagingList.map((st) => st.localPos?.[0] ?? 0);

    for (let si = 0; si < stagingList.length; si++) {
      const st = stagingList[si];
      const rig = this.rigs.get(st.characterId);
      if (!rig) continue;

      let localPos: [number, number, number] = [st.localPos[0], st.localPos[1], st.localPos[2]];
      let charAction = st.action;

      // Smooth same-zone coordinate interpolation `(prev_pos -> curr_pos)` of the SAME character instance!
      if (isSameZoneAsPrev && beatLocalSec < transDurChar && prevStagingById.has(st.characterId)) {
        const prevSt = prevStagingById.get(st.characterId)!;
        const pPos = prevSt.endLocalPos || prevSt.localPos;
        const tC = Math.max(0, Math.min(1, beatLocalSec / transDurChar));
        const smoothC = tC * tC * (3 - 2 * tC);
        localPos = [
          THREE.MathUtils.lerp(pPos[0], localPos[0], smoothC),
          THREE.MathUtils.lerp(pPos[1], localPos[1], smoothC),
          THREE.MathUtils.lerp(pPos[2], localPos[2], smoothC),
        ];
      }

      if (st.endLocalPos) {
        const u = Math.max(0, Math.min(1, beatProgress));
        localPos = [
          localPos[0] + (st.endLocalPos[0] - st.localPos[0]) * u,
          localPos[1] + (st.endLocalPos[1] - st.localPos[1]) * u,
          localPos[2] + (st.endLocalPos[2] - st.localPos[2]) * u,
        ];
      }

      // V5.1 Character `entryMotion` (`enter_from_side`, `exit_offscreen`, `pass_across`)!
      let charVisible = true;
      if (st.entryMotion && st.entryMotion !== 'none') {
        const u = Math.max(0, Math.min(1, beatProgress));
        const dirSign = st.entryDirection === 'right' ? 1 : -1;
        if (st.entryMotion === 'enter_from_side') {
          const easeOut = 1 - Math.pow(1 - u, 3);
          const startX = dirSign * 4.2;
          localPos[0] = THREE.MathUtils.lerp(startX, localPos[0], easeOut);
          localPos[1] += Math.abs(Math.sin(u * Math.PI * 4)) * 0.08 * (1 - u);
          if (u < 0.88) charAction = 'walk';
        } else if (st.entryMotion === 'exit_offscreen') {
          if (u >= 0.96) {
            charVisible = false;
          } else {
            const exitDir = st.entryDirection === 'left' ? -1 : 1;
            const accel = u * u;
            localPos[0] += exitDir * 4.8 * accel;
            localPos[1] += Math.abs(Math.sin(u * Math.PI * 5)) * 0.1;
            charAction = 'walk';
          }
        } else if (st.entryMotion === 'pass_across') {
          const fromRight = st.entryDirection === 'right';
          localPos[0] = THREE.MathUtils.lerp(fromRight ? 4.4 : -4.4, fromRight ? -4.4 : 4.4, u);
          localPos[1] += Math.abs(Math.sin(u * Math.PI * 6)) * 0.12;
          charAction = 'walk';
        }
      }

      rig.rootGroup.visible = charVisible;
      if (!charVisible) continue;
      rig.setVisualTint(1.0, ambientHex, 0.08);

      const tr = this.worldBuilder.getAttachmentTransform(
        beat.zoneId,
        st.attachedTo,
        st.attachSlot,
        localPos
      );
      const activePose =
        st.secondaryPose && st.expressionTriggerNorm != null && beatProgress >= st.expressionTriggerNorm
          ? st.secondaryPose
          : st.pose;

      const hasCloseNeighbor = stagedLocalXs.some(
        (ox, oi) => oi !== si && Math.abs(ox - stagedLocalXs[si]) < 1.1
      );

      rig.updateAnimation({
        action: charAction,
        pose: activePose,
        lookAtTarget: st.lookAtTarget,
        lipSync,
        globalSec,
        beatProgress,
        worldPos: tr.worldPos,
        facingYaw: st.facingYaw ?? tr.rotationY,
        cameraWorldPos: camEval.pose.position,
        isSeatedAttached: st.attachSlot === 'driver_seat' || st.attachSlot === 'passenger_seat',
        isChairSeated: st.attachSlot === 'sitting_chair' || st.action === 'sit',
        appearance: beatAppearances?.get(st.characterId),
        hasCloseNeighbor,
        beatIndex: beat.beatIndex,
      });
      stagedWorldPos.set(st.characterId, new THREE.Vector3(tr.worldPos.x, tr.worldPos.y + 1.52, tr.worldPos.z));
      const headTopW = rig.getHeadTopWorldPosition();
      activeHeadTopsWorld.push(headTopW);

      // Project Hero Head + Hat + Upper Shoulder screen bounding box for Zero Face-Occlusion Layout!
      const topNdc = headTopW.clone().project(this.camera);
      const chestNdc = new THREE.Vector3(tr.worldPos.x, tr.worldPos.y + 0.92, tr.worldPos.z).project(this.camera);
      const cxPx = (topNdc.x * 0.5 + 0.5) * this.width;
      const topPx = (-topNdc.y * 0.5 + 0.5) * this.height;
      const chestPx = (-chestNdc.y * 0.5 + 0.5) * this.height;
      const halfW = Math.max(110, Math.min(240, Math.abs(chestPx - topPx) * 0.52));
      heroScreenBoxes.push({
        x0: Math.max(0, Math.round(cxPx - halfW)),
        y0: Math.max(0, Math.round(topPx - 28)),
        x1: Math.min(this.width, Math.round(cxPx + halfW)),
        y1: Math.min(this.height, Math.round(chestPx + 60)),
      });
    }

    // V4.2 / V5 Update Crowd Groups (`beat.crowdGroups[]`) with non-overlap spacing (`min_dx >= 0.42m`) & diverse expressions!
    const activeZoneOffset = this.worldBuilder.getZoneWorldOffset(beat.zoneId);
    this.crowdManager.updateForBeat(
      beat,
      activeZoneOffset,
      beatProgress,
      globalSec,
      camEval.pose.position,
      ambientHex,
      Array.from(stagedWorldPos.values())
    );

    const resolveTargetWorldPos = (targetId: string | null | undefined): THREE.Vector3 | null => {
      if (!targetId) return null;
      const chPos = stagedWorldPos.get(targetId);
      if (chPos) return chPos;
      return this.worldBuilder.getPropWorldPosition(targetId);
    };

    const getMinHeadTopScreenY = (): number | null => {
      if (activeHeadTopsWorld.length === 0) return null;
      let minY = Infinity;
      for (const wp of activeHeadTopsWorld) {
        const ndc = wp.clone().project(this.camera);
        const sy = (-ndc.y * 0.5 + 0.5) * this.height;
        if (sy < minY) minY = sy;
      }
      return Number.isFinite(minY) ? minY : null;
    };

    // 4. Update persistent 3D World props (Hard Active Zone Isolation, Closeup Anti-Occlusion, particles)
    this.worldBuilder.updateForFrame(beat, beatProgress, globalSec, {
      storyboard,
      beatLocalSec,
      cameraWorldPos: camEval.pose.position,
      resolveTargetWorldPos,
    });

    // 5. Render Scene (V4.6 Multi-Layer Scenery Mode OR Full 3D CinemaPostProcessor Mode!)
    const isHorror = storyboard.pacingMode === 'slow_dread' || storyboard.genre === 'horror_folklore';
    const isDay = activeZoneSpec?.lightingMood === 'golden_daylight';
    const useMultiLayerScenery =
      this.worldBuilder.zoneHasCustomScenery(beat.zoneId) &&
      this.sceneryCompositor.hasPreparedScenery(beat.zoneId);

    this.renderer.toneMappingExposure = isDay ? 0.98 : 0.96;
    const requestedShotStyle = camEval.activeShotStyle || beat.camera.shotStyle || 'standard';
    const comparison = beat.camera.comparison;
    const hasExplicitComparison = Boolean(
      comparison?.left?.entityId && comparison?.right?.entityId &&
      comparison.left.entityId !== comparison.right.entityId &&
      comparison.left.label.trim() && comparison.right.label.trim() &&
      comparison.left.label.trim().toLocaleLowerCase() !== comparison.right.label.trim().toLocaleLowerCase()
    );
    const activeShotStyle = requestedShotStyle === 'split_screen_vs' && !hasExplicitComparison
      ? 'standard'
      : requestedShotStyle;

    const renderBasePassToOutput = (backdropOnly = false) => {
      const savedVis: Array<{ rig: CharacterRig25D; vis: boolean }> = [];
      if (backdropOnly) {
        for (const r of this.rigs.values()) {
          savedVis.push({ rig: r, vis: r.rootGroup.visible });
          r.rootGroup.visible = false;
        }
      }
      if (useMultiLayerScenery) {
        this.sceneryCompositor.drawBackdropBehindCharacters(
          this.outCtx,
          beat.zoneId,
          this.width,
          this.height,
          camEval.panOffsetPx,
          camEval.zoomFactor,
          camEval.dofStrength,
          activeZoneSpec?.lightingMood || 'golden_daylight'
        );
        this.renderer.setClearColor(0x000000, 0);
        this.renderer.clear(true, true, true);
        this.renderer.render(this.scene, this.camera);
        this.outCtx.drawImage(this.webglCanvas, 0, 0, this.width, this.height);
        this.sceneryCompositor.drawForegroundFrame(
          this.outCtx,
          beat.zoneId,
          this.width,
          this.height,
          camEval.panOffsetPx,
          camEval.zoomFactor
        );
      } else {
        this.renderer.setClearColor(0x16223c, 1);
        this.postProcessor.render({
          timeSec: globalSec,
          bloomStrength: isHorror ? 0.14 : 0.09,
          bloomThreshold: 0.96,
          vignetteStrength: isHorror ? 0.34 : isDay ? 0.12 : 0.22,
          chromaticAberration: camEval.whipBlurAmount * 0.0085,
          shadowTintHex: isHorror ? '#0D1528' : isDay ? '#2B3554' : '#181E38',
          highlightTintHex: isHorror ? '#FFB464' : isDay ? '#FFF1D2' : '#FFD49B',
          splitToneMix: isHorror ? 0.18 : 0.12,
          contrast: isHorror ? 1.10 : 1.04,
        });
        this.outCtx.drawImage(this.webglCanvas, 0, 0, this.width, this.height);
      }
      if (backdropOnly) {
        for (const s of savedVis) s.rig.rootGroup.visible = s.vis;
      }
    };

    // V6 Intelligent Auto-Cutaway Detection: if a beat has NO characters and showcases a focal TV/newspaper/photo/chart prop,
    // automatically upgrade to rich full-screen `cutaway_card`!
    const activeDocProps = this.worldBuilder.getActiveDocumentShowcaseProps();
    const isAutoCutaway =
      activeShotStyle === 'standard' &&
      Boolean(beat.camera.cutawayTheme) &&
      stagingList.length === 0 &&
      (activeDocProps.length > 0 || beat.camera.framing === 'macro_prop');
    const requestedCutaway = isAutoCutaway || activeShotStyle === 'cutaway_card';
    const resolvedShotStyle = requestedCutaway && !beat.camera.cutawayTheme ? 'standard' : (requestedCutaway ? 'cutaway_card' : activeShotStyle);

    // V6 REAL EXECUTION OF ALL CINEMATIC SHOT STYLES (`cutaway_card`, `split_screen_vs`, `comic_trio`, `pip_monitor`, `freeze_intro`, `spotlight_dramatic`, `crash_zoom`)!
    if (resolvedShotStyle === 'cutaway_card') {
      this.renderCutawayCardShot(beat, activeDocProps, beatLocalSec, beatProgress);
    } else if (resolvedShotStyle === 'split_screen_vs') {
      this.renderSplitScreenVsShot(
        beat,
        stagedWorldPos,
        resolveTargetWorldPos,
        useMultiLayerScenery,
        camEval,
        isHorror,
        isDay,
        globalSec,
        beatLocalSec,
        activeZoneSpec?.lightingMood || 'golden_daylight'
      );
    } else if (resolvedShotStyle === 'comic_trio') {
      this.renderComicTrioShot(
        beat,
        stagedWorldPos,
        resolveTargetWorldPos,
        useMultiLayerScenery,
        camEval,
        isHorror,
        isDay,
        globalSec,
        beatProgress,
        activeZoneSpec?.lightingMood || 'golden_daylight'
      );
    } else if (resolvedShotStyle === 'pip_monitor') {
      renderBasePassToOutput(false);
      this.renderPipMonitorInset(
        beat,
        stagedWorldPos,
        resolveTargetWorldPos,
        useMultiLayerScenery,
        camEval,
        isHorror,
        isDay,
        globalSec,
        activeZoneSpec?.lightingMood || 'golden_daylight'
      );
    } else if (resolvedShotStyle === 'freeze_intro') {
      // V6 GHOST-CLONE FIX: Render BACKDROP ONLY (zero characters!) for blur/desat layer,
      // draw slanted color ribbon, then render each unique hero ONCE cleanly on foreground!
      renderBasePassToOutput(true);
      this.fxMaskCtx.clearRect(0, 0, this.width, this.height);
      this.fxMaskCtx.save();
      this.fxMaskCtx.filter = 'blur(4px) saturate(0.5)';
      this.fxMaskCtx.drawImage(this.outputCanvas, 0, 0, this.width, this.height);
      this.fxMaskCtx.restore();
      this.outCtx.drawImage(this.fxMaskCanvas, 0, 0, this.width, this.height);

      const ribbonCol = activeZoneSpec?.palette?.accent || '#F59E0B';
      this.outCtx.save();
      const y0 = this.height * 0.33;
      const y1 = this.height * 0.61;
      this.outCtx.fillStyle = ribbonCol;
      this.outCtx.beginPath();
      this.outCtx.moveTo(0, y0 + 70);
      this.outCtx.lineTo(this.width, y0 - 70);
      this.outCtx.lineTo(this.width, y1 - 70);
      this.outCtx.lineTo(0, y1 + 70);
      this.outCtx.closePath();
      this.outCtx.fill();
      this.outCtx.strokeStyle = '#1A1614';
      this.outCtx.lineWidth = 10;
      this.outCtx.stroke();
      this.outCtx.restore();

      // Render hero character ONCE cleanly onto transparent WebGL buffer & pop onto foreground!
      const bounce = beatProgress < 0.25 ? 1.0 + Math.sin((beatProgress / 0.25) * Math.PI * 0.65) * 0.12 : 1.08;
      this.worldBuilder.setAllZonesVisibleForOverlayPass(false);
      this.renderer.setClearColor(0x000000, 0);
      this.renderer.clear(true, true, true);
      this.renderer.render(this.scene, this.camera);
      this.outCtx.save();
      const dw = this.width * bounce;
      const dh = this.height * bounce;
      this.outCtx.drawImage(this.webglCanvas, (this.width - dw) * 0.5, (this.height - dh) * 0.5, dw, dh);
      this.outCtx.restore();
      this.worldBuilder.updateForFrame(beat, beatProgress, globalSec, {
        storyboard,
        beatLocalSec,
        cameraWorldPos: camEval.pose.position,
        resolveTargetWorldPos,
      });
    } else {
      renderBasePassToOutput(false);
    }

    // 6. V6 Cinematography Polish + Spotlight Dramatic & Crash Zoom Speed Lines (ZERO ghost-stamped whip blurs!)
    if (resolvedShotStyle !== 'cutaway_card') {
      this.drawMoodColorGradeAndVignette(beat.bgmMood || (isHorror ? 'horror_ambient' : 'explainer_bright'));
    }

    if (resolvedShotStyle === 'spotlight_dramatic') {
      const focusW =
        resolveTargetWorldPos(beat.camera.focusTargetId) ||
        (stagingList[0] ? stagedWorldPos.get(stagingList[0].characterId) : null);
      let fx = this.width * 0.5;
      let fy = this.height * 0.46;
      if (focusW) {
        const ndc = focusW.clone().project(this.camera);
        fx = Math.max(this.width * 0.14, Math.min(this.width * 0.86, (ndc.x * 0.5 + 0.5) * this.width));
        fy = Math.max(this.height * 0.16, Math.min(this.height * 0.78, (-ndc.y * 0.5 + 0.5) * this.height));
      }
      this.drawSpotlightDramaticOverlay(fx, fy);
    }

    if (resolvedShotStyle === 'crash_zoom' || beat.camera.moveType === 'crash_zoom') {
      this.drawCrashZoomSpeedLines(beatLocalSec);
    }

    // V6 Smooth Cross-Zone `diagonal_wipe` (0.22s) / `zoom_blur_transition` (0.20s) replacing harsh hard cuts!
    const isCrossZoneEntry = Boolean(
      prevBeat && prevBeat.zoneId !== beat.zoneId && this.lastRenderedZoneId === prevBeat.zoneId
    );
    const entryTrans = beat.transitionType || 'diagonal_wipe';
    if (isCrossZoneEntry && beatLocalSec <= 0.22) {
      if (entryTrans === 'zoom_blur_transition') {
        const zp = Math.max(0, Math.min(1, beatLocalSec / 0.20));
        this.applyZoomBlurEntryOverlay(zp);
      } else {
        const dp = Math.max(0, Math.min(1, beatLocalSec / 0.22));
        this.applyDiagonalWipeFromPrevZone(dp);
      }
    }

    // Snapshot current zone clean frame (after full settle) for smooth next cross-zone diagonal wipe!
    if (beatLocalSec > 0.25) {
      this.prevZoneSnapCtx.clearRect(0, 0, this.width, this.height);
      this.prevZoneSnapCtx.drawImage(this.outputCanvas, 0, 0, this.width, this.height);
      this.lastRenderedZoneId = beat.zoneId;
    }

    // V6 Document Presentation Layer (skipped when full-screen `cutaway_card` already showcases the document!)
    if (resolvedShotStyle !== 'cutaway_card') {
      drawDocumentShowcaseOverlaysV51(
        this.outCtx,
        activeDocProps,
        heroScreenBoxes,
        this.width,
        this.height,
        this.propSideLocks
      );
    }

    // V6 Absolute Top Z-Index + Zero Face-Occlusion + Split-Screen Center-Ribbon Action Overlays!
    drawActionOverlaysV3(
      this.outCtx,
      beat.actionOverlays,
      beatProgress,
      globalSec,
      this.camera,
      { getTargetWorldPos: resolveTargetWorldPos, getMinHeadTopScreenY },
      this.width,
      this.height,
      beat.durationSec,
      heroScreenBoxes,
      resolvedShotStyle
    );

    // Real Dynamic Beat VFX (`uv_rays`, `sun_burn`, `pressure_wave`, `dust_crumble`, `vapor_rise`, `speed_lines_soft`, `freeze_desaturate`, `vignette_focus`)
    drawSubtleMoodVfxLayer(
      this.outCtx,
      this.width,
      this.height,
      (beat as any).moodVfx as MoodVfxSpec | undefined,
      beatLocalSec,
      globalSec,
      beatProgress
    );
    drawBeatEntryTransitionOverlay(
      this.outCtx,
      this.width,
      this.height,
      (beat as any).entryTransition as string | undefined,
      beatLocalSec
    );

    // Layer 2: Fixed Safe-Zone Glassmorphism Explainer Overlays (STRICTLY skipped if `explainerDisabled`!)
    if (!(beat as any).explainerDisabled && Array.isArray((beat as any).explainerOverlays) && (beat as any).explainerOverlays.length > 0) {
      drawExplainerOverlaysLayer(
        this.outCtx,
        this.width,
        this.height,
        (beat as any).explainerOverlays as ExplainerOverlaySpec[],
        beatProgress
      );
    }

    // Optional synced Channel Watermark from Dashboard
    this.drawWatermarkOverlay();

    if (this.showCaptions && storyboard.showCaptions !== false) {
      drawKineticSubtitlesV2(this.outCtx, subtitle, this.width, this.height);
    }

    // V6 True Iris Wipe DEFAULT on Final Beat (`0.65s` smooth circular close on hero face + `0.20s` crisp black hold!)
    const isFinalBeat = beat.beatIndex === storyboard.beats.length - 1;
    const rawTransType = beat.transitionType;
    const transType =
      rawTransType && rawTransType !== 'none' && rawTransType !== 'cut'
        ? rawTransType
        : isFinalBeat
          ? 'iris_wipe'
          : 'none';
    const timeRemaining = Math.max(0, beat.durationSec - beatLocalSec);
    if (transType === 'iris_wipe' && timeRemaining <= 0.85) {
      const wipeP = timeRemaining <= 0.20 ? 1.0 : Math.max(0, Math.min(1, (0.85 - timeRemaining) / 0.65));
      const focusW =
        resolveTargetWorldPos(beat.camera.focusTargetId) ||
        (stagingList[0] ? stagedWorldPos.get(stagingList[0].characterId) : null);
      let cx = this.width * 0.5;
      let cy = this.height * 0.46;
      if (focusW) {
        const ndc = focusW.clone().project(this.camera);
        cx = Math.max(this.width * 0.18, Math.min(this.width * 0.82, (ndc.x * 0.5 + 0.5) * this.width));
        cy = Math.max(this.height * 0.2, Math.min(this.height * 0.78, (-ndc.y * 0.5 + 0.5) * this.height));
      }
      this.drawIrisWipeOverlay(wipeP, cx, cy);
    } else if (transType === 'fade_black' && timeRemaining <= 0.45) {
      const fadeP = Math.max(0, Math.min(1, 1 - timeRemaining / 0.45));
      this.outCtx.save();
      this.outCtx.fillStyle = `rgba(0, 0, 0, ${(fadeP * fadeP).toFixed(3)})`;
      this.outCtx.fillRect(0, 0, this.width, this.height);
      this.outCtx.restore();
    }
  }

  private drawSpotlightDramaticOverlay(fx: number, fy: number): void {
    const mctx = this.fxMaskCtx;
    mctx.clearRect(0, 0, this.width, this.height);
    mctx.fillStyle = 'rgba(8, 10, 18, 0.58)';
    mctx.fillRect(0, 0, this.width, this.height);

    // Cut soft radial spotlight + overhead theatrical light cone directly onto `focusTargetId`!
    mctx.save();
    mctx.globalCompositeOperation = 'destination-out';
    const rg = mctx.createRadialGradient(fx, fy, this.width * 0.11, fx, fy, this.width * 0.36);
    rg.addColorStop(0.0, 'rgba(0, 0, 0, 1.0)');
    rg.addColorStop(0.6, 'rgba(0, 0, 0, 0.78)');
    rg.addColorStop(1.0, 'rgba(0, 0, 0, 0.0)');
    mctx.fillStyle = rg;
    mctx.beginPath();
    mctx.arc(fx, fy, this.width * 0.36, 0, Math.PI * 2);
    mctx.fill();

    const cg = mctx.createLinearGradient(fx, 0, fx, fy + 260);
    cg.addColorStop(0.0, 'rgba(0, 0, 0, 0.65)');
    cg.addColorStop(0.85, 'rgba(0, 0, 0, 0.55)');
    cg.addColorStop(1.0, 'rgba(0, 0, 0, 0.0)');
    mctx.fillStyle = cg;
    mctx.beginPath();
    mctx.moveTo(fx - 80, 0);
    mctx.lineTo(fx + 80, 0);
    mctx.lineTo(fx + this.width * 0.28, fy + 240);
    mctx.lineTo(fx - this.width * 0.28, fy + 240);
    mctx.closePath();
    mctx.fill();
    mctx.restore();

    this.outCtx.drawImage(this.fxMaskCanvas, 0, 0, this.width, this.height);
  }

  private drawCrashZoomSpeedLines(beatLocalSec: number): void {
    const ctx = this.outCtx;
    const cx = this.width * 0.5;
    const cy = this.height * 0.48;
    const diag = Math.hypot(this.width, this.height) * 0.62;
    const pulse = Math.max(0.45, Math.min(1.0, 1.0 - beatLocalSec * 0.18));

    ctx.save();
    ctx.globalAlpha = 0.78 * pulse;
    const lines = 44;
    for (let i = 0; i < lines; i++) {
      const ang = (i / lines) * Math.PI * 2 + (i % 3) * 0.018;
      const rIn = diag * (0.58 + (i % 4) * 0.045);
      const rOut = diag * 1.06;
      const x1 = cx + Math.cos(ang) * rIn;
      const y1 = cy + Math.sin(ang) * rIn;
      const x2 = cx + Math.cos(ang) * rOut;
      const y2 = cy + Math.sin(ang) * rOut;

      ctx.strokeStyle = 'rgba(18, 16, 22, 0.65)';
      ctx.lineWidth = 4;
      ctx.beginPath();
      ctx.moveTo(x1 + 2, y1 + 2);
      ctx.lineTo(x2 + 2, y2 + 2);
      ctx.stroke();

      ctx.strokeStyle = 'rgba(255, 255, 255, 0.85)';
      ctx.lineWidth = 2.5;
      ctx.beginPath();
      ctx.moveTo(x1, y1);
      ctx.lineTo(x2, y2);
      ctx.stroke();
    }
    ctx.restore();
  }

  private drawIrisWipeOverlay(wipeP: number, cx: number, cy: number): void {
    const mctx = this.fxMaskCtx;
    mctx.clearRect(0, 0, this.width, this.height);
    mctx.fillStyle = '#000000';
    mctx.fillRect(0, 0, this.width, this.height);

    const maxR = Math.hypot(Math.max(cx, this.width - cx), Math.max(cy, this.height - cy)) * 1.05;
    const eased = wipeP * wipeP * (3 - 2 * wipeP);
    const curR = Math.max(0, maxR * (1 - eased));
    if (curR > 1) {
      mctx.save();
      mctx.globalCompositeOperation = 'destination-out';
      mctx.beginPath();
      mctx.arc(cx, cy, curR, 0, Math.PI * 2);
      mctx.fill();
      mctx.restore();
    }
    this.outCtx.drawImage(this.fxMaskCanvas, 0, 0, this.width, this.height);
  }

  private renderSplitScreenVsShot(
    beat: StoryboardV2['beats'][number],
    stagedWorldPos: Map<string, THREE.Vector3>,
    resolveTargetWorldPos: (id: string | null | undefined) => THREE.Vector3 | null,
    useMultiLayerScenery: boolean,
    camEval: { panOffsetPx: { x: number; y: number }; zoomFactor: number; dofStrength: number; whipBlurAmount: number },
    isHorror: boolean,
    isDay: boolean,
    globalSec: number,
    beatLocalSec: number,
    lightingMood: string
  ): void {
    const savedPos = this.camera.position.clone();
    const savedQuat = this.camera.quaternion.clone();
    const savedFov = this.camera.fov;

    const charKeys = Array.from(stagedWorldPos.keys());
    const topTarget =
      (charKeys[0] ? stagedWorldPos.get(charKeys[0]) : null) ||
      resolveTargetWorldPos(beat.camera.focusTargetId) ||
      new THREE.Vector3(0, 1.45, 0);
    const botTarget =
      (charKeys[1] ? stagedWorldPos.get(charKeys[1]) : null) ||
      resolveTargetWorldPos(beat.camera.focusTargetId) ||
      topTarget.clone().add(new THREE.Vector3(0.8, -0.1, -0.4));

    const yLeft = this.height * 0.5 + 58;
    const yRight = this.height * 0.5 - 58;
    // V6 Opposing Horizontal Slide-In (`0.24s` ease-out cubic from opposite directions!)
    const slideU = Math.min(1, Math.max(0, beatLocalSec / 0.24));
    const slideEase = 1 - Math.pow(1 - slideU, 3);
    const slidePx = Math.round((1 - slideEase) * this.width * 0.42);

    const renderPanel = (targetPt: THREE.Vector3, isTop: boolean) => {
      this.camera.position.set(targetPt.x + (isTop ? -0.18 : 0.18), targetPt.y + 0.08, targetPt.z + 2.55);
      this.camera.fov = 34;
      this.camera.updateProjectionMatrix();
      this.camera.lookAt(targetPt.x, targetPt.y - 0.06, targetPt.z);

      this.outCtx.save();
      this.outCtx.beginPath();
      if (isTop) {
        this.outCtx.moveTo(0, 0);
        this.outCtx.lineTo(this.width, 0);
        this.outCtx.lineTo(this.width, yRight);
        this.outCtx.lineTo(0, yLeft);
      } else {
        this.outCtx.moveTo(0, yLeft);
        this.outCtx.lineTo(this.width, yRight);
        this.outCtx.lineTo(this.width, this.height);
        this.outCtx.lineTo(0, this.height);
      }
      this.outCtx.closePath();
      this.outCtx.clip();

      const shiftX = isTop ? -slidePx : slidePx;
      const shiftY = isTop ? -this.height * 0.22 : this.height * 0.22;
      if (useMultiLayerScenery) {
        this.sceneryCompositor.drawBackdropBehindCharacters(
          this.outCtx,
          beat.zoneId,
          this.width,
          this.height,
          { x: camEval.panOffsetPx.x + (isTop ? -60 : 60), y: camEval.panOffsetPx.y },
          1.12,
          0.6,
          lightingMood
        );
        this.renderer.setClearColor(0x000000, 0);
        this.renderer.clear(true, true, true);
        this.renderer.render(this.scene, this.camera);
        this.outCtx.drawImage(this.webglCanvas, shiftX, shiftY, this.width, this.height);
      } else {
        this.renderer.setClearColor(0x16223c, 1);
        this.postProcessor.render({
          timeSec: globalSec,
          bloomStrength: isHorror ? 0.14 : 0.09,
          bloomThreshold: 0.96,
          vignetteStrength: isDay ? 0.12 : 0.2,
          chromaticAberration: 0,
          shadowTintHex: isHorror ? '#0D1528' : '#181E38',
          highlightTintHex: isDay ? '#FFF1D2' : '#FFD49B',
          splitToneMix: 0.12,
          contrast: 1.06,
        });
        this.outCtx.drawImage(this.webglCanvas, shiftX, shiftY, this.width, this.height);
      }
      // V6 Contrasting Dual Lighting Glaze (Top cool blue/cyan vs Bottom intense warm crimson/amber!)
      this.outCtx.fillStyle = isTop ? 'rgba(30, 124, 218, 0.14)' : 'rgba(218, 52, 34, 0.15)';
      this.outCtx.fillRect(0, 0, this.width, this.height);
      this.outCtx.restore();
    };

    renderPanel(topTarget, true);
    renderPanel(botTarget, false);

    // Bold black-and-white diagonal slash divider separating the two panels!
    this.outCtx.save();
    this.outCtx.lineCap = 'butt';
    this.outCtx.strokeStyle = '#121014';
    this.outCtx.lineWidth = 18;
    this.outCtx.beginPath();
    this.outCtx.moveTo(0, yLeft);
    this.outCtx.lineTo(this.width, yRight);
    this.outCtx.stroke();

    this.outCtx.strokeStyle = '#FFFFFF';
    this.outCtx.lineWidth = 8;
    this.outCtx.beginPath();
    this.outCtx.moveTo(0, yLeft);
    this.outCtx.lineTo(this.width, yRight);
    this.outCtx.stroke();
    this.outCtx.restore();

    this.camera.position.copy(savedPos);
    this.camera.quaternion.copy(savedQuat);
    this.camera.fov = savedFov;
    this.camera.updateProjectionMatrix();
  }

  /**
   * V6 Full-Screen Cutaway Card Shot (`tv_news`, `polaroid_flash`, `blueprint_chart`, `cctv_monitor`)
   * Multiplies visual variety by breaking away from standard room/street sets every 4–6 beats!
   */
  private renderCutawayCardShot(
    beat: StoryboardV2['beats'][number],
    activeDocProps: Array<{ id: string; label: string; svgMarkup: string }>,
    beatLocalSec: number,
    beatProgress: number
  ): void {
    const ctx = this.outCtx;
    const w = this.width;
    const h = this.height;
    const focusInfo = this.worldBuilder.getPropSvgInfo(beat.camera.focusTargetId);
    const primarySvg = activeDocProps[0]?.svgMarkup || focusInfo.svgMarkup || null;
    const label = String(
      beat.camera.cutawayLabel || activeDocProps[0]?.label || focusInfo.label || beat.title || ''
    ).trim();
    const theme = beat.camera.cutawayTheme;

    if (!theme) {
      this.renderer.render(this.scene, this.camera);
      ctx.clearRect(0, 0, w, h);
      ctx.drawImage(this.webglCanvas, 0, 0, w, h);
      return;
    }
    const svgImg = primarySvg ? getCachedSvgImageSync(primarySvg) : null;

    if (theme === 'tv_news') {
      ctx.fillStyle = '#121624';
      ctx.fillRect(0, 0, w, h);
      const rg = ctx.createRadialGradient(w * 0.5, h * 0.44, 60, w * 0.5, h * 0.44, w * 0.65);
      rg.addColorStop(0, 'rgba(48, 102, 186, 0.45)');
      rg.addColorStop(1, 'rgba(14, 18, 30, 0)');
      ctx.fillStyle = rg;
      ctx.fillRect(0, 0, w, h);

      const tvW = Math.round(w * 0.86);
      const tvH = Math.round(h * 0.42);
      const tvX = Math.round((w - tvW) * 0.5);
      const tvY = Math.round(h * 0.23);

      // Retro rabbit-ear antennas + CRT cabinet
      ctx.save();
      ctx.strokeStyle = '#B8C4D8';
      ctx.lineWidth = 10;
      ctx.beginPath();
      ctx.moveTo(w * 0.5 - 38, tvY);
      ctx.lineTo(w * 0.5 - 148, tvY - 110);
      ctx.moveTo(w * 0.5 + 38, tvY);
      ctx.lineTo(w * 0.5 + 158, tvY - 125);
      ctx.stroke();

      ctx.fillStyle = '#2E3442';
      ctx.strokeStyle = '#121014';
      ctx.lineWidth = 12;
      ctx.beginPath();
      ctx.roundRect(tvX, tvY, tvW, tvH, 38);
      ctx.fill();
      ctx.stroke();

      const sx = tvX + 34;
      const sy = tvY + 34;
      const sw = tvW - 68;
      const sh = tvH - 128;
      ctx.fillStyle = '#E4EFFA';
      ctx.beginPath();
      ctx.roundRect(sx, sy, sw, sh, 22);
      ctx.fill();
      ctx.stroke();

      if (svgImg) {
        const fit = Math.min((sw - 40) / Math.max(1, svgImg.naturalWidth), (sh - 40) / Math.max(1, svgImg.naturalHeight));
        const dw = svgImg.naturalWidth * fit;
        const dh = svgImg.naturalHeight * fit;
        ctx.drawImage(svgImg, sx + (sw - dw) * 0.5, sy + (sh - dh) * 0.5, dw, dh);
      }

      // CRT scanlines + soft flicker
      ctx.fillStyle = 'rgba(12, 18, 30, 0.14)';
      for (let yy = sy + 6; yy < sy + sh; yy += 8) {
        ctx.fillRect(sx + 4, yy, sw - 8, 2);
      }

      // Optional authored ticker only. Missing label means no ticker band or invented breaking-news copy.
      if (label) {
        const ty0 = sy + sh + 14;
        const th0 = 60;
        ctx.fillStyle = '#334155';
        ctx.beginPath();
        ctx.roundRect(sx, ty0, sw, th0, 12);
        ctx.fill();
        ctx.stroke();

        ctx.save();
        ctx.beginPath();
        ctx.rect(sx + 12, ty0, sw - 24, th0);
        ctx.clip();
        ctx.fillStyle = '#FFFFFF';
        ctx.font = '900 26px "Montserrat", "Be Vietnam Pro", Arial, sans-serif';
        ctx.textBaseline = 'middle';
        ctx.textAlign = 'left';
        const ticker = label.toLocaleUpperCase();
        const tickerWidth = ctx.measureText(ticker).width;
        const scrollOff = tickerWidth > sw - 32 ? (beatProgress * Math.min(320, tickerWidth)) % Math.max(1, tickerWidth + 32) : 0;
        ctx.fillText(ticker, sx + 16 - scrollOff, ty0 + th0 * 0.5, sw - 32);
        ctx.restore();
      }
      ctx.restore();
      return;
    }

    if (theme === 'polaroid_flash') {
      ctx.fillStyle = '#161A28';
      ctx.fillRect(0, 0, w, h);
      ctx.fillStyle = 'rgba(255, 255, 255, 0.08)';
      for (let gy = 28; gy < h; gy += 48) {
        for (let gx = 28; gx < w; gx += 48) {
          ctx.beginPath();
          ctx.arc(gx, gy, 4, 0, Math.PI * 2);
          ctx.fill();
        }
      }

      const pw = Math.round(w * 0.78);
      const ph = Math.round(pw * 1.18);
      const pop = beatLocalSec < 0.22 ? 0.72 + 0.34 * Math.sin((beatLocalSec / 0.22) * Math.PI * 0.65) : 1.0;

      ctx.save();
      ctx.translate(w * 0.5, h * 0.44);
      ctx.rotate((-4 * Math.PI) / 180);
      ctx.scale(pop, pop);

      ctx.shadowColor = 'rgba(0, 0, 0, 0.55)';
      ctx.shadowBlur = 32;
      ctx.shadowOffsetX = 12;
      ctx.shadowOffsetY = 18;
      ctx.fillStyle = '#FCF9F2';
      ctx.strokeStyle = '#181412';
      ctx.lineWidth = 10;
      ctx.beginPath();
      ctx.roundRect(-pw * 0.5, -ph * 0.5, pw, ph, 16);
      ctx.fill();
      ctx.shadowBlur = 0;
      ctx.stroke();

      const photoPad = 36;
      const photoH = Math.round(ph * 0.72);
      ctx.fillStyle = '#DAE4F0';
      ctx.fillRect(-pw * 0.5 + photoPad, -ph * 0.5 + photoPad, pw - photoPad * 2, photoH);
      ctx.strokeRect(-pw * 0.5 + photoPad, -ph * 0.5 + photoPad, pw - photoPad * 2, photoH);

      if (svgImg) {
        const bw = pw - photoPad * 2 - 20;
        const bh = photoH - 20;
        const fit = Math.min(bw / Math.max(1, svgImg.naturalWidth), bh / Math.max(1, svgImg.naturalHeight));
        const dw = svgImg.naturalWidth * fit;
        const dh = svgImg.naturalHeight * fit;
        ctx.drawImage(svgImg, -dw * 0.5, -ph * 0.5 + photoPad + (photoH - dh) * 0.5, dw, dh);
      }

      ctx.fillStyle = '#1E1A18';
      ctx.font = '800 34px "Montserrat", "Be Vietnam Pro", Arial, sans-serif';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText(label.slice(0, 32), 0, ph * 0.5 - (ph - photoH - photoPad) * 0.5);
      ctx.restore();

      // 0.15s bright camera flash fade!
      if (beatLocalSec < 0.15) {
        ctx.fillStyle = `rgba(255, 255, 255, ${(1 - beatLocalSec / 0.15).toFixed(3)})`;
        ctx.fillRect(0, 0, w, h);
      }
      return;
    }

    if (theme === 'blueprint_chart') {
      ctx.fillStyle = '#112A52';
      ctx.fillRect(0, 0, w, h);
      ctx.strokeStyle = 'rgba(120, 186, 255, 0.16)';
      ctx.lineWidth = 2;
      for (let gx = 0; gx < w; gx += 48) {
        ctx.beginPath();
        ctx.moveTo(gx, 0);
        ctx.lineTo(gx, h);
        ctx.stroke();
      }
      for (let gy = 0; gy < h; gy += 48) {
        ctx.beginPath();
        ctx.moveTo(0, gy);
        ctx.lineTo(w, gy);
        ctx.stroke();
      }
      ctx.strokeStyle = 'rgba(210, 236, 255, 0.72)';
      ctx.lineWidth = 5;
      ctx.strokeRect(42, 130, w - 84, h - 460);

      if (label) {
        ctx.fillStyle = '#D6F2FF';
        ctx.font = '800 32px "Montserrat", "Be Vietnam Pro", Arial, sans-serif';
        ctx.textAlign = 'left';
        ctx.fillText(label.toLocaleUpperCase(), 68, 186, w - 136);
      }

      const cw = Math.round(w * 0.82);
      const ch = Math.round(h * 0.44);
      const cx0 = Math.round((w - cw) * 0.5);
      const cy0 = Math.round(h * 0.24);
      const revealFrac = Math.min(1, Math.max(0.06, beatProgress / 0.65));
      const revealW = Math.round(cw * revealFrac);

      ctx.save();
      ctx.beginPath();
      ctx.rect(cx0, cy0, revealW, ch);
      ctx.clip();
      if (svgImg) {
        const fit = Math.min(cw / Math.max(1, svgImg.naturalWidth), ch / Math.max(1, svgImg.naturalHeight));
        const dw = svgImg.naturalWidth * fit;
        const dh = svgImg.naturalHeight * fit;
        ctx.drawImage(svgImg, cx0 + (cw - dw) * 0.5, cy0 + (ch - dh) * 0.5, dw, dh);
      }
      ctx.restore();

      if (revealFrac < 0.99) {
        ctx.strokeStyle = '#74F0FF';
        ctx.lineWidth = 6;
        ctx.beginPath();
        ctx.moveTo(cx0 + revealW, cy0);
        ctx.lineTo(cx0 + revealW, cy0 + ch);
        ctx.stroke();
      }
      return;
    }

    // `cctv_monitor`
    ctx.fillStyle = '#0E1816';
    ctx.fillRect(0, 0, w, h);
    if (svgImg) {
      const cw = Math.round(w * 0.80);
      const ch = Math.round(h * 0.46);
      const fit = Math.min(cw / Math.max(1, svgImg.naturalWidth), ch / Math.max(1, svgImg.naturalHeight));
      const dw = svgImg.naturalWidth * fit;
      const dh = svgImg.naturalHeight * fit;
      ctx.drawImage(svgImg, (w - dw) * 0.5, h * 0.24 + (ch - dh) * 0.5, dw, dh);
    }
    ctx.fillStyle = 'rgba(18, 42, 34, 0.20)';
    for (let yy = 0; yy < h; yy += 6) {
      ctx.fillRect(0, yy, w, 2);
    }
    // 4 crisp white corner viewfinder reticles
    const m = 58;
    const arm = 76;
    ctx.strokeStyle = 'rgba(238, 255, 246, 0.92)';
    ctx.lineWidth = 7;
    for (const [rx, ry, dx, dy] of [
      [m, m + 60, 1, 1],
      [w - m, m + 60, -1, 1],
      [m, h - 300, 1, -1],
      [w - m, h - 300, -1, -1],
    ]) {
      ctx.beginPath();
      ctx.moveTo(rx + dx * arm, ry);
      ctx.lineTo(rx, ry);
      ctx.lineTo(rx, ry + dy * arm);
      ctx.stroke();
    }
    if (Math.floor(beatLocalSec * 2.5) % 2 === 0) {
      ctx.fillStyle = '#F22626';
      ctx.beginPath();
      ctx.arc(m + 34, m + 104, 15, 0, Math.PI * 2);
      ctx.fill();
    }
    const authoredLabel = String(beat.camera.cutawayLabel || beat.title || '').trim();
    if (authoredLabel) {
      ctx.fillStyle = '#E6FFF2';
      ctx.font = '800 32px monospace';
      ctx.textAlign = 'left';
      ctx.fillText(authoredLabel, m + 18, h - 332, w - 2 * m - 36);
    }
  }

  /**
   * V6 `comic_trio` (3 slanted horizontal strips opening sequentially at 0% -> 33% -> 66%!)
   */
  private renderComicTrioShot(
    beat: StoryboardV2['beats'][number],
    stagedWorldPos: Map<string, THREE.Vector3>,
    resolveTargetWorldPos: (id: string | null | undefined) => THREE.Vector3 | null,
    useMultiLayerScenery: boolean,
    camEval: { panOffsetPx: { x: number; y: number }; zoomFactor: number; dofStrength: number; whipBlurAmount: number },
    isHorror: boolean,
    isDay: boolean,
    globalSec: number,
    beatProgress: number,
    lightingMood: string
  ): void {
    const savedPos = this.camera.position.clone();
    const savedQuat = this.camera.quaternion.clone();
    const savedFov = this.camera.fov;

    const charVals = Array.from(stagedWorldPos.values());
    const baseTarget =
      charVals[0] || resolveTargetWorldPos(beat.camera.focusTargetId) || new THREE.Vector3(0, 1.45, 0);
    const targets: THREE.Vector3[] = [
      charVals[0] || baseTarget,
      charVals[1] || baseTarget.clone().add(new THREE.Vector3(0.45, 0.08, -0.2)),
      charVals[2] || baseTarget.clone().add(new THREE.Vector3(-0.45, -0.05, 0.1)),
    ];

    const slant = Math.round(this.height * 0.024);
    const y1L = Math.round(this.height * 0.34) + slant;
    const y1R = Math.round(this.height * 0.34) - slant;
    const y2L = Math.round(this.height * 0.67) - slant;
    const y2R = Math.round(this.height * 0.67) + slant;

    this.outCtx.fillStyle = '#0F121A';
    this.outCtx.fillRect(0, 0, this.width, this.height);

    const thresholds = [0.0, 0.33, 0.66];
    const shiftYs = [-this.height * 0.30, 0, this.height * 0.30];
    const tints = ['rgba(45, 136, 224, 0.12)', 'rgba(255, 196, 68, 0.10)', 'rgba(218, 56, 42, 0.13)'];

    for (let pi = 0; pi < 3; pi++) {
      if (beatProgress < thresholds[pi]) continue;
      const tgt = targets[pi];
      this.camera.position.set(tgt.x + (pi - 1) * 0.32, tgt.y + 0.06, tgt.z + 2.45);
      this.camera.fov = 33;
      this.camera.updateProjectionMatrix();
      this.camera.lookAt(tgt.x, tgt.y - 0.05, tgt.z);

      this.outCtx.save();
      this.outCtx.beginPath();
      if (pi === 0) {
        this.outCtx.moveTo(0, 0);
        this.outCtx.lineTo(this.width, 0);
        this.outCtx.lineTo(this.width, y1R);
        this.outCtx.lineTo(0, y1L);
      } else if (pi === 1) {
        this.outCtx.moveTo(0, y1L);
        this.outCtx.lineTo(this.width, y1R);
        this.outCtx.lineTo(this.width, y2R);
        this.outCtx.lineTo(0, y2L);
      } else {
        this.outCtx.moveTo(0, y2L);
        this.outCtx.lineTo(this.width, y2R);
        this.outCtx.lineTo(this.width, this.height);
        this.outCtx.lineTo(0, this.height);
      }
      this.outCtx.closePath();
      this.outCtx.clip();

      if (useMultiLayerScenery) {
        this.sceneryCompositor.drawBackdropBehindCharacters(
          this.outCtx,
          beat.zoneId,
          this.width,
          this.height,
          { x: camEval.panOffsetPx.x + (pi - 1) * 70, y: camEval.panOffsetPx.y },
          1.12,
          0.5,
          lightingMood
        );
        this.renderer.setClearColor(0x000000, 0);
        this.renderer.clear(true, true, true);
        this.renderer.render(this.scene, this.camera);
        this.outCtx.drawImage(this.webglCanvas, 0, shiftYs[pi], this.width, this.height);
      } else {
        this.renderer.setClearColor(0x16223c, 1);
        this.postProcessor.render({
          timeSec: globalSec,
          bloomStrength: isHorror ? 0.14 : 0.09,
          bloomThreshold: 0.96,
          vignetteStrength: isDay ? 0.12 : 0.2,
          chromaticAberration: 0,
          shadowTintHex: isHorror ? '#0D1528' : '#181E38',
          highlightTintHex: isDay ? '#FFF1D2' : '#FFD49B',
          splitToneMix: 0.12,
          contrast: 1.06,
        });
        this.outCtx.drawImage(this.webglCanvas, 0, shiftYs[pi], this.width, this.height);
      }
      this.outCtx.fillStyle = tints[pi];
      this.outCtx.fillRect(0, 0, this.width, this.height);
      this.outCtx.restore();
    }

    // Crisp comic dividers separating all 3 strips!
    this.outCtx.save();
    for (const [yl, yr] of [[y1L, y1R], [y2L, y2R]]) {
      this.outCtx.strokeStyle = '#121014';
      this.outCtx.lineWidth = 18;
      this.outCtx.beginPath();
      this.outCtx.moveTo(0, yl);
      this.outCtx.lineTo(this.width, yr);
      this.outCtx.stroke();
      this.outCtx.strokeStyle = '#FFFFFF';
      this.outCtx.lineWidth = 7;
      this.outCtx.beginPath();
      this.outCtx.moveTo(0, yl);
      this.outCtx.lineTo(this.width, yr);
      this.outCtx.stroke();
    }
    this.outCtx.restore();

    this.camera.position.copy(savedPos);
    this.camera.quaternion.copy(savedQuat);
    this.camera.fov = savedFov;
    this.camera.updateProjectionMatrix();
  }

  /**
   * V6 `pip_monitor`: Secondary ink-bordered inset monitor (CCTV / reaction close-up) in upper-right corner!
   */
  private renderPipMonitorInset(
    beat: StoryboardV2['beats'][number],
    stagedWorldPos: Map<string, THREE.Vector3>,
    resolveTargetWorldPos: (id: string | null | undefined) => THREE.Vector3 | null,
    useMultiLayerScenery: boolean,
    camEval: { panOffsetPx: { x: number; y: number }; zoomFactor: number; dofStrength: number; whipBlurAmount: number },
    isHorror: boolean,
    isDay: boolean,
    globalSec: number,
    lightingMood: string
  ): void {
    const savedPos = this.camera.position.clone();
    const savedQuat = this.camera.quaternion.clone();
    const savedFov = this.camera.fov;

    const vals = Array.from(stagedWorldPos.values());
    const pipTarget =
      vals[1] || vals[0] || resolveTargetWorldPos(beat.camera.focusTargetId) || new THREE.Vector3(0, 1.48, 0);

    this.camera.position.set(pipTarget.x + 0.35, pipTarget.y + 0.14, pipTarget.z + 2.05);
    this.camera.fov = 30;
    this.camera.updateProjectionMatrix();
    this.camera.lookAt(pipTarget.x, pipTarget.y - 0.04, pipTarget.z);

    const pipW = Math.round(this.width * 0.35);
    const pipH = Math.round(pipW * 1.16);
    const px = this.width - pipW - Math.round(this.width * 0.06);
    const py = Math.round(this.height * 0.09);

    this.outCtx.save();
    // Drop shadow
    this.outCtx.fillStyle = 'rgba(10, 12, 20, 0.56)';
    this.outCtx.beginPath();
    this.outCtx.roundRect(px + 8, py + 10, pipW, pipH, 22);
    this.outCtx.fill();

    // Clip inset monitor interior
    this.outCtx.beginPath();
    this.outCtx.roundRect(px, py, pipW, pipH, 22);
    this.outCtx.clip();

    if (useMultiLayerScenery) {
      this.sceneryCompositor.drawBackdropBehindCharacters(
        this.outCtx,
        beat.zoneId,
        this.width,
        this.height,
        { x: camEval.panOffsetPx.x + 40, y: camEval.panOffsetPx.y },
        1.2,
        0.5,
        lightingMood
      );
      this.renderer.setClearColor(0x000000, 0);
      this.renderer.clear(true, true, true);
      this.renderer.render(this.scene, this.camera);
      this.outCtx.drawImage(this.webglCanvas, px, py, pipW, pipH);
    } else {
      this.renderer.setClearColor(0x142034, 1);
      this.postProcessor.render({
        timeSec: globalSec,
        bloomStrength: isHorror ? 0.12 : 0.08,
        bloomThreshold: 0.96,
        vignetteStrength: isDay ? 0.1 : 0.18,
        chromaticAberration: 0,
        shadowTintHex: '#0D1528',
        highlightTintHex: '#D8F2FF',
        splitToneMix: 0.12,
        contrast: 1.08,
      });
      this.outCtx.drawImage(this.webglCanvas, px, py, pipW, pipH);
    }

    // Optional script-authored inset label. No invented REC/CAM text or status badge.
    this.outCtx.fillStyle = 'rgba(16, 48, 36, 0.14)';
    this.outCtx.fillRect(px, py, pipW, pipH);
    const pipLabel = String(beat.camera.cutawayLabel || '').trim();
    if (pipLabel) {
      this.outCtx.fillStyle = '#FFFFFF';
      this.outCtx.font = '800 22px monospace';
      this.outCtx.textAlign = 'left';
      this.outCtx.fillText(pipLabel, px + 16, py + 35, pipW - 32);
    }
    this.outCtx.restore();

    // Crisp double ink-and-white border around monitor
    this.outCtx.save();
    this.outCtx.strokeStyle = '#FFFFFF';
    this.outCtx.lineWidth = 10;
    this.outCtx.beginPath();
    this.outCtx.roundRect(px, py, pipW, pipH, 22);
    this.outCtx.stroke();
    this.outCtx.strokeStyle = '#121014';
    this.outCtx.lineWidth = 5;
    this.outCtx.stroke();
    this.outCtx.restore();

    this.camera.position.copy(savedPos);
    this.camera.quaternion.copy(savedQuat);
    this.camera.fov = savedFov;
    this.camera.updateProjectionMatrix();
  }

  private applyDiagonalWipeFromPrevZone(progress: number): void {
    const p = Math.max(0, Math.min(1, progress));
    if (p >= 0.995) return;
    const eased = p * p * (3 - 2 * p);
    const slant = Math.round(this.width * 0.22);
    const cutTop = Math.round(-slant + eased * (this.width + slant * 2));
    const cutBot = cutTop - slant;

    // Draw remaining right portion of `prevZoneSnapCanvas` cleanly so the new zone sweeps across from left!
    this.outCtx.save();
    this.outCtx.beginPath();
    this.outCtx.moveTo(cutTop, 0);
    this.outCtx.lineTo(this.width, 0);
    this.outCtx.lineTo(this.width, this.height);
    this.outCtx.lineTo(cutBot, this.height);
    this.outCtx.closePath();
    this.outCtx.clip();
    this.outCtx.drawImage(this.prevZoneSnapCanvas, 0, 0, this.width, this.height);
    this.outCtx.restore();

    // Bold diagonal slash bar matching split_screen_vs style!
    this.outCtx.save();
    this.outCtx.strokeStyle = '#121014';
    this.outCtx.lineWidth = 18;
    this.outCtx.beginPath();
    this.outCtx.moveTo(cutTop, 0);
    this.outCtx.lineTo(cutBot, this.height);
    this.outCtx.stroke();
    this.outCtx.strokeStyle = '#FFFFFF';
    this.outCtx.lineWidth = 7;
    this.outCtx.stroke();
    this.outCtx.restore();
  }

  private applyZoomBlurEntryOverlay(progress: number): void {
    const p = Math.max(0, Math.min(1, progress));
    if (p >= 0.99) return;
    const rem = 1 - p;
    this.outCtx.save();
    this.outCtx.globalAlpha = rem * 0.65;
    const sc = 1 + (1 - rem) * 0.14;
    const dw = this.width * sc;
    const dh = this.height * sc;
    this.outCtx.drawImage(this.prevZoneSnapCanvas, (this.width - dw) * 0.5, (this.height - dh) * 0.5, dw, dh);
    this.outCtx.restore();
  }

  private drawMoodColorGradeAndVignette(bgmMood: string): void {
    const ctx = this.outCtx;
    ctx.save();
    // Subtle mood-matched atmospheric color glaze (never washes out bright scenes!)
    if (bgmMood === 'reflective_piano') {
      ctx.fillStyle = 'rgba(255, 198, 132, 0.055)';
      ctx.fillRect(0, 0, this.width, this.height);
    } else if (bgmMood === 'drama_tension') {
      ctx.fillStyle = 'rgba(38, 62, 108, 0.05)';
      ctx.fillRect(0, 0, this.width, this.height);
    } else if (bgmMood === 'horror_ambient') {
      ctx.fillStyle = 'rgba(18, 34, 62, 0.08)';
      ctx.fillRect(0, 0, this.width, this.height);
    }

    // Soft 10–14% radial edge vignette focusing viewer eye on central 9:16 subject
    const cx = this.width * 0.5;
    const cy = this.height * 0.48;
    const rInner = this.width * 0.42;
    const rOuter = Math.hypot(this.width * 0.62, this.height * 0.58);
    const vigAlpha = bgmMood === 'horror_ambient' ? 0.16 : bgmMood === 'drama_tension' ? 0.14 : 0.11;
    const vg = ctx.createRadialGradient(cx, cy, rInner, cx, cy, rOuter);
    vg.addColorStop(0.0, 'rgba(8, 10, 18, 0.0)');
    vg.addColorStop(0.68, 'rgba(8, 10, 18, 0.03)');
    vg.addColorStop(1.0, `rgba(8, 10, 18, ${vigAlpha})`);
    ctx.fillStyle = vg;
    ctx.fillRect(0, 0, this.width, this.height);
    ctx.restore();
  }

  public renderBeatThumbnail(storyboard: StoryboardV2, beatIndex: number): string {
    const beat = storyboard.beats[beatIndex];
    if (!beat) return '';
    const midFrame = Math.floor((beat.startFrame + beat.endFrame) / 2);
    this.renderGlobalFrame(storyboard, midFrame);
    const thumb = document.createElement('canvas');
    thumb.width = 270;
    thumb.height = 480;
    thumb.getContext('2d')!.drawImage(this.outputCanvas, 0, 0, 270, 480);
    return thumb.toDataURL('image/jpeg', 0.84);
  }

  /**
   * Exports the ENTIRE Storyboard V2 (20–36+ beats) deterministically at `1080×1920@30fps`
   * H.264/AAC MP4 directly in Chrome via WebCodecs + `mp4-muxer`!
   */
  public async exportMP4(
    storyboard: StoryboardV2,
    onProgress?: (p: EngineV2ExportProgress) => void
  ): Promise<EngineV2ExportResult> {
    if (typeof VideoEncoder === 'undefined' || typeof VideoFrame === 'undefined') {
      throw new Error('Trình duyệt không hỗ trợ WebCodecs API (VideoEncoder). Hãy dùng Chrome/Edge mới nhất.');
    }

    const t0 = performance.now();
    await this.loadStoryboard(storyboard);

    const fps = storyboard.fps || 30;
    const baseTotalFrames = Math.max(1, storyboard.totalFrames);
    const frameDurUs = Math.round(1_000_000 / fps);

    // Fetch & decode mastered audio track FIRST (V4 Audio-First Duration Lock!)
    let decodedAudio: AudioBuffer | null = null;
    if (storyboard.audioUrl) {
      onProgress?.({
        frame: 0,
        totalFrames: baseTotalFrames,
        percent: 2,
        effectiveFps: 0,
        memoryMb: this.sampleMemoryMb(),
        statusText: 'Đang tải track âm thanh -14 LUFS...',
      });
      try {
        const resp = await fetch(storyboard.audioUrl);
        if (resp.ok) {
          const buf = await resp.arrayBuffer();
          const AudioCtx = window.AudioContext || (window as any).webkitAudioContext;
          const ctx = new AudioCtx({ sampleRate: 48000 });
          try {
            decodedAudio = await ctx.decodeAudioData(buf);
          } finally {
            await ctx.close().catch(() => {});
          }
        }
      } catch {
        decodedAudio = null;
      }
    }

    // V4 Anti-Cutoff Lock: NEVER stop video before audio finishes!
    // Guarantee `video_duration >= audio_duration + 0.15s` by holding the last frame cleanly!
    const audioDurSec = decodedAudio ? decodedAudio.duration : storyboard.totalDurationSec;
    const totalFrames = Math.max(
      baseTotalFrames,
      decodedAudio ? Math.ceil((decodedAudio.duration + 0.15) * fps) : baseTotalFrames
    );

    const hasAudioEncoder = Boolean(decodedAudio && typeof AudioEncoder !== 'undefined' && typeof AudioData !== 'undefined');
    const muxerTarget = new ArrayBufferTarget();
    const muxer = new Muxer({
      target: muxerTarget,
      video: { codec: 'avc', width: this.width, height: this.height },
      audio: hasAudioEncoder && decodedAudio
        ? { codec: 'aac', numberOfChannels: Math.min(2, decodedAudio.numberOfChannels), sampleRate: decodedAudio.sampleRate }
        : undefined,
      fastStart: 'in-memory',
      firstTimestampBehavior: 'offset',
    });

    // Pick supported H.264 profile cleanly
    const codecs = ['avc1.64002a', 'avc1.4d002a', 'avc1.42002a'];
    let chosenCodec = codecs[0];
    for (const c of codecs) {
      const sup = await VideoEncoder.isConfigSupported({
        codec: c,
        width: this.width,
        height: this.height,
        bitrate: 7_500_000,
        framerate: fps,
      });
      if (sup.supported) {
        chosenCodec = c;
        break;
      }
    }

    let videoErr: Error | null = null;
    const videoEncoder = new VideoEncoder({
      output: (chunk, meta) => muxer.addVideoChunk(chunk, meta),
      error: (e) => {
        videoErr = e instanceof Error ? e : new Error(String(e));
      },
    });
    videoEncoder.configure({
      codec: chosenCodec,
      width: this.width,
      height: this.height,
      bitrate: 7_500_000,
      framerate: fps,
      hardwareAcceleration: 'prefer-hardware',
    });

    let peakMem = this.sampleMemoryMb();
    for (let f = 0; f < totalFrames; f++) {
      if (videoErr) throw videoErr;
      while (videoEncoder.encodeQueueSize > 8) {
        await new Promise((r) => setTimeout(r, 4));
      }

      // Hold the clean final storyboard frame smoothly for any extra anti-cutoff tail frames
      this.renderGlobalFrame(storyboard, Math.min(f, baseTotalFrames - 1));
      const vf = new VideoFrame(this.outputCanvas, {
        timestamp: f * frameDurUs,
        duration: frameDurUs,
      });
      videoEncoder.encode(vf, { keyFrame: f % (fps * 2) === 0 });
      vf.close(); // Strict M3 8GB RAM discipline!

      if (f % 15 === 0 || f === totalFrames - 1) {
        const mem = this.sampleMemoryMb();
        if (mem > peakMem) peakMem = mem;
        const elapsed = Math.max(0.05, (performance.now() - t0) / 1000);
        onProgress?.({
          frame: f + 1,
          totalFrames,
          percent: Math.min(95, Math.round(((f + 1) / totalFrames) * 92) + 3),
          effectiveFps: Math.round(((f + 1) / elapsed) * 10) / 10,
          memoryMb: mem,
          statusText: `Đang kết xuất Engine V2: frame ${f + 1}/${totalFrames} (${storyboard.beats.length} beats)...`,
        });
        await new Promise((r) => setTimeout(r, 0));
      }
    }

    await videoEncoder.flush();
    videoEncoder.close();

    // Mux mastered AAC audio
    if (hasAudioEncoder && decodedAudio) {
      let audioErr: Error | null = null;
      const nCh = Math.min(2, decodedAudio.numberOfChannels);
      const sr = decodedAudio.sampleRate;
      const audioEncoder = new AudioEncoder({
        output: (chunk, meta) => muxer.addAudioChunk(chunk, meta),
        error: (e) => {
          audioErr = e instanceof Error ? e : new Error(String(e));
        },
      });
      audioEncoder.configure({
        codec: 'mp4a.40.2',
        numberOfChannels: nCh,
        sampleRate: sr,
        bitrate: 192_000,
      });

      const chData: Float32Array[] = [];
      for (let c = 0; c < nCh; c++) chData.push(decodedAudio.getChannelData(c));
      // Encode the ENTIRE audio buffer — NEVER truncate the ending sentence!
      const totalAudioSamples = decodedAudio.length;
      const chunkLen = 4096;

      for (let offset = 0; offset < totalAudioSamples; offset += chunkLen) {
        if (audioErr) throw audioErr;
        const count = Math.min(chunkLen, totalAudioSamples - offset);
        const planar = new Float32Array(count * nCh);
        for (let c = 0; c < nCh; c++) {
          planar.set(chData[c].subarray(offset, offset + count), c * count);
        }
        const ad = new AudioData({
          format: 'f32-planar',
          sampleRate: sr,
          numberOfChannels: nCh,
          numberOfFrames: count,
          timestamp: Math.round((offset / sr) * 1_000_000),
          data: planar,
        });
        audioEncoder.encode(ad);
        ad.close();
      }
      await audioEncoder.flush();
      audioEncoder.close();
    }

    muxer.finalize();
    const blob = new Blob([muxerTarget.buffer], { type: 'video/mp4' });
    const renderSeconds = Math.round(((performance.now() - t0) / 1000) * 100) / 100;

    onProgress?.({
      frame: totalFrames,
      totalFrames,
      percent: 100,
      effectiveFps: Math.round((totalFrames / Math.max(0.1, renderSeconds)) * 10) / 10,
      memoryMb: this.sampleMemoryMb(),
      statusText: `Hoàn tất MP4 V2 (${(blob.size / (1024 * 1024)).toFixed(2)} MB · ${storyboard.beats.length} beats)!`,
    });

    const finalVideoDurSec = Math.round((totalFrames / fps) * 1000) / 1000;
    return {
      blob,
      fileSizeBytes: blob.size,
      totalFrames,
      durationSec: finalVideoDurSec,
      audioDurationSec: Math.round(audioDurSec * 1000) / 1000,
      codecUsed: chosenCodec,
      renderSeconds,
      peakMemoryMb: peakMem,
      totalBeats: storyboard.beats.length,
      zonesCount: storyboard.world.zones.length,
    };
  }

  public dispose(): void {
    if (this.disposed) return;
    this.disposed = true;
    for (const r of this.rigs.values()) {
      this.scene.remove(r.rootGroup);
      r.dispose();
    }
    this.rigs.clear();
    this.crowdManager.dispose();
    this.sceneryCompositor.dispose();
    this.worldBuilder.dispose();
    this.audioSync.dispose();
    this.postProcessor.dispose();
    this.renderer.renderLists.dispose();
    this.renderer.dispose();
  }
}
