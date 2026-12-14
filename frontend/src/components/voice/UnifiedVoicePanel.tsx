import React, { useEffect, useRef, useState } from 'react';
import { Check, Loader2, Play, Save, Sparkles, Volume2 } from 'lucide-react';
import { safeReadJson } from '../../utils/safeFetch';

export interface UnifiedVoicePersona {
  personaId?: string;
  voiceId: string;
  rate: string;
  pitch: string;
  label: string;
  eqPreset?: string;
  pitchFactor?: number;
}

export interface UnifiedVoiceConfig {
  provider: 'edge_tts_expressive' | 'elevenlabs_v3';
  defaultPersonaId: string;
  defaultVoiceId: string;
  elevenApiKey?: string | null;
  elevenBaseUrl: string;
  elevenModelId: string;
  stabilityMode: 'creative' | 'natural' | 'robust';
  postSpeed: number;
  smartTrimSilence: boolean;
  autoProsodyTags: boolean;
  dramaticPacing: boolean;
}

interface UnifiedVoicePanelProps {
  onConfigSynced?: (cfg: UnifiedVoiceConfig, activePersona: UnifiedVoicePersona | null) => void;
  onInsertEmotionTag?: (tag: string) => void;
  sampleText?: string;
  compact?: boolean;
}

const DEFAULT_CONFIG: UnifiedVoiceConfig = {
  provider: 'edge_tts_expressive',
  defaultPersonaId: 'adam_viral_free',
  defaultVoiceId: 'vi-VN-NamMinhNeural',
  elevenApiKey: '',
  elevenBaseUrl: 'https://api.elevenlabs.io',
  elevenModelId: 'eleven_v3',
  stabilityMode: 'creative',
  postSpeed: 1.18,
  smartTrimSilence: true,
  autoProsodyTags: true,
  dramaticPacing: true,
};

export const UnifiedVoicePanel: React.FC<UnifiedVoicePanelProps> = ({
  onConfigSynced,
  onInsertEmotionTag,
  sampleText,
  compact = false,
}) => {
  const [config, setConfig] = useState<UnifiedVoiceConfig>(DEFAULT_CONFIG);
  const [personas, setPersonas] = useState<UnifiedVoicePersona[]>([]);
  const [emotionTags, setEmotionTags] = useState<Record<string, string>>({});
  const [saving, setSaving] = useState(false);
  const [savedOk, setSavedOk] = useState(false);
  const [previewing, setPreviewing] = useState(false);
  const [previewInfo, setPreviewInfo] = useState<string | null>(null);
  const [errMsg, setErrMsg] = useState<string | null>(null);
  const audioRef = useRef<HTMLAudioElement | null>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const resp = await fetch('/api/v1/voice/personas');
        const res = await safeReadJson<{
          personas?: UnifiedVoicePersona[];
          emotionTags?: Record<string, string>;
          config?: UnifiedVoiceConfig;
        }>(resp);
        if (cancelled || !res.ok || !res.data) return;
        const pList = res.data.personas || [];
        const cfg = { ...DEFAULT_CONFIG, ...(res.data.config || {}) };
        setPersonas(pList);
        setEmotionTags(res.data.emotionTags || {});
        setConfig(cfg);
        const activeP = pList.find((p) => p.personaId === cfg.defaultPersonaId) || pList[0] || null;
        onConfigSynced?.(cfg, activeP);
      } catch {
        // Non-blocking fallback
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  const activePersona =
    personas.find((p) => p.personaId === config.defaultPersonaId) || personas[0] || null;

  const updateField = <K extends keyof UnifiedVoiceConfig>(key: K, val: UnifiedVoiceConfig[K]) => {
    setConfig((prev) => {
      const next = { ...prev, [key]: val };
      if (key === 'defaultPersonaId') {
        const matched = personas.find((p) => p.personaId === val);
        if (matched?.voiceId) next.defaultVoiceId = matched.voiceId;
      }
      const nextP = personas.find((p) => p.personaId === next.defaultPersonaId) || activePersona;
      onConfigSynced?.(next, nextP);
      return next;
    });
    setSavedOk(false);
  };

  const handleSaveGlobal = async () => {
    setSaving(true);
    setErrMsg(null);
    try {
      const resp = await fetch('/api/v1/voice/config', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(config),
      });
      const res = await safeReadJson<UnifiedVoiceConfig>(resp);
      if (!res.ok || !res.data) throw new Error(res.errorMessage || 'Không thể lưu cấu hình giọng chung.');
      const saved = res.data;
      setConfig({ ...DEFAULT_CONFIG, ...saved });
      const matched = personas.find((p) => p.personaId === saved.defaultPersonaId) || activePersona;
      onConfigSynced?.(saved, matched);
      setSavedOk(true);
      window.setTimeout(() => setSavedOk(false), 2400);
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : 'Không thể lưu cấu hình giọng chung.');
    } finally {
      setSaving(false);
    }
  };

  const handlePreviewVoice = async () => {
    setPreviewing(true);
    setErrMsg(null);
    setPreviewInfo(null);
    try {
      const resp = await fetch('/api/v1/voice/preview', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          text:
            sampleText ||
            'Xin chào! Đây là giọng đọc hợp nhất Unified Voice dùng chung cho cả Threads Studio và 2.5D Story Studio.',
          personaId: config.defaultPersonaId,
          voiceId: config.defaultVoiceId,
          config,
        }),
      });
      const res = await safeReadJson<{
        audioUrl: string;
        durationMs: number;
        engineUsed: string;
        maxDb?: number;
        audible?: boolean;
      }>(resp);
      if (!res.ok || !res.data) throw new Error(res.errorMessage || 'Lỗi nghe thử giọng.');
      const data = res.data;
      setPreviewInfo(
        `${data.engineUsed} · ${(data.durationMs / 1000).toFixed(1)}s · Peak ${data.maxDb ?? -6} dB ${
          data.audible ? '✓' : '⚠'
        }`
      );
      if (audioRef.current) {
        audioRef.current.pause();
      }
      const aud = new Audio(`${data.audioUrl}?t=${Date.now()}`);
      audioRef.current = aud;
      await aud.play().catch(() => undefined);
    } catch (err) {
      setErrMsg(err instanceof Error ? err.message : 'Lỗi nghe thử giọng.');
    } finally {
      setPreviewing(false);
    }
  };

  const tagEntries = Object.entries(emotionTags).slice(0, 15);

  return (
    <div
      data-testid="unified-voice-panel"
      className="bg-[#131020] border border-[#3a305c] rounded-xl p-3.5 space-y-2.5 text-xs"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-1.5 font-bold text-[#ffd08a]">
          <Volume2 className="w-4 h-4 text-[#ffae4a]" />
          <span>Unified Voice Engine (Đồng bộ Threads ↔ 2.5D)</span>
        </div>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => void handlePreviewVoice()}
            disabled={previewing}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-[#251f38] hover:bg-[#342c4f] border border-[#4a3e73] text-[#9be8ff] font-bold text-[11px] disabled:opacity-50"
          >
            {previewing ? <Loader2 className="w-3 h-3 animate-spin" /> : <Play className="w-3 h-3" />}
            Nghe thử
          </button>
          <button
            type="button"
            onClick={() => void handleSaveGlobal()}
            disabled={saving}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-[#ffae4a]/20 hover:bg-[#ffae4a]/30 border border-[#ffae4a]/50 text-[#ffd08a] font-bold text-[11px] disabled:opacity-50"
          >
            {savedOk ? <Check className="w-3 h-3 text-[#7ef4c2]" /> : <Save className="w-3 h-3" />}
            {saving ? 'Đang lưu...' : savedOk ? 'Đã đồng bộ!' : 'Lưu đồng bộ'}
          </button>
        </div>
      </div>

      <div className={`grid ${compact ? 'grid-cols-1' : 'grid-cols-1 sm:grid-cols-2'} gap-2`}>
        <div className="space-y-1">
          <label className="text-[10px] text-[#b8aed0] font-semibold">Nhà cung cấp giọng (Dual-Provider):</label>
          <select
            value={config.provider}
            onChange={(e) =>
              updateField('provider', e.target.value as 'edge_tts_expressive' | 'elevenlabs_v3')
            }
            className="w-full rounded-lg bg-[#1d182e] border border-[#352d50] px-2.5 py-1.5 text-white text-[11px]"
          >
            <option value="edge_tts_expressive">⚡ Edge-TTS Expressive (Miễn phí 0đ · Liền hơi)</option>
            <option value="elevenlabs_v3">🔥 ElevenLabs v3 / GenMax Proxy</option>
          </select>
        </div>

        <div className="space-y-1">
          <label className="text-[10px] text-[#b8aed0] font-semibold">
            Chọn Persona ({personas.length || 12} giọng chuẩn):
          </label>
          <select
            value={config.defaultPersonaId}
            onChange={(e) => updateField('defaultPersonaId', e.target.value)}
            className="w-full rounded-lg bg-[#1d182e] border border-[#352d50] px-2.5 py-1.5 text-white text-[11px]"
          >
            {personas.length > 0 ? (
              personas.map((p) => (
                <option key={p.personaId || p.label} value={p.personaId || p.voiceId}>
                  {p.label}
                </option>
              ))
            ) : (
              <>
                <option value="adam_viral_free">🔥 Adam Biểu Cảm (Free EQ)</option>
                <option value="male_chill">Nam Minh · Kể chuyện (Nam)</option>
                <option value="female_storyteller">Hoài Mỹ · Kể chuyện (Nữ)</option>
              </>
            )}
          </select>
        </div>
      </div>

      {config.provider === 'elevenlabs_v3' && (
        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 pt-0.5">
          <input
            type="password"
            value={config.elevenApiKey || ''}
            onChange={(e) => updateField('elevenApiKey', e.target.value)}
            placeholder="ElevenLabs / GenMax API Key"
            className="rounded-lg bg-[#1d182e] border border-[#352d50] px-2.5 py-1.5 text-white text-[11px]"
          />
          <input
            type="text"
            value={config.elevenBaseUrl || 'https://api.elevenlabs.io'}
            onChange={(e) => updateField('elevenBaseUrl', e.target.value)}
            placeholder="Base URL (https://api.elevenlabs.io)"
            className="rounded-lg bg-[#1d182e] border border-[#352d50] px-2.5 py-1.5 text-white text-[11px]"
          />
        </div>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2 pt-0.5">
        <label className="flex items-center gap-2 text-[11px] text-[#cfc6e2]">
          <span>Tốc độ đọc:</span>
          <input
            type="range"
            min={0.85}
            max={1.35}
            step={0.02}
            value={config.postSpeed}
            onChange={(e) => updateField('postSpeed', Number(e.target.value))}
            className="w-24 accent-[#ffae4a]"
          />
          <span className="font-mono text-[#ffd08a] font-bold">{config.postSpeed.toFixed(2)}x</span>
        </label>
        <label className="inline-flex items-center gap-1.5 text-[11px] text-[#cfc6e2] cursor-pointer">
          <input
            type="checkbox"
            checked={config.smartTrimSilence}
            onChange={(e) => updateField('smartTrimSilence', e.target.checked)}
            className="accent-[#ffae4a]"
          />
          Cắt khoảng lặng thông minh
        </label>
      </div>

      {onInsertEmotionTag && tagEntries.length > 0 && (
        <div className="space-y-1 pt-1 border-t border-[#2d2546]">
          <div className="text-[10px] text-[#b8aed0] font-semibold flex items-center gap-1">
            <Sparkles className="w-3 h-3 text-[#ffb5f4]" />
            Chèn nhanh Emotion Audio Tags (15 sắc thái):
          </div>
          <div className="flex flex-wrap gap-1">
            {tagEntries.map(([tag, desc]) => (
              <button
                key={tag}
                type="button"
                onClick={() => onInsertEmotionTag(`[${tag}] `)}
                title={desc}
                className="px-1.5 py-0.5 rounded bg-[#231d36] hover:bg-[#352b54] border border-[#3f3463] text-[10px] font-mono text-[#d9cff7] transition"
              >
                [{tag}]
              </button>
            ))}
          </div>
        </div>
      )}

      {previewInfo && (
        <div className="text-[10px] font-mono text-[#7ef4c2] bg-[#122a25] border border-[#246656] rounded-lg px-2.5 py-1">
          🔊 {previewInfo}
        </div>
      )}
      {errMsg && (
        <div className="text-[10px] text-rose-300 bg-rose-950/40 border border-rose-500/40 rounded-lg px-2.5 py-1">
          {errMsg}
        </div>
      )}
    </div>
  );
};
