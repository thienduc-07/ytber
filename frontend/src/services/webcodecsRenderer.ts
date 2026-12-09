import { Muxer, ArrayBufferTarget } from 'mp4-muxer';
import type { SceneManifest, SceneItem, SubtitleItem } from '../types/database';
import { AnimationEngine } from './animationEngine';
import { SoundDesignEngine } from './soundDesignEngine';
import { getAuthHeaders } from './apiClient';

export interface RenderProgressEvent {
  percent: number;
  currentFrame: number;
  totalFrames: number;
  effectiveFps: number;
  estimatedRemainingSec: number;
  statusText: string;
  peakMemoryMb?: number;
  encodeQueueDepth?: number;
}

export interface RenderResult {
  blob: Blob;
  durationSec: number;
  effectiveFps: number;
  totalFrames: number;
  fileSizeBytes: number;
  peakMemoryMb?: number;
  renderDurationSec?: number;
  outputBitrateBps?: number;
  codecUsed?: string;
}

export interface WebCodecsOptions {
  bitrate?: number;
  maxVideoQueueSize?: number;
  maxAudioQueueSize?: number;
  fallbackToBackend?: boolean;
}

export class WebCodecsRenderer {
  private cancelled: boolean = false;
  private peakMemoryMb: number = 0;

  public cancel() {
    this.cancelled = true;
  }

  /**
   * Samples browser JS heap memory (when available on Chromium) for M3 8GB RAM monitoring.
   */
  private sampleMemoryMb(): number {
    const perfAny = performance as any;
    if (perfAny && perfAny.memory && typeof perfAny.memory.usedJSHeapSize === 'number') {
      const mb = Math.round((perfAny.memory.usedJSHeapSize / (1024 * 1024)) * 10) / 10;
      if (mb > this.peakMemoryMb) this.peakMemoryMb = mb;
      return mb;
    }
    return this.peakMemoryMb;
  }

  /**
   * Streaming single-scene ImageBitmap loader so we never hold all scene bitmaps in RAM at once
   * (critical for MacBook Air M3 8GB RAM during 60s+ 1080x1920 exports).
   */
  private async loadSceneBitmap(scene: SceneItem): Promise<ImageBitmap | null> {
    const assetUrl =
      scene.assets?.[0]?.local_url ||
      scene.assets?.[0]?.source_url ||
      scene.assets?.[0]?.preview_url ||
      scene.visual_config?.imageUrl;

    if (!assetUrl || assetUrl.startsWith('procedural://')) {
      return null;
    }
    try {
      const res = await fetch(assetUrl, { mode: 'cors' });
      if (res.ok) {
        const blob = await res.blob();
        if (blob.type.startsWith('image/') || blob.size > 0) {
          return await createImageBitmap(blob);
        }
      }
    } catch (err) {
      console.warn(`Could not load asset bitmap (${assetUrl}):`, err);
    }
    return null;
  }

  private disposeBitmap(bmp: ImageBitmap | null | undefined) {
    if (bmp) {
      try {
        bmp.close();
      } catch {
        // ignore already closed
      }
    }
  }

  /**
   * Bounded backpressure wait preventing encoder queue memory growth on 8GB RAM machines.
   */
  private async waitForEncoderQueue(encoder: any, maxQueue: number): Promise<void> {
    let spins = 0;
    while (encoder && encoder.state === 'configured' && encoder.encodeQueueSize > maxQueue) {
      if (this.cancelled) throw new Error('Video rendering was cancelled');
      await new Promise((r) => setTimeout(r, 4));
      spins++;
      if (spins > 2500) {
        throw new Error('Encoder backpressure timeout: hardware/software encoder stalled');
      }
    }
  }

  /**
   * Detects WebCodecs support & selects best H.264 configuration (hardware -> software fallback).
   */
  private async resolveVideoEncoderConfig(
    width: number,
    height: number,
    fps: number,
    bitrate: number
  ): Promise<any> {
    const candidates = [
      { codec: 'avc1.4d002a', width, height, bitrate, framerate: fps, hardwareAcceleration: 'prefer-hardware' as const },
      { codec: 'avc1.42002a', width, height, bitrate, framerate: fps, hardwareAcceleration: 'prefer-hardware' as const },
      { codec: 'avc1.4d002a', width, height, bitrate, framerate: fps, hardwareAcceleration: 'prefer-software' as const },
      { codec: 'avc1.42001f', width, height, bitrate, framerate: fps, hardwareAcceleration: 'no-preference' as const },
    ];
    const VideoEncoderCtor = (window as any).VideoEncoder;
    if (typeof VideoEncoderCtor.isConfigSupported === 'function') {
      for (const cfg of candidates) {
        try {
          const sup = await VideoEncoderCtor.isConfigSupported(cfg);
          if (sup && sup.supported) return cfg;
        } catch {
          // try next codec profile
        }
      }
    }
    return candidates[0];
  }

  /**
   * Preloads and decodes actual audio files into PCM AudioBuffers.
   * Strictly enforces real speech availability: fails if narration audio cannot be loaded.
   */
  private async preloadAudioBuffers(
    manifest: SceneManifest,
    audioCtx: AudioContext,
    onProgress?: (status: string) => void
  ): Promise<Map<number, AudioBuffer | null>> {
    const buffers = new Map<number, AudioBuffer | null>();
    const authHeaders = await getAuthHeaders();

    for (let i = 0; i < manifest.scenes.length; i++) {
      if (this.cancelled) break;
      const scene = manifest.scenes[i];
      const audioUrl = scene.audio_url;

      if (audioUrl) {
        if (onProgress) {
          onProgress(`Đang nạp giọng đọc AI cảnh ${i + 1}/${manifest.scenes.length}...`);
        }
        try {
          const res = await fetch(audioUrl, { headers: authHeaders });
          if (res.ok) {
            const arrayBuf = await res.arrayBuffer();
            if (arrayBuf.byteLength < 100) {
              throw new Error(`Tệp âm thanh cảnh ${i + 1} quá nhỏ hoặc rỗng (${arrayBuf.byteLength} bytes)`);
            }
            const decoded = await audioCtx.decodeAudioData(arrayBuf);
            if (decoded.length === 0 || decoded.duration < 0.1) {
              throw new Error(`Tệp âm thanh cảnh ${i + 1} không chứa tín hiệu giọng đọc hợp lệ`);
            }
            buffers.set(i, decoded);
            continue;
          } else {
            throw new Error(`Máy chủ từ chối tải tệp âm thanh (Mã lỗi HTTP ${res.status})`);
          }
        } catch (err: any) {
          console.error(`Không thể giải mã tệp âm thanh cảnh ${i + 1} (${audioUrl}):`, err);
          throw new Error(`Lỗi tải giọng đọc cảnh ${i + 1}: ${err.message}. Yêu cầu phải có giọng đọc thực tế để sản xuất video.`);
        }
      } else if (scene.narration_text && scene.narration_text.trim().length > 10) {
        throw new Error(`Cảnh ${i + 1} có lời thoại nhưng chưa được lồng tiếng. Vui lòng bấm 'Lồng Tiếng Các Cảnh' trước khi kết xuất.`);
      }

      buffers.set(i, null);
    }

    return buffers;
  }

  /**
   * Determines whether character is speaking at local normalized scene time (localT: 0..1)
   */
  private isSpeechActiveAt(scene: SceneItem, localT: number): boolean {
    const currentSec = localT * scene.duration_seconds;
    if (scene.subtitles_json && scene.subtitles_json.length > 0) {
      const currentMs = currentSec * 1000;
      return scene.subtitles_json.some((c) => currentMs >= c.start_ms - 50 && currentMs <= c.end_ms + 50);
    }
    return !!scene.audio_url && localT <= 0.85;
  }

  public async renderVideo(
    manifest: SceneManifest,
    onProgress?: (event: RenderProgressEvent) => void,
    options?: WebCodecsOptions
  ): Promise<RenderResult> {
    this.cancelled = false;
    this.peakMemoryMb = 0;

    const maxVideoQueue = options?.maxVideoQueueSize ?? 4;
    const maxAudioQueue = options?.maxAudioQueueSize ?? 4;
    const targetBitrate = options?.bitrate ?? 5_500_000;

    if (typeof window === 'undefined' || !('VideoEncoder' in window) || !('AudioEncoder' in window)) {
      throw new Error(
        'WEBCODECS_UNAVAILABLE: Browser does not support WebCodecs VideoEncoder/AudioEncoder. Use backend HyperFrames render fallback (/api/v1/render/start).'
      );
    }

    const width = manifest.video_specs?.width ?? 1080;
    const height = manifest.video_specs?.height ?? 1920;
    const fps = manifest.video_specs?.fps ?? 30;

    if (width <= 0 || height <= 0 || fps <= 0) {
      throw new Error(`Invalid video specifications: ${width}x${height}@${fps}fps. Dimensions and frame rate must be positive numbers.`);
    }

    // Calculate exact integer frame counts per scene and total frames
    const sceneFrameCounts = manifest.scenes.map((s) => Math.max(1, Math.round(s.duration_seconds * fps)));
    const totalFrames = Math.max(90, sceneFrameCounts.reduce((acc, count) => acc + count, 0));
    const exactDurationSec = totalFrames / fps;
    const sampleRate = 48000;
    const totalAudioSamples = Math.round(exactDurationSec * sampleRate);

    // Reuse a single offscreen/2D canvas across the entire export (zero per-frame canvas allocations)
    const canvas = document.createElement('canvas');
    canvas.width = width;
    canvas.height = height;
    const ctx = canvas.getContext('2d', { alpha: false, desynchronized: true });
    if (!ctx) throw new Error('Could not acquire 2D canvas context');

    if (onProgress) {
      onProgress({
        percent: 2,
        currentFrame: 0,
        totalFrames: totalFrames,
        effectiveFps: 0,
        estimatedRemainingSec: 0,
        peakMemoryMb: this.sampleMemoryMb(),
        statusText: 'Đang chuẩn bị bộ mã hóa WebCodecs tối ưu RAM 8GB...',
      });
    }

    // Audio Context for PCM decoding (released immediately after synthesis)
    let audioCtx: AudioContext | null = null;
    let preloadedAudios = new Map<number, AudioBuffer | null>();
    try {
      const AudioContextClass = window.AudioContext || (window as any).webkitAudioContext;
      if (AudioContextClass) {
        audioCtx = new AudioContextClass({ sampleRate: 48000 });
        preloadedAudios = await this.preloadAudioBuffers(manifest, audioCtx, (statusText) => {
          if (onProgress) {
            onProgress({
              percent: 6,
              currentFrame: 0,
              totalFrames: totalFrames,
              effectiveFps: 0,
              estimatedRemainingSec: 0,
              peakMemoryMb: this.sampleMemoryMb(),
              statusText,
            });
          }
        });
      }
    } catch (e) {
      console.warn('Web Audio Context initialization warning:', e);
    }

    // Setup MP4 Muxer with Fast Start (moov before mdat) for video & audio tracks
    const muxer = new Muxer({
      target: new ArrayBufferTarget(),
      video: {
        codec: 'avc',
        width: width,
        height: height,
        frameRate: fps,
      },
      audio: {
        codec: 'aac',
        numberOfChannels: 2,
        sampleRate: sampleRate,
      },
      fastStart: 'in-memory',
      firstTimestampBehavior: 'offset',
    });

    let encodingError: Error | null = null;
    let videoChunksCount = 0;
    let audioChunksCount = 0;

    // Resolve H.264 encoder config with automatic hardware -> software fallback
    const videoConfig = await this.resolveVideoEncoderConfig(width, height, fps, targetBitrate);

    let videoEncoder: any = null;
    let audioEncoder: any = null;
    let currentBmp: ImageBitmap | null = null;
    let nextBmp: ImageBitmap | null = null;

    try {
      videoEncoder = new (window as any).VideoEncoder({
        output: (chunk: EncodedVideoChunk, meta?: EncodedVideoChunkMetadata) => {
          try {
            if (typeof chunk.duration === 'number' && Number.isFinite(chunk.duration) && chunk.duration >= 0) {
              muxer.addVideoChunk(chunk, meta);
            } else {
              const data = new Uint8Array(chunk.byteLength);
              chunk.copyTo(data);
              const fallbackDurationUs = Math.round(1_000_000 / fps);
              muxer.addVideoChunkRaw(data, chunk.type, chunk.timestamp, fallbackDurationUs, meta);
            }
            videoChunksCount++;
          } catch (err: any) {
            console.error('Muxer addVideoChunk error:', err);
            encodingError = err instanceof Error ? err : new Error(String(err));
          }
        },
        error: (e: any) => {
          console.error('VideoEncoder error:', e);
          encodingError = e instanceof Error ? e : new Error(String(e));
        },
      });
      videoEncoder.configure(videoConfig);

      // Setup AudioEncoder (48kHz Stereo AAC)
      const audioConfig = {
        codec: 'mp4a.40.2',
        sampleRate: sampleRate,
        numberOfChannels: 2,
        bitrate: 192000,
      };

      audioEncoder = new (window as any).AudioEncoder({
        output: (chunk: EncodedAudioChunk, meta?: EncodedAudioChunkMetadata) => {
          try {
            if (typeof chunk.duration === 'number' && Number.isFinite(chunk.duration) && chunk.duration >= 0) {
              muxer.addAudioChunk(chunk, meta);
            } else {
              const data = new Uint8Array(chunk.byteLength);
              chunk.copyTo(data);
              const fallbackDurationUs = Math.round((1024 * 1_000_000) / sampleRate);
              muxer.addAudioChunkRaw(data, chunk.type, chunk.timestamp, fallbackDurationUs, meta);
            }
            audioChunksCount++;
          } catch (err: any) {
            console.error('Muxer addAudioChunk error:', err);
            encodingError = err instanceof Error ? err : new Error(String(err));
          }
        },
        error: (e: any) => {
          console.error('AudioEncoder error:', e);
          encodingError = e instanceof Error ? e : new Error(String(e));
        },
      });
      audioEncoder.configure(audioConfig);

      // 1. Synthesize Complete 4-Bus Audio (Narration Speech + Dynamic BGM Bed + Ambience + SFX)
      if (onProgress) {
        onProgress({
          percent: 8,
          currentFrame: 0,
          totalFrames: totalFrames,
          effectiveFps: 0,
          estimatedRemainingSec: 0,
          peakMemoryMb: this.sampleMemoryMb(),
          statusText: 'Đang phối âm đa lớp (Thuyết minh + BGM + Môi trường + SFX)...',
        });
      }

      let interleavedAudio: Float32Array | null = await SoundDesignEngine.synthesizeCompleteAudio(
        manifest,
        preloadedAudios,
        totalAudioSamples,
        fps,
        (p) => {
          if (onProgress) {
            onProgress({
              percent: Math.round(8 + (p.percent / 100) * 10),
              currentFrame: 0,
              totalFrames: totalFrames,
              effectiveFps: 0,
              estimatedRemainingSec: 0,
              peakMemoryMb: this.sampleMemoryMb(),
              statusText: p.status,
            });
          }
        }
      );

      // Free decoded AudioBuffers immediately to reduce RAM footprint before video frame encoding
      preloadedAudios.clear();
      if (audioCtx && audioCtx.state !== 'closed') {
        try {
          await audioCtx.close();
        } catch {
          // ignore
        }
        audioCtx = null;
      }

      // Encode audio chunks with bounded backpressure queue (48000 stereo sample frames at a time)
      let samplesProcessed = 0;
      while (samplesProcessed < totalAudioSamples) {
        if (this.cancelled) throw new Error('Video rendering was cancelled');
        if (encodingError) throw encodingError;

        await this.waitForEncoderQueue(audioEncoder, maxAudioQueue);

        const chunkSize = Math.min(48000, totalAudioSamples - samplesProcessed);
        const pcmInterleaved = interleavedAudio.subarray(samplesProcessed * 2, (samplesProcessed + chunkSize) * 2);

        const timestampMicro = Math.round((samplesProcessed * 1_000_000) / sampleRate);
        const audioData = new (window as any).AudioData({
          format: 'f32',
          sampleRate: sampleRate,
          numberOfFrames: chunkSize,
          numberOfChannels: 2,
          timestamp: timestampMicro,
          data: pcmInterleaved,
        });

        audioEncoder.encode(audioData);
        audioData.close();

        samplesProcessed += chunkSize;
      }

      await audioEncoder.flush();
      // Release large PCM buffer before frame encoding starts
      interleavedAudio = null;
      this.sampleMemoryMb();

      const startTime = performance.now();

      // 2. Streaming Per-Scene Frame Render & Encode (At most 2 ImageBitmaps alive in RAM at once)
      let sceneStartFrame = 0;
      if (manifest.scenes.length > 0) {
        currentBmp = await this.loadSceneBitmap(manifest.scenes[0]);
      }

      for (let sIdx = 0; sIdx < manifest.scenes.length; sIdx++) {
        const scene = manifest.scenes[sIdx];
        const sceneFrames = sceneFrameCounts[sIdx];
        nextBmp = sIdx + 1 < manifest.scenes.length
          ? await this.loadSceneBitmap(manifest.scenes[sIdx + 1])
          : null;

        for (let f = 0; f < sceneFrames; f++) {
          if (this.cancelled) {
            throw new Error('Video rendering was cancelled');
          }
          if (encodingError) {
            throw encodingError;
          }

          const globalFrame = sceneStartFrame + f;
          const globalT = globalFrame / fps;
          const localT = f / sceneFrames;

          const isSpeaking = this.isSpeechActiveAt(scene, localT);
          AnimationEngine.renderScene(
            ctx,
            width,
            height,
            scene,
            localT,
            globalT,
            manifest.character_registry,
            isSpeaking,
            currentBmp
          );

          // Scene Transition (Crossfade in last 15 frames if dissolve/fade)
          const transitionFrames = 15;
          const framesRemaining = sceneFrames - f;
          if (framesRemaining <= transitionFrames && sIdx + 1 < manifest.scenes.length && scene.transition !== 'cut') {
            const nextScene = manifest.scenes[sIdx + 1];
            const blendAlpha = (transitionFrames - framesRemaining) / transitionFrames;
            ctx.save();
            ctx.globalAlpha = Math.min(1.0, Math.max(0.0, blendAlpha));
            AnimationEngine.renderScene(
              ctx,
              width,
              height,
              nextScene,
              0,
              globalT,
              manifest.character_registry,
              false,
              nextBmp
            );
            ctx.restore();
          }

          this.renderSubtitles(ctx, width, height, scene, localT);

          // Strict bounded backpressure before allocating VideoFrame
          await this.waitForEncoderQueue(videoEncoder, maxVideoQueue);

          const timestampMicro = Math.round((globalFrame * 1_000_000) / fps);
          const durationMicro = Math.round(1_000_000 / fps);
          const frame = new (window as any).VideoFrame(canvas, {
            timestamp: timestampMicro,
            duration: durationMicro,
          });

          if (this.cancelled) {
            frame.close();
            throw new Error('Video rendering was cancelled');
          }
          if (encodingError) {
            frame.close();
            throw encodingError;
          }

          videoEncoder.encode(frame, { keyFrame: globalFrame % 60 === 0 });
          frame.close();

          // Progress & Memory telemetry
          if (onProgress && globalFrame % 10 === 0) {
            const elapsedSec = (performance.now() - startTime) / 1000;
            const currentFps = (globalFrame + 1) / Math.max(0.1, elapsedSec);
            const remainingFrames = totalFrames - globalFrame - 1;
            const estRemaining = remainingFrames / Math.max(1, currentFps);

            onProgress({
              percent: Math.min(99, Math.round(18 + ((globalFrame + 1) / totalFrames) * 81)),
              currentFrame: globalFrame + 1,
              totalFrames: totalFrames,
              effectiveFps: Math.round(currentFps),
              estimatedRemainingSec: Math.round(estRemaining),
              peakMemoryMb: this.sampleMemoryMb(),
              encodeQueueDepth: videoEncoder.encodeQueueSize,
              statusText: `Đang kết xuất hoạt hình ${globalFrame + 1}/${totalFrames} (Cảnh ${scene.scene_order})`,
            });
          }
        }

        // Immediately dispose finished scene bitmap to free GPU/RAM memory on M3 8GB
        this.disposeBitmap(currentBmp);
        currentBmp = nextBmp;
        nextBmp = null;
        sceneStartFrame += sceneFrames;
      }

      await videoEncoder.flush();

      if (this.cancelled) {
        throw new Error('Video rendering was cancelled');
      }
      if (encodingError) {
        throw encodingError;
      }

      if (videoChunksCount === 0) {
        throw new Error('No video chunks were encoded');
      }
      if (audioChunksCount === 0) {
        throw new Error('No audio chunks were encoded');
      }

      // Finalize Fast-Start MP4 muxer
      muxer.finalize();
      const { buffer } = muxer.target;
      const outputBlob = new Blob([buffer], { type: 'video/mp4' });

      if (outputBlob.size === 0) {
        throw new Error('Muxed MP4 output file is empty');
      }

      const endTime = performance.now();
      const renderDurationSec = (endTime - startTime) / 1000;
      const finalFps = totalFrames / Math.max(0.1, renderDurationSec);
      const outputBitrateBps = Math.round((outputBlob.size * 8) / Math.max(0.1, exactDurationSec));
      this.sampleMemoryMb();

      if (onProgress) {
        onProgress({
          percent: 100,
          currentFrame: totalFrames,
          totalFrames: totalFrames,
          effectiveFps: Math.round(finalFps),
          estimatedRemainingSec: 0,
          peakMemoryMb: this.peakMemoryMb,
          encodeQueueDepth: 0,
          statusText: 'Hoàn tất kết xuất video MP4 chuẩn Fast-Start!',
        });
      }

      return {
        blob: outputBlob,
        durationSec: exactDurationSec,
        effectiveFps: Math.round(finalFps * 10) / 10,
        totalFrames: totalFrames,
        fileSizeBytes: outputBlob.size,
        peakMemoryMb: this.peakMemoryMb,
        renderDurationSec: Math.round(renderDurationSec * 100) / 100,
        outputBitrateBps,
        codecUsed: videoConfig.codec,
      };
    } finally {
      this.disposeBitmap(currentBmp);
      this.disposeBitmap(nextBmp);
      preloadedAudios.clear();
      if (audioCtx && audioCtx.state !== 'closed') {
        try {
          audioCtx.close();
        } catch {
          // ignore
        }
      }
      if (videoEncoder && videoEncoder.state !== 'closed') {
        try {
          videoEncoder.close();
        } catch {
          // ignore
        }
      }
      if (audioEncoder && audioEncoder.state !== 'closed') {
        try {
          audioEncoder.close();
        } catch {
          // ignore
        }
      }
      canvas.width = 0;
      canvas.height = 0;
    }
  }



  /**
   * Renders synchronized Vietnamese animated subtitles using Phase 2 word cues
   */
  private renderSubtitles(
    ctx: CanvasRenderingContext2D,
    w: number,
    h: number,
    scene: SceneItem,
    t: number
  ) {
    const text = scene.narration_text.trim();
    if (!text) return;

    // Check if word-level cues exist from Phase 2 Edge-TTS
    const cues: SubtitleItem[] = scene.subtitles_json || [];
    const localMs = Math.round(t * scene.duration_seconds * 1000);

    let activeWordIndex = -1;
    if (cues.length > 0) {
      activeWordIndex = cues.findIndex((c) => localMs >= c.start_ms && localMs <= c.end_ms);
      if (activeWordIndex === -1) {
        // Fallback to closest preceding word
        for (let i = cues.length - 1; i >= 0; i--) {
          if (localMs >= cues[i].start_ms) {
            activeWordIndex = i;
            break;
          }
        }
      }
    }

    const words = text.split(/\s+/).filter(Boolean);
    if (words.length === 0) return;

    if (activeWordIndex === -1) {
      activeWordIndex = Math.min(words.length - 1, Math.floor(t * words.length));
    }

    // Position: Eye-level upper-middle for viral short-form retention (Y at 54% of height)
    const y = Math.round(h * 0.54);
    const wordsPerChunk = 4;
    const chunkStart = Math.floor(activeWordIndex / wordsPerChunk) * wordsPerChunk;
    const currentChunk = words.slice(chunkStart, chunkStart + wordsPerChunk);
    const relativeActive = activeWordIndex - chunkStart;

    const fontSize = Math.round(Math.min(w, h) * 0.058);
    ctx.save();
    ctx.font = `900 ${fontSize}px "Montserrat", "Impact", "Arial Black", sans-serif`;
    ctx.textAlign = 'left';
    ctx.textBaseline = 'middle';

    // Measure and render words with Ricks Clips kinetic pop highlight
    const spaceWidth = ctx.measureText(' ').width;
    const wordWidths = currentChunk.map((wd) => ctx.measureText(wd.toUpperCase()).width);
    const totalChunkWidth = wordWidths.reduce((a, b) => a + b, 0) + (currentChunk.length - 1) * spaceWidth;

    let startX = (w - totalChunkWidth) / 2;

    for (let idx = 0; idx < currentChunk.length; idx++) {
      const wd = currentChunk[idx].toUpperCase();
      const isWordActive = idx === relativeActive;
      const wordW = wordWidths[idx];

      ctx.save();
      if (isWordActive) {
        // Ricks Clips Signature Kinetic Pop bounce (scale 1.15x)
        const cx = startX + wordW / 2;
        const cy = y;
        ctx.translate(cx, cy);
        ctx.scale(1.15, 1.15);
        ctx.translate(-cx, -cy);

        ctx.shadowColor = '#FACC15';
        ctx.shadowBlur = 18;
      } else {
        ctx.shadowColor = 'rgba(0, 0, 0, 0.95)';
        ctx.shadowBlur = 12;
        ctx.shadowOffsetX = 0;
        ctx.shadowOffsetY = 4;
      }

      // Heavy Black Outline Stroke
      ctx.strokeStyle = '#000000';
      ctx.lineWidth = Math.round(fontSize * 0.22);
      ctx.lineJoin = 'round';
      ctx.miterLimit = 2;
      ctx.strokeText(wd, startX, y);

      // Active word highlighted in bright yellow (#FACC15), inactive in white (#FFFFFF)
      ctx.fillStyle = isWordActive ? '#FACC15' : '#FFFFFF';
      ctx.fillText(wd, startX, y);
      ctx.restore();

      startX += wordW + spaceWidth;
    }
    ctx.restore();
  }
}
