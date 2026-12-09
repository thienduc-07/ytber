import React, { useEffect, useRef, useState } from 'react';
import {
  PhaseADemoEngine,
  PHASE_A_WIDTH,
  PHASE_A_HEIGHT,
  type FrameTelemetry,
} from '../engine25d/PhaseADemoEngine';
import {
  PHASE_A_AUDIO_URL,
  PHASE_A_FPS,
  PHASE_A_TOTAL_FRAMES,
} from '../engine25d/phaseAAudioData';

declare global {
  interface Window {
    __PHASE_A_ENGINE__?: PhaseADemoEngine;
    __PHASE_A_READY__?: boolean;
    __PHASE_A_RENDER_FRAME__?: (frame: number) => FrameTelemetry;
    __PHASE_A_EXPORT_MP4_TO_URL__?: (uploadUrl: string) => Promise<{
      ok: boolean;
      size: number;
      codecUsed: string;
      totalFrames: number;
      durationSec: number;
    }>;
  }
}

export const Preview25DPage: React.FC = () => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const engineRef = useRef<PhaseADemoEngine | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const rafRef = useRef<number | null>(null);

  const [frame, setFrame] = useState<number>(60); // Default preview at t = 2.0s
  const [isPlaying, setIsPlaying] = useState<boolean>(false);
  const [telemetry, setTelemetry] = useState<FrameTelemetry | null>(null);
  const [exportStatus, setExportStatus] = useState<string>('');
  const [isExporting, setIsExporting] = useState<boolean>(false);

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;

    const engine = new PhaseADemoEngine(canvas);
    engineRef.current = engine;

    const initialTel = engine.renderFrame(60);
    setTelemetry(initialTel);

    // Expose deterministic hooks for headless Chrome / Playwright verification & export
    window.__PHASE_A_ENGINE__ = engine;
    window.__PHASE_A_RENDER_FRAME__ = (f: number) => {
      const tel = engine.renderFrame(f);
      setFrame(tel.frame);
      setTelemetry(tel);
      return tel;
    };
    window.__PHASE_A_EXPORT_MP4_TO_URL__ = async (uploadUrl: string) => {
      const result = await engine.exportWebCodecsMP4();
      const postRes = await fetch(uploadUrl, {
        method: 'POST',
        headers: { 'Content-Type': 'video/mp4' },
        body: result.blob,
      });
      if (!postRes.ok) {
        throw new Error(`Upload failed: ${postRes.status} ${postRes.statusText}`);
      }
      return {
        ok: true,
        size: result.fileSizeBytes,
        codecUsed: result.codecUsed,
        totalFrames: result.totalFrames,
        durationSec: result.durationSec,
      };
    };
    window.__PHASE_A_READY__ = true;

    return () => {
      if (rafRef.current !== null) cancelAnimationFrame(rafRef.current);
      window.__PHASE_A_READY__ = false;
      delete window.__PHASE_A_ENGINE__;
      delete window.__PHASE_A_RENDER_FRAME__;
      delete window.__PHASE_A_EXPORT_MP4_TO_URL__;
      engine.dispose();
      engineRef.current = null;
    };
  }, []);

  const scrubToFrame = (nextFrame: number) => {
    const clamped = Math.max(0, Math.min(PHASE_A_TOTAL_FRAMES - 1, Math.floor(nextFrame)));
    setFrame(clamped);
    if (engineRef.current) {
      setTelemetry(engineRef.current.renderFrame(clamped));
    }
    if (audioRef.current && !isPlaying) {
      audioRef.current.currentTime = clamped / PHASE_A_FPS;
    }
  };

  const togglePlayback = async () => {
    if (isPlaying) {
      setIsPlaying(false);
      if (rafRef.current !== null) cancelAnimationFrame(rafRef.current);
      audioRef.current?.pause();
      return;
    }

    const audio = audioRef.current;
    const startFrame = frame >= PHASE_A_TOTAL_FRAMES - 2 ? 0 : frame;
    if (audio) {
      audio.currentTime = startFrame / PHASE_A_FPS;
      try {
        await audio.play();
      } catch {
        // Fallback to clock-driven playback if autoplay blocked
      }
    }

    setIsPlaying(true);
    const startWall = performance.now() - (startFrame / PHASE_A_FPS) * 1000;

    const tick = () => {
      const tSec =
        audio && !audio.paused
          ? audio.currentTime
          : (performance.now() - startWall) / 1000;
      const f = Math.min(PHASE_A_TOTAL_FRAMES - 1, Math.floor(tSec * PHASE_A_FPS));
      setFrame(f);
      if (engineRef.current) {
        setTelemetry(engineRef.current.renderFrame(f));
      }
      if (f >= PHASE_A_TOTAL_FRAMES - 1) {
        setIsPlaying(false);
        audio?.pause();
        return;
      }
      rafRef.current = requestAnimationFrame(tick);
    };
    rafRef.current = requestAnimationFrame(tick);
  };

  const handleExportMP4 = async () => {
    const engine = engineRef.current;
    if (!engine || isExporting) return;
    setIsExporting(true);
    setExportStatus('Starting WebCodecs 1080x1920@30fps H.264/AAC export...');
    try {
      const res = await engine.exportWebCodecsMP4((cur, total, status) => {
        setExportStatus(`${status} (${Math.round((cur / total) * 100)}%)`);
      });
      const url = URL.createObjectURL(res.blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = 'ricks_demo_10s.mp4';
      a.click();
      URL.revokeObjectURL(url);
      setExportStatus(
        `Exported ${(res.fileSizeBytes / (1024 * 1024)).toFixed(2)} MB (${res.codecUsed}, ${res.totalFrames} frames)`
      );
    } catch (err: any) {
      setExportStatus(`Export failed: ${err?.message || String(err)}`);
    } finally {
      setIsExporting(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#15121e] text-[#f5efe6] flex flex-col lg:flex-row items-center justify-center gap-8 p-6 font-sans">
      <audio ref={audioRef} src={PHASE_A_AUDIO_URL} preload="auto" />

      {/* 9:16 Vertical Shorts Viewport */}
      <div className="relative rounded-2xl overflow-hidden shadow-2xl border border-[#3a3154] bg-black flex-shrink-0">
        <canvas
          ref={canvasRef}
          width={PHASE_A_WIDTH}
          height={PHASE_A_HEIGHT}
          className="block h-[82vh] w-auto aspect-[9/16]"
        />
      </div>

      {/* Interactive Look-Dev Controls & Telemetry Panel */}
      <div className="w-full max-w-md bg-[#1f1a2d] border border-[#382f52] rounded-2xl p-6 space-y-5 shadow-xl">
        <div>
          <span className="inline-block text-xs font-bold uppercase tracking-wider px-2.5 py-1 rounded bg-[#ffae4a]/20 text-[#ffd08a] mb-2">
            Phase A · Proof-of-Look (1080×1920 @ 30fps)
          </span>
          <h1 className="text-xl font-bold text-white">
            YTBER 2.5D Hybrid Engine — Canyon Railroad
          </h1>
          <p className="text-xs text-[#b7adc9] mt-1">
            Real Three.js painterly 3D world + flat 2D ink-outlined billboard cutouts + motivated
            golden-hour lighting & colored violet shadows.
          </p>
        </div>

        {/* Scrubber */}
        <div className="space-y-2">
          <div className="flex justify-between text-xs font-mono text-[#d8cfe8]">
            <span>
              Frame {frame} / {PHASE_A_TOTAL_FRAMES - 1}
            </span>
            <span>{(frame / PHASE_A_FPS).toFixed(2)}s / 10.00s</span>
          </div>
          <input
            type="range"
            min={0}
            max={PHASE_A_TOTAL_FRAMES - 1}
            value={frame}
            onChange={(e) => scrubToFrame(Number(e.target.value))}
            className="w-full accent-[#ffae4a] cursor-pointer"
          />
        </div>

        {/* Playback & Key Still Jump Buttons */}
        <div className="flex flex-wrap gap-2">
          <button
            onClick={togglePlayback}
            className="px-4 py-2 rounded-lg bg-[#ffae4a] text-[#1a1614] font-bold text-sm hover:bg-[#ffc370] transition"
          >
            {isPlaying ? 'Pause' : 'Play with Audio'}
          </button>
          {[
            { label: '0.0s', f: 0 },
            { label: 'Still 2.0s', f: 60 },
            { label: 'Still 5.0s', f: 150 },
            { label: 'Still 8.5s', f: 255 },
          ].map((btn) => (
            <button
              key={btn.label}
              onClick={() => scrubToFrame(btn.f)}
              className="px-3 py-2 rounded-lg bg-[#2e2742] hover:bg-[#3f355c] text-xs font-semibold text-[#ece6f6] transition"
            >
              {btn.label}
            </button>
          ))}
        </div>

        {/* Live Telemetry */}
        {telemetry && (
          <div className="bg-[#161221] rounded-xl p-4 space-y-1.5 text-xs font-mono text-[#cfc5e0] border border-[#2d2642]">
            <div className="text-[#ffd08a] font-bold">{telemetry.beatLabel}</div>
            <div>Engineer Pose: {telemetry.engineerPose}</div>
            <div>Boss Pose: {telemetry.bossPose}</div>
            <div>Camera XYZ: [{telemetry.cameraPos.join(', ')}]</div>
            <div>Caption: {telemetry.activeCaption || '(silence gap)'}</div>
            <div className="text-[#9e94b5]">
              GPU Resources: {telemetry.gpuGeometries} geometries · {telemetry.gpuTextures} textures
            </div>
          </div>
        )}

        {/* Direct WebCodecs Export */}
        <div className="pt-2 border-t border-[#32294a] space-y-2">
          <button
            onClick={handleExportMP4}
            disabled={isExporting}
            className="w-full py-2.5 rounded-lg bg-[#5b4896] hover:bg-[#6e58b2] disabled:opacity-50 text-white font-bold text-sm transition"
          >
            {isExporting ? 'Exporting MP4...' : 'Export 10s 1080×1920 MP4 (WebCodecs)'}
          </button>
          {exportStatus && (
            <div className="text-xs text-[#ffd08a] font-mono break-words">{exportStatus}</div>
          )}
        </div>
      </div>
    </div>
  );
};

export default Preview25DPage;
