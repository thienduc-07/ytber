import * as THREE from 'three';
import { Muxer, ArrayBufferTarget } from 'mp4-muxer';
import { CutoutBillboardCharacter } from './cutoutCharacter';
import { assembleDynamic3DWorld, type AssembledWorldHandle } from './worldAssembler';
import {
  rasterizePngUrlToCanvasTexture,
  rasterizeSvgToCanvasTexture,
} from './propBuilder';
import type {
  CameraMoveType,
  CharacterDNASpec,
  CharacterPose,
  PacingMode,
  Scene25DSpec,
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
  move: CameraMoveType,
  seed: number,
  progress: number, // 0..1 within scene
  localSec: number,
  primaryAnchor: THREE.Vector3,
  secondaryAnchor: THREE.Vector3,
  hasSecondary: boolean,
  pacingMode: PacingMode = 'fast_viral',
  shockTriggerSec?: number | null
): void {
  const isSlowDread = pacingMode === 'slow_dread';
  // Slow eerie creeping progression in `slow_dread` horror mode!
  const u = Math.max(0, Math.min(1, isSlowDread ? progress * 0.72 + 0.14 : progress));
  const eu = easeInOutQuad(u);
  const flip = seed % 2 === 0 ? 1 : -1;
  const angleBias = ((seed % 5) - 2) * 0.14;
  const eerieLowY = isSlowDread ? -0.14 : 0;

  const target = new THREE.Vector3(primaryAnchor.x + 0.1, 1.38, primaryAnchor.z);
  const pos = new THREE.Vector3();
  let fov = 40;

  if (move === 'orbit') {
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

  // Creeping micro-drift (+ subtle shock shake on horror reveal beat!)
  const driftFreq = isSlowDread ? 0.75 : 1.4;
  const driftX = (isSlowDread ? 0.022 : 0.016) * Math.sin(localSec * driftFreq + seed);
  const driftY = (isSlowDread ? 0.018 : 0.012) * Math.cos(localSec * (driftFreq * 0.82) + seed * 0.7);
  let shockX = 0;
  let shockY = 0;
  if (isSlowDread && shockTriggerSec != null && localSec >= shockTriggerSec && localSec < shockTriggerSec + 0.42) {
    const dt = localSec - shockTriggerSec;
    const damp = Math.exp(-dt * 9.0);
    shockX = Math.sin(dt * 48.0) * 0.048 * damp;
    shockY = Math.cos(dt * 42.0) * 0.036 * damp;
  }

  pos.x += driftX + shockX;
  pos.y += driftY + shockY;
  target.x += driftX * 0.4 + shockX * 0.65;
  target.y += driftY * 0.4 + shockY * 0.65;

  camera.position.copy(pos);
  camera.fov = fov;
  camera.updateProjectionMatrix();
  camera.lookAt(target);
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
    if (this.activeWorld) {
      this.activeWorld.dispose();
      this.activeWorld = null;
    }
    this.renderer.renderLists.dispose();
    this.activeSceneKey = null;
  }

  /**
   * Async pre-rasterizer for per-scene `customPngUrl` (user upload) or `customSvgProp`
   * (sanitized inline SVG). Cached cleanly per manifest scene key and disposed on cleanup.
   */
  public async prepareSceneCustomProp(sc: Scene25DSpec): Promise<void> {
    const customKey = this.getCustomPropKey(sc);
    if (!customKey || this.customTextureCache.has(customKey)) return;

    let tex: THREE.CanvasTexture | null = null;
    if (sc.customPngUrl) {
      tex = await rasterizePngUrlToCanvasTexture(sc.customPngUrl);
    } else if (sc.customSvgProp) {
      tex = await rasterizeSvgToCanvasTexture(sc.customSvgProp);
    }
    if (tex) {
      this.customTextureCache.set(customKey, tex);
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

  public disposeCustomTextureCache(): void {
    for (const t of this.customTextureCache.values()) {
      t.dispose();
    }
    this.customTextureCache.clear();
  }

  private ensureSceneMounted(manifest: Story25DManifest, sc: Scene25DSpec): void {
    const customKey = this.getCustomPropKey(sc);
    const sceneKey = `${manifest.storyId}_${sc.sceneIndex}_${sc.cameraSeed}_${sc.worldSpec.terrain}_${sc.worldSpec.backdrop}_${sc.worldSpec.stylePalette}_${sc.propSpec?.headline ?? ''}_${customKey ?? ''}`;
    if (this.activeSceneKey === sceneKey && this.activeWorld) {
      return;
    }

    this.clearActiveScene();

    // Clone cached CanvasTexture wrapper cleanly so world.dispose() never corrupts cache mid-scrub
    let propTex: THREE.CanvasTexture | null = null;
    if (customKey && this.customTextureCache.has(customKey)) {
      const baseTex = this.customTextureCache.get(customKey)!;
      const cloned = new THREE.CanvasTexture(baseTex.image as HTMLCanvasElement);
      cloned.colorSpace = THREE.SRGBColorSpace;
      cloned.anisotropy = 4;
      cloned.needsUpdate = true;
      propTex = cloned;
    }

    const world = assembleDynamic3DWorld(
      this.scene,
      sc.worldSpec,
      sc.propSpec,
      manifest.pacingMode ?? 'fast_viral',
      propTex
    );
    this.activeWorld = world;

    const findDna = (id: string | null | undefined): CharacterDNASpec | undefined =>
      manifest.cast.find((c) => c.id === id);

    const primaryDna = findDna(sc.featuredCharacterId) ?? manifest.cast[0];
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
    const progress = sc.durationSec > 0 ? localSec / sc.durationSec : 0;

    world.updateForTime(globalSec);

    const shockCue = (sc.actingCues || []).find(
      (c) => c.pose === 'terrified_pale' || c.pose === 'shocked_sweat' || c.pose === 'furious_purple_steam'
    );
    computeSceneCamera(
      this.camera,
      sc.cameraMove,
      sc.cameraSeed ?? sc.sceneIndex,
      progress,
      localSec,
      world.primaryAnchor,
      world.secondaryAnchor,
      this.activeCharacters.size > 1,
      manifest.pacingMode ?? 'fast_viral',
      shockCue ? shockCue.triggerSec : sc.sfxCue?.offsetSec ?? null
    );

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
   * for any scene in the manifest, showcasing framing, custom character, and 3D world.
   */
  public renderSceneThumbnail(manifest: Story25DManifest, sceneIndex: number): string {
    const sc = manifest.scenes[sceneIndex];
    if (!sc) return '';
    // Render mid-scene frame (~52% through scene so hero acting pose & camera orbit are active!)
    const sampleLocal = Math.min(sc.durationSec * 0.55, Math.max(0.4, sc.durationSec * 0.5));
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
