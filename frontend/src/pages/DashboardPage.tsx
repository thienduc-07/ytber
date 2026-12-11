import React, { useEffect, useMemo, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { Header } from '../components/layout/Header';
import {
  ArrowRight,
  Clock,
  Download,
  Film,
  HardDrive,
  Image as ImageIcon,
  Link2,
  Loader2,
  MessageSquare,
  Play,
  RefreshCw,
  Server,
  Sparkles,
  Sticker,
  Trash2,
  Video,
  X,
} from 'lucide-react';

interface VideoItem {
  id: string;
  filename: string;
  title: string;
  source: 'story_25d' | 'threads';
  videoUrl: string;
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

  const loadSummary = async () => {
    setLoading(true);
    try {
      const resp = await fetch('/api/v1/dashboard/summary');
      if (!resp.ok) throw new Error('Dashboard API unavailable');
      const data = await resp.json();
      setStats(data.stats);
      setVideos(data.videos || []);
      setBackendOffline(false);
    } catch {
      setBackendOffline(true);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadSummary();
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

      <main className="relative z-10 max-w-7xl w-full mx-auto px-4 sm:px-6 py-8 space-y-8 flex-1">
        {/* Khối 1 — Studio Launcher (2 Equal Hero Cards 50/50) */}
        <section className="space-y-4">
          <div className="flex flex-col sm:flex-row sm:items-end justify-between gap-2">
            <div>
              <span className="inline-flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-widest text-indigo-300 bg-indigo-500/10 border border-indigo-400/25 px-3 py-1 rounded-full mb-2">
                <Sparkles className="w-3.5 h-3.5" />
                Creator Hub • Zero-Cost Local Engine
              </span>
              <h1 className="text-2xl sm:text-3xl font-extrabold text-white tracking-tight">
                Chọn Studio để sản xuất Video 9:16
              </h1>
            </div>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
            {/* Card A — 2.5D Story Studio (Engine V2) */}
            <div className="group relative rounded-3xl bg-white/[0.03] backdrop-blur-xl border border-white/10 hover:border-[#ffae4a]/50 p-6 sm:p-7 transition-all duration-300 shadow-2xl flex flex-col justify-between">
              <div className="absolute inset-x-6 top-0 h-px bg-gradient-to-r from-transparent via-[#ffae4a]/50 to-transparent opacity-60" />
              <div className="space-y-4">
                <div className="flex items-center justify-between gap-3">
                  <span className="inline-flex items-center gap-1.5 text-xs font-bold text-[#ffd08a] bg-[#ffae4a]/15 border border-[#ffae4a]/35 px-3 py-1 rounded-full">
                    <Film className="w-3.5 h-3.5" />
                    Hoạt hình 2.5D • 9:16
                  </span>
                  <span className="text-[11px] font-mono text-gray-400">Engine V2</span>
                </div>

                <div>
                  <h2 className="text-xl sm:text-2xl font-extrabold text-white tracking-tight group-hover:text-[#ffd08a] transition">
                    2.5D Story Studio
                  </h2>
                  <p className="text-sm text-gray-300/90 mt-2 leading-relaxed">
                    Dựng phim hoạt hình 2.5D Diorama chuẩn Rick Clips từ kịch bản 4 thẻ / JSON V2, đa bối cảnh 3D &amp; khóa lip-sync tự động.
                  </p>
                </div>
              </div>

              <div className="pt-6 mt-6 border-t border-white/10 flex flex-wrap items-center justify-between gap-3">
                <span className="text-xs text-gray-400">Three.js WebGL • WebCodecs MP4</span>
                <Link
                  to="/studio-25d"
                  className="inline-flex items-center gap-2 bg-gradient-to-r from-amber-500 to-orange-500 hover:brightness-110 text-slate-950 text-sm font-extrabold px-5 py-2.5 rounded-xl shadow-lg shadow-amber-500/20 transition"
                >
                  Mở 2.5D Studio
                  <ArrowRight className="w-4 h-4" />
                </Link>
              </div>
            </div>

            {/* Card B — Threads Reader Studio */}
            <div className="group relative rounded-3xl bg-white/[0.03] backdrop-blur-xl border border-white/10 hover:border-fuchsia-400/50 p-6 sm:p-7 transition-all duration-300 shadow-2xl flex flex-col justify-between">
              <div className="absolute inset-x-6 top-0 h-px bg-gradient-to-r from-transparent via-fuchsia-400/55 to-transparent opacity-60" />
              <div className="space-y-4">
                <div className="flex items-center justify-between gap-3">
                  <span className="inline-flex items-center gap-1.5 text-xs font-bold text-fuchsia-200 bg-fuchsia-500/15 border border-fuchsia-400/35 px-3 py-1 rounded-full">
                    <MessageSquare className="w-3.5 h-3.5" />
                    Threads 1-Click • 9:16
                  </span>
                  <span className="text-[11px] font-mono text-gray-400">Stickers + Multi-Voice</span>
                </div>

                <div>
                  <h2 className="text-xl sm:text-2xl font-extrabold text-white tracking-tight group-hover:text-fuchsia-200 transition">
                    Threads Reader Studio
                  </h2>
                  <p className="text-sm text-gray-300/90 mt-2 leading-relaxed">
                    Dán link bài Threads, tự lấy bình luận, đọc giọng cảm xúc kèm sticker lắc lắc &amp; nền gameplay Minecraft.
                  </p>
                </div>

                {/* Quick Threads URL Input */}
                <form onSubmit={handleQuickThreadsLaunch} className="flex flex-col sm:flex-row gap-2 pt-1">
                  <div className="relative flex-1">
                    <Link2 className="w-4 h-4 text-gray-400 absolute left-3.5 top-1/2 -translate-y-1/2" />
                    <input
                      type="text"
                      value={quickThreadsUrl}
                      onChange={(e) => setQuickThreadsUrl(e.target.value)}
                      placeholder="Dán nhanh link Threads (threads.net / threads.com)..."
                      className="w-full bg-[#0b0c12]/80 border border-white/15 focus:border-fuchsia-400 rounded-xl pl-10 pr-3 py-2.5 text-xs text-white placeholder-gray-500 outline-none transition"
                    />
                  </div>
                  <button
                    type="submit"
                    className="shrink-0 inline-flex items-center justify-center gap-1.5 bg-gradient-to-r from-indigo-500 via-purple-500 to-fuchsia-500 hover:brightness-110 text-white text-xs sm:text-sm font-bold px-4 py-2.5 rounded-xl shadow-lg shadow-fuchsia-500/20 transition"
                  >
                    Tạo nhanh
                    <ArrowRight className="w-4 h-4" />
                  </button>
                </form>
              </div>

              <div className="pt-5 mt-5 border-t border-white/10 flex flex-wrap items-center justify-between gap-3">
                <span className="text-xs text-gray-400">Edge-TTS Đa Giọng • Safe Zone 9:16</span>
                <Link
                  to="/threads-studio"
                  className="inline-flex items-center gap-1.5 bg-white/10 hover:bg-white/15 border border-white/15 text-white text-xs font-bold px-4 py-2 rounded-xl transition"
                >
                  Mở Threads Studio
                </Link>
              </div>
            </div>
          </div>
        </section>

        {/* Khối 2 — Thanh Thống Kê Nhanh (4 Compact Status Cells) */}
        <section className="grid grid-cols-2 lg:grid-cols-4 gap-4" aria-label="Thống kê nhanh">
          <div className="rounded-2xl bg-white/[0.03] backdrop-blur-lg border border-white/10 px-4 py-3.5 flex items-center gap-3.5">
            <div className="w-10 h-10 rounded-xl bg-indigo-500/15 border border-indigo-400/25 flex items-center justify-center text-indigo-300 shrink-0">
              <Video className="w-5 h-5" />
            </div>
            <div className="min-w-0">
              <p className="text-[11px] uppercase tracking-wider text-gray-400 font-semibold">Tổng Video Đã Xuất</p>
              <p className="text-lg font-extrabold text-white leading-tight">{stats.totalVideos}</p>
              <p className="text-[11px] text-gray-400 truncate">
                {stats.story25dCount} 2.5D • {stats.threadsCount} Threads
              </p>
            </div>
          </div>

          <div className="rounded-2xl bg-white/[0.03] backdrop-blur-lg border border-white/10 px-4 py-3.5 flex items-center gap-3.5">
            <div className="w-10 h-10 rounded-xl bg-fuchsia-500/15 border border-fuchsia-400/25 flex items-center justify-center text-fuchsia-300 shrink-0">
              <Sticker className="w-5 h-5" />
            </div>
            <div className="min-w-0">
              <p className="text-[11px] uppercase tracking-wider text-gray-400 font-semibold">Sticker Lắc Lắc</p>
              <p className="text-lg font-extrabold text-white leading-tight">{stats.stickerCount}</p>
              <p className="text-[11px] text-gray-400 truncate">Viền trắng 8px • 8 cảm xúc</p>
            </div>
          </div>

          <div className="rounded-2xl bg-white/[0.03] backdrop-blur-lg border border-white/10 px-4 py-3.5 flex items-center gap-3.5">
            <div className="w-10 h-10 rounded-xl bg-amber-500/15 border border-amber-400/25 flex items-center justify-center text-amber-300 shrink-0">
              <ImageIcon className="w-5 h-5" />
            </div>
            <div className="min-w-0">
              <p className="text-[11px] uppercase tracking-wider text-gray-400 font-semibold">Video Background</p>
              <p className="text-lg font-extrabold text-white leading-tight">{stats.backgroundCount}</p>
              <p className="text-[11px] text-gray-400 truncate">
                {stats.bgmCount} nhạc nền trong kho
              </p>
            </div>
          </div>

          <div className="rounded-2xl bg-white/[0.03] backdrop-blur-lg border border-white/10 px-4 py-3.5 flex items-center gap-3.5">
            <div
              className={`w-10 h-10 rounded-xl border flex items-center justify-center shrink-0 ${
                backendOffline
                  ? 'bg-red-500/15 border-red-400/30 text-red-300'
                  : 'bg-emerald-500/15 border-emerald-400/30 text-emerald-300'
              }`}
            >
              <Server className="w-5 h-5" />
            </div>
            <div className="min-w-0">
              <p className="text-[11px] uppercase tracking-wider text-gray-400 font-semibold">Backend &amp; TTS</p>
              <div className="flex items-center gap-2">
                <span
                  className={`inline-block w-2 h-2 rounded-full ${
                    backendOffline ? 'bg-red-400' : 'bg-emerald-400 animate-pulse'
                  }`}
                />
                <span className={`text-sm font-extrabold ${backendOffline ? 'text-red-300' : 'text-emerald-300'}`}>
                  {backendOffline ? 'Offline' : 'Online'}
                </span>
              </div>
              <p className="text-[11px] text-gray-400 truncate">{stats.ttsEngine}</p>
            </div>
          </div>
        </section>

        {/* Khối 3 — Thư Viện Video Gần Đây (Unified 9:16 Video Library) */}
        <section className="space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-3 bg-white/[0.03] backdrop-blur-lg border border-white/10 rounded-2xl px-4 py-3">
            <div>
              <h2 className="text-base sm:text-lg font-extrabold text-white flex items-center gap-2">
                <HardDrive className="w-4 h-4 text-indigo-400" />
                Thư Viện Video Gần Đây
              </h2>
              <p className="text-xs text-gray-400">
                Tổng hợp video 9:16 đã xuất từ 2.5D Story Studio và Threads Reader Studio
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {(
                [
                  { id: 'all', label: `Tất cả (${videos.length})` },
                  { id: 'story_25d', label: `2.5D Studio (${stats.story25dCount})` },
                  { id: 'threads', label: `Threads Studio (${stats.threadsCount})` },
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
                        src={vid.videoUrl}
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
                        <a
                          href={vid.videoUrl}
                          download={vid.filename}
                          className="inline-flex items-center justify-center gap-1 bg-emerald-500/15 hover:bg-emerald-500/30 border border-emerald-400/35 text-emerald-200 text-[11px] font-bold py-1.5 rounded-xl transition"
                        >
                          <Download className="w-3 h-3" />
                          Tải về
                        </a>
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
                src={previewVideo.videoUrl}
                controls
                autoPlay
                playsInline
                className="w-full h-full object-contain"
              />
            </div>

            <div className="flex gap-2">
              <a
                href={previewVideo.videoUrl}
                download={previewVideo.filename}
                className="flex-1 inline-flex items-center justify-center gap-2 bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-extrabold py-2.5 rounded-xl transition"
              >
                <Download className="w-4 h-4" />
                Tải xuống MP4 ({previewVideo.sizeMb} MB)
              </a>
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
