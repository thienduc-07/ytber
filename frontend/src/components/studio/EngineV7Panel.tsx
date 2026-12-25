/**
 * Master Studio Engine interactive workspace
 * (`frontend/src/components/studio/EngineV7Panel.tsx`).
 *
 * Features:
 *   - 3 Infinite 3D JSON Demo Loaders (Wing Test, Deep Ocean, Saigon Alley)
 *   - Copy the unified prompt + import Universal, legacy, or external AI JSON
 *   - Live Three.js WebGL 2.5D/3D preview with Play/Pause & Scrub
 *   - Shot Variety Meter (`>= 60%` 3D Spatial/Mechanism Rule)
 *   - SSE audio synthesis + headless WebGL -> FFmpeg MP4 export + QA gate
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

interface PreviewPipelineProgress {
  percent: number;
  step: string;
  beatsDone: number;
  totalBeats: number;
  message: string;
}

interface ExportProgressV7 {
  percent: number;
  message: string;
  stage?: string;
  phase?: string;
  frame?: number;
  totalFrames?: number | null;
  beatId?: string | null;
  currentFps?: number | null;
  etaSec?: number | null;
  elapsedSec?: number | null;
  renderElapsedSec?: number | null;
  heartbeatAt?: number | null;
  audioCompletedBeats?: number | null;
  audioTotalBeats?: number | null;
  captureMode?: string | null;
}

type ExportPresetV7 = 'preview' | 'final';

// No fixed total render timeout: only fail when frame/stage progress stalls this long.
const EXPORT_STALL_TIMEOUT_MS = 120_000;
const EXPORT_PHASE_LABELS: Record<string, string> = {
  queued: 'Đang chờ',
  preparing_audio: 'Chuẩn bị audio',
  launching_browser: 'Khởi chạy Chromium/WebGL',
  loading_scene: 'Tải scene',
  rendering: 'Render frame',
  finalizing: 'Hoàn tất encode',
  qa: 'Kiểm tra QA',
  completed: 'Hoàn tất',
  failed: 'Lỗi',
  cancelled: 'Đã hủy',
};

interface AudioStreamComplete {
  event: 'complete';
  storyboard?: StoryboardV7;
  audioUrl?: string;
  durationSec?: number;
  ttsEngineUsed?: string;
  ttsFallbackReason?: string | null;
  warnings?: string[];
  shotVariety?: ShotVarietyReport | null;
  completedBeats?: number;
  totalBeats?: number;
}

function formatClock(seconds: number): string {
  const safe = Math.max(0, Math.floor(Number.isFinite(seconds) ? seconds : 0));
  return `${Math.floor(safe / 60).toString().padStart(2, '0')}:${(safe % 60).toString().padStart(2, '0')}`;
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

export const MasterStudioPanel: React.FC = () => {
  const [demos, setDemos] = useState<V7DemoMeta[]>([]);
  const [activeDemoId, setActiveDemoId] = useState<string | null>(null);
  const [channelBrand, setChannelBrand] = useState('YTBER');
  const [scriptText, setScriptText] = useState('');
  const [scriptTextDirty, setScriptTextDirty] = useState(false);
  const [pastedJson, setPastedJson] = useState('');
  const [copiedPrompt, setCopiedPrompt] = useState(false);

  const [storyboard, setStoryboard] = useState<StoryboardV7 | null>(null);
  const [warnings, setWarnings] = useState<string[]>([]);
  const [normalization, setNormalization] = useState<NormalizationReport | null>(null);
  const [fieldErrors, setFieldErrors] = useState<FieldValidationError[]>([]);
  const [shotVariety, setShotVariety] = useState<ShotVarietyReport | null>(null);
  const [debugState, setDebugState] = useState<DebugStateV7 | null>(null);
  const [statusMsg, setStatusMsg] = useState('Chọn một mẫu hoặc dán JSON để mở dự án trong Master Studio Engine.');

  const [isPlaying, setIsPlaying] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [isBusy, setIsBusy] = useState(false);
  const [backendOffline, setBackendOffline] = useState(false);
  const [autoDirector, setAutoDirector] = useState(true);
  const [enableExplainer, setEnableExplainer] = useState(true);
  const [compileAiAssets, setCompileAiAssets] = useState(true);
  const [allowPartialTtsFallback, setAllowPartialTtsFallback] = useState(false);
  const [importProgress, setImportProgress] = useState<{ percent: number; message: string } | null>(null);
  const [exportProgress, setExportProgress] = useState<ExportProgressV7 | null>(null);
  const [previewProgress, setPreviewProgress] = useState<PreviewPipelineProgress | null>(null);
  const [previewVolume, setPreviewVolume] = useState(1);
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

  // Load the demo catalog without mounting a story-specific scene as the default project.
  useEffect(() => {
    let alive = true;
    (async () => {
      try {
        const res = await safeReadJson(await fetch('/api/studio/demos'));
        if (!alive) return;
        if (!res.ok) {
          if (res.status >= 500 || res.status === 0) setBackendOffline(true);
          return;
        }
        setBackendOffline(false);
        const list = (res.data?.demos || []) as V7DemoMeta[];
        setDemos(list);
        if (res.data?.channelBrand) setChannelBrand(String(res.data.channelBrand));
        setStatusMsg('Chọn một demo hoặc nhập JSON để mở dự án trong Master Studio Engine.');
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
      const res = await safeReadJson(await fetch(`/api/studio/demos/${demoId}`));
      if (!res.ok) throw new Error(res.errorMessage || 'Không tải được mẫu dự án');
      const sb = { ...(res.data.storyboard as StoryboardV7), audioUrl: undefined };
      setActiveDemoId(demoId);
      setWarnings(res.data.warnings || []);
      setNormalization(res.data.normalization || null);
      setFieldErrors([]);
      setShotVariety(res.data.shotVariety || null);
      const joinedScript = buildScriptTextFromV7Storyboard(sb);
      if (joinedScript) {
        setScriptText(joinedScript);
        setScriptTextDirty(false);
      }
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
      const res = await safeReadJson(await fetch(`/api/studio/prompt-blueprint?${params.toString()}`));
      if (res.ok && typeof res.data?.prompt === 'string' && res.data.prompt.length > 80) {
        prompt = res.data.prompt;
        setBackendOffline(false);
      }
    } catch {
      // Fallback to local template when backend is temporarily offline
    }
    if (!prompt) {
      prompt = buildDirectorV7Prompt(scriptText, 'explainer_science');
    }
    await navigator.clipboard.writeText(prompt);
    setCopiedPrompt(true);
    setStatusMsg('Đã copy Prompt Chuẩn của Master Studio — dán vào AI để tạo JSON!');
    setTimeout(() => setCopiedPrompt(false), 2400);
  };

  const handleImportV7Json = async () => {
    if (!pastedJson.trim()) {
      setStatusMsg('Vui lòng dán JSON Universal, storyboard cũ hoặc JSON do AI tạo trước khi nạp.');
      return;
    }
    setIsBusy(true);
    setImportProgress({ percent: 1, message: 'Đang khởi tạo Universal Import...' });
    setFieldErrors([]);
    setNormalization(null);
    setStatusMsg('Đang kiểm định JSON; TTS và biên dịch cảnh sẽ chạy trong Build Preview...');

    // Send raw text directly so `backend/core/json_extractor.py` strips AI prose, multiple fences,
    // comments, trailing commas, single quotes, and wraps top-level arrays `[...]` automatically!
    try {
      let res: SafeJsonResult<V7ImportResult> | null = null;
      let startRes: SafeJsonResult<{ job_id?: string }>;
      try {
        startRes = await safeReadJson<{ job_id?: string }>(await fetch('/api/studio/import/start', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            raw_json_text: pastedJson,
            channelBrand,
            autoDirector,
            enableExplainer,
            enableAiAutoAdapt: true,
            // Import validates and normalizes only. Gemini scene compilation runs in
            // Build Preview after TTS so the displayed pipeline follows its real stages.
            compileAiAssets: false,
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
            `/api/studio/import/status/${encodeURIComponent(jobId)}`,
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
          setStatusMsg(`JSON chưa hợp lệ: ${res.errorMessage || 'Vui lòng kiểm tra các trường báo đỏ bên dưới.'}`);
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
          if (importedScriptOffline) {
            setScriptText(importedScriptOffline);
            setScriptTextDirty(false);
          }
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
        setScriptTextDirty(false);
      }
      setStoryboard(sb);
      setCurrentTime(0);
      const assets = norm?.assetCompilation;
      const assetNote = assets?.enabled
        ? ` · Tài sản hình ảnh ${assets.ready ?? 0}/${assets.requested ?? 0} (Gemini/cache + procedural)`
        : ' · Tài sản procedural';
      setStatusMsg(
        `${norm?.summary || `Đã nhập ${sb.beats.length} beats · ${sb.world.zones.length} zones`}${assetNote}. Nhấn “Build Preview” để tạo giọng đọc, biên dịch hình ảnh và nạp timeline.`
      );
    } catch (err: any) {
      setStatusMsg(`Lỗi Import JSON: ${err?.message || String(err)}`);
    } finally {
      setImportProgress(null);
      setIsBusy(false);
    }
  };

  const synthesizeAudioForStoryboard = async (
    targetSb: StoryboardV7,
    onProgress?: (payload: Record<string, unknown>) => void,
  ): Promise<StoryboardV7> => {
    const resp = await fetch('/api/studio/audio-stream', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        storyboard: targetSb,
        narratorVoice: targetSb.lockedNarratorVoice || 'vi-VN-NamMinhNeural',
        fallbackPolicy: allowPartialTtsFallback ? 'fill_failed' : 'raise',
      }),
    });
    if (!resp.ok || !resp.body) {
      throw new Error(`HTTP ${resp.status}`);
    }
    const reader = resp.body.getReader();
    const dec = new TextDecoder();
    let buf = '';
    let completed: AudioStreamComplete | null = null;
    let streamError = '';
    const consumeEvent = (chunk: string): { complete?: AudioStreamComplete; error?: string } | void => {
      const line = chunk.trim().split('\n').find((part) => part.trim().startsWith('data:'));
      if (!line) return;
      const payload = JSON.parse(line.trim().slice(5).trim()) as Record<string, unknown>;
      if (payload.event === 'progress') {
        onProgress?.(payload);
      } else if (payload.event === 'complete') {
        return { complete: payload as unknown as AudioStreamComplete };
      } else if (payload.event === 'error') {
        return { error: String(payload.detail || 'Lỗi audio stream') };
      }
    };
    while (true) {
      const { done, value } = await reader.read();
      if (done) {
        buf += dec.decode();
        break;
      }
      buf += dec.decode(value, { stream: true });
      const parts = buf.split('\n\n');
      buf = parts.pop() || '';
      for (const chunk of parts) {
        const ev = consumeEvent(chunk);
        if (ev?.complete) completed = ev.complete;
        if (ev?.error) streamError = ev.error;
      }
    }
    if (buf.trim()) {
      const ev = consumeEvent(buf);
      if (ev?.complete) completed = ev.complete;
      if (ev?.error) streamError = ev.error;
    }

    if (streamError) throw new Error(streamError);
    if (!completed?.storyboard || !(completed.audioUrl || completed.storyboard.audioUrl)) {
      throw new Error('TTS chưa trả về storyboard và tệp âm thanh hoàn chỉnh.');
    }
    const result = {
      ...completed.storyboard,
      audioUrl: completed.audioUrl || completed.storyboard.audioUrl,
      ttsEngineUsed: completed.ttsEngineUsed || (completed.storyboard as any).ttsEngineUsed || 'edge_tts_neural',
      ttsFallbackReason: completed.ttsFallbackReason || null,
    } as StoryboardV7;
    setWarnings((completed as any).warnings || []);
    setShotVariety((completed as any).shotVariety || null);
    setStoryboard(result);
    return result;
  };

  const handleSynthesizeAudio = async () => {
    if (!storyboard) return;
    setIsBusy(true);
    try {
      const voiced = await synthesizeAudioForStoryboard(storyboard, (payload) => {
        const done = Number(payload.completedBeats || 0);
        const total = Number(payload.totalBeats || storyboard.beats.length);
        const percent = Math.min(35, Math.max(1, Math.round(Number(payload.percent || 0) * 0.35)));
        setStatusMsg(`[${percent}%] ${String(payload.message || 'Đang tổng hợp TTS...')}`);
        setPreviewProgress({ percent, step: 'Bước 1/3 · TTS & đo timeline', beatsDone: done, totalBeats: total, message: String(payload.message || '') });
      });
      await mountStoryboardIntoRuntime(voiced);
      setStatusMsg(`Đã tạo voice + BGM/SFX (${Number(voiced.totalDurationSec || 0).toFixed(1)}s).`);
    } catch (err: any) {
      setStatusMsg(`Lỗi tạo âm thanh: ${err?.message || String(err)}`);
    } finally {
      setIsBusy(false);
    }
  };

  const handlePreviewV7 = async () => {
    if (!storyboard || isBusy) return;
    if (scriptTextDirty) {
      setStatusMsg('Kịch bản text đã đổi nhưng chưa thành storyboard. Hãy dùng “Copy Prompt Chuẩn”, tạo JSON bằng LLM rồi dán vào Import JSON và nhấn “Nhập JSON”; chưa có API tự sinh storyboard từ text.');
      return;
    }
    setIsBusy(true);
    setExportResult(null);
    let sourceSb = storyboard;
    const totalBeats = storyboard.beats.length;
    try {
      setPreviewProgress({ percent: 0, step: 'Bước 1/3 · TTS & đo timeline', beatsDone: 0, totalBeats, message: 'Chuẩn bị tạo giọng đọc cho toàn bộ beats...' });
      if (!sourceSb.audioUrl) {
        sourceSb = await synthesizeAudioForStoryboard(sourceSb, (payload) => {
          const done = Math.max(0, Math.min(totalBeats, Number(payload.completedBeats || 0)));
          const total = Math.max(1, Number(payload.totalBeats || totalBeats));
          const percent = Math.min(35, Math.max(1, Math.round(Number(payload.percent || 0) * 0.35)));
          const message = String(payload.message || 'Đang tổng hợp TTS và đo thời lượng thật...');
          setPreviewProgress({ percent, step: 'Bước 1/3 · TTS & đo timeline', beatsDone: done, totalBeats: total, message });
          setStatusMsg(`[${percent}%] ${message}`);
        });
      }

      setPreviewProgress({ percent: 35, step: 'Bước 2/3 · Biên dịch cảnh Gemini', beatsDone: totalBeats, totalBeats, message: 'Đang kiểm tra cache hình ảnh theo zone và beat...' });
      const startRes = await safeReadJson<{ job_id?: string }>(await fetch('/api/studio/import/start', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          raw_json_text: JSON.stringify(sourceSb),
          channelBrand: sourceSb.channelBrand || channelBrand,
          autoDirector,
          enableExplainer,
          enableAiAutoAdapt: false,
          compileAiAssets,
          preserveBeatStructure: true,
        }),
      }));
      if (!startRes.ok || !startRes.data?.job_id) {
        throw new Error(startRes.errorMessage || 'Không thể bắt đầu biên dịch cảnh.');
      }
      const jobId = startRes.data.job_id;
      const deadline = Date.now() + 600_000;
      let finalImport: any = null;
      while (Date.now() < deadline) {
        const statusRes = await safeReadJson<any>(await fetch(`/api/studio/import/status/${encodeURIComponent(jobId)}`, { cache: 'no-store' }));
        if (!statusRes.ok || !statusRes.data) throw new Error(statusRes.errorMessage || 'Mất kết nối khi biên dịch cảnh.');
        const job = statusRes.data;
        const stagePercent = Math.max(0, Math.min(100, Number(job.progress || 0)));
        const percent = 35 + Math.round(stagePercent * 0.45);
        const message = String(job.message || 'Đang biên dịch visual assets...');
        setPreviewProgress({ percent, step: 'Bước 2/3 · Biên dịch cảnh Gemini', beatsDone: totalBeats, totalBeats, message });
        setStatusMsg(`[${percent}%] ${message}`);
        if (job.status === 'completed') {
          finalImport = job.result;
          break;
        }
        if (job.status === 'failed') throw new Error(job.error || message);
        await new Promise((resolve) => setTimeout(resolve, 350));
      }
      if (!finalImport?.storyboard) throw new Error('Hết thời gian chờ biên dịch cảnh.');

      const compiledSb = finalImport.storyboard as StoryboardV7;
      if (compiledSb.beats.length !== sourceSb.beats.length) {
        const sourceIds = new Set(sourceSb.beats.map((b) => b.beatId));
        const compiledIds = new Set(compiledSb.beats.map((b) => b.beatId));
        const addedBeats = compiledSb.beats
          .filter((b) => !sourceIds.has(b.beatId))
          .map((b) => `${b.beatId} ("${(b.speech?.text || '').slice(0, 32)}")`);
        const removedBeats = sourceSb.beats
          .filter((b) => !compiledIds.has(b.beatId))
          .map((b) => `${b.beatId} ("${(b.speech?.text || '').slice(0, 32)}")`);
        const firstDiffIdx = sourceSb.beats.findIndex((b, idx) => compiledSb.beats[idx]?.beatId !== b.beatId);
        const diffSummary = [
          firstDiffIdx >= 0 ? `lệch từ beat #${firstDiffIdx + 1} (${sourceSb.beats[firstDiffIdx]?.beatId} vs ${compiledSb.beats[firstDiffIdx]?.beatId || 'none'})` : '',
          addedBeats.length ? `thêm=[${addedBeats.slice(0, 4).join('; ')}]` : '',
          removedBeats.length ? `mất=[${removedBeats.slice(0, 4).join('; ')}]` : '',
        ].filter(Boolean).join(' · ');
        console.error('[BuildPreview] Beat count mismatch diff:', {
          sourceCount: sourceSb.beats.length,
          compiledCount: compiledSb.beats.length,
          addedBeats,
          removedBeats,
          firstDiffIdx,
        });
        throw new Error(
          `Bước biên dịch đổi số beats (${sourceSb.beats.length} → ${compiledSb.beats.length}); dừng để tránh lệch audio.${diffSummary ? ` Chi tiết: ${diffSummary}` : ''}`
        );
      }
      if (sourceSb.audioSpeechHash && compiledSb.audioSpeechHash && compiledSb.audioSpeechHash !== sourceSb.audioSpeechHash) {
        throw new Error(
          `Bước biên dịch làm thay đổi hash lời thoại (${sourceSb.audioSpeechHash.slice(0, 10)} → ${compiledSb.audioSpeechHash.slice(0, 10)}); dừng để tránh lệch audio.`
        );
      }
      compiledSb.audioSpeechHash = sourceSb.audioSpeechHash || compiledSb.audioSpeechHash || null;
      // Keep the measured audio timeline and word timings verbatim while using the
      // compiler's themed scenes, props, lighting, and zone cache.
      compiledSb.beats = compiledSb.beats.map((beat, index) => {
        const timed = sourceSb.beats[index];
        if (beat.beatId !== timed.beatId) {
          console.error('[BuildPreview] Beat ID mismatch:', {
            index,
            expected: timed.beatId,
            got: beat.beatId,
            expectedText: timed.speech?.text,
            gotText: beat.speech?.text,
          });
          throw new Error(
            `Beat ${index + 1} bị đổi ID khi biên dịch (${timed.beatId} → ${beat.beatId}); dừng để tránh lệch audio.`
          );
        }
        return {
          ...beat,
          durationSec: timed.durationSec,
          startSec: timed.startSec,
          endSec: timed.endSec,
          audioEndSec: timed.audioEndSec,
          startFrame: timed.startFrame,
          endFrame: timed.endFrame,
          speech: timed.speech,
          captions: timed.captions,
          rmsEnvelope: timed.rmsEnvelope,
          bgmMood: timed.bgmMood,
        };
      });
      compiledSb.audioUrl = sourceSb.audioUrl;
      compiledSb.totalDurationSec = sourceSb.totalDurationSec;
      compiledSb.totalFrames = sourceSb.totalFrames;
      compiledSb.expectedVoiceEndSec = sourceSb.expectedVoiceEndSec;
      (compiledSb as any).ttsEngineUsed = (sourceSb as any).ttsEngineUsed;
      (compiledSb as any).ttsFallbackReason = (sourceSb as any).ttsFallbackReason;
      (compiledSb as any).bgmPack = (sourceSb as any).bgmPack || compiledSb.bgmPack;
      const mergedWarnings = [
        ...(finalImport.warnings || []),
        ...((sourceSb as any).ttsFallbackReason ? [`⚠️ ${(sourceSb as any).ttsFallbackReason}`] : []),
      ];
      setWarnings(Array.from(new Set(mergedWarnings)));
      setNormalization(finalImport.normalization || null);
      setShotVariety(finalImport.shotVariety || null);

      setPreviewProgress({ percent: 82, step: 'Bước 3/3 · Nạp audio master & preview', beatsDone: totalBeats, totalBeats, message: 'Đang nạp audio đã ghép cùng timeline 9:16, voice, BGM/SFX, phụ đề và hình ảnh...' });
      setStoryboard(compiledSb);
      await mountStoryboardIntoRuntime(compiledSb);
      setPreviewProgress({ percent: 100, step: 'Hoàn tất · Preview sẵn sàng', beatsDone: totalBeats, totalBeats, message: 'Audio master và hình ảnh đã đồng bộ; có thể Play hoặc tua tới từng beat.' });
      setStatusMsg(`Build Preview sẵn sàng · ${Number(compiledSb.totalDurationSec || 0).toFixed(1)}s · ${totalBeats} beats · ${compiledSb.world.zones.length} zones.`);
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
    setStatusMsg('Đang gửi yêu cầu hủy xuất MP4...');
    setExportProgress((prev) => prev ? { ...prev, message: 'Đang hủy & giải phóng Chromium/FFmpeg...' } : prev);
    try {
      const response = await safeReadJson(await fetch(
        resolveApiUrl(`/api/studio/render-mp4/cancel/${encodeURIComponent(jobId)}`),
        { method: 'POST' },
      ));
      if (!response.ok) throw new Error(response.errorMessage || 'Không gửi được yêu cầu hủy.');
      setStatusMsg('Đã nhận yêu cầu hủy. Renderer sẽ dừng tại frame kế tiếp và giải phóng Chromium/FFmpeg.');
    } catch (err: any) {
      cancelExportRequestedRef.current = false;
      setStatusMsg(`Lỗi hủy xuất MP4: ${err?.message || String(err)}`);
    }
  };

  const handleRenderMp4V7 = async (preset: ExportPresetV7 = 'final') => {
    if (!storyboard) return;
    if (scriptTextDirty) {
      setStatusMsg('Không xuất MP4 từ storyboard cũ: kịch bản text đã đổi. Hãy tạo/dán JSON storyboard mới vào Import JSON rồi nhấn “Nhập JSON”.');
      return;
    }
    const presetDims = preset === 'preview'
      ? { width: 540, height: 960, fps: 15, label: 'Preview 540×960@15fps' }
      : { width: 1080, height: 1920, fps: 30, label: 'Final 1080×1920@30fps' };
    setIsBusy(true);
    setExportResult(null);
    activeExportJobIdRef.current = null;
    cancelExportRequestedRef.current = false;
    setExportProgress({ percent: 2, message: `Đang khởi tạo tác vụ xuất ${presetDims.label}...` });
    setStatusMsg(`Đang khởi chạy tác vụ xuất MP4 ${presetDims.label} bất đồng bộ với FFmpeg...`);
    try {
      const startRes = await safeReadJson<{ job_id?: string; status?: string; phase?: string; totalFrames?: number; message?: string; detail?: string }>(
        await fetch(resolveApiUrl('/api/studio/render-mp4/start'), {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            storyboard,
            narratorVoice: storyboard.lockedNarratorVoice || 'vi-VN-NamMinhNeural',
            width: presetDims.width,
            height: presetDims.height,
            fps: presetDims.fps,
            skipAudioSynthesis: Boolean(storyboard.audioUrl),
            fallbackPolicy: allowPartialTtsFallback ? 'fill_failed' : 'raise',
          }),
        })
      );
      if (!startRes.ok || !startRes.data?.job_id) {
        throw new Error(startRes.errorMessage || 'Không thể khởi tạo tác vụ xuất MP4');
      }

      const jobId = startRes.data.job_id;
      activeExportJobIdRef.current = jobId;
      setExportProgress({
        percent: 0,
        message: String(startRes.data.message || 'Đã xếp hàng tác vụ xuất MP4...'),
        phase: String(startRes.data.phase || 'queued'),
        frame: 0,
        totalFrames: Number(startRes.data.totalFrames || 0) || null,
      });
      let finalJob: any = null;
      let lastProgressKey = '';
      let lastProgressAt = Date.now();
      while (true) {
        await new Promise((r) => setTimeout(r, 1200));
        const stRes = await safeReadJson<any>(
          await fetch(resolveApiUrl(`/api/studio/render-mp4/status/${encodeURIComponent(jobId)}`), {
            cache: 'no-store',
          })
        );
        if (!stRes.ok || !stRes.data) {
          throw new Error(stRes.errorMessage || 'Mất kết nối khi theo dõi tiến trình xuất MP4');
        }
        const job = stRes.data;
        const pct = Math.max(0, Math.min(100, Number(job.progress || 0)));
        const msg = String(job.message || `Đang xử lý (${pct}%)...`);
        const stage = String(job.stage || '');
        const phase = String(job.phase || stage || 'queued');
        const frame = Math.max(0, Number(job.frame || 0));
        const totalFramesRaw = Number(job.totalFrames || 0);
        const totalFrames = totalFramesRaw > 0 ? totalFramesRaw : null;

        // Stall timeout only: during rendering, progress means the frame counter advanced;
        // elsewhere, the stage/message/updatedAt must change. Never a fixed total deadline.
        const heartbeat = String(job.heartbeatAt ?? job.updatedAt ?? '');
        const progressKey = job.status === 'running' && phase === 'rendering'
          ? `rendering:${phase}:${frame}/${totalFrames ?? '?'}:${heartbeat}`
          : `${job.status}:${phase}:${pct}:${heartbeat}:${String(job.updatedAt ?? '')}:${msg}`;
        if (progressKey !== lastProgressKey) {
          lastProgressKey = progressKey;
          lastProgressAt = Date.now();
        }
        const stalledMs = Date.now() - lastProgressAt;
        if (job.status !== 'completed' && job.status !== 'failed' && job.status !== 'cancelled' && stalledMs > EXPORT_STALL_TIMEOUT_MS) {
          let cleanupError = '';
          try {
            const cancelRes = await safeReadJson(await fetch(
              resolveApiUrl(`/api/studio/render-mp4/cancel/${encodeURIComponent(jobId)}`),
              { method: 'POST' },
            ));
            if (!cancelRes.ok) cleanupError = ` Hủy cleanup cũng lỗi: ${cancelRes.errorMessage || 'HTTP failure'}.`;
          } catch (cancelErr: any) {
            console.error('Không gửi được yêu cầu cancel sau stall:', cancelErr);
            cleanupError = ` Không gửi được cancel cleanup: ${cancelErr?.message || String(cancelErr)}.`;
          }
          throw new Error(
            `Tiến trình xuất MP4 bị treo ${Math.round(stalledMs / 1000)}s ở pha ${phase} không có heartbeat mới ` +
            `(frame ${frame}/${totalFrames ?? '?'}${job.beatId ? ` · ${job.beatId}` : ''}).` + cleanupError
          );
        }

        setExportProgress({
          percent: pct,
          message: msg,
          stage,
          phase,
          frame,
          totalFrames,
          beatId: job.beatId ? String(job.beatId) : null,
          currentFps: typeof job.currentFps === 'number' && Number.isFinite(job.currentFps) ? job.currentFps : null,
          etaSec: typeof job.etaSec === 'number' && Number.isFinite(job.etaSec) ? job.etaSec : null,
          elapsedSec: typeof job.elapsedSec === 'number' && Number.isFinite(job.elapsedSec) ? job.elapsedSec : null,
          renderElapsedSec: typeof job.renderElapsedSec === 'number' && Number.isFinite(job.renderElapsedSec) ? job.renderElapsedSec : null,
          heartbeatAt: typeof job.heartbeatAt === 'number' && Number.isFinite(job.heartbeatAt) ? job.heartbeatAt : null,
          audioCompletedBeats: typeof job.audioCompletedBeats === 'number' ? job.audioCompletedBeats : null,
          audioTotalBeats: typeof job.audioTotalBeats === 'number' ? job.audioTotalBeats : null,
          captureMode: job.captureMode ? String(job.captureMode) : null,
        });
        setStatusMsg(`[${pct}%] ${msg}`);

        if (job.status === 'completed') {
          finalJob = job;
          break;
        }
        if (job.status === 'cancelled') {
          setStatusMsg(job.message || 'Đã hủy tác vụ xuất MP4.');
          return;
        }
        if (job.status === 'failed') {
          throw new Error(job.error || job.message || 'Render thất bại');
        }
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
        `Xuất MP4 ${presetDims.label} thành công (${finalJob.durationSec}s · ${finalJob.width}×${finalJob.height}@${finalJob.fps}fps · QA: ${finalJob.qa?.passed ? 'ĐẠT' : 'CẢNH BÁO'
        })!`
      );
    } catch (err: any) {
      setStatusMsg(`Lỗi xuất MP4: ${err?.message || String(err)}`);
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
      setStatusMsg(`Lỗi tải xuống MP4: ${err?.message || String(err)}`);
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
      aud.play().catch(() => { });
    }

    const tick = () => {
      let elapsed: number;
      if (aud && storyboard.audioUrl && aud.ended) {
        elapsed = total;
      } else if (aud && storyboard.audioUrl && !aud.paused) {
        elapsed = aud.currentTime;
      } else {
        elapsed = playStartOffsetRef.current + (performance.now() - playStartWallRef.current) / 1000;
      }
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

  useEffect(() => {
    if (audioRef.current) audioRef.current.volume = Math.max(0, Math.min(1, previewVolume));
  }, [previewVolume, storyboard?.audioUrl]);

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
        <audio
          ref={audioRef}
          src={resolveApiUrl(storyboard.audioUrl)}
          preload="auto"
          onEnded={() => {
            const totalEnd = Math.max(0.5, storyboard.totalDurationSec || 10);
            setCurrentTime(totalEnd);
            if (runtimeRef.current) {
              setDebugState(runtimeRef.current.seekAndRender(totalEnd));
            }
            setIsPlaying(false);
          }}
        />
      )}

      {(storyboard as any)?.ttsEngineUsed &&
        (storyboard as any)?.ttsEngineUsed !== 'edge_tts_neural' && (
        <div className="xl:col-span-12 rounded-xl bg-amber-950/50 border border-amber-400/60 p-3 text-xs text-amber-100 flex items-start gap-2">
          <AlertTriangle className="w-4 h-4 text-amber-300 shrink-0 mt-0.5" />
          <div>
            <span className="font-extrabold">
              Cảnh báo giọng đọc dự phòng ({(storyboard as any)?.ttsEngineUsed}):{' '}
            </span>
            <span>
              {(storyboard as any)?.ttsFallbackReason ||
                'Edge-TTS Neural gặp lỗi mạng hoặc rate-limit nên hệ thống tạm dùng giọng macOS Linh. Hãy kiểm tra mạng và bấm Build Preview lại để dùng giọng Edge-TTS Neural chất lượng cao.'}
            </span>
          </div>
        </div>
      )}

      {/* Unified Master Studio controls, samples, import, and preview actions */}
      <section className="xl:col-span-7 space-y-4">
        <div className="bg-[#191626] border border-[#2f2746] rounded-2xl p-5 space-y-4 shadow-xl">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Box className="w-5 h-5 text-amber-400" />
              <div>
                <h2 className="text-sm font-extrabold text-white">
                  Master Studio Engine · WebGL 2.5D/3D Cinematic
                </h2>
                <p className="text-[11px] text-[#b8aed0]">
                  5 Topology · 15 Họa tiết · Đùn khối `extrude_svg` · 5 Modifier vật lý · Khóa 60%+ góc máy 3D
                </p>
              </div>
            </div>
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
                  className={`text-left p-2.5 rounded-xl border transition ${activeDemoId === d.id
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

          {/* Script prompt helper */}
          <div className="space-y-2">
            <div className="flex items-center justify-between gap-2">
              <label className="text-xs font-bold text-white">Ý tưởng / Kịch bản bất kỳ</label>
              <button
                type="button"
                data-testid="btn-copy-v7-prompt"
                onClick={handleCopyPrompt}
                className="px-3 py-1.5 rounded-lg bg-amber-400 hover:bg-amber-300 text-slate-950 font-extrabold text-xs flex items-center gap-1.5 transition"
              >
                {copiedPrompt ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
                {copiedPrompt ? 'Đã Copy Prompt!' : 'Copy Prompt Chuẩn (0đ)'}
              </button>
            </div>
            <textarea
              rows={3}
              value={scriptText}
              onChange={(e) => {
                const nextText = e.target.value;
                const changedFromLoadedStoryboard = Boolean(storyboard)
                  && nextText.trim() !== buildScriptTextFromV7Storyboard(storyboard!).trim();
                setScriptText(nextText);
                setScriptTextDirty(changedFromLoadedStoryboard);
                setActiveDemoId(null);
                if (changedFromLoadedStoryboard) {
                  setStatusMsg('Kịch bản text đã đổi nhưng storyboard preview vẫn là bản cũ. Ô này chỉ tạo prompt; hãy tạo JSON bằng LLM rồi dán vào Import JSON và nhấn “Nhập JSON”.');
                }
              }}
              className="w-full rounded-xl bg-[#110f1a] border border-[#342c4e] p-3 text-xs text-[#f4eee5] focus:outline-none focus:border-amber-400"
              placeholder="Nhập bất kỳ chủ đề nào (khoa học, đại dương, hẻm phố, y học, vũ trụ, lịch sử)..."
            />
            <p className="text-[10px] text-[#aaa0bf]">
              Ô này chỉ dùng để tạo prompt. Ứng dụng chưa tự chuyển văn bản thành storyboard; hãy tạo JSON bằng LLM rồi dán vào Import JSON.
            </p>
          </div>

          {/* One universal JSON import field */}
          <div className="bg-[#120f1e] border border-[#372d58] rounded-xl p-3.5 space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-bold text-indigo-200 flex items-center gap-1.5">
                <FileJson className="w-3.5 h-3.5 text-amber-300" />
                Import JSON (nhận UniversalShortsV1, storyboard cũ và JSON AI ngoài)
              </span>
              <div className="flex items-center gap-1.5">
                <button
                  type="button"
                  data-testid="btn-copy-prompt-standard-v7"
                  onClick={handleCopyPrompt}
                  className="px-2.5 py-1.5 rounded-lg bg-amber-400/15 hover:bg-amber-400/25 border border-amber-400/45 text-amber-200 font-bold text-xs flex items-center gap-1.5 transition"
                >
                  {copiedPrompt ? <Check className="w-3.5 h-3.5 text-emerald-300" /> : <Copy className="w-3.5 h-3.5" />}
                  {copiedPrompt ? 'Đã Copy!' : 'Copy Prompt Chuẩn'}
                </button>
                <button
                  type="button"
                  data-testid="btn-import-v7-json"
                  disabled={isBusy}
                  onClick={handleImportV7Json}
                  className="px-3 py-1.5 rounded-lg bg-indigo-500 hover:bg-indigo-400 disabled:opacity-50 text-white font-extrabold text-xs flex items-center gap-1.5"
                >
                  <Sparkles className="w-3.5 h-3.5" />
                  Nhập JSON
                </button>
              </div>
            </div>

            {/* Import options; TTS and scene compilation run as Build Preview stages. */}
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
                <span>Biên dịch cảnh và đạo cụ bằng Gemini khi Build Preview</span>
              </label>
            </div>
            <textarea
              rows={6}
              value={pastedJson}
              onChange={(e) => setPastedJson(e.target.value)}
              className="w-full rounded-lg bg-[#191529] border border-[#362c54] p-2.5 text-[11px] font-mono text-[#e9e3f8] focus:outline-none focus:border-indigo-400"
              placeholder="Dán JSON Universal, storyboard V6/V7 cũ hoặc JSON do Gemini / ChatGPT / Claude tạo vào đây..."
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
                  <span>{normalization.summary || `Đã nạp ${normalization.outputBeatCount ?? storyboard?.beats.length ?? 0} cảnh vào Master Studio`}</span>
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
              Build Preview
            </button>
            <button
              type="button"
              data-testid="btn-v7-synthesize-audio"
              disabled={isBusy || !storyboard}
              onClick={handleSynthesizeAudio}
              className="flex-1 min-w-[180px] py-2.5 px-4 rounded-xl bg-[#272040] hover:bg-[#352b57] disabled:opacity-50 border border-[#4e3f7d] text-white font-extrabold text-xs flex items-center justify-center gap-2 transition"
            >
              <Volume2 className="w-4 h-4 text-amber-300" />
              Tạo Giọng Đọc + SFX
            </button>
            <button
              type="button"
              data-testid="btn-v7-render-preview-mp4"
              disabled={isBusy || !storyboard}
              onClick={() => void handleRenderMp4V7('preview')}
              title="Render nhanh bản xem trước 540×960@15fps"
              className="flex-1 min-w-[190px] py-2.5 px-4 rounded-xl bg-[#272040] hover:bg-[#352b57] disabled:opacity-50 border border-[#4e3f7d] text-white font-extrabold text-xs flex items-center justify-center gap-2 transition"
            >
              <Film className="w-4 h-4 text-sky-300" />
              Preview 540×960@15fps
            </button>
            <button
              type="button"
              data-testid="btn-v7-render-mp4"
              disabled={isBusy || !storyboard}
              onClick={() => void handleRenderMp4V7('final')}
              title="Render bản cuối 1080×1920@30fps"
              className="flex-1 min-w-[200px] py-2.5 px-4 rounded-xl bg-gradient-to-r from-amber-400 to-orange-500 hover:brightness-110 disabled:opacity-50 text-slate-950 font-extrabold text-xs flex items-center justify-center gap-2 shadow-lg transition"
            >
              <Film className="w-4 h-4" />
              Final 1080×1920@30fps
            </button>
          </div>

          <label className="flex items-start gap-2 text-[11px] text-[#cfc5e0] cursor-pointer select-none">
            <input
              type="checkbox"
              checked={allowPartialTtsFallback}
              disabled={isBusy}
              onChange={(e) => setAllowPartialTtsFallback(e.target.checked)}
              className="mt-0.5 accent-amber-400"
              data-testid="chk-v7-partial-tts-fallback"
            />
            <span>
              Cho phép thay <b>chỉ beat lỗi</b> bằng giọng macOS dự phòng (giữ nguyên các beat Edge-TTS Neural đã thành công). Mặc định tắt: hệ thống báo rõ beat lỗi và cache beat tốt để bấm lại chỉ chạy tiếp beat lỗi.
            </span>
          </label>

          {previewProgress && (
            <div className="bg-[#120f1e] border border-sky-400/40 rounded-xl p-3 space-y-2 text-xs font-mono" aria-live="polite" data-testid="v7-preview-pipeline-progress">
              <div className="flex items-center justify-between gap-2 text-sky-100">
                <span className="font-bold">{previewProgress.step}</span>
                <span className="font-extrabold text-amber-200">{previewProgress.percent}%</span>
              </div>
              <div className="w-full h-2 rounded-full bg-[#2a2340] overflow-hidden">
                <div className="h-full bg-gradient-to-r from-sky-400 to-amber-300 transition-all duration-300" style={{ width: `${previewProgress.percent}%` }} />
              </div>
              <div className="text-[10px] text-[#cfc5e0]">
                {previewProgress.beatsDone}/{previewProgress.totalBeats} beats · {previewProgress.message}
              </div>
            </div>
          )}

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
                          audioUrl: undefined,
                          audioSpeechHash: undefined,
                          beats: current.beats.map((item, beatIndex) => beatIndex === index
                            ? {
                              ...item,
                              speech: {
                                ...item.speech,
                                text,
                                audioDurationSec: undefined,
                                actualDurationSec: undefined,
                              },
                            }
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
                  className={`px-2 py-0.5 rounded-full border ${shotVariety.passed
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
              <div
                data-testid="v7-export-progress-detail"
                className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[10px] text-[#cfc5e0]"
              >
                {exportProgress.phase ? (
                  <span className="text-sky-200">Pha: {EXPORT_PHASE_LABELS[exportProgress.phase] || exportProgress.phase}</span>
                ) : null}
                {typeof exportProgress.audioTotalBeats === 'number' && exportProgress.audioTotalBeats > 0 ? (
                  <span>Audio {exportProgress.audioCompletedBeats ?? 0}/{exportProgress.audioTotalBeats} beat</span>
                ) : null}
                {exportProgress.totalFrames ? (
                  <span>
                    Frame <b className="text-amber-200">{exportProgress.frame ?? 0}/{exportProgress.totalFrames}</b>
                  </span>
                ) : null}
                {exportProgress.beatId ? (
                  <span>Beat <b className="text-sky-300">{exportProgress.beatId}</b></span>
                ) : null}
                {typeof exportProgress.currentFps === 'number' ? (
                  <span>{exportProgress.currentFps.toFixed(2)} fps</span>
                ) : null}
                {typeof exportProgress.etaSec === 'number' ? (
                  <span>ETA ~{Math.max(0, Math.ceil(exportProgress.etaSec))}s</span>
                ) : null}
                {typeof exportProgress.elapsedSec === 'number' ? (
                  <span>đã capture {formatClock(exportProgress.elapsedSec)}</span>
                ) : null}
                {exportProgress.captureMode ? (
                  <span className="text-[#9d93b8]">{exportProgress.captureMode}</span>
                ) : null}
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
              disabled={!storyboard?.audioUrl}
              title={storyboard?.audioUrl ? 'Play preview có âm thanh' : 'Build Preview để tạo giọng đọc trước'}
              className="p-2 rounded-xl bg-amber-400 hover:bg-amber-300 disabled:opacity-40 text-slate-950 font-bold"
            >
              {isPlaying ? <Pause className="w-4 h-4" /> : <Play className="w-4 h-4" />}
            </button>
            <div className="flex-1 flex items-center gap-3">
              <input
                type="range"
                min={0}
                max={totalDur}
                step={0.033}
                value={Math.min(currentTime, totalDur)}
                onChange={(e) => handleScrub(Number(e.target.value))}
                className="flex-1 accent-amber-400"
                aria-label="Tua timeline preview"
              />
              <div className="flex items-center gap-1.5" title="Âm lượng xem trước">
                <Volume2 className="w-3.5 h-3.5 text-sky-300" />
                <input
                  type="range"
                  min={0}
                  max={1}
                  step={0.01}
                  value={previewVolume}
                  onChange={(e) => setPreviewVolume(Number(e.target.value))}
                  className="w-16 accent-sky-400"
                  aria-label="Âm lượng preview"
                />
              </div>
            </div>
            <span className="text-[11px] font-mono text-[#d4cbe8] w-20 text-right">
              {formatClock(currentTime)} / {formatClock(totalDur)}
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
