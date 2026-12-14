import * as THREE from 'three';
import { Muxer, ArrayBufferTarget } from 'mp4-muxer';
import { CinemaPostProcessor } from '../engine25d/postProcessing';
import type { StoryboardV2 } from '../schema/storyboardV2';
import { WorldBuilder } from './WorldBuilder';
import { CharacterRig25D } from './CharacterRig25D';
import { CrowdManager } from './CrowdManager';
import { CameraDirector } from './CameraDirector';
import { AudioSyncManager, drawKineticSubtitlesV2 } from './AudioSyncManager';
import { SceneryLayerCompositor, getZoneAmbientHex } from './SceneryLayerCompositor';
import {
  computeStickyAppearancesV3,
  rasterizeSvgToImageCached,
  type StickyCharacterAppearance,
} from './svgPropRenderer';
import { drawActionOverlaysV3 } from './actionOverlayRenderer';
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

    // Build unified multi-zone persistent 3D world + rasterize ALL SVG props, states, diorama layers, scenery layers & particles!
    this.worldBuilder.buildWorld(storyboard);
    await Promise.all([
      this.worldBuilder.prepareSvgAssets(),
      this.sceneryCompositor.prepareZones(storyboard.world.zones || []),
    ]);

    // Compute sticky `appearanceOverride` inheritance once across all beats
    this.stickyAppearances = computeStickyAppearancesV3(storyboard.cast, storyboard.beats);

    // Pre-decode all V3 custom hair/accessory/callout SVGs into hash cache BEFORE frame 0!
    const svgImgPreload: Array<Promise<unknown>> = [];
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
    for (const st of beat.staging || []) {
      const rig = this.rigs.get(st.characterId);
      if (!rig) continue;
      rig.rootGroup.visible = true;
      rig.setVisualTint(1.0, ambientHex, 0.08);

      let localPos = st.localPos;
      if (st.endLocalPos) {
        const u = Math.max(0, Math.min(1, beatProgress));
        localPos = [
          st.localPos[0] + (st.endLocalPos[0] - st.localPos[0]) * u,
          st.localPos[1] + (st.endLocalPos[1] - st.localPos[1]) * u,
          st.localPos[2] + (st.endLocalPos[2] - st.localPos[2]) * u,
        ];
      }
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

      rig.updateAnimation({
        action: st.action,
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
      });
      stagedWorldPos.set(st.characterId, new THREE.Vector3(tr.worldPos.x, tr.worldPos.y + 1.52, tr.worldPos.z));
      activeHeadTopsWorld.push(rig.getHeadTopWorldPosition());
    }

    // V4.2 Update Crowd Groups (`beat.crowdGroups[]`) with seeded variation & 2.5D rear-row dimming
    const activeZoneOffset = this.worldBuilder.getZoneWorldOffset(beat.zoneId);
    this.crowdManager.updateForBeat(
      beat,
      activeZoneOffset,
      beatProgress,
      globalSec,
      camEval.pose.position,
      ambientHex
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

    if (useMultiLayerScenery) {
      // Tier 1 / Tier 2 Infinite Multi-Layer Scenery:
      // Draw `far_bg (0.15x) -> mid_bg (0.48x) -> floor_stage (1.0x)` with DoF blur behind transparent WebGL!
      this.sceneryCompositor.drawBackdropBehindCharacters(
        this.outCtx,
        beat.zoneId,
        this.width,
        this.height,
        camEval.panOffsetPx,
        camEval.zoomFactor,
        camEval.dofStrength
      );
      this.renderer.setClearColor(0x000000, 0);
      this.renderer.clear(true, true, true);
      this.renderer.render(this.scene, this.camera);
      this.outCtx.drawImage(this.webglCanvas, 0, 0, this.width, this.height);
      // Optional `fg_frame` (1.45x foreground parallax) composited IN FRONT of characters!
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

    // 6. V4.5 Cinematography Pass (Soft 10–14% Vignette + Mood Color Grade synced to `beat.bgmMood`)
    this.drawMoodColorGradeAndVignette(beat.bgmMood || (isHorror ? 'horror_ambient' : 'explainer_bright'));

    if (camEval.whipBlurAmount > 0.15) {
      this.outCtx.save();
      this.outCtx.globalAlpha = Math.min(0.32, camEval.whipBlurAmount * 0.36);
      const smearPx = Math.round(camEval.whipBlurAmount * 22);
      this.outCtx.drawImage(this.webglCanvas, -smearPx, 0, this.width, this.height);
      this.outCtx.drawImage(this.webglCanvas, smearPx, 0, this.width, this.height);
      this.outCtx.restore();
    }

    // Engine V3/V4.1 Kinetic Action Overlays (`comic_text` + `callout_bubble` pushed strictly ABOVE character hats!)
    drawActionOverlaysV3(
      this.outCtx,
      beat.actionOverlays,
      beatProgress,
      globalSec,
      this.camera,
      { getTargetWorldPos: resolveTargetWorldPos, getMinHeadTopScreenY },
      this.width,
      this.height
    );

    // Optional synced Channel Watermark from Dashboard
    this.drawWatermarkOverlay();

    if (this.showCaptions && storyboard.showCaptions !== false) {
      drawKineticSubtitlesV2(this.outCtx, subtitle, this.width, this.height);
    }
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
