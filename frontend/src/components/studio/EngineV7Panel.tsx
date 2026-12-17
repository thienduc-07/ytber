/**
 * Engine V7 ("INFINITE 3D HYBRID STUDIO") Interactive Studio Workspace
 * (`frontend/src/components/studio/EngineV7Panel.tsx`).
 *
 * Features:
 *   - 3 Infinite 3D JSON Demo Loaders (Wing Test, Deep Ocean, Saigon Alley)
 *   - Copy AI Director V7 Prompt (0đ) + Paste V7 / Legacy V6 JSON Import & Validation
 *   - Live Three.js WebGL 3D Hybrid Preview (`EngineV7Runtime`) with Play/Pause & Scrub
 *   - Shot Variety Meter (`>= 60%` 3D Spatial/Mechanism Rule)
 *   - SSE V7 Audio Synthesis + Headless WebGL -> FFmpeg VideoToolbox MP4 Export + QA Gate
 */

import React, { useEffect, useRef, useState } from 'react';
import {
  Box,
  Check,
  Copy,
  Download,
  FileJson,
  Film,
  Pause,
  Play,
  ShieldCheck,
  Sparkles,
  Volume2,
  AlertTriangle,
} from 'lucide-react';
import { buildDirectorV7Prompt } from '../../ai/directorV7Prompt';
import { EngineV7Runtime } from '../../engine3d/EngineV7Runtime';
import type { DebugStateV7, StoryboardV7 } from '../../engine3d/typesV7';
import { downloadVideoViaBlob, resolveApiUrl, safeReadJson, type SafeJsonResult } from '../../utils/safeFetch';

interface ShotVarietyReport {
  totalBeats: number;
  spatialRatio: number;
  pureCharacterRatio: number;
  maxConsecutiveSameShot: number;
  passed: boolean;
  warnings: string[];
}

interface V7DemoMeta {
  id: string;
  title: string;
  topologies: string[];
  description: string;
}

interface NormalizationReport {
  normalized: boolean;
  sourceKind?: string;
  sourceSceneCount?: number;
  outputBeatCount?: number;
  estimatedDurationSec?: number;
  explainerOverlayCount?: number;
  moodPresetsApplied?: string[];
  autoDirectorEnabled?: boolean;
  summary?: string;
  actions?: string[];
  usedAiAutoAdapt?: boolean;
  assetCompilation?: { enabled?: boolean; requested?: number; ready?: number; source?: string; error?: string };
}

interface FieldValidationError {
  field: string;
  message: string;
}

interface V7ImportResult {
  storyboard?: StoryboardV7;
  warnings?: string[];
  shotVariety?: ShotVarietyReport;
  normalization?: NormalizationReport;
  errors?: FieldValidationError[];
}

function buildScriptTextFromV7Storyboard(sb: StoryboardV7): string {
  const castNameById = new Map<string, string>();
  for (const cm of sb.cast || []) {
    if (cm?.id) castNameById.set(cm.id, cm.name || cm.id);
  }
  const lines: string[] = [];
  for (const beat of sb.beats || []) {
    const txt = String(beat.speech?.text || '').trim();
    if (!txt) continue;
    if (beat.speech?.mode === 'dialogue' && (beat.speech.speakerId || beat.speech.lipSyncTargetId)) {
      const spkId = beat.speech.speakerId || beat.speech.lipSyncTargetId || '';
      const spkName = castNameById.get(spkId) || spkId;
      lines.push(`[THOẠI - ${spkName}]: "${txt}"`);
    } else {
      lines.push(`[KỂ]: ${txt}`);
    }
  }
  return lines.join('\n');
}

export const EngineV7Panel: React.FC = () => {
  const [demos, setDemos] = useState<V7DemoMeta[]>([]);
  const [activeDemoId, setActiveDemoId] = useState<string | null>(null);
  const [channelBrand, setChannelBrand] = useState('YTBER');
  const [scriptText, setScriptText] = useState(
    'Vì sao đôi cánh máy bay có thể uốn cong hơn 7 mét mà không hề gãy trong cơn giông bão?'
  );
  const [pastedJson, setPastedJson] = useState('');
  const [copiedPrompt, setCopiedPrompt] = useState(false);

  const [storyboard, setStoryboard] = useState<StoryboardV7 | null>(null);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [normalization, setNormalization] = useState<NormalizationReport | null>(null);
  const [fieldErrors, setFieldErrors] = useState<FieldValidationError[]>([]);
  const [shotVariety, setShotVariety] = useState<ShotVarietyReport | null>(null);
  const [debugState, setDebugState] = useState<DebugStateV7 | null>(null);
  const [statusMsg, setStatusMsg] = useState('Chọn 1 trong 3 Demo 3D Vô Hạn hoặc dán JSON V7 để xem trước 3D.');

  const [isPlaying, setIsPlaying] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [isBusy, setIsBusy] = useState(false);
  const [backendOffline, setBackendOffline] = useState(false);
  const [autoDirector, setAutoDirector] = useState(true);
  const [enableTtsOnImport, setEnableTtsOnImport] = useState(false);
  const [enableExplainer, setEnableExplainer] = useState(true);
  const [compileAiAssets, setCompileAiAssets] = useState(true);
  const [importProgress, setImportProgress] = useState<{ percent: number; message: string } | null>(null);
  const [exportProgress, setExportProgress] = useState<{ percent: number; message: string } | null>(null);
  const [isDownloadingMp4, setIsDownloadingMp4] = useState(false);
  const [exportResult, setExportResult] = useState<{
    previewUrl: string;
    downloadUrl: string;
    filename: string;
    durationSec: number;
    qa?: Record<string, unknown>;
  } | null>(null);

  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const runtimeRef = useRef<EngineV7Runtime | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const rafRef = useRef<number | null>(null);
  const activeExportJobIdRef = useRef<string | null>(null);
  const cancelExportRequestedRef = useRef(false);
  const playStartWallRef = useRef<number>(0);
  const playStartOffsetRef = useRef<number>(0);

  // Initialize Three.js V7 Runtime preview canvas (`540×960` crisp 9:16 preview)
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const rt = new EngineV7Runtime(canvas, 540, 960);
    runtimeRef.current = rt;
    return () => {
      if (rafRef.current) cancelAnimationFrame(rafRef.current);
      rt.dispose();
      runtimeRef.current = null;
    };
  }, []);

  // Load 3 Infinite Demos catalog & auto-load Demo 1 on mount
  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const res = await safeReadJson(await fetch('/api/v1/director/v7/demos'));
        if (!alive) return;
        if (!res.ok) {
          if (res.status >= 500 || res.status === 0) setBackendOffline(true);
          return;
        }
        setBackendOffline(false);
        const list = (res.data?.demos || []) as V7DemoMeta[];
        setDemos(list);
        if (res.data?.channelBrand) setChannelBrand(String(res.data.channelBrand));
        if (list.length > 0) {
          await loadDemo(list[0].id);
        }
      } catch {
        if (alive) setBackendOffline(true);
      }
    })();
    return () => {
      alive = false;
    };
  }, []);

  const clearStaleAudioAndExports = () => {
    if (rafRef.current) {
      cancelAnimationFrame(rafRef.current);
      rafRef.current = null;
    }
    setIsPlaying(false);
    setCurrentTime(0);
    setExportResult(null);
    const aud = audioRef.current;
    if (aud) {
      aud.pause();
      aud.currentTime = 0;
      aud.removeAttribute('src');
      aud.load();
    }
  };

  const mountStoryboardIntoRuntime = async (sb: StoryboardV7) => {
    setStoryboard(sb);
    setCurrentTime(0);
    setIsPlaying(false);
    if (runtimeRef.current) {
      await runtimeRef.current.loadStoryboard(sb);
      const dbg = runtimeRef.current.seekAndRender(0);
      setDebugState(dbg);
    }
  };

  const loadDemo = async (demoId: string) => {
    setIsBusy(true);
    clearStaleAudioAndExports();
    setStatusMsg(`Đang nạp Demo 3D "${demoId}"...`);
    try {
      const res = await safeReadJson(await fetch(`/api/v1/director/v7/demos/${demoId}`));
      if (!res.ok) throw new Error(res.errorMessage || 'Không tải được demo V7');
      const sb = { ...(res.data.storyboard as StoryboardV7), audioUrl: undefined };
      setActiveDemoId(demoId);
      setWarnings(res.data.warnings || []);
      setNormalization(res.data.normalization || null);
      setFieldErrors([]);
      setShotVariety(res.data.shotVariety || null);
      const joinedScript = buildScriptTextFromV7Storyboard(sb);
      if (joinedScript) setScriptText(joinedScript);
      setPastedJson(JSON.stringify(sb, null, 2));
      await mountStoryboardIntoRuntime(sb);
      setStatusMsg(`Đã nạp "${sb.title}" (${sb.world.zones.length} zone 3D · ${sb.beats.length} beats).`);
    } catch (err: any) {
      setStatusMsg(`Lỗi nạp demo: ${err?.message || String(err)}`);
    } finally {
      setIsBusy(false);
    }
  };

  const handleCopyPrompt = async () => {
    let prompt = '';
    try {
      const params = new URLSearchParams({ mode: '3d' });
      if (scriptText.trim()) params.set('topic', scriptText.trim());
      if (channelBrand) params.set('channelBrand', channelBrand);
      const res = await safeReadJson(await fetch(`/api/prompt-blueprint?${params.toString()}`));
      if (res.ok && typeof res.data?.prompt === 'string' && res.data.prompt.length > 80) {
        prompt = res.data.prompt;
        setBackendOffline(false);
      }
    } catch {
      // Fallback to local template when backend is temporarily offline
    }
    if (!prompt) {
      prompt = buildDirectorV7Prompt(scriptText, 'explainer_science', channelBrand);
    }
    await navigator.clipboard.writeText(prompt);
    setCopiedPrompt(true);
    setStatusMsg('Đã copy Prompt Chuẩn 3D V7 (đồng bộ từ /api/prompt-blueprint?mode=3d) — dán sang AI để tạo JSON!');
    setTimeout(() => setCopiedPrompt(false), 2400);
  };

  const handleImportV7Json = async () => {
    if (!pastedJson.trim()) {
      setStatusMsg('Vui lòng dán JSON V7 (hoặc JSON từ AI bên ngoài / V2–V6 cũ) trước khi nạp.');
      return;
    }
    setIsBusy(true);
    setImportProgress({ percent: 1, message: 'Đang khởi tạo Universal Import...' });
    setFieldErrors([]);
    setNormalization(null);
    setStatusMsg(compileAiAssets
      ? 'Đang nhập JSON, biên dịch tài sản hình ảnh còn thiếu, rồi kiểm định storyboard...'
      : 'Đang nhập JSON, dựng tài sản procedural, rồi kiểm định storyboard...');

    // Send raw text directly so `backend/core/json_extractor.py` strips AI prose, multiple fences,
    // comments, trailing commas, single quotes, and wraps top-level arrays `[...]` automatically!
    try {
      let res: SafeJsonResult<V7ImportResult> | null = null;
      let startRes: SafeJsonResult<{ job_id?: string }>;
      try {
        startRes = await safeReadJson<{ job_id?: string }>(await fetch('/api/v1/director/v7/validate/start', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            raw_json_text: pastedJson,
            channelBrand,
            autoDirector,
            enableExplainer,
            enableAiAutoAdapt: true,
            compileAiAssets,
          }),
        }));
      } catch (err: any) {
        startRes = {
          ok: false,
          status: 503,
          data: null,
          errorMessage: err?.message || 'Backend Import không phản hồi.',
        };
      }
      if (!startRes.ok || !startRes.data?.job_id) {
        res = {
          ok: false,
          status: startRes.status,
          data: null,
          errorMessage: startRes.errorMessage,
        };
      } else {
        const jobId = startRes.data.job_id;
        const deadline = Date.now() + 600_000;
        let finalResult: any = null;
        while (Date.now() < deadline) {
          const statusRes = await safeReadJson<any>(await fetch(
            `/api/v1/director/v7/validate/status/${encodeURIComponent(jobId)}`,
            { cache: 'no-store' },
          ));
          if (!statusRes.ok || !statusRes.data) {
            throw new Error(statusRes.errorMessage || 'Mất kết nối khi theo dõi Universal Import.');
          }
          const job = statusRes.data;
          const percent = Math.max(0, Math.min(100, Number(job.progress || 0)));
          const message = String(job.message || `Đang nhập JSON (${percent}%)...`);
          setImportProgress({ percent, message });
          setStatusMsg(`[${percent}%] ${message}`);
          if (job.status === 'completed') {
            finalResult = job.result;
            break;
          }
          if (job.status === 'failed') {
            res = {
              ok: false,
              status: Number(job.httpStatus || 500),
              data: { errors: job.errors || [] },
              errorMessage: job.error || message,
            };
            break;
          }
          await new Promise((resolve) => setTimeout(resolve, 350));
        }
        if (finalResult) {
          res = { ok: true, status: 200, data: finalResult, errorMessage: null };
        } else if (!res) {
          throw new Error('Hết thời gian chờ Universal Import (timeout 10 phút).');
        }
      }
      if (!res) throw new Error('Universal Import không trả về kết quả.');
      if (!res.ok) {
        if (res.status === 422 && Array.isArray(res.data?.errors)) {
          setFieldErrors(res.data.errors as FieldValidationError[]);
          setStatusMsg(`JSON chưa khớp chuẩn V7: ${res.errorMessage || 'Vui lòng kiểm tra các trường báo đỏ bên dưới.'}`);
          return;
        }
        // Offline client-side fallback when Backend port 8000 is down
        let parsed: any = null;
        try {
          let cleaned = pastedJson.trim().replace(/^```(?:json)?/i, '').replace(/```$/i, '').trim();
          const fb = cleaned.indexOf('{');
          const lb = cleaned.lastIndexOf('}');
          if (fb !== -1 && lb > fb) cleaned = cleaned.slice(fb, lb + 1);
          parsed = JSON.parse(cleaned);
        } catch {
          parsed = null;
        }
        const rawZones = parsed?.world?.zones || parsed?.zones || [];
        const rawSeq = (Array.isArray(parsed?.beats) && parsed.beats.length > 0)
          ? parsed.beats
          : (Array.isArray(parsed?.scenes) ? parsed.scenes : []);
        if (res.status >= 500 && rawSeq.length > 0) {
          setBackendOffline(true);
          const normZones = rawZones.length > 0
            ? rawZones.map((z: any, zi: number) => ({
                id: z.id || `zone_${zi + 1}`,
                name: z.name || `Zone ${zi + 1}`,
                topology: typeof z.topology === 'string' ? { type: z.topology } : (z.topology || { type: 'enclosed_box' }),
                atmosphere: z.atmosphere || {},
                objects3D: z.objects3D || [],
                modifiers: z.modifiers || [],
              }))
            : [{ id: 'zone_default', name: 'Stage 3D', topology: { type: 'enclosed_box' }, atmosphere: {}, objects3D: [], modifiers: [] }];
          const normBeats = rawSeq.map((b: any, bi: number) => {
            const vo = b.voiceover;
            const rawSp = b.speech && typeof b.speech === 'object' && b.speech.text ? b.speech : vo;
            const speechObj =
              rawSp && typeof rawSp === 'object' && rawSp.text
                ? {
                    mode: rawSp.mode === 'dialogue' ? ('dialogue' as const) : ('narrator' as const),
                    speakerId: rawSp.mode === 'dialogue' ? (rawSp.speakerId || null) : null,
                    lipSyncTargetId: rawSp.mode === 'dialogue' ? (rawSp.lipSyncTargetId || rawSp.speakerId || null) : null,
                    text: String(rawSp.text),
                  }
                : {
                    mode: 'narrator' as const,
                    speakerId: null,
                    lipSyncTargetId: null,
                    text: String(
                      (typeof rawSp === 'string' ? rawSp : '') ||
                        b.narration ||
                        b.text ||
                        (typeof b.captions === 'object' && b.captions?.text ? b.captions.text : '') ||
                        ''
                    ),
                  };
            return {
              beatId: b.beatId || b.sceneId || `beat_${bi + 1}`,
              beatIndex: bi,
              zoneId: b.zoneId || b.locationId || normZones[0].id,
              durationSec: Number(b.durationSec || 2.4),
              startSec: bi * 2.4,
              endSec: (bi + 1) * 2.4,
              speech: speechObj,
              camera: b.camera || { shotType: 'crane_wide_3d' },
              staging: b.staging || b.actors || [],
            };
          });
          const localSb: StoryboardV7 = {
            version: '7.0',
            engine: 'v7_3d_hybrid',
            storyId: parsed.storyId || 'local_preview_v7',
            title: parsed.title || 'Local 3D Preview',
            channelBrand: parsed.channelBrand || channelBrand,
            audioUrl: undefined,
            world: { zones: normZones },
            cast: parsed.cast || parsed.characters || [],
            beats: normBeats,
          };
          clearStaleAudioAndExports();
          setActiveDemoId(null);
          const importedScriptOffline = buildScriptTextFromV7Storyboard(localSb);
          if (importedScriptOffline) setScriptText(importedScriptOffline);
          setWarnings([
            'Backend API (cổng 8000) hiện đang tắt — đã dựng xem trước 3D trực tiếp trên trình duyệt. Hãy chạy Backend để chuẩn hóa đầy đủ, tạo giọng đọc TTS & xuất MP4.',
          ]);
          await mountStoryboardIntoRuntime(localSb);
          setStatusMsg(
            `Đã nạp xem trước 3D cục bộ: ${localSb.beats.length} beats · ${localSb.world.zones.length} zones (Backend port 8000 đang tắt).`
          );
          return;
        }
        throw new Error(res.errorMessage || 'JSON không hợp lệ');
      }
      if (!res.data?.storyboard) throw new Error('Universal Import hoàn tất nhưng không trả về storyboard.');
      setBackendOffline(false);
      clearStaleAudioAndExports();
      setActiveDemoId(null);
      const sb: StoryboardV7 = {
        ...(res.data.storyboard as StoryboardV7),
        audioUrl: undefined,
      };
      const norm = (res.data.normalization || null) as NormalizationReport | null;
      setWarnings(res.data.warnings || []);
      setNormalization(norm);
      setFieldErrors([]);
      setShotVariety(res.data.shotVariety || null);
      // Immediately overwrite Vietnamese script textarea with ALL imported beats' text!
      const importedScript = buildScriptTextFromV7Storyboard(sb);
      if (importedScript) {
        setScriptText(importedScript);
      }
      setStoryboard(sb);
      setCurrentTime(0);
      const assets = norm?.assetCompilation;
      const assetNote = assets?.enabled
        ? ` · Tài sản hình ảnh ${assets.ready ?? 0}/${assets.requested ?? 0} (Gemini/cache + procedural)`
        : ' · Tài sản procedural';
      setStatusMsg(
        `${norm?.summary || `Đã nhập ${sb.beats.length} beats · ${sb.world.zones.length} zones`}${assetNote}. Nhấn “Xem trước 9:16” để phát preview.`
      );
      if (enableTtsOnImport) {
        await synthesizeAudioForStoryboard(sb);
      }
    } catch (err: any) {
      setStatusMsg(`Lỗi Import JSON V7: ${err?.message || String(err)}`);
    } finally {
      setImportProgress(null);
      setIsBusy(false);
    }
  };

  const synthesizeAudioForStoryboard = async (targetSb: StoryboardV7) => {
    setStatusMsg('Đang tổng hợp giọng đọc đa vai V7 + Auto-Ducking (-11dB) + -14 LUFS...');
    const resp = await fetch('/api/v1/director/v7/audio-stream', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        storyboard: targetSb,
        narratorVoice: targetSb.lockedNarratorVoice || 'vi-VN-NamMinhNeural',
      }),
    });
    if (!resp.ok || !resp.body) {
      throw new Error(`HTTP ${resp.status}`);
    }
    const reader = resp.body.getReader();
    const dec = new TextDecoder();
    let buf = '';
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buf += dec.decode(value, { stream: true });
      const parts = buf.split('\n\n');
      buf = parts.pop() || '';
      for (const chunk of parts) {
        const line = chunk.trim();
        if (!line.startsWith('data:')) continue;
        const payload = JSON.parse(line.slice(5).trim());
        if (payload.event === 'progress') {
          setStatusMsg(`[${payload.percent || 0}%] ${payload.message || ''}`);
        } else if (payload.event === 'complete' && payload.storyboard) {
          setWarnings(payload.warnings || []);
          setShotVariety(payload.shotVariety || null);
          await mountStoryboardIntoRuntime(payload.storyboard as StoryboardV7);
          setStatusMsg(
            `Hoàn tất âm thanh V7 (${Number(payload.durationSec || 0).toFixed(1)}s · ${payload.ttsEngineUsed}). Sẵn sàng phát hoặc xuất MP4!`
          );
        } else if (payload.event === 'error') {
          throw new Error(payload.detail || 'Lỗi audio stream');
        }
      }
    }
  };

  const handleSynthesizeAudio = async () => {
    if (!storyboard) return;
    setIsBusy(true);
    setStatusMsg('Đang tổng hợp giọng đọc V7 (Khóa giọng nam/nữ + SFX vật lý + BGM)...');
    try {
      const resp = await fetch('/api/v1/director/v7/audio-stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          storyboard,
          narratorVoice: storyboard.lockedNarratorVoice || 'vi-VN-NamMinhNeural',
        }),
      });
      if (!resp.ok || !resp.body) {
        throw new Error(`HTTP ${resp.status}`);
      }
      const reader = resp.body.getReader();
      const dec = new TextDecoder();
      let buf = '';
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        const parts = buf.split('\n\n');
        buf = parts.pop() || '';
        for (const chunk of parts) {
          const line = chunk.trim();
          if (!line.startsWith('data:')) continue;
          const payload = JSON.parse(line.slice(5).trim());
          if (payload.event === 'progress') {
            setStatusMsg(`[${payload.percent || 0}%] ${payload.message || ''}`);
          } else if (payload.event === 'complete' && payload.storyboard) {
            setWarnings(payload.warnings || []);
            setShotVariety(payload.shotVariety || null);
            await mountStoryboardIntoRuntime(payload.storyboard as StoryboardV7);
            setStatusMsg(
              `Hoàn tất âm thanh V7 (${Number(payload.durationSec || 0).toFixed(1)}s · ${payload.ttsEngineUsed}). Sẵn sàng phát hoặc xuất MP4!`
            );
          } else if (payload.event === 'error') {
            throw new Error(payload.detail || 'Lỗi audio stream');
          }
        }
      }
    } catch (err: any) {
      setStatusMsg(`Lỗi tạo âm thanh V7: ${err?.message || String(err)}`);
    } finally {
      setIsBusy(false);
    }
  };

  const handlePreviewV7 = async () => {
    if (!storyboard || isBusy) return;
    setIsBusy(true);
    try {
      await mountStoryboardIntoRuntime(storyboard);
      setStatusMsg(`Preview WebGL 9:16 đã sẵn sàng · ${storyboard.beats.length} beats · ${storyboard.world.zones.length} zones.`);
    } catch (err: any) {
      setStatusMsg(`Lỗi dựng preview: ${err?.message || String(err)}`);
    } finally {
      setIsBusy(false);
    }
  };

  const handleCancelExportV7 = async () => {
    const jobId = activeExportJobIdRef.current;
    if (!jobId || cancelExportRequestedRef.current) return;
    cancelExportRequestedRef.current = true;
    setStatusMsg('Đang gửi yêu cầu hủy xuất MP4 V7...');
    try {
      const response = await safeReadJson(await fetch(
        resolveApiUrl(`/api/v1/director/v7/render-mp4/cancel/${encodeURIComponent(jobId)}`),
        { method: 'POST' },
      ));
      if (!response.ok) throw new Error(response.errorMessage || 'Không gửi được yêu cầu hủy.');
      setStatusMsg('Đã nhận yêu cầu hủy. Renderer sẽ dừng tại frame kế tiếp.');
    } catch (err: any) {
      cancelExportRequestedRef.current = false;
      setStatusMsg(`Lỗi hủy xuất MP4: ${err?.message || String(err)}`);
    }
  };

  const handleRenderMp4V7 = async () => {
    if (!storyboard) return;
    setIsBusy(true);
    setExportResult(null);
    activeExportJobIdRef.current = null;
    cancelExportRequestedRef.current = false;
    setExportProgress({ percent: 2, message: 'Đang khởi tạo tác vụ xuất MP4 3D V7...' });
    setStatusMsg('Đang khởi chạy tác vụ xuất MP4 3D V7 (Async Job + FFmpeg libx264/yuv420p/AAC)...');
    try {
      const startRes = await safeReadJson<{ job_id?: string; status?: string; detail?: string }>(
        await fetch(resolveApiUrl('/api/v1/director/v7/render-mp4/start'), {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            storyboard,
            narratorVoice: storyboard.lockedNarratorVoice || 'vi-VN-NamMinhNeural',
            width: 1080,
            height: 1920,
            fps: 30,
            skipAudioSynthesis: Boolean(storyboard.audioUrl),
          }),
        })
      );
      if (!startRes.ok || !startRes.data?.job_id) {
        throw new Error(startRes.errorMessage || 'Không thể khởi tạo tác vụ xuất MP4 V7');
      }

      const jobId = startRes.data.job_id;
      activeExportJobIdRef.current = jobId;
      let finalJob: any = null;
      const pollStart = Date.now();
      while (Date.now() - pollStart < 600_000) {
        await new Promise((r) => setTimeout(r, 1200));
        const stRes = await safeReadJson<any>(
          await fetch(resolveApiUrl(`/api/v1/director/v7/render-mp4/status/${encodeURIComponent(jobId)}`), {
            cache: 'no-store',
          })
        );
        if (!stRes.ok || !stRes.data) {
          throw new Error(stRes.errorMessage || 'Mất kết nối khi theo dõi tiến trình xuất MP4 V7');
        }
        const job = stRes.data;
        const pct = Math.max(0, Math.min(100, Number(job.progress || 0)));
        const msg = String(job.message || `Đang xử lý (${pct}%)...`);
        setExportProgress({ percent: pct, message: msg });
        setStatusMsg(`[${pct}%] ${msg}`);

        if (job.status === 'completed') {
          finalJob = job;
          break;
        }
        if (job.status === 'cancelled') {
          setStatusMsg(job.message || 'Đã hủy tác vụ xuất MP4 V7.');
          return;
        }
        if (job.status === 'failed') {
          throw new Error(job.error || job.message || 'Render V7 thất bại');
        }
      }
      if (!finalJob) {
        throw new Error('Hết thời gian chờ xuất MP4 V7 (timeout 10 phút).');
      }

      const previewUrl = resolveApiUrl(finalJob.preview_url || finalJob.videoUrl, true);
      const downloadUrl = resolveApiUrl(finalJob.download_url || finalJob.preview_url || finalJob.videoUrl, false);
      setExportResult({
        previewUrl,
        downloadUrl,
        filename: finalJob.filename || 'video_v7.mp4',
        durationSec: Number(finalJob.durationSec || 0),
        qa: finalJob.qa,
      });
      if (finalJob.storyboard) {
        await mountStoryboardIntoRuntime(finalJob.storyboard as StoryboardV7);
      }
      setStatusMsg(
        `Xuất MP4 V7 3D thành công (${finalJob.durationSec}s · ${finalJob.width}×${finalJob.height} · QA: ${
          finalJob.qa?.passed ? 'ĐẠT' : 'CẢNH BÁO'
        })!`
      );
    } catch (err: any) {
      setStatusMsg(`Lỗi xuất MP4 V7: ${err?.message || String(err)}`);
    } finally {
      activeExportJobIdRef.current = null;
      cancelExportRequestedRef.current = false;
      setIsBusy(false);
    }
  };

  const handleDownloadMp4V7 = async () => {
    if (!exportResult || isDownloadingMp4) return;
    setIsDownloadingMp4(true);
    try {
      await downloadVideoViaBlob(exportResult.downloadUrl, exportResult.filename);
    } catch (err: any) {
      setStatusMsg(`Lỗi tải xuống MP4 V7: ${err?.message || String(err)}`);
    } finally {
      setIsDownloadingMp4(false);
    }
  };

  // Playback loop synced to Audio or deterministic wall clock
  useEffect(() => {
    if (!isPlaying || !storyboard) return;
    const total = Math.max(0.5, storyboard.totalDurationSec || 10);
    const aud = audioRef.current;
    playStartWallRef.current = performance.now();
    playStartOffsetRef.current = currentTime >= total - 0.05 ? 0 : currentTime;

    if (aud && storyboard.audioUrl) {
      aud.currentTime = playStartOffsetRef.current;
      aud.play().catch(() => {});
    }

    const tick = () => {
      const elapsed =
        aud && storyboard.audioUrl && !aud.paused
          ? aud.currentTime
          : playStartOffsetRef.current + (performance.now() - playStartWallRef.current) / 1000;
      if (elapsed >= total) {
        setCurrentTime(total);
        if (runtimeRef.current) {
          setDebugState(runtimeRef.current.seekAndRender(total));
        }
        setIsPlaying(false);
        return;
      }
      setCurrentTime(elapsed);
      if (runtimeRef.current) {
        setDebugState(runtimeRef.current.seekAndRender(elapsed));
      }
      rafRef.current = requestAnimationFrame(tick);
    };
    rafRef.current = requestAnimationFrame(tick);
    return () => {
      if (rafRef.current) cancelAnimationFrame(rafRef.current);
      if (aud) aud.pause();
    };
  }, [isPlaying, storyboard]);

  const handleScrub = (val: number) => {
    setIsPlaying(false);
    setCurrentTime(val);
    if (audioRef.current) audioRef.current.currentTime = val;
    if (runtimeRef.current && storyboard) {
      setDebugState(runtimeRef.current.seekAndRender(val));
    }
  };

  const totalDur = Math.max(0.5, storyboard?.totalDurationSec || 10);

  return (
    <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
      {storyboard?.audioUrl && (
        <audio ref={audioRef} src={resolveApiUrl(storyboard.audioUrl)} preload="auto" />
      )}

      {/* LEFT COLUMN: Infinite 3D Controls, 3 Demos & AI Bridge V7 */}
      <section className="xl:col-span-7 space-y-4">
        <div className="bg-[#191626] border border-[#2f2746] rounded-2xl p-5 space-y-4 shadow-xl">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Box className="w-5 h-5 text-amber-400" />
              <div>
                <h2 className="text-sm font-extrabold text-white">
                  Engine V7 · Infinite 3D Hybrid Studio (Three.js Cel-Shaded)
                </h2>
                <p className="text-[11px] text-[#b8aed0]">
                  5 Topology · 15 Họa tiết · Đùn khối `extrude_svg` · 5 Modifier vật lý · Khóa 60%+ góc máy 3D
                </p>
              </div>
            </div>
            <span className="text-[11px] font-mono px-2.5 py-1 rounded-full bg-emerald-500/15 border border-emerald-400/40 text-emerald-200">
              Brand 3D: {channelBrand}
            </span>
          </div>

          {backendOffline && (
            <div className="rounded-xl bg-rose-950/40 border border-rose-500/50 p-3 text-xs text-rose-200 flex items-start gap-2">
              <AlertTriangle className="w-4 h-4 text-rose-400 shrink-0 mt-0.5" />
              <div className="space-y-1">
                <div className="font-bold">Backend API (cổng 8000) hiện chưa chạy</div>
                <div className="text-[11px] text-rose-200/90">
                  Mở terminal tại thư mục gốc dự án và chạy:{' '}
                  <code className="px-1.5 py-0.5 rounded bg-black/50 font-mono text-amber-300">
                    PYTHONPATH=. backend/.venv/bin/uvicorn backend.main:app --reload --port 8000
                  </code>
                </div>
              </div>
            </div>
          )}

          {/* 3 Infinite Declarative JSON Demos */}
          <div className="space-y-1.5">
            <span className="text-[11px] font-bold text-amber-300 uppercase tracking-wider">
              3 Demo Vô Hạn (Chứng minh 0% hardcode chủ đề)
            </span>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
              {demos.map((d) => (
                <button
                  key={d.id}
                  type="button"
                  disabled={isBusy}
                  data-testid={`btn-v7-demo-${d.id}`}
                  onClick={() => loadDemo(d.id)}
                  className={`text-left p-2.5 rounded-xl border transition ${
                    activeDemoId === d.id
                      ? 'bg-amber-400/15 border-amber-400/60 text-white'
                      : 'bg-[#120f1e] border-[#30284a] hover:border-amber-400/40 text-[#d8d0ec]'
                  }`}
                >
                  <div className="text-xs font-extrabold truncate">{d.title}</div>
                  <div className="text-[10px] text-sky-300 font-mono mt-0.5 truncate">
                    {d.topologies.join(' · ')}
                  </div>
                </button>
              ))}
            </div>
          </div>

          {/* Script + Copy V7 Director Prompt */}
          <div className="space-y-2">
            <div className="flex items-center justify-between gap-2">
              <label className="text-xs font-bold text-white">Ý tưởng / Kịch bản bất kỳ (Free AI Bridge V7)</label>
              <button
                type="button"
                data-testid="btn-copy-v7-prompt"
                onClick={handleCopyPrompt}
                className="px-3 py-1.5 rounded-lg bg-amber-400 hover:bg-amber-300 text-slate-950 font-extrabold text-xs flex items-center gap-1.5 transition"
              >
                {copiedPrompt ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
                {copiedPrompt ? 'Đã Copy Prompt V7!' : 'Copy Prompt Đạo diễn AI V7 (0đ)'}
              </button>
            </div>
            <textarea
              rows={3}
              value={scriptText}
              onChange={(e) => {
                setScriptText(e.target.value);
                setActiveDemoId(null);
              }}
              className="w-full rounded-xl bg-[#110f1a] border border-[#342c4e] p-3 text-xs text-[#f4eee5] focus:outline-none focus:border-amber-400"
              placeholder="Nhập bất kỳ chủ đề nào (khoa học, đại dương, hẻm phố, y học, vũ trụ, lịch sử)..."
            />
          </div>

          {/* Paste & Validate V7 / External AI / Legacy V6 JSON */}
          <div className="bg-[#120f1e] border border-[#372d58] rounded-xl p-3.5 space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-bold text-indigo-200 flex items-center gap-1.5">
                <FileJson className="w-3.5 h-3.5 text-amber-300" />
                Import JSON V7 (nhận mọi JSON AI ngoài: scenes, actors, audio.tracks, V2–V6)
              </span>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  data-testid="btn-copy-prompt-standard-v7"
                  onClick={handleCopyPrompt}
                  className="px-2.5 py-1.5 rounded-lg bg-amber-400/15 hover:bg-amber-400/25 border border-amber-400/45 text-amber-200 font-bold text-xs flex items-center gap-1.5 transition"
                >
                  {copiedPrompt ? <Check className="w-3.5 h-3.5 text-emerald-300" /> : <Copy className="w-3.5 h-3.5" />}
                  {copiedPrompt ? 'Đã Copy!' : 'Copy Prompt Chuẩn cho AI'}
                </button>
                <button
                  type="button"
                  data-testid="btn-import-v7-json"
                  disabled={isBusy}
                  onClick={handleImportV7Json}
                  className="px-3 py-1.5 rounded-lg bg-indigo-500 hover:bg-indigo-400 disabled:opacity-50 text-white font-extrabold text-xs flex items-center gap-1.5"
                >
                  <Sparkles className="w-3.5 h-3.5" />
                  Tạo tài sản AI
                </button>
              </div>
            </div>

            {/* Quick Options Toolbar: Auto-Director + TTS + Explainer */}
            <div className="flex flex-wrap items-center gap-3 text-[11px] text-[#d6cde8] bg-[#181429] border border-[#2f274a] rounded-lg px-2.5 py-1.5">
              <label className="inline-flex items-center gap-1.5 cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={autoDirector}
                  onChange={(e) => setAutoDirector(e.target.checked)}
                  className="accent-amber-400"
                />
                <span>Tự động nâng cấp đạo diễn (Auto-Director)</span>
              </label>
              <label className="inline-flex items-center gap-1.5 cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={enableTtsOnImport}
                  onChange={(e) => setEnableTtsOnImport(e.target.checked)}
                  className="accent-amber-400"
                />
                <span>Lồng tiếng (TTS)</span>
              </label>
              <label className="inline-flex items-center gap-1.5 cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={enableExplainer}
                  onChange={(e) => setEnableExplainer(e.target.checked)}
                  className="accent-amber-400"
                />
                <span>Chèn chữ giải thích (Explainer)</span>
              </label>
              <label className="inline-flex items-center gap-1.5 cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={compileAiAssets}
                  onChange={(e) => setCompileAiAssets(e.target.checked)}
                  className="accent-amber-400"
                />
                <span>Biên dịch SVG Gemini cho tài sản chưa có trong thư viện</span>
              </label>
            </div>
            <textarea
              rows={6}
              value={pastedJson}
              onChange={(e) => setPastedJson(e.target.value)}
              className="w-full rounded-lg bg-[#191529] border border-[#362c54] p-2.5 text-[11px] font-mono text-[#e9e3f8] focus:outline-none focus:border-indigo-400"
              placeholder="Dán JSON V7 hoặc JSON do Gemini / ChatGPT / Claude tạo vào đây (tự chuẩn hóa scenes -> beats, topology string, tách beat 1.5–2.8s)..."
            />

            {importProgress && isBusy && (
              <div className="rounded-lg bg-[#120f1e] border border-violet-400/40 p-2.5 space-y-1.5 text-[11px] font-mono">
                <div className="flex items-center justify-between gap-2 text-violet-100">
                  <span className="truncate">{importProgress.message}</span>
                  <span className="font-extrabold shrink-0">{importProgress.percent}%</span>
                </div>
                <div className="w-full h-1.5 rounded-full bg-[#2a2340] overflow-hidden">
                  <div
                    className="h-full bg-gradient-to-r from-violet-400 to-sky-400 transition-all duration-300"
                    style={{ width: `${importProgress.percent}%` }}
                  />
                </div>
              </div>
            )}

            {normalization && (normalization.normalized || normalization.summary || (normalization.explainerOverlayCount ?? 0) > 0) && (
              <div
                data-testid="v7-normalization-banner"
                className="rounded-lg bg-sky-950/50 border border-sky-400/45 p-2.5 text-[11px] text-sky-100 space-y-1.5"
              >
                <div className="flex flex-wrap items-center gap-2 font-bold text-sky-200">
                  <Sparkles className="w-3.5 h-3.5 text-amber-300 shrink-0" />
                  <span>{normalization.summary || `Đã nạp ${normalization.outputBeatCount ?? storyboard?.beats.length ?? 0} beats chuẩn V7`}</span>
                  {normalization.usedAiAutoAdapt && (
                    <span className="px-1.5 py-0.5 rounded bg-amber-400/20 border border-amber-400/50 text-amber-200 text-[10px] font-mono">
                      Gemini AI Auto-Adapt
                    </span>
                  )}
                </div>
                <div className="flex flex-wrap gap-1.5 text-[10px] font-mono">
                  <span className="px-2 py-0.5 rounded bg-slate-900/70 border border-sky-500/30 text-sky-200">
                    {normalization.outputBeatCount ?? storyboard?.beats.length ?? 0} beats · ~{normalization.estimatedDurationSec ?? 0}s
                  </span>
                  <span className="px-2 py-0.5 rounded bg-slate-900/70 border border-amber-400/30 text-amber-200">
                    Thẻ giải thích: {normalization.explainerOverlayCount ?? 0}
                  </span>
                  {normalization.assetCompilation && (
                    <span className="px-2 py-0.5 rounded bg-slate-900/70 border border-violet-400/30 text-violet-200">
                      Tài sản AI/cache: {normalization.assetCompilation.ready ?? 0}/{normalization.assetCompilation.requested ?? 0}
                    </span>
                  )}
                  {normalization.moodPresetsApplied && normalization.moodPresetsApplied.length > 0 && (
                    <span className="px-2 py-0.5 rounded bg-slate-900/70 border border-emerald-400/30 text-emerald-200">
                      Mood VFX: {normalization.moodPresetsApplied.slice(0, 4).join(', ')}
                    </span>
                  )}
                </div>
                {normalization.actions && normalization.actions.length > 0 && (
                  <ul className="list-disc pl-5 text-[10px] text-sky-200/85 space-y-0.5">
                    {normalization.actions.slice(0, 4).map((act, idx) => (
                      <li key={idx}>{act}</li>
                    ))}
                  </ul>
                )}
              </div>
            )}

            {fieldErrors.length > 0 && (
              <div
                data-testid="v7-validation-errors"
                className="rounded-lg bg-rose-950/50 border border-rose-500/50 p-2.5 text-[11px] text-rose-100 space-y-1"
              >
                <div className="font-bold text-rose-200 flex items-center gap-1.5">
                  <AlertTriangle className="w-3.5 h-3.5 text-rose-400 shrink-0" />
                  Chi tiết trường JSON chưa hợp lệ (HTTP 422):
                </div>
                <ul className="list-disc pl-5 space-y-0.5 text-[10px] font-mono text-rose-200">
                  {fieldErrors.map((fe, idx) => (
                    <li key={idx}>
                      <span className="text-amber-300">{fe.field}</span>: {fe.message}
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>

          {/* Shared workflow: assets, preview, voice, then async MP4 export */}
          <div className="flex flex-wrap items-center gap-2.5">
            <button
              type="button"
              data-testid="btn-v7-preview"
              disabled={isBusy || !storyboard}
              onClick={handlePreviewV7}
              className="flex-1 min-w-[150px] py-2.5 px-4 rounded-xl bg-[#272040] hover:bg-[#352b57] disabled:opacity-50 border border-[#4e3f7d] text-white font-extrabold text-xs flex items-center justify-center gap-2 transition"
            >
              <Play className="w-4 h-4 text-sky-300" />
              Xem trước 9:16
            </button>
            <button
              type="button"
              data-testid="btn-v7-synthesize-audio"
              disabled={isBusy || !storyboard}
              onClick={handleSynthesizeAudio}
              className="flex-1 min-w-[180px] py-2.5 px-4 rounded-xl bg-[#272040] hover:bg-[#352b57] disabled:opacity-50 border border-[#4e3f7d] text-white font-extrabold text-xs flex items-center justify-center gap-2 transition"
            >
              <Volume2 className="w-4 h-4 text-amber-300" />
              1. Tạo Giọng Đọc + SFX Vật Lý V7
            </button>
            <button
              type="button"
              data-testid="btn-v7-render-mp4"
              disabled={isBusy || !storyboard}
              onClick={handleRenderMp4V7}
              className="flex-1 min-w-[200px] py-2.5 px-4 rounded-xl bg-gradient-to-r from-amber-400 to-orange-500 hover:brightness-110 disabled:opacity-50 text-slate-950 font-extrabold text-xs flex items-center justify-center gap-2 shadow-lg transition"
            >
              <Film className="w-4 h-4" />
              Xuất MP4
            </button>
          </div>

          {storyboard && (
            <details className="bg-[#120f1e] border border-[#2d2644] rounded-xl p-3" open>
              <summary className="cursor-pointer text-xs font-bold text-white">
                Timeline / Beats · {storyboard.beats.length} cảnh · chỉnh nhanh lời thoại
              </summary>
              <div className="mt-2 max-h-72 overflow-y-auto space-y-1.5 pr-1">
                {storyboard.beats.map((beat, index) => (
                  <div key={beat.beatId} className="grid grid-cols-[70px_1fr] gap-2 items-start rounded-lg bg-[#191626] p-2">
                    <button
                      type="button"
                      onClick={() => {
                        setIsPlaying(false);
                        handleScrub(beat.startSec);
                      }}
                      className="text-left text-[10px] font-mono text-amber-200 hover:text-white"
                      title="Tới beat này trong preview"
                    >
                      {beat.beatId}<br />{beat.startSec.toFixed(1)}s
                    </button>
                    <textarea
                      aria-label={`Lời thoại ${beat.beatId}`}
                      rows={2}
                      value={beat.speech?.text || ''}
                      onChange={(event) => {
                        const text = event.target.value;
                        setStoryboard((current) => current ? {
                          ...current,
                          beats: current.beats.map((item, beatIndex) => beatIndex === index
                            ? { ...item, speech: { ...item.speech, text } }
                            : item),
                        } : current);
                      }}
                      className="w-full resize-y rounded-md bg-[#110f1a] border border-[#342c4e] px-2 py-1 text-[11px] text-[#e9e3f8] focus:outline-none focus:border-amber-400"
                    />
                  </div>
                ))}
              </div>
            </details>
          )}

          {/* Status & Shot Variety QA Bar */}
          <div className="bg-[#120f1e] border border-[#2d2644] rounded-xl p-3 space-y-2 text-xs">
            <div className="font-semibold text-amber-200">{statusMsg}</div>
            {shotVariety && (
              <div className="flex flex-wrap items-center gap-2 text-[11px] font-mono">
                <span
                  className={`px-2 py-0.5 rounded-full border ${
                    shotVariety.passed
                      ? 'bg-emerald-500/15 border-emerald-400/40 text-emerald-200'
                      : 'bg-amber-500/20 border-amber-400/50 text-amber-200'
                  }`}
                >
                  3D Spatial/Mechanism: {Math.round(shotVariety.spatialRatio * 100)}% (Chuẩn ≥ 60%)
                </span>
                <span className="px-2 py-0.5 rounded-full bg-slate-800 border border-slate-600 text-slate-200">
                  Pure Character: {Math.round(shotVariety.pureCharacterRatio * 100)}%
                </span>
                <span className="px-2 py-0.5 rounded-full bg-slate-800 border border-slate-600 text-slate-200">
                  Max lặp góc: {shotVariety.maxConsecutiveSameShot}
                </span>
              </div>
            )}
            {warnings.length > 0 && (
              <div className="space-y-1 text-[11px] text-amber-300">
                {warnings.map((w, i) => (
                  <div key={i} className="flex items-start gap-1.5">
                    <AlertTriangle className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                    <span>{w}</span>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Real-time Async Export Progress Bar */}
          {exportProgress && isBusy && (
            <div className="bg-[#120f1e] border border-amber-400/40 rounded-xl p-3 space-y-1.5 text-xs font-mono">
              <div className="flex items-center justify-between text-amber-200 gap-2">
                <span className="truncate">{exportProgress.message}</span>
                <div className="flex items-center gap-2 shrink-0">
                  <span className="font-extrabold">{exportProgress.percent}%</span>
                  {activeExportJobIdRef.current && (
                    <button
                      type="button"
                      onClick={() => void handleCancelExportV7()}
                      disabled={cancelExportRequestedRef.current}
                      className="px-2 py-1 rounded-md bg-rose-500/20 border border-rose-400/40 text-rose-200 disabled:opacity-50"
                    >
                      {cancelExportRequestedRef.current ? 'Đang hủy…' : 'Hủy'}
                    </button>
                  )}
                </div>
              </div>
              <div className="w-full h-2 rounded-full bg-[#2a2340] overflow-hidden">
                <div
                  className="h-full bg-gradient-to-r from-amber-400 to-orange-500 transition-all duration-300"
                  style={{ width: `${exportProgress.percent}%` }}
                />
              </div>
            </div>
          )}

          {/* Rendered MP4 Output Card */}
          {exportResult && (
            <div className="bg-emerald-950/30 border border-emerald-500/40 rounded-xl p-3.5 space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-extrabold text-emerald-200 flex items-center gap-1.5 truncate">
                  <ShieldCheck className="w-4 h-4 shrink-0" />
                  Đã xuất & lưu vào Creator Hub: {exportResult.filename}
                </span>
                <button
                  type="button"
                  data-testid="btn-download-v7-mp4"
                  disabled={isDownloadingMp4}
                  onClick={() => void handleDownloadMp4V7()}
                  className="shrink-0 px-3 py-1 rounded-lg bg-emerald-500 hover:bg-emerald-400 disabled:opacity-50 text-slate-950 font-extrabold text-xs flex items-center gap-1"
                >
                  <Download className="w-3.5 h-3.5" />
                  {isDownloadingMp4 ? 'Đang tải...' : 'Tải MP4'}
                </button>
              </div>
              <video
                key={exportResult.previewUrl}
                src={exportResult.previewUrl}
                controls
                playsInline
                preload="metadata"
                className="w-full max-h-[340px] rounded-lg bg-black"
              />
            </div>
          )}
        </div>
      </section>

      {/* RIGHT COLUMN: Live 9:16 Three.js Cel-Shaded Stage Preview */}
      <aside className="xl:col-span-5 flex flex-col items-center space-y-3">
        <div className="w-full max-w-[380px] bg-[#191626] border border-[#2f2746] rounded-2xl p-3 shadow-2xl space-y-3">
          <div className="relative w-full aspect-[9/16] rounded-xl overflow-hidden bg-black border border-[#3a3159]">
            <canvas
              ref={canvasRef}
              width={540}
              height={960}
              className="w-full h-full object-contain block"
            />
          </div>

          {/* Transport Controls */}
          <div className="flex items-center gap-2.5">
            <button
              type="button"
              onClick={() => setIsPlaying((p) => !p)}
              disabled={!storyboard}
              className="p-2 rounded-xl bg-amber-400 hover:bg-amber-300 disabled:opacity-40 text-slate-950 font-bold"
            >
              {isPlaying ? <Pause className="w-4 h-4" /> : <Play className="w-4 h-4" />}
            </button>
            <input
              type="range"
              min={0}
              max={totalDur}
              step={0.033}
              value={Math.min(currentTime, totalDur)}
              onChange={(e) => handleScrub(Number(e.target.value))}
              className="flex-1 accent-amber-400"
            />
            <span className="text-[11px] font-mono text-[#d4cbe8] w-20 text-right">
              {currentTime.toFixed(1)}s / {totalDur.toFixed(1)}s
            </span>
          </div>

          {debugState && (
            <div className="grid grid-cols-2 gap-1.5 text-[10px] font-mono bg-[#120f1e] p-2 rounded-lg border border-[#2d2644] text-[#c7bee0]">
              <div>Zone: <span className="text-sky-300">{debugState.activeZoneId}</span></div>
              <div>Shot: <span className="text-amber-300">{debugState.shotType}</span></div>
              <div>Beat: <span className="text-white">{debugState.activeBeatId}</span></div>
              <div>Chars: <span className="text-emerald-300">{debugState.renderedCharacterIds.join(', ') || '0'}</span></div>
            </div>
          )}
        </div>
      </aside>
    </div>
  );
};
