/**
 * Deterministic Headless Three.js Render Route (`/render-v7`).
 * Driven directly by `backend/director_v7/renderer.py` via Playwright:
 *   - `window.__v7LoadStoryboard(sb)`
 *   - `window.__v7SeekAndRender(timeSec)`
 *   - `window.__v7Ready === true`
 */

import React, { useEffect, useRef } from 'react';
import { EngineV7Runtime } from '../engine3d/EngineV7Runtime';
import type { DebugStateV7, StoryboardV7 } from '../engine3d/typesV7';
import { V7PipelineStatusPanel } from '../components/V7PipelineStatusPanel';

declare global {
  interface Window {
    __v7Ready?: boolean;
    __v7LoadStoryboard?: (sb: StoryboardV7) => Promise<{ ok: boolean; renderer: string; zones: number; beats: number }>;
    __v7SeekAndRender?: (timeSec: number) => DebugStateV7;
    __v7GetRendererInfo?: () => string;
  }
}

export const RenderV7Page: React.FC = () => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);

  const params = new URLSearchParams(window.location.search);
  const ASPECT_DIMENSIONS: Record<string, [number, number]> = {
    '9:16': [1080, 1920],
    '16:9': [1920, 1080],
    '1:1': [1080, 1080],
  };
  const rawAspect = (params.get('aspectRatio') || params.get('aspect_ratio') || '').trim();
  const [fallbackW, fallbackH] = ASPECT_DIMENSIONS[rawAspect] || ASPECT_DIMENSIONS['9:16'];
  // Default remains vertical 1080x1920; explicit w/h from the renderer remain authoritative.
  const w = Math.max(180, Math.min(2160, Number(params.get('w')) || fallbackW));
  const h = Math.max(180, Math.min(2160, Number(params.get('h')) || fallbackH));
  const forcePipelineUi = params.get('pipelineUi') === '1';
  const isHeadlessRender =
    !forcePipelineUi &&
    (params.has('w') || params.has('h') || params.has('headless') || Boolean(navigator.webdriver));
  const pipelineRunId = params.get('pipelineRunId') || params.get('runId') || '';

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;

    const runtime = new EngineV7Runtime(canvas, w, h);

    window.__v7LoadStoryboard = (sb: StoryboardV7) => runtime.loadStoryboard(sb);
    window.__v7SeekAndRender = (timeSec: number) => runtime.seekAndRender(timeSec);
    window.__v7GetRendererInfo = () => runtime.getRendererInfo();
    window.__v7Ready = true;

    return () => {
      window.__v7Ready = false;
      delete window.__v7LoadStoryboard;
      delete window.__v7SeekAndRender;
      delete window.__v7GetRendererInfo;
      runtime.dispose();
    };
  }, [w, h]);

  return (
    <>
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
          id="v7-output-canvas"
          ref={canvasRef}
          width={w}
          height={h}
          style={{ display: 'block', width: `${w}px`, height: `${h}px` }}
        />
      </div>
      {!isHeadlessRender && <V7PipelineStatusPanel initialRunId={pipelineRunId} />}
    </>
  );
};

export default RenderV7Page;
