import React, { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Header } from '../components/layout/Header';
import { UnifiedVoicePanel } from '../components/voice/UnifiedVoicePanel';
import {
  ArrowRight,
  CheckCircle2,
  Clock,
  Download,
  Film,
  HardDrive,
  Link2,
  Loader2,
  MessageSquare,
  Play,
  RefreshCw,
  Save,
  Tag,
  Trash2,
  Video,
  Volume2,
  X,
} from 'lucide-react';
import {
  DEFAULT_WATERMARK,
  downloadVideoViaBlob,
  resolveApiUrl,
  safeReadJson,
  type WatermarkConfig,
  type WatermarkPosition,
  type WatermarkStyle,
} from '../utils/safeFetch';

interface VideoItem {
  id: string;
  filename: string;
  title: string;
  source: 'story_25d' | 'threads';
  videoUrl: string;
  previewUrl?: string;
  downloadUrl?: string;
  sizeMb: number;
  createdAt: string;
  durationSec?: number | null;
}

interface DashboardStats {
  totalVideos: number;
  story25dCount: number;
  threadsCount: number;
  stickerCount: number;
  backgroundCount: number;
  bgmCount: number;
  backendStatus: 'online' | 'offline';
  ttsEngine: string;
}

type SourceFilter = 'all' | 'story_25d' | 'threads';

function formatVietnameseDateTime(iso: string): string {
  try {
    return new Date(iso).toLocaleString('vi-VN', {
      day: '2-digit',
      month: '2-digit',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    });
  } catch {
    return iso;
  }
}

export const DashboardPage: React.FC = () => {
  const navigate = useNavigate();

  const [quickThreadsUrl, setQuickThreadsUrl] = useState('');
  const [stats, setStats] = useState<DashboardStats>({
    totalVideos: 0,
    story25dCount: 0,
    threadsCount: 0,
    stickerCount: 0,
    backgroundCount: 0,
    bgmCount: 0,
    backendStatus: 'online',
    ttsEngine: 'Edge-TTS Neural',
  });
  const [videos, setVideos] = useState<VideoItem[]>([]);
  const [filterSource, setFilterSource] = useState<SourceFilter>('all');
  const [loading, setLoading] = useState(true);
  const [backendOffline, setBackendOffline] = useState(false);

  const [previewVideo, setPreviewVideo] = useState<VideoItem | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<VideoItem | null>(null);
  const [isDeleting, setIsDeleting] = useState(false);

  // V5 Channel Watermark Config synced with `/api/v1/threads/watermark`
  const [watermark, setWatermark] = useState<WatermarkConfig>(DEFAULT_WATERMARK);
  const [savingWatermark, setSavingWatermark] = useState(false);
  const [watermarkSavedMsg, setWatermarkSavedMsg] = useState<string | null>(null);
  const [watermarkErr, setWatermarkErr] = useState<string | null>(null);

  const loadSummary = async () => {
    setLoading(true);
    try {
      const resp = await fetch('/api/v1/dashboard/summary');
      const res = await safeReadJson(resp);
      if (!res.ok || !res.data) throw new Error(res.errorMessage || 'Dashboard API unavailable');
      setStats(res.data.stats);
      setVideos(res.data.videos || []);
      setBackendOffline(false);
    } catch {
      setBackendOffline(true);
    } finally {
      setLoading(false);
    }
  };

  const loadWatermark = async () => {
    try {
      const resp = await fetch('/api/v1/threads/watermark');
      const res = await safeReadJson<WatermarkConfig>(resp);
      if (res.ok && res.data) {
        setWatermark(res.data);
      }
    } catch {
      // Keep default
    }
  };

  const handleSaveWatermark = async () => {
    setSavingWatermark(true);
    setWatermarkErr(null);
    setWatermarkSavedMsg(null);
    try {
      const resp = await fetch('/api/v1/threads/watermark', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(watermark),
      });
      const res = await safeReadJson<WatermarkConfig>(resp);
      if (!res.ok || !res.data) throw new Error(res.errorMessage || 'Lưu Watermark thất bại');
      setWatermark(res.data);
      try {
        localStorage.setItem('ytber_channel_watermark', JSON.stringify(res.data));
      } catch {
        // Ignore storage quota errors
      }
      setWatermarkSavedMsg('Đã lưu! Tự động đồng bộ lên 2.5D Studio & Threads Studio.');
      window.setTimeout(() => setWatermarkSavedMsg(null), 2600);
    } catch (err: any) {
      setWatermarkErr(err?.message || 'Không thể lưu cấu hình Watermark.');
    } finally {
      setSavingWatermark(false);
    }
  };

  useEffect(() => {
    loadSummary();
    loadWatermark();
  }, []);

  const handleQuickThreadsLaunch = (e: React.FormEvent) => {
    e.preventDefault();
    const cleaned = quickThreadsUrl.trim();
    if (cleaned) {
      navigate(`/threads-studio?url=${encodeURIComponent(cleaned)}`);
    } else {
      navigate('/threads-studio');
    }
  };

  const handleConfirmDelete = async () => {
    if (!deleteTarget) return;
    setIsDeleting(true);
    try {
      const resp = await fetch(
        `/api/v1/dashboard/videos/${encodeURIComponent(deleteTarget.filename)}`,
        { method: 'DELETE' }
      );
      if (resp.ok) {
        if (previewVideo?.filename === deleteTarget.filename) {
          setPreviewVideo(null);
        }
        setDeleteTarget(null);
        await loadSummary();
      }
    } finally {
      setIsDeleting(false);
    }
  };

  const filteredVideos = useMemo(() => {
    if (filterSource === 'all') return videos;
    return videos.filter((v) => v.source === filterSource);
  }, [videos, filterSource]);

  return (
    <div className="min-h-screen bg-[#0b0c12] text-gray-100 flex flex-col relative overflow-x-hidden">
      {/* Subtle Ambient Background Glow */}
      <div className="pointer-events-none fixed inset-0 overflow-hidden">
        <div className="absolute -top-40 left-1/4 w-[520px] h-[520px] rounded-full bg-indigo-600/12 blur-[140px]" />
        <div className="absolute top-20 right-1/6 w-[460px] h-[460px] rounded-full bg-fuchsia-600/10 blur-[140px]" />
      </div>

      <Header />

      <main className="relative z-10 max-w-7xl w-full mx-auto px-4 sm:px-6 py-6 space-y-6 flex-1">
        {/* Khối 1 — 2 Thẻ Studio Chính */}
        <section className="grid grid-cols-1 md:grid-cols-2 gap-5" aria-label="Studio chính">
          {/* Card 1: 2.5D Story Studio */}
          <div className="group rounded-2xl bg-white/[0.03] border border-white/10 hover:border-amber-400/45 p-5 sm:p-6 transition flex flex-col justify-between gap-4">
            <div className="flex items-start justify-between gap-3">
              <div className="space-y-1.5">
                <div className="flex items-center gap-2">
                  <div className="w-9 h-9 rounded-xl bg-amber-400/15 border border-amber-400/35 flex items-center justify-center text-amber-300">
                    <Film className="w-4 h-4" />
                  </div>
                  <h2 className="text-lg sm:text-xl font-extrabold text-white group-hover:text-amber-200 transition">
                    2.5D Story Studio
                  </h2>
                </div>
                <p className="text-xs sm:text-sm text-gray-400">
                  Dựng phim hoạt hình 2.5D từ kịch bản hoặc JSON V3/V2 với đạo cụ SVG tự do và lip-sync chuẩn.
                </p>
              </div>
              <span className="shrink-0 text-[10px] font-mono text-amber-300 bg-amber-500/10 border border-amber-400/25 px-2 py-0.5 rounded-full">
                Engine V3
              </span>
            </div>

            <div className="flex items-center justify-between pt-3 border-t border-white/10">
              <span className="text-xs text-gray-500">{stats.story25dCount} video đã xuất</span>
              <Link
                to="/studio-25d"
                className="inline-flex items-center gap-1.5 bg-gradient-to-r from-amber-400 to-orange-500 hover:brightness-110 text-slate-950 text-xs sm:text-sm font-extrabold px-4 py-2 rounded-xl shadow transition"
              >
                Mở 2.5D Studio
                <ArrowRight className="w-4 h-4" />
              </Link>
            </div>
          </div>

          {/* Card 2: Threads Reader Studio */}
          <div className="group rounded-2xl bg-white/[0.03] border border-white/10 hover:border-fuchsia-400/45 p-5 sm:p-6 transition flex flex-col justify-between gap-4">
            <div className="space-y-3">
              <div className="flex items-start justify-between gap-3">
                <div className="space-y-1.5">
                  <div className="flex items-center gap-2">
                    <div className="w-9 h-9 rounded-xl bg-fuchsia-500/15 border border-fuchsia-400/35 flex items-center justify-center text-fuchsia-300">
                      <MessageSquare className="w-4 h-4" />
                    </div>
                    <h2 className="text-lg sm:text-xl font-extrabold text-white group-hover:text-fuchsia-200 transition">
                      Threads Reader Studio
                    </h2>
                  </div>
                  <p className="text-xs sm:text-sm text-gray-400">
                    Dán link Threads, tự cào đúng bài gốc, ghép nền Minecraft Parkour, ảnh đính kèm &amp; Meme Pairs.
                  </p>
                </div>
                <span className="shrink-0 text-[10px] font-mono text-fuchsia-300 bg-fuchsia-500/10 border border-fuchsia-400/25 px-2 py-0.5 rounded-full">
                  9:16 Shorts
                </span>
              </div>

              <form onSubmit={handleQuickThreadsLaunch} className="flex gap-2">
                <div className="relative flex-1">
                  <Link2 className="w-3.5 h-3.5 text-gray-400 absolute left-3 top-1/2 -translate-y-1/2" />
                  <input
                    type="text"
                    value={quickThreadsUrl}
                    onChange={(e) => setQuickThreadsUrl(e.target.value)}
                    placeholder="Dán nhanh link Threads..."
                    className="w-full bg-[#0b0c12]/80 border border-white/15 focus:border-fuchsia-400 rounded-xl pl-8 pr-3 py-2 text-xs text-white placeholder-gray-500 outline-none"
                  />
                </div>
                <button
                  type="submit"
                  className="shrink-0 inline-flex items-center gap-1.5 bg-gradient-to-r from-indigo-500 to-fuchsia-500 hover:brightness-110 text-white text-xs font-bold px-3.5 py-2 rounded-xl transition"
                >
                  Mở ngay
                  <ArrowRight className="w-3.5 h-3.5" />
                </button>
              </form>
            </div>

            <div className="flex items-center justify-between pt-3 border-t border-white/10">
              <span className="text-xs text-gray-500">{stats.threadsCount} video đã xuất</span>
              <Link
                to="/threads-studio"
                className="text-xs font-bold text-fuchsia-300 hover:text-fuchsia-200 transition"
              >
                Vào Threads Studio →
              </Link>
            </div>
          </div>
        </section>

        {/* Khối 2 — Cài Đặt Kênh Dùng Chung (Watermark Kênh + Giọng Đọc Chung) */}
        <section
          className="grid grid-cols-1 lg:grid-cols-12 gap-5 items-stretch"
          aria-label="Cài đặt kênh dùng chung"
        >
          {/* Cột Trái: Watermark Kênh */}
          <div className="lg:col-span-6 rounded-2xl bg-white/[0.03] border border-white/10 p-5 flex flex-col justify-between gap-4">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-sm sm:text-base font-extrabold text-white flex items-center gap-2">
                <Tag className="w-4 h-4 text-cyan-400" />
                Watermark Kênh
              </h2>
              <label className="inline-flex items-center gap-2 text-xs font-bold text-gray-200 cursor-pointer">
                <input
                  type="checkbox"
                  checked={watermark.enabled}
                  onChange={(e) => setWatermark({ ...watermark, enabled: e.target.checked })}
                  className="accent-cyan-400 w-4 h-4"
                />
                {watermark.enabled ? 'Đang bật' : 'Đang tắt'}
              </label>
            </div>

            <div className="flex flex-col sm:flex-row gap-4 items-stretch flex-1">
              <div className="flex-1 space-y-3">
                <label className="space-y-1 block">
                  <span className="text-[11px] text-gray-400 font-semibold">Nội dung Watermark</span>
                  <input
                    type="text"
                    value={watermark.text}
                    onChange={(e) => setWatermark({ ...watermark, text: e.target.value })}
                    placeholder="@tenkenh..."
                    className="w-full bg-[#0b0c12]/80 border border-white/15 focus:border-cyan-400 rounded-xl px-3 py-2 text-xs text-white font-semibold outline-none"
                  />
                </label>

                <div className="grid grid-cols-2 gap-1.5">
                  {(
                    [
                      { id: 'top_left', label: '↖ Trên-Trái' },
                      { id: 'top_right', label: '↗ Trên-Phải' },
                      { id: 'bottom_left', label: '↙ Dưới-Trái' },
                      { id: 'bottom_right', label: '↘ Dưới-Phải' },
                    ] as Array<{ id: WatermarkPosition; label: string }>
                  ).map((pos) => (
                    <button
                      key={pos.id}
                      type="button"
                      onClick={() => setWatermark({ ...watermark, position: pos.id })}
                      className={`text-[11px] font-bold py-1.5 px-2 rounded-lg border transition ${
                        watermark.position === pos.id
                          ? 'bg-cyan-500/20 border-cyan-400 text-cyan-100'
                          : 'bg-[#0b0c12]/70 border-white/10 text-gray-400 hover:text-white'
                      }`}
                    >
                      {pos.label}
                    </button>
                  ))}
                </div>

                <div className="grid grid-cols-2 gap-2.5">
                  <label className="space-y-1">
                    <span className="text-[11px] text-gray-400">Kiểu</span>
                    <select
                      value={watermark.style}
                      onChange={(e) => setWatermark({ ...watermark, style: e.target.value as WatermarkStyle })}
                      className="w-full bg-[#0b0c12]/80 border border-white/15 rounded-lg px-2 py-1.5 text-xs text-white"
                    >
                      <option value="clean_shadow">Chữ bóng mờ</option>
                      <option value="glass_pill">Thẻ kính mờ</option>
                    </select>
                  </label>
                  <label className="space-y-1">
                    <span className="text-[11px] text-gray-400">Độ mờ ({Math.round(watermark.opacity * 100)}%)</span>
                    <input
                      type="range"
                      min={0.3}
                      max={1.0}
                      step={0.02}
                      value={watermark.opacity}
                      onChange={(e) => setWatermark({ ...watermark, opacity: Number(e.target.value) })}
                      className="w-full accent-cyan-400 mt-1.5"
                    />
                  </label>
                </div>

                <label className="space-y-1 block">
                  <span className="text-[11px] text-gray-400">Cỡ chữ ({watermark.fontSize}px)</span>
                  <input
                    type="range"
                    min={22}
                    max={44}
                    step={1}
                    value={watermark.fontSize}
                    onChange={(e) => setWatermark({ ...watermark, fontSize: Number(e.target.value) })}
                    className="w-full accent-cyan-400"
                  />
                </label>
              </div>

              {/* Compact 9:16 Corner Preview */}
              <div className="w-full sm:w-28 shrink-0 flex flex-col items-center justify-center">
                <div className="w-24 aspect-[9/16] rounded-xl border border-white/15 bg-gradient-to-br from-slate-800 via-indigo-950 to-slate-900 relative overflow-hidden flex items-center justify-center">
                  <div className="w-[78%] rounded bg-white/90 text-slate-900 px-1.5 py-1.5 text-[6px] font-bold text-center">
                    9:16
                  </div>
                  {watermark.enabled && watermark.text.trim() && (
                    <div
                      style={{
                        opacity: watermark.opacity,
                        fontSize: `${Math.max(7, Math.round(watermark.fontSize * 0.28))}px`,
                      }}
                      className={`absolute font-extrabold text-white max-w-[85%] truncate pointer-events-none ${
                        watermark.position === 'top_left'
                          ? 'top-2 left-1.5'
                          : watermark.position === 'top_right'
                          ? 'top-2 right-1.5'
                          : watermark.position === 'bottom_left'
                          ? 'bottom-3 left-1.5'
                          : 'bottom-3 right-2'
                      } ${
                        watermark.style === 'glass_pill'
                          ? 'bg-black/55 border border-white/25 px-1 py-0.5 rounded-full'
                          : 'drop-shadow-[0_1px_2px_rgba(0,0,0,0.95)]'
                      }`}
                    >
                      {watermark.text}
                    </div>
                  )}
                </div>
              </div>
            </div>

            <div className="flex items-center justify-between gap-2 pt-2 border-t border-white/10">
              <div className="min-w-0">
                {watermarkSavedMsg && (
                  <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-emerald-300">
                    <CheckCircle2 className="w-3.5 h-3.5" /> {watermarkSavedMsg}
                  </span>
                )}
                {watermarkErr && <span className="text-[11px] text-rose-300">{watermarkErr}</span>}
              </div>
              <button
                type="button"
                onClick={() => void handleSaveWatermark()}
                disabled={savingWatermark}
                className="inline-flex items-center gap-1.5 bg-cyan-400 hover:bg-cyan-300 text-slate-950 text-xs font-extrabold px-4 py-2 rounded-xl transition disabled:opacity-50"
              >
                {savingWatermark ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Save className="w-3.5 h-3.5" />}
                Lưu Watermark
              </button>
            </div>
          </div>

          {/* Cột Phải: Giọng Đọc Chung (Unified Voice Engine) */}
          <div className="lg:col-span-6 rounded-2xl bg-white/[0.03] border border-white/10 p-5 flex flex-col gap-3">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-sm sm:text-base font-extrabold text-white flex items-center gap-2">
                <Volume2 className="w-4 h-4 text-fuchsia-400" />
                Giọng Đọc Chung (2.5D &amp; Threads)
              </h2>
              <span className="text-[11px] text-gray-400">{stats.ttsEngine}</span>
            </div>
            <UnifiedVoicePanel compact />
          </div>
        </section>

        {/* Khối 3 — Thư Viện Video Gần Đây */}
        <section className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3 bg-white/[0.03] border border-white/10 rounded-2xl px-4 py-3">
            <div className="flex items-center gap-3">
              <h2 className="text-sm sm:text-base font-extrabold text-white flex items-center gap-2">
                <HardDrive className="w-4 h-4 text-indigo-400" />
                Video Xuất Gần Đây
              </h2>
              <span
                className={`inline-flex items-center gap-1.5 text-[11px] font-semibold px-2.5 py-0.5 rounded-full border ${
                  backendOffline
                    ? 'bg-red-500/10 border-red-400/30 text-red-300'
                    : 'bg-emerald-500/10 border-emerald-400/30 text-emerald-300'
                }`}
              >
                <span className={`w-1.5 h-1.5 rounded-full ${backendOffline ? 'bg-red-400' : 'bg-emerald-400'}`} />
                {backendOffline ? 'Offline' : 'Online'}
              </span>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {(
                [
                  { id: 'all', label: `Tất cả (${videos.length})` },
                  { id: 'story_25d', label: `2.5D (${stats.story25dCount})` },
                  { id: 'threads', label: `Threads (${stats.threadsCount})` },
                ] as const
              ).map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  onClick={() => setFilterSource(tab.id)}
                  className={`text-xs font-bold px-3.5 py-1.5 rounded-xl border transition ${
                    filterSource === tab.id
                      ? 'bg-indigo-500/25 border-indigo-400/50 text-white'
                      : 'bg-white/[0.03] border-white/10 text-gray-400 hover:text-white'
                  }`}
                >
                  {tab.label}
                </button>
              ))}

              <button
                type="button"
                onClick={loadSummary}
                disabled={loading}
                className="p-2 rounded-xl bg-white/[0.03] hover:bg-white/[0.08] border border-white/10 text-gray-300 hover:text-white transition"
                title="Làm mới danh sách"
              >
                <RefreshCw className={`w-4 h-4 ${loading ? 'animate-spin' : ''}`} />
              </button>
            </div>
          </div>

          {loading ? (
            <div className="py-16 flex justify-center">
              <Loader2 className="w-8 h-8 animate-spin text-indigo-400" />
            </div>
          ) : filteredVideos.length === 0 ? (
            <div className="rounded-3xl bg-white/[0.02] border border-dashed border-white/15 p-12 text-center space-y-3">
              <Video className="w-10 h-10 text-gray-500 mx-auto" />
              <h3 className="text-base font-bold text-gray-200">
                Chưa có video nào trong thư viện
              </h3>
              <p className="text-xs text-gray-400 max-w-md mx-auto">
                Hãy mở <span className="text-[#ffd08a] font-semibold">2.5D Story Studio</span> hoặc{' '}
                <span className="text-fuchsia-300 font-semibold">Threads Studio</span> ở trên để xuất video 9:16 đầu tiên của bạn.
              </p>
            </div>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 lg:grid-cols-4 gap-5">
              {filteredVideos.map((vid) => {
                const is25d = vid.source === 'story_25d';
                return (
                  <div
                    key={vid.id}
                    className="group rounded-2xl bg-white/[0.03] backdrop-blur-lg border border-white/10 hover:border-white/25 overflow-hidden flex flex-col shadow-xl transition"
                  >
                    {/* 9:16 Preview Poster / Hover Video */}
                    <div
                      onClick={() => setPreviewVideo(vid)}
                      className="relative aspect-[9/16] max-h-[320px] w-full bg-[#090a0f] overflow-hidden cursor-pointer flex items-center justify-center"
                    >
                      <video
                        src={resolveApiUrl(vid.previewUrl || vid.videoUrl)}
                        preload="metadata"
                        muted
                        playsInline
                        className="w-full h-full object-cover group-hover:scale-[1.03] transition duration-300"
                      />
                      <div className="absolute inset-0 bg-gradient-to-t from-black/80 via-transparent to-black/30 opacity-85" />

                      {/* Source Badge */}
                      <span
                        className={`absolute top-3 left-3 text-[10px] font-extrabold uppercase tracking-wider px-2.5 py-1 rounded-full border backdrop-blur-md ${
                          is25d
                            ? 'bg-amber-500/20 border-amber-400/40 text-amber-200'
                            : 'bg-fuchsia-500/20 border-fuchsia-400/40 text-fuchsia-200'
                        }`}
                      >
                        {is25d ? '2.5D' : 'Threads'}
                      </span>

                      {vid.durationSec ? (
                        <span className="absolute top-3 right-3 text-[10px] font-mono font-bold bg-black/65 border border-white/15 text-gray-200 px-2 py-0.5 rounded-full">
                          {vid.durationSec.toFixed(1)}s
                        </span>
                      ) : null}

                      {/* Center Play Hint */}
                      <div className="w-12 h-12 rounded-full bg-white/15 backdrop-blur-md border border-white/30 flex items-center justify-center text-white opacity-90 group-hover:scale-110 transition">
                        <Play className="w-5 h-5 fill-white ml-0.5" />
                      </div>

                      <div className="absolute bottom-3 inset-x-3">
                        <p className="text-xs font-bold text-white truncate">{vid.filename}</p>
                      </div>
                    </div>

                    {/* Card Info + 3 Action Buttons */}
                    <div className="p-3.5 space-y-3">
                      <div className="flex items-center justify-between text-[11px] text-gray-400">
                        <span className="inline-flex items-center gap-1">
                          <Clock className="w-3 h-3" />
                          {formatVietnameseDateTime(vid.createdAt)}
                        </span>
                        <span className="font-mono text-gray-300">{vid.sizeMb} MB</span>
                      </div>

                      <div className="grid grid-cols-3 gap-1.5">
                        <button
                          type="button"
                          onClick={() => setPreviewVideo(vid)}
                          className="inline-flex items-center justify-center gap-1 bg-indigo-500/20 hover:bg-indigo-500/35 border border-indigo-400/35 text-indigo-200 text-[11px] font-bold py-1.5 rounded-xl transition"
                        >
                          <Play className="w-3 h-3" />
                          Xem thử
                        </button>
                        <button
                          type="button"
                          onClick={() => void downloadVideoViaBlob(vid.downloadUrl || vid.videoUrl, vid.filename)}
                          className="inline-flex items-center justify-center gap-1 bg-emerald-500/15 hover:bg-emerald-500/30 border border-emerald-400/35 text-emerald-200 text-[11px] font-bold py-1.5 rounded-xl transition"
                        >
                          <Download className="w-3 h-3" />
                          Tải về
                        </button>
                        <button
                          type="button"
                          onClick={() => setDeleteTarget(vid)}
                          className="inline-flex items-center justify-center gap-1 bg-rose-500/10 hover:bg-rose-500/25 border border-rose-400/30 text-rose-300 text-[11px] font-bold py-1.5 rounded-xl transition"
                        >
                          <Trash2 className="w-3 h-3" />
                          Xóa
                        </button>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>
      </main>

      {/* Modal 9:16 Video Preview */}
      {previewVideo && (
        <div
          className="fixed inset-0 z-50 bg-black/80 backdrop-blur-md flex items-center justify-center p-4"
          onClick={() => setPreviewVideo(null)}
        >
          <div
            className="bg-[#12131c] border border-white/15 rounded-3xl max-w-md w-full p-4 space-y-3 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between px-1">
              <div className="min-w-0">
                <span
                  className={`inline-block text-[10px] font-extrabold uppercase px-2 py-0.5 rounded-full mr-2 ${
                    previewVideo.source === 'story_25d'
                      ? 'bg-amber-500/20 text-amber-200'
                      : 'bg-fuchsia-500/20 text-fuchsia-200'
                  }`}
                >
                  {previewVideo.source === 'story_25d' ? '2.5D Studio' : 'Threads Studio'}
                </span>
                <span className="text-xs font-bold text-white truncate">{previewVideo.filename}</span>
              </div>
              <button
                type="button"
                onClick={() => setPreviewVideo(null)}
                className="p-1.5 rounded-xl hover:bg-white/10 text-gray-400 hover:text-white"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            <div className="aspect-[9/16] max-h-[70vh] mx-auto rounded-2xl overflow-hidden bg-black border border-white/10">
              <video
                key={previewVideo.videoUrl}
                src={resolveApiUrl(previewVideo.previewUrl || previewVideo.videoUrl, true)}
                controls
                autoPlay
                playsInline
                className="w-full h-full object-contain"
              />
            </div>

            <div className="flex gap-2">
              <button
                type="button"
                onClick={() =>
                  void downloadVideoViaBlob(
                    previewVideo.downloadUrl || previewVideo.videoUrl,
                    previewVideo.filename
                  )
                }
                className="flex-1 inline-flex items-center justify-center gap-2 bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-extrabold py-2.5 rounded-xl transition"
              >
                <Download className="w-4 h-4" />
                Tải xuống MP4 ({previewVideo.sizeMb} MB)
              </button>
            </div>
          </div>
        </div>
      )}

      {/* Confirmation Modal for Video Delete */}
      {deleteTarget && (
        <div
          className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4"
          onClick={() => !isDeleting && setDeleteTarget(null)}
        >
          <div
            className="bg-[#141520] border border-white/15 rounded-2xl max-w-sm w-full p-5 space-y-4 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <h3 className="text-base font-bold text-white">Xác nhận xóa video?</h3>
            <p className="text-xs text-gray-300 leading-relaxed">
              Tệp <span className="font-mono text-rose-300">{deleteTarget.filename}</span> ({deleteTarget.sizeMb} MB) sẽ bị xóa vĩnh viễn khỏi thư viện.
            </p>
            <div className="flex justify-end gap-2.5 pt-1">
              <button
                type="button"
                disabled={isDeleting}
                onClick={() => setDeleteTarget(null)}
                className="px-4 py-2 rounded-xl bg-white/10 hover:bg-white/15 text-xs font-semibold text-gray-200"
              >
                Hủy
              </button>
              <button
                type="button"
                disabled={isDeleting}
                onClick={handleConfirmDelete}
                className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-rose-500 hover:bg-rose-400 text-white text-xs font-extrabold disabled:opacity-50"
              >
                {isDeleting ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Trash2 className="w-3.5 h-3.5" />}
                Xóa vĩnh viễn
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
