/**
 * Deterministic Headless 2.5D Legacy (Engine V6 / RickClipsEngineV2) Render Route (`/render-v6`).
 * Driven directly by `backend/providers/v6_renderer.py` via Playwright:
 *   - `window.__v6LoadStoryboard(rawSb, watermark)`
 *   - `window.__v6RenderFrame(frameIndex)`
 *   - `window.__v6Ready === true`
 */

import React, { useEffect, useRef } from 'react';
import { RickClipsEngineV2 } from '../engine/RickClipsEngineV2';
import { parseAndValidateStoryboardV2, type StoryboardV2 } from '../schema/storyboardV2';
import type { WatermarkConfig } from '../utils/safeFetch';

declare global {
  interface Window {
    __v6Ready?: boolean;
    __v6LoadStoryboard?: (
      rawSb: unknown,
      watermark?: WatermarkConfig | null
    ) => Promise<{ ok: boolean; totalFrames: number; durationSec: number; beats: number }>;
    __v6RenderFrame?: (frameIndex: number) => { ok: boolean; frameIndex: number };
  }
}

export const RenderV6Page: React.FC = () => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  const params = new URLSearchParams(window.location.search);
  const w = Math.max(180, Math.min(2160, Number(params.get('w')) || 1080));
  const h = Math.max(180, Math.min(2160, Number(params.get('h')) || 1920));

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;

    const engine = new RickClipsEngineV2(canvas, w, h);
    let loadedSb: StoryboardV2 | null = null;

    window.__v6LoadStoryboard = async (rawSb: unknown, watermark?: WatermarkConfig | null) => {
      const checked = parseAndValidateStoryboardV2(rawSb);
      const sb: StoryboardV2 = { ...checked.storyboard };
      loadedSb = sb;
      engine.setShowCaptions(sb.showCaptions !== false);
      if (watermark) {
        engine.setWatermark(watermark);
      }
      await engine.loadStoryboard(sb);
      engine.renderGlobalFrame(sb, 0);
      return {
        ok: true,
        totalFrames: sb.totalFrames,
        durationSec: sb.totalDurationSec,
        beats: sb.beats.length,
      };
    };

    window.__v6RenderFrame = (frameIndex: number) => {
      if (!loadedSb) {
        throw new Error('No StoryboardV2 loaded in /render-v6');
      }
      const clamped = Math.max(0, Math.min(Math.max(0, loadedSb.totalFrames - 1), frameIndex));
      engine.renderGlobalFrame(loadedSb, clamped);
      return { ok: true, frameIndex: clamped };
    };

    window.__v6Ready = true;

    return () => {
      window.__v6Ready = false;
      delete window.__v6LoadStoryboard;
      delete window.__v6RenderFrame;
      loadedSb = null;
      engine.dispose();
    };
  }, [w, h]);

  return (
    <div
      style={{
        margin: 0,
        padding: 0,
        width: `${w}px`,
        height: `${h}px`,
        overflow: 'hidden',
        background: '#000000',
      }}
    >
      <canvas
        id="v6-output-canvas"
        ref={canvasRef}
        width={w}
        height={h}
        style={{ display: 'block', width: `${w}px`, height: `${h}px` }}
      />
    </div>
  );
};

export default RenderV6Page;
