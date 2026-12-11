import * as THREE from 'three';
import { Muxer, ArrayBufferTarget } from 'mp4-muxer';
import { CinemaPostProcessor } from '../engine25d/postProcessing';
import type { StoryboardV2 } from '../schema/storyboardV2';
import { WorldBuilder } from './WorldBuilder';
import { CharacterRig25D } from './CharacterRig25D';
import { CameraDirector } from './CameraDirector';
import { AudioSyncManager, drawKineticSubtitlesV2 } from './AudioSyncManager';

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
  private readonly cameraDirector: CameraDirector;
  public readonly audioSync: AudioSyncManager;
  private readonly rigs = new Map<string, CharacterRig25D>();

  private loadedStoryId: string | null = null;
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
    this.renderer.toneMappingExposure = 1.06;
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;

    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(42, width / height, 0.12, 260);
    this.scene.add(this.camera);

    this.postProcessor = new CinemaPostProcessor(this.renderer, this.scene, this.camera, width, height);
    this.worldBuilder = new WorldBuilder(this.scene);
    this.cameraDirector = new CameraDirector();
    this.audioSync = new AudioSyncManager();
  }

  public setShowCaptions(enabled: boolean): void {
    this.showCaptions = enabled;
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
  public async loadStoryboard(storyboard: StoryboardV2): Promise<void> {
    if (this.disposed) throw new Error('RickClipsEngineV2 has been disposed');
    if (this.loadedStoryId === storyboard.storyId && this.rigs.size > 0) {
      return;
    }

    // Dispose old rigs cleanly
    for (const r of this.rigs.values()) {
      this.scene.remove(r.rootGroup);
      r.dispose();
    }
    this.rigs.clear();

    // Build unified multi-zone persistent 3D world + rasterize ALL 1024px SVG diorama layers & custom props!
    this.worldBuilder.buildWorld(storyboard);
    await this.worldBuilder.prepareSvgAssets();

    // Build 1 persistent articulated `CharacterRig25D` per cast member + custom SVG handheld props
    for (const member of storyboard.cast) {
      const rig = new CharacterRig25D(member);
      await rig.prepareCustomProp();
      rig.rootGroup.visible = false;
      this.scene.add(rig.rootGroup);
      this.rigs.set(member.id, rig);
    }

    if (storyboard.audioUrl) {
      await this.audioSync.loadAudioForRmsAnalysis(storyboard.audioUrl);
    }
    this.loadedStoryId = storyboard.storyId;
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
      this.loadedStoryId = storyboard.storyId;
    }

    const fps = storyboard.fps || 30;
    const clampedFrame = Math.max(0, Math.min(Math.max(0, storyboard.totalFrames - 1), frameIndex));
    const globalSec = clampedFrame / fps;

    // 1. Evaluate AudioSyncManager (Hard Narrator Lip-Sync Lock + RMS + Word-by-Word Subtitles!)
    const snap = this.audioSync.evaluateFrame(storyboard, globalSec);
    const { beat, beatLocalSec, beatProgress, lipSync, subtitle } = snap;

    // 2. Update persistent 3D World props, lights, highway motion & atmospheric VFX
    this.worldBuilder.updateForFrame(beat, beatProgress, globalSec);

    // 3. Evaluate continuous cross-beat Rick Clips Camera Director
    const camEval = this.cameraDirector.evaluateCamera(
      storyboard,
      beat,
      beatLocalSec,
      globalSec,
      this.worldBuilder,
      this.camera
    );

    // 4. Position & animate ONLY staged characters in the active beat (supporting `attachedTo` Z-depth occlusion!)
    for (const rig of this.rigs.values()) {
      rig.rootGroup.visible = false;
    }
    for (const st of beat.staging || []) {
      const rig = this.rigs.get(st.characterId);
      if (!rig) continue;
      rig.rootGroup.visible = true;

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
      });
    }

    // 5. Render through CinemaPostProcessor (restrained bloom + color grade + whip-pan directional feel)
    const isHorror = storyboard.pacingMode === 'slow_dread' || storyboard.genre === 'horror_folklore';
    const isDay =
      Boolean(beat.zoneId) &&
      storyboard.world.zones.find((z) => z.id === beat.zoneId)?.lightingMood === 'golden_daylight';
    this.renderer.toneMappingExposure = isDay ? 1.08 : 1.02;
    this.postProcessor.render({
      timeSec: globalSec,
      bloomStrength: isHorror ? 0.20 : 0.15,
      bloomThreshold: 0.92,
      vignetteStrength: isHorror ? 0.42 : isDay ? 0.18 : 0.28,
      chromaticAberration: camEval.whipBlurAmount * 0.0085,
      shadowTintHex: isHorror ? '#0D1528' : isDay ? '#2B3554' : '#181E38',
      highlightTintHex: isHorror ? '#FFB464' : isDay ? '#FFF1D2' : '#FFD49B',
      splitToneMix: isHorror ? 0.20 : 0.14,
      contrast: isHorror ? 1.12 : 1.05,
    });

    // 6. Composite WebGL frame + subtle whip-pan smear + Word-by-Word Kinetic Subtitles onto 1080×1920 output canvas
    this.outCtx.drawImage(this.webglCanvas, 0, 0, this.width, this.height);
    if (camEval.whipBlurAmount > 0.15) {
      this.outCtx.save();
      this.outCtx.globalAlpha = Math.min(0.32, camEval.whipBlurAmount * 0.36);
      const smearPx = Math.round(camEval.whipBlurAmount * 22);
      this.outCtx.drawImage(this.webglCanvas, -smearPx, 0, this.width, this.height);
      this.outCtx.drawImage(this.webglCanvas, smearPx, 0, this.width, this.height);
      this.outCtx.restore();
    }

    if (this.showCaptions && storyboard.showCaptions !== false) {
      drawKineticSubtitlesV2(this.outCtx, subtitle, this.width, this.height);
    }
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
    const totalFrames = Math.max(1, storyboard.totalFrames);
    const frameDurUs = Math.round(1_000_000 / fps);

    // Fetch & decode mastered audio track if available
    let decodedAudio: AudioBuffer | null = null;
    if (storyboard.audioUrl) {
      onProgress?.({
        frame: 0,
        totalFrames,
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

      this.renderGlobalFrame(storyboard, f);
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
      const totalAudioSamples = Math.min(decodedAudio.length, Math.ceil((totalFrames / fps) * sr));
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

    return {
      blob,
      fileSizeBytes: blob.size,
      totalFrames,
      durationSec: storyboard.totalDurationSec,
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
    this.worldBuilder.dispose();
    this.audioSync.dispose();
    this.postProcessor.dispose();
    this.renderer.renderLists.dispose();
    this.renderer.dispose();
  }
}
