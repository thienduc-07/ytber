import * as THREE from 'three';
import { Muxer, ArrayBufferTarget } from 'mp4-muxer';
import { PainterlyTextureLibrary } from './painterlyTextures';
import { buildCanyonRailroadWorld, type CanyonWorldHandle } from './worldBuilder';
import {
  CutoutBillboardCharacter,
  type CharacterPose,
  type VisemeCode,
} from './cutoutCharacter';
import { createMotivatedLightingRig, type LightingRigHandle } from './lightingRig';
import { ContinuousCameraRig } from './cameraRig';
import {
  PHASE_A_AUDIO_URL,
  PHASE_A_CAPTIONS,
  PHASE_A_FPS,
  PHASE_A_TOTAL_FRAMES,
  PHASE_A_VISEMES,
  type PhaseACaptionCue,
} from './phaseAAudioData';

export const PHASE_A_WIDTH = 1080;
export const PHASE_A_HEIGHT = 1920;

export interface FrameTelemetry {
  frame: number;
  timeSec: number;
  beatLabel: string;
  engineerPose: CharacterPose;
  bossPose: CharacterPose;
  activeCaption: string;
  cameraPos: [number, number, number];
  gpuGeometries: number;
  gpuTextures: number;
}

export interface WebCodecsExportResult {
  blob: Blob;
  totalFrames: number;
  durationSec: number;
  fileSizeBytes: number;
  codecUsed: string;
}

function getActiveCaption(timeSec: number): PhaseACaptionCue | null {
  for (const cue of PHASE_A_CAPTIONS) {
    if (timeSec >= cue.start && timeSec <= cue.end + 0.08) {
      return cue;
    }
  }
  return null;
}

function getActiveViseme(speaker: 'engineer' | 'boss', timeSec: number): VisemeCode {
  for (const v of PHASE_A_VISEMES) {
    if (v.speaker === speaker && timeSec >= v.start && timeSec <= v.end) {
      return v.viseme;
    }
  }
  return 'rest';
}

export class PhaseADemoEngine {
  public readonly outputCanvas: HTMLCanvasElement;
  private readonly outCtx: CanvasRenderingContext2D;

  private readonly webglCanvas: HTMLCanvasElement;
  private readonly renderer: THREE.WebGLRenderer;
  private readonly scene: THREE.Scene;
  private readonly texLib: PainterlyTextureLibrary;
  private readonly world: CanyonWorldHandle;
  private readonly lighting: LightingRigHandle;
  private readonly cameraRig: ContinuousCameraRig;
  private readonly engineer: CutoutBillboardCharacter;
  private readonly boss: CutoutBillboardCharacter;
  private disposed = false;

  constructor(targetCanvas?: HTMLCanvasElement) {
    this.outputCanvas = targetCanvas ?? document.createElement('canvas');
    this.outputCanvas.width = PHASE_A_WIDTH;
    this.outputCanvas.height = PHASE_A_HEIGHT;
    this.outCtx = this.outputCanvas.getContext('2d', { alpha: false })!;

    // Single reusable offscreen WebGL canvas (M3 8GB RAM discipline)
    this.webglCanvas = document.createElement('canvas');
    this.webglCanvas.width = PHASE_A_WIDTH;
    this.webglCanvas.height = PHASE_A_HEIGHT;

    this.renderer = new THREE.WebGLRenderer({
      canvas: this.webglCanvas,
      antialias: true,
      alpha: false,
      powerPreference: 'high-performance',
      preserveDrawingBuffer: true,
    });
    this.renderer.setPixelRatio(1);
    this.renderer.setSize(PHASE_A_WIDTH, PHASE_A_HEIGHT, false);
    this.renderer.outputColorSpace = THREE.SRGBColorSpace;
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.08;
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;

    this.scene = new THREE.Scene();
    this.scene.background = new THREE.Color(0x3a2b4a);

    this.texLib = new PainterlyTextureLibrary();
    this.world = buildCanyonRailroadWorld(this.scene, this.texLib);
    this.lighting = createMotivatedLightingRig(
      this.scene,
      this.world.lanternLightPos,
      this.world.bossAnchor
    );
    this.cameraRig = new ContinuousCameraRig(PHASE_A_WIDTH / PHASE_A_HEIGHT);

    // Flat 2D ink-outlined billboard cutouts staged in real 3D depth
    this.engineer = new CutoutBillboardCharacter('engineer', this.world.engineerAnchor, 1.88);
    this.boss = new CutoutBillboardCharacter('boss', this.world.bossAnchor, 2.08);
    this.scene.add(this.engineer.group);
    this.scene.add(this.boss.group);
  }

  /**
   * Renders a single deterministic frame (0..299) at 1080x1920 and composites
   * subtle filmic vignette + punchy Vietnamese lower-third Shorts captions.
   */
  public renderFrame(frameIndex: number): FrameTelemetry {
    if (this.disposed) {
      throw new Error('PhaseADemoEngine has been disposed');
    }
    const clampedFrame = Math.max(0, Math.min(PHASE_A_TOTAL_FRAMES - 1, Math.floor(frameIndex)));
    const timeSec = clampedFrame / PHASE_A_FPS;

    // 1. Update 3D world subtle atmospheric props & motivated lighting
    this.world.updateForTime(timeSec);
    this.lighting.updateForTime(timeSec);

    // 2. Update continuous 3D camera rig
    const camState = this.cameraRig.update(timeSec);

    // 3. Determine decisive snappy pose swaps (ZERO idle wobble!)
    const engineerPose: CharacterPose =
      timeSec < 6.52 ? 'neutral' : timeSec < 7.45 ? 'smug' : 'pointing';
    const bossPose: CharacterPose =
      timeSec >= 3.52 && timeSec < 6.52 ? 'furious_purple_steam' : 'neutral';

    const engViseme = getActiveViseme('engineer', timeSec);
    const bossViseme = getActiveViseme('boss', timeSec);

    this.engineer.setState(engineerPose, engViseme, timeSec);
    this.boss.setState(bossPose, bossViseme, timeSec);

    this.engineer.updateBillboardAndLight(
      this.cameraRig.camera.position,
      this.lighting.getCharacterLightTint('engineer', timeSec)
    );
    this.boss.updateBillboardAndLight(
      this.cameraRig.camera.position,
      this.lighting.getCharacterLightTint('boss', timeSec)
    );

    // 4. Render Three.js WebGL scene
    this.renderer.render(this.scene, this.cameraRig.camera);

    // 5. Composite WebGL output + subtle warm/indigo cinema vignette + Vietnamese captions
    this.outCtx.drawImage(this.webglCanvas, 0, 0, PHASE_A_WIDTH, PHASE_A_HEIGHT);
    this.drawColorGradeAndVignette(timeSec);

    const activeCue = getActiveCaption(timeSec);
    if (activeCue) {
      this.drawVietnameseCaption(activeCue, timeSec);
    }

    const mem = this.renderer.info.memory;
    return {
      frame: clampedFrame,
      timeSec,
      beatLabel: camState.beatLabel,
      engineerPose,
      bossPose,
      activeCaption: activeCue?.text ?? '',
      cameraPos: [
        Math.round(camState.position.x * 100) / 100,
        Math.round(camState.position.y * 100) / 100,
        Math.round(camState.position.z * 100) / 100,
      ],
      gpuGeometries: mem.geometries,
      gpuTextures: mem.textures,
    };
  }

  /**
   * Subtle colored cinema vignette (deep plum-indigo edges — NEVER pure black)
   * plus brief dramatic rim flash on Beat 2 slam impact.
   */
  private drawColorGradeAndVignette(timeSec: number): void {
    const ctx = this.outCtx;
    const cx = PHASE_A_WIDTH * 0.5;
    const cy = PHASE_A_HEIGHT * 0.45;
    const grad = ctx.createRadialGradient(cx, cy, PHASE_A_WIDTH * 0.34, cx, cy, PHASE_A_HEIGHT * 0.68);
    grad.addColorStop(0.0, 'rgba(255, 210, 145, 0.03)');
    grad.addColorStop(0.58, 'rgba(44, 34, 68, 0.0)');
    grad.addColorStop(1.0, 'rgba(34, 24, 54, 0.42)');
    ctx.fillStyle = grad;
    ctx.fillRect(0, 0, PHASE_A_WIDTH, PHASE_A_HEIGHT);

    // Brief warm sunset rim pulse on Beat 2 furious swap (3.52s)
    if (timeSec >= 3.52 && timeSec < 3.74) {
      const alpha = (1.0 - (timeSec - 3.52) / 0.22) * 0.16;
      ctx.fillStyle = `rgba(210, 62, 118, ${alpha.toFixed(3)})`;
      ctx.fillRect(0, 0, PHASE_A_WIDTH, PHASE_A_HEIGHT);
    }
  }

  /**
   * Punchy 1-3 word centered-lower Vietnamese Shorts captions:
   * bold white/gold font, thick #1A1614 dark ink stroke, subtle pop-in, ZERO background box.
   */
  private drawVietnameseCaption(cue: PhaseACaptionCue, timeSec: number): void {
    const ctx = this.outCtx;
    const elapsed = Math.max(0, timeSec - cue.start);
    // Crisp 4-frame pop-in overshoot (0.88 -> 1.05 -> 1.0)
    const popScale =
      elapsed < 0.09
        ? 0.88 + (elapsed / 0.09) * 0.17
        : elapsed < 0.16
          ? 1.05 - ((elapsed - 0.09) / 0.07) * 0.05
          : 1.0;

    const text = cue.text.toUpperCase();
    const x = PHASE_A_WIDTH * 0.5;
    // Lower-third vertical Shorts safe zone (sits cleanly below torso props, above Shorts bottom chrome)
    const y = PHASE_A_HEIGHT * 0.805;

    ctx.save();
    ctx.translate(x, y);
    ctx.scale(popScale, popScale);
    ctx.font = '900 84px "Montserrat", "Inter", "SF Pro Display", "Helvetica Neue", Arial, sans-serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';

    // Subtle colored drop shadow (deep twilight indigo, never harsh flat box)
    ctx.fillStyle = 'rgba(30, 22, 46, 0.72)';
    ctx.fillText(text, 0, 10, PHASE_A_WIDTH - 120);

    // Thick hand-inked dark stroke (#1A1614)
    ctx.strokeStyle = '#1A1614';
    ctx.lineWidth = 22;
    ctx.strokeText(text, 0, 0, PHASE_A_WIDTH - 120);

    // Crisp bright fill (warm gold highlight on emphasis / furious beats, pure crisp white otherwise)
    ctx.fillStyle = cue.speaker === 'boss' ? '#FFD65A' : cue.emphasis ? '#FFE88A' : '#FFFFFF';
    ctx.fillText(text, 0, 0, PHASE_A_WIDTH - 120);

    ctx.restore();
  }

  /**
   * Exports all 300 deterministic frames + mastered 48kHz stereo Vietnamese AAC audio
   * into a Fast-Start H.264/AAC MP4 using WebCodecs (`VideoEncoder` + `AudioEncoder` + `mp4-muxer`).
   * Strictly disposes every `VideoFrame` and `AudioData` immediately after encoding (M3 8GB RAM).
   */
  public async exportWebCodecsMP4(
    onProgress?: (frame: number, total: number, status: string) => void
  ): Promise<WebCodecsExportResult> {
    const VideoEncoderCtor = (window as any).VideoEncoder;
    const VideoFrameCtor = (window as any).VideoFrame;
    const AudioEncoderCtor = (window as any).AudioEncoder;
    const AudioDataCtor = (window as any).AudioData;

    if (!VideoEncoderCtor || !VideoFrameCtor) {
      throw new Error('WebCodecs VideoEncoder is not supported in this browser environment');
    }

    onProgress?.(0, PHASE_A_TOTAL_FRAMES, 'Decoding mastered Vietnamese audio...');
    const audioRes = await fetch(PHASE_A_AUDIO_URL);
    if (!audioRes.ok) {
      throw new Error(`Failed to fetch mastered audio ${PHASE_A_AUDIO_URL}: ${audioRes.status}`);
    }
    const audioBytes = await audioRes.arrayBuffer();
    const audioCtx = new AudioContext({ sampleRate: 48000 });
    const decodedAudio = await audioCtx.decodeAudioData(audioBytes.slice(0));
    await audioCtx.close();

    const sampleRate = decodedAudio.sampleRate;
    const channels = Math.min(2, decodedAudio.numberOfChannels);
    const hasAudioEncoder = Boolean(AudioEncoderCtor && AudioDataCtor);

    const target = new ArrayBufferTarget();
    const muxer = new Muxer({
      target,
      video: {
        codec: 'avc',
        width: PHASE_A_WIDTH,
        height: PHASE_A_HEIGHT,
      },
      audio: hasAudioEncoder
        ? {
            codec: 'aac',
            numberOfChannels: channels,
            sampleRate,
          }
        : undefined,
      fastStart: 'in-memory',
      firstTimestampBehavior: 'offset',
    });

    const bitrate = 8_500_000;
    const candidates = [
      {
        codec: 'avc1.64002a',
        width: PHASE_A_WIDTH,
        height: PHASE_A_HEIGHT,
        bitrate,
        framerate: PHASE_A_FPS,
        hardwareAcceleration: 'prefer-hardware' as const,
      },
      {
        codec: 'avc1.4d002a',
        width: PHASE_A_WIDTH,
        height: PHASE_A_HEIGHT,
        bitrate,
        framerate: PHASE_A_FPS,
        hardwareAcceleration: 'prefer-hardware' as const,
      },
      {
        codec: 'avc1.4d002a',
        width: PHASE_A_WIDTH,
        height: PHASE_A_HEIGHT,
        bitrate,
        framerate: PHASE_A_FPS,
        hardwareAcceleration: 'prefer-software' as const,
      },
      {
        codec: 'avc1.42002a',
        width: PHASE_A_WIDTH,
        height: PHASE_A_HEIGHT,
        bitrate,
        framerate: PHASE_A_FPS,
        hardwareAcceleration: 'no-preference' as const,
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
          // try next profile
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

    const frameDurationUs = Math.round(1_000_000 / PHASE_A_FPS);

    for (let f = 0; f < PHASE_A_TOTAL_FRAMES; f++) {
      if (encoderError) throw encoderError;

      // Bounded backpressure queue for M3 8GB RAM discipline
      while (videoEncoder.encodeQueueSize > 8) {
        await new Promise((r) => setTimeout(r, 4));
      }

      this.renderFrame(f);

      const vf = new VideoFrameCtor(this.outputCanvas, {
        timestamp: f * frameDurationUs,
        duration: frameDurationUs,
      });
      videoEncoder.encode(vf, { keyFrame: f % PHASE_A_FPS === 0 });
      vf.close(); // Mandatory immediate GPU/RAM disposal

      if (f % 15 === 0 || f === PHASE_A_TOTAL_FRAMES - 1) {
        onProgress?.(f + 1, PHASE_A_TOTAL_FRAMES, `Encoding WebGL frame ${f + 1}/${PHASE_A_TOTAL_FRAMES}`);
        await new Promise((r) => setTimeout(r, 0));
      }
    }

    await videoEncoder.flush();
    videoEncoder.close();
    if (encoderError) throw encoderError;

    // Encode stereo 48kHz AAC audio track
    if (hasAudioEncoder) {
      onProgress?.(PHASE_A_TOTAL_FRAMES, PHASE_A_TOTAL_FRAMES, 'Encoding 48kHz stereo AAC audio...');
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

      const totalSamples = Math.min(
        decodedAudio.length,
        Math.round((PHASE_A_TOTAL_FRAMES / PHASE_A_FPS) * sampleRate)
      );
      const ch0 = decodedAudio.getChannelData(0);
      const ch1 = channels > 1 ? decodedAudio.getChannelData(1) : ch0;
      const chunkFrames = 1024;

      for (let offset = 0; offset < totalSamples; offset += chunkFrames) {
        if (encoderError) throw encoderError;
        const count = Math.min(chunkFrames, totalSamples - offset);
        const planar = new Float32Array(count * channels);
        planar.set(ch0.subarray(offset, offset + count), 0);
        if (channels > 1) {
          planar.set(ch1.subarray(offset, offset + count), count);
        }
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
    return {
      blob,
      totalFrames: PHASE_A_TOTAL_FRAMES,
      durationSec: PHASE_A_TOTAL_FRAMES / PHASE_A_FPS,
      fileSizeBytes: blob.size,
      codecUsed: chosenCfg.codec,
    };
  }

  /**
   * Strict M3 8GB RAM cleanup: disposes all geometries, materials, textures,
   * shadow maps, render lists, and WebGL context resources.
   */
  public dispose(): void {
    if (this.disposed) return;
    this.disposed = true;
    this.engineer.dispose();
    this.boss.dispose();
    this.world.dispose();
    this.lighting.dispose();
    this.texLib.dispose();
    this.renderer.renderLists.dispose();
    this.renderer.dispose();
  }
}
