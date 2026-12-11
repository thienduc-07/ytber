import React, { useEffect, useMemo, useRef, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Header } from '../components/layout/Header';
import {
  ArrowDown,
  ArrowUp,
  CheckCircle2,
  Download,
  Film,
  Image as ImageIcon,
  Link2,
  Loader2,
  MessageSquare,
  Music,
  Palette,
  Play,
  Plus,
  Sparkles,
  Sticker,
  Subtitles,
  Upload,
  Volume2,
  Wand2,
  X,
  Zap,
} from 'lucide-react';

type EmotionType =
  | 'laugh'
  | 'shock'
  | 'angry'
  | 'sad'
  | 'love'
  | 'thinking'
  | 'sarcastic'
  | 'neutral';

type WiggleStyle =
  | 'wiggle_pendulum'
  | 'bounce_hop'
  | 'shake_intense'
  | 'float_wobble';

type AnchorCorner = 'top_right' | 'bottom_right' | 'bottom_left';
type ThemeMode = 'light' | 'dark';
type BackgroundType = 'video' | 'gradient' | 'post_media';

interface VoiceProfile {
  voiceId: string;
  rate: string;
  pitch: string;
  label: string;
}

interface ThreadsItem {
  id: string;
  role: 'op' | 'comment' | 'reply';
  username: string;
  displayName: string;
  avatarUrl?: string | null;
  avatarLocalPath?: string | null;
  isVerified: boolean;
  timeAgo: string;
  displayText: string;
  ttsText: string;
  likeCount: number;
  replyCount: number;
  mediaUrls: string[];
  isAuthorReply: boolean;
  parentCommentId?: string | null;
  emotion: EmotionType;
  wiggleStyle: WiggleStyle;
  anchorCorner: AnchorCorner;
  stickerId?: string | null;
  stickerPath?: string | null;
  stickerUrl?: string | null;
  voiceProfile: VoiceProfile;
  enabled: boolean;
}

interface ThreadsPostData {
  url: string;
  source: 'playwright' | 'http' | 'manual' | 'mock';
  op: ThreadsItem;
  comments: ThreadsItem[];
  warnings: string[];
}

interface RenderSettings {
  theme: ThemeMode;
  backgroundType: BackgroundType;
  backgroundAsset?: string | null;
  showSubtitles: boolean;
  showSticker: boolean;
  defaultWiggleStyle: WiggleStyle;
  bgmId: string;
  bgmVolumeDb: number;
  sfxEnabled: boolean;
  maxComments: number;
  targetDurationSec: number;
}

interface StickerAssetInfo {
  id: string;
  emotion: EmotionType;
  filename: string;
  url: string;
  isAnimated: boolean;
  hasOutline: boolean;
}

interface BgmAssetInfo {
  id: string;
  name: string;
  filename: string;
  url: string;
}

interface BackgroundAssetInfo {
  id: string;
  name: string;
  filename: string;
  url: string;
  kind: 'video' | 'image';
}

interface AssetsInventory {
  stickersByEmotion: Record<string, StickerAssetInfo[]>;
  bgmList: BgmAssetInfo[];
  backgrounds: BackgroundAssetInfo[];
  voiceProfiles: VoiceProfile[];
}

interface JobStatus {
  jobId: string;
  status: 'queued' | 'fetching' | 'planning' | 'tts' | 'rendering' | 'muxing' | 'done' | 'error';
  progress: number;
  message: string;
  videoUrl?: string | null;
  durationSec?: number | null;
  itemCount: number;
  error?: string | null;
  post?: ThreadsPostData | null;
}

const EMOTION_LABELS: Record<EmotionType, { label: string; badge: string }> = {
  laugh: { label: 'Cười hài', badge: 'bg-amber-500/20 text-amber-300 border-amber-500/40' },
  shock: { label: 'Sốc / Bất ngờ', badge: 'bg-sky-500/20 text-sky-300 border-sky-500/40' },
  angry: { label: 'Phẫn nộ', badge: 'bg-rose-500/20 text-rose-300 border-rose-500/40' },
  sad: { label: 'Buồn / Tủi', badge: 'bg-indigo-500/20 text-indigo-300 border-indigo-500/40' },
  love: { label: 'Ngọt / Thả tim', badge: 'bg-pink-500/20 text-pink-300 border-pink-500/40' },
  thinking: { label: 'Thắc mắc', badge: 'bg-yellow-500/20 text-yellow-300 border-yellow-500/40' },
  sarcastic: { label: 'Cà khịa', badge: 'bg-purple-500/20 text-purple-300 border-purple-500/40' },
  neutral: { label: 'Bình thường', badge: 'bg-slate-500/20 text-slate-300 border-slate-500/40' },
};

const WIGGLE_LABELS: Array<{ id: WiggleStyle; label: string }> = [
  { id: 'wiggle_pendulum', label: 'Lắc con lắc (±8°)' },
  { id: 'bounce_hop', label: 'Nhún nhảy đàn hồi' },
  { id: 'shake_intense', label: 'Rung mạnh (Sốc/Cọc)' },
  { id: 'float_wobble', label: 'Trôi bồng bềnh' },
];

const WIGGLE_CLASS_MAP: Record<WiggleStyle, string> = {
  wiggle_pendulum: 'animate-sticker-pendulum',
  bounce_hop: 'animate-sticker-bounce',
  shake_intense: 'animate-sticker-shake',
  float_wobble: 'animate-sticker-float',
};

export const ThreadsStudioPage: React.FC = () => {
  const [searchParams] = useSearchParams();
  const [urlInput, setUrlInput] = useState(() => searchParams.get('url') || '');
  const [manualText, setManualText] = useState('');
  const [showManualFallback, setShowManualFallback] = useState(false);

  const [settings, setSettings] = useState<RenderSettings>({
    theme: 'dark',
    backgroundType: 'gradient',
    backgroundAsset: null,
    showSubtitles: true,
    showSticker: true,
    defaultWiggleStyle: 'wiggle_pendulum',
    bgmId: 'warm_lofi',
    bgmVolumeDb: -22,
    sfxEnabled: true,
    maxComments: 6,
    targetDurationSec: 50,
  });

  const [assets, setAssets] = useState<AssetsInventory | null>(null);
  const [post, setPost] = useState<ThreadsPostData | null>(null);
  const [estimatedSec, setEstimatedSec] = useState<number>(0);
  const [selectedPreviewId, setSelectedPreviewId] = useState<string>('op');

  const [isFetching, setIsFetching] = useState(false);
  const [job, setJob] = useState<JobStatus | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // Sticker picker modal state
  const [pickerTargetId, setPickerTargetId] = useState<string | null>(null);
  const [pickerEmotionFilter, setPickerEmotionFilter] = useState<string>('all');
  const [uploadEmotion, setUploadEmotion] = useState<EmotionType>('laugh');
  const [uploadOutline, setUploadOutline] = useState(true);
  const [isUploadingSticker, setIsUploadingSticker] = useState(false);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const loadAssets = async () => {
    try {
      const resp = await fetch('/api/v1/threads/assets');
      if (resp.ok) {
        const data: AssetsInventory = await resp.json();
        setAssets(data);
      }
    } catch {
      // Non-fatal UI load
    }
  };

  useEffect(() => {
    loadAssets();
  }, []);

  // Poll active render job until terminal state
  useEffect(() => {
    if (!job || job.status === 'done' || job.status === 'error') {
      return;
    }
    const timer = window.setInterval(async () => {
      try {
        const resp = await fetch(`/api/v1/threads/jobs/${job.jobId}`);
        if (resp.ok) {
          const next: JobStatus = await resp.json();
          setJob(next);
          if (next.post && !post) {
            setPost(next.post);
          }
          if (next.status === 'error') {
            setErrorMsg(next.error || next.message);
          }
        }
      } catch {
        // Retry next tick
      }
    }, 850);
    return () => window.clearInterval(timer);
  }, [job?.jobId, job?.status]);

  const handleFetchComments = async (useMock = false) => {
    setErrorMsg(null);
    if (!useMock && !urlInput.trim() && !manualText.trim()) {
      setErrorMsg('Hãy dán link Threads (threads.net / threads.com), nhập nội dung thủ công, hoặc bấm Demo Mock.');
      return;
    }
    setIsFetching(true);
    try {
      const resp = await fetch('/api/v1/threads/fetch', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          url: useMock ? null : urlInput.trim() || null,
          rawJsonOrText: useMock ? null : manualText.trim() || null,
          useMock,
          maxComments: settings.maxComments,
          defaultWiggleStyle: settings.defaultWiggleStyle,
        }),
      });
      const data = await resp.json();
      if (!resp.ok) {
        throw new Error(data.detail || 'Không thể lấy dữ liệu bài viết Threads.');
      }
      setPost(data.post);
      setEstimatedSec(data.estimatedDurationSec || 0);
      setSelectedPreviewId(data.post.op.id);
      setJob(null);
    } catch (err: any) {
      setErrorMsg(err?.message || 'Lỗi kết nối tới server Threads Studio.');
      if (!useMock) {
        setShowManualFallback(true);
      }
    } finally {
      setIsFetching(false);
    }
  };

  const handleOneClickRender = async (useMock = false) => {
    setErrorMsg(null);
    if (!useMock && !urlInput.trim() && !manualText.trim()) {
      setErrorMsg('Hãy dán link Threads hoặc bấm "Thử dữ liệu mẫu Threads (Demo Mock)".');
      return;
    }
    try {
      const resp = await fetch('/api/v1/threads/one-click', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          url: useMock ? null : urlInput.trim() || null,
          rawJsonOrText: useMock ? null : manualText.trim() || null,
          useMock,
          settings,
        }),
      });
      const data = await resp.json();
      if (!resp.ok) {
        throw new Error(data.detail || 'Không thể khởi chạy job 1-Click.');
      }
      setJob(data);
    } catch (err: any) {
      setErrorMsg(err?.message || 'Không thể khởi chạy render 1-Click.');
    }
  };

  const handleRenderEdited = async () => {
    if (!post) return;
    setErrorMsg(null);
    try {
      const resp = await fetch('/api/v1/threads/render', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ post, settings }),
      });
      const data = await resp.json();
      if (!resp.ok) {
        throw new Error(data.detail || 'Không thể tạo video từ danh sách thẻ.');
      }
      setJob(data);
    } catch (err: any) {
      setErrorMsg(err?.message || 'Lỗi khi bắt đầu render video.');
    }
  };

  const updateItem = (itemId: string, patch: Partial<ThreadsItem>) => {
    if (!post) return;
    if (post.op.id === itemId) {
      setPost({ ...post, op: { ...post.op, ...patch } });
      return;
    }
    setPost({
      ...post,
      comments: post.comments.map((c) => (c.id === itemId ? { ...c, ...patch } : c)),
    });
  };

  const moveComment = (idx: number, dir: -1 | 1) => {
    if (!post) return;
    const nextIdx = idx + dir;
    if (nextIdx < 0 || nextIdx >= post.comments.length) return;
    const arr = [...post.comments];
    const tmp = arr[idx];
    arr[idx] = arr[nextIdx];
    arr[nextIdx] = tmp;
    setPost({ ...post, comments: arr });
  };

  const handleUploadSticker = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setIsUploadingSticker(true);
    try {
      const fd = new FormData();
      fd.append('file', file);
      fd.append('emotion', uploadEmotion);
      fd.append('applyOutline', String(uploadOutline));
      const resp = await fetch('/api/v1/threads/stickers/upload', {
        method: 'POST',
        body: fd,
      });
      const data = await resp.json();
      if (!resp.ok) {
        throw new Error(data.detail || 'Upload sticker thất bại.');
      }
      await loadAssets();
      if (pickerTargetId) {
        updateItem(pickerTargetId, {
          stickerId: data.id,
          stickerUrl: data.url,
          emotion: data.emotion,
        });
        setPickerTargetId(null);
      }
    } catch (err: any) {
      setErrorMsg(err?.message || 'Lỗi upload sticker.');
    } finally {
      setIsUploadingSticker(false);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  const allItems: ThreadsItem[] = useMemo(() => {
    if (!post) return [];
    return [post.op, ...post.comments];
  }, [post]);

  const activePreviewItem: ThreadsItem | null = useMemo(() => {
    if (!post) return null;
    return allItems.find((i) => i.id === selectedPreviewId) || post.op;
  }, [post, allItems, selectedPreviewId]);

  const pickerStickers: StickerAssetInfo[] = useMemo(() => {
    if (!assets) return [];
    if (pickerEmotionFilter === 'all') {
      return Object.values(assets.stickersByEmotion).flat();
    }
    return assets.stickersByEmotion[pickerEmotionFilter] || [];
  }, [assets, pickerEmotionFilter]);

  const isRenderingNow = job && !['done', 'error'].includes(job.status);

  return (
    <div className="min-h-screen bg-studio-bg text-gray-100 flex flex-col">
      <style>{`
        @keyframes stickerPendulum {
          0%, 100% { transform: rotate(-8deg); }
          50% { transform: rotate(8deg); }
        }
        @keyframes stickerBounce {
          0%, 100% { transform: translateY(0px) scaleX(1.04) scaleY(0.96); }
          50% { transform: translateY(-12px) scaleX(0.96) scaleY(1.05); }
        }
        @keyframes stickerShake {
          0%, 100% { transform: translate(0px, 0px) rotate(0deg); }
          25% { transform: translate(-3px, 2px) rotate(-3.5deg); }
          50% { transform: translate(3px, -2px) rotate(3.5deg); }
          75% { transform: translate(-2px, -2px) rotate(-2deg); }
        }
        @keyframes stickerFloat {
          0%, 100% { transform: translateY(-4px) rotate(-2.5deg); }
          50% { transform: translateY(6px) rotate(2.5deg); }
        }
        .animate-sticker-pendulum { animation: stickerPendulum 0.72s ease-in-out infinite; transform-origin: center center; }
        .animate-sticker-bounce { animation: stickerBounce 0.56s ease-in-out infinite; transform-origin: bottom center; }
        .animate-sticker-shake { animation: stickerShake 0.22s linear infinite; }
        .animate-sticker-float { animation: stickerFloat 1.5s ease-in-out infinite; }
      `}</style>

      <Header />

      <main className="max-w-7xl w-full mx-auto px-4 sm:px-6 py-6 space-y-6 flex-1">
        {/* Hero Input & 1-Click Bar */}
        <section className="bg-studio-surface border border-studio-border rounded-2xl p-5 sm:p-6 shadow-xl space-y-5">
          <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
            <div>
              <div className="inline-flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-fuchsia-300 bg-fuchsia-500/15 border border-fuchsia-500/30 px-3 py-1 rounded-full mb-2">
                <MessageSquare className="w-3.5 h-3.5" />
                Threads Reader Studio • 9:16 + Sticker Lắc Lắc
              </div>
              <h1 className="text-2xl sm:text-3xl font-extrabold text-white tracking-tight">
                Biến bài viết & comment Threads thành Video 9:16 cuốn hút
              </h1>
              <p className="text-sm text-gray-400 mt-1">
                Tự động chuẩn hóa tiếng lóng Việt Nam, luân phiên đa giọng AI, đồng bộ chữ từng từ và gắn sticker viền trắng lắc lắc.
              </p>
            </div>
            <button
              type="button"
              onClick={() => handleFetchComments(true)}
              disabled={isFetching || !!isRenderingNow}
              className="shrink-0 inline-flex items-center gap-2 bg-amber-500/15 hover:bg-amber-500/25 border border-amber-400/40 text-amber-200 text-sm font-bold px-4 py-2.5 rounded-xl transition disabled:opacity-50"
            >
              <Sparkles className="w-4 h-4" />
              Thử dữ liệu mẫu Threads (Demo Mock)
            </button>
          </div>

          {/* URL Bar + Primary Actions */}
          <div className="flex flex-col lg:flex-row gap-3">
            <div className="relative flex-1">
              <Link2 className="w-4 h-4 text-gray-400 absolute left-3.5 top-1/2 -translate-y-1/2" />
              <input
                type="text"
                value={urlInput}
                onChange={(e) => setUrlInput(e.target.value)}
                placeholder="Dán link bài viết Threads (https://www.threads.net/@.../post/... hoặc threads.com)"
                className="w-full bg-studio-bg border border-studio-border focus:border-studio-primary rounded-xl pl-10 pr-4 py-3 text-sm text-white placeholder-gray-500 outline-none transition"
              />
            </div>
            <div className="flex flex-wrap gap-2.5">
              <button
                type="button"
                onClick={() => handleOneClickRender(false)}
                disabled={isFetching || !!isRenderingNow}
                className="inline-flex items-center gap-2 bg-gradient-to-r from-indigo-500 via-purple-500 to-fuchsia-500 hover:brightness-110 text-white text-sm font-bold px-5 py-3 rounded-xl shadow-lg transition disabled:opacity-50"
              >
                <Zap className="w-4 h-4" />
                Tạo Video Ngay (1-Click)
              </button>
              <button
                type="button"
                onClick={() => handleFetchComments(false)}
                disabled={isFetching || !!isRenderingNow}
                className="inline-flex items-center gap-2 bg-studio-card hover:bg-studio-border border border-studio-border text-gray-100 text-sm font-semibold px-4 py-3 rounded-xl transition disabled:opacity-50"
              >
                {isFetching ? <Loader2 className="w-4 h-4 animate-spin" /> : <Wand2 className="w-4 h-4 text-indigo-400" />}
                Lấy Comment để duyệt trước
              </button>
              <button
                type="button"
                onClick={() => setShowManualFallback((v) => !v)}
                className="inline-flex items-center gap-1.5 text-xs font-semibold text-gray-400 hover:text-gray-200 px-3 py-2 rounded-xl border border-studio-border/70 bg-studio-bg/50"
              >
                {showManualFallback ? 'Ẩn dán thủ công' : 'Dán nội dung thủ công'}
              </button>
            </div>
          </div>

          {showManualFallback && (
            <div className="bg-studio-bg/80 border border-studio-border rounded-xl p-4 space-y-2">
              <p className="text-xs text-gray-300 font-medium">
                Nếu bài viết Threads đặt riêng tư hoặc bị giới hạn mạng, dán từng dòng theo dạng{' '}
                <code className="text-amber-300">@ten_user: Nội dung bình luận</code> (dòng đầu là chủ thớt OP) hoặc dán JSON:
              </p>
              <textarea
                rows={4}
                value={manualText}
                onChange={(e) => setManualText(e.target.value)}
                placeholder={'@minh.saigon: Lương 15 triệu ở Sài Gòn sao tháng nào cũng hết tiền từ ngày 20 vậy mn?\n@tuananh: Sáng cà phê 55k tối trà sữa 90k là bay màu rồi b ơi 😂'}
                className="w-full bg-studio-surface border border-studio-border rounded-xl p-3 text-xs text-gray-100 placeholder-gray-500 outline-none"
              />
            </div>
          )}

          {/* Quick Settings Grid */}
          <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 pt-2 border-t border-studio-border/70">
            <label className="space-y-1">
              <span className="text-[11px] uppercase tracking-wider text-gray-400 flex items-center gap-1 font-semibold">
                <Palette className="w-3 h-3" /> Giao diện Thẻ
              </span>
              <select
                value={settings.theme}
                onChange={(e) => setSettings({ ...settings, theme: e.target.value as ThemeMode })}
                className="w-full bg-studio-card border border-studio-border rounded-lg px-2.5 py-2 text-xs text-white"
              >
                <option value="dark">Threads Tối (Dark)</option>
                <option value="light">Threads Sáng (Light)</option>
              </select>
            </label>

            <label className="space-y-1">
              <span className="text-[11px] uppercase tracking-wider text-gray-400 flex items-center gap-1 font-semibold">
                <ImageIcon className="w-3 h-3" /> Nền Video
              </span>
              <select
                value={settings.backgroundType}
                onChange={(e) => setSettings({ ...settings, backgroundType: e.target.value as BackgroundType })}
                className="w-full bg-studio-card border border-studio-border rounded-lg px-2.5 py-2 text-xs text-white"
              >
                <option value="gradient">Gradient Động Đẹp</option>
                <option value="post_media">Ảnh Bài Viết (Blur)</option>
                <option value="video">Video Loop (assets)</option>
              </select>
            </label>

            <label className="space-y-1">
              <span className="text-[11px] uppercase tracking-wider text-gray-400 flex items-center gap-1 font-semibold">
                <Sticker className="w-3 h-3" /> Kiểu Sticker Lắc
              </span>
              <select
                value={settings.defaultWiggleStyle}
                onChange={(e) => setSettings({ ...settings, defaultWiggleStyle: e.target.value as WiggleStyle })}
                className="w-full bg-studio-card border border-studio-border rounded-lg px-2.5 py-2 text-xs text-white"
              >
                {WIGGLE_LABELS.map((w) => (
                  <option key={w.id} value={w.id}>{w.label}</option>
                ))}
              </select>
            </label>

            <label className="space-y-1">
              <span className="text-[11px] uppercase tracking-wider text-gray-400 flex items-center gap-1 font-semibold">
                <Music className="w-3 h-3" /> Nhạc Nền (-22dB)
              </span>
              <select
                value={settings.bgmId}
                onChange={(e) => setSettings({ ...settings, bgmId: e.target.value })}
                className="w-full bg-studio-card border border-studio-border rounded-lg px-2.5 py-2 text-xs text-white"
              >
                <option value="none">Không nhạc nền</option>
                {(assets?.bgmList || [
                  { id: 'warm_lofi', name: 'Warm Lo-Fi Rhodes (Chill)' },
                  { id: 'upbeat_chill', name: 'Upbeat Pluck' },
                  { id: 'night_story', name: 'Night Story Ambient' },
                ]).map((b) => (
                  <option key={b.id} value={b.id}>{b.name}</option>
                ))}
              </select>
            </label>

            <label className="space-y-1">
              <span className="text-[11px] uppercase tracking-wider text-gray-400 flex items-center gap-1 font-semibold">
                Số Comment ({settings.maxComments})
              </span>
              <input
                type="range"
                min={2}
                max={10}
                value={settings.maxComments}
                onChange={(e) => setSettings({ ...settings, maxComments: Number(e.target.value) })}
                className="w-full accent-indigo-500 mt-2"
              />
            </label>

            <div className="flex flex-col justify-center gap-1.5 pt-1">
              <label className="inline-flex items-center gap-2 text-xs text-gray-200 cursor-pointer">
                <input
                  type="checkbox"
                  checked={settings.showSticker}
                  onChange={(e) => setSettings({ ...settings, showSticker: e.target.checked })}
                  className="accent-fuchsia-500 rounded"
                />
                <Sticker className="w-3.5 h-3.5 text-fuchsia-400" /> Bật Sticker Lắc
              </label>
              <label className="inline-flex items-center gap-2 text-xs text-gray-200 cursor-pointer">
                <input
                  type="checkbox"
                  checked={settings.showSubtitles}
                  onChange={(e) => setSettings({ ...settings, showSubtitles: e.target.checked })}
                  className="accent-indigo-500 rounded"
                />
                <Subtitles className="w-3.5 h-3.5 text-amber-300" /> Phụ đề Karaoke
              </label>
            </div>
          </div>

          {errorMsg && (
            <div className="bg-red-500/15 border border-red-500/40 text-red-200 text-xs rounded-xl px-4 py-3">
              {errorMsg}
            </div>
          )}
        </section>

        {/* Main 2-Column Workspace: Comment Editor (Left) + 9:16 Preview & Output Player (Right) */}
        <section className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
          {/* Left: Cards Editor */}
          <div className="lg:col-span-7 space-y-4">
            <div className="flex items-center justify-between bg-studio-surface border border-studio-border rounded-2xl px-4 py-3">
              <div>
                <h2 className="text-sm font-bold text-white flex items-center gap-2">
                  <Film className="w-4 h-4 text-indigo-400" />
                  Kịch bản thẻ Threads & Sticker ({allItems.filter((i) => i.enabled).length} thẻ bật)
                </h2>
                <p className="text-xs text-gray-400">
                  {post
                    ? `Nguồn: ${post.source.toUpperCase()} • Ước tính ~${estimatedSec}s (khóa chuẩn theo duration audio thật)`
                    : 'Bấm "Lấy Comment để duyệt trước" hoặc "Thử dữ liệu mẫu Threads (Demo Mock)" để xem và chỉnh sửa từng thẻ.'}
                </p>
              </div>
              {post && (
                <button
                  type="button"
                  onClick={handleRenderEdited}
                  disabled={!!isRenderingNow}
                  className="inline-flex items-center gap-2 bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-xs font-extrabold px-4 py-2.5 rounded-xl shadow transition disabled:opacity-50"
                >
                  {isRenderingNow ? <Loader2 className="w-4 h-4 animate-spin" /> : <Play className="w-4 h-4" />}
                  Xuất Video MP4
                </button>
              )}
            </div>

            {!post ? (
              <div className="bg-studio-surface/60 border border-dashed border-studio-border rounded-2xl p-10 text-center space-y-3">
                <MessageSquare className="w-10 h-10 text-gray-500 mx-auto" />
                <p className="text-sm text-gray-300 font-medium">Chưa có bài viết Threads nào được nạp</p>
                <p className="text-xs text-gray-500 max-w-md mx-auto">
                  Dán URL bài viết từ Threads hoặc dùng nút Demo Mock ở trên để xem ngay hệ thống chuẩn hóa tiếng Việt, đổi giọng đa nhân vật và gắn sticker lắc lắc.
                </p>
              </div>
            ) : (
              <div className="space-y-3.5">
                {allItems.map((item, idx) => {
                  const isOp = item.role === 'op';
                  const commentIdx = idx - 1;
                  const emoMeta = EMOTION_LABELS[item.emotion] || EMOTION_LABELS.neutral;
                  const wiggleCls = WIGGLE_CLASS_MAP[item.wiggleStyle] || WIGGLE_CLASS_MAP.wiggle_pendulum;

                  return (
                    <div
                      key={item.id}
                      onClick={() => setSelectedPreviewId(item.id)}
                      className={`rounded-2xl border p-4 transition cursor-pointer ${
                        selectedPreviewId === item.id
                          ? 'bg-studio-card border-indigo-500/70 shadow-lg'
                          : 'bg-studio-surface border-studio-border hover:border-studio-border/90'
                      } ${!item.enabled ? 'opacity-55' : ''}`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
                        <div className="flex items-center gap-2.5">
                          <input
                            type="checkbox"
                            checked={item.enabled}
                            onChange={(e) => updateItem(item.id, { enabled: e.target.checked })}
                            className="accent-emerald-500 w-4 h-4"
                            title="Bật/Tắt thẻ này"
                          />
                          <span
                            className={`text-[10px] font-extrabold uppercase px-2 py-0.5 rounded-full ${
                              isOp
                                ? 'bg-amber-500/20 text-amber-300 border border-amber-500/40'
                                : item.isAuthorReply
                                ? 'bg-indigo-500/20 text-indigo-300 border border-indigo-500/40'
                                : 'bg-slate-700/60 text-gray-300'
                            }`}
                          >
                            {isOp ? 'Chủ Thớt (OP)' : item.isAuthorReply ? 'Tác giả Rep' : `Comment #${commentIdx + 1}`}
                          </span>
                          <span className="text-sm font-bold text-white">{item.displayName}</span>
                          <span className="text-xs text-gray-400">@{item.username}</span>
                          <span className={`text-[10px] font-semibold px-2 py-0.5 rounded-full border ${emoMeta.badge}`}>
                            {emoMeta.label}
                          </span>
                        </div>

                        {!isOp && (
                          <div className="flex items-center gap-1">
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                moveComment(commentIdx, -1);
                              }}
                              disabled={commentIdx === 0}
                              className="p-1.5 rounded-lg bg-studio-bg border border-studio-border text-gray-300 hover:text-white disabled:opacity-30"
                              title="Đẩy lên"
                            >
                              <ArrowUp className="w-3.5 h-3.5" />
                            </button>
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                moveComment(commentIdx, 1);
                              }}
                              disabled={commentIdx === post.comments.length - 1}
                              className="p-1.5 rounded-lg bg-studio-bg border border-studio-border text-gray-300 hover:text-white disabled:opacity-30"
                              title="Đẩy xuống"
                            >
                              <ArrowDown className="w-3.5 h-3.5" />
                            </button>
                          </div>
                        )}
                      </div>

                      <div className="grid grid-cols-1 md:grid-cols-12 gap-4 items-start">
                        {/* Original & TTS Text */}
                        <div className="md:col-span-8 space-y-2.5">
                          <div className="bg-studio-bg/70 border border-studio-border/80 rounded-xl px-3 py-2 text-xs text-gray-200 leading-relaxed">
                            <span className="text-[10px] uppercase font-semibold text-gray-500 block mb-0.5">
                              Hiển thị trên Card Threads (nguyên bản):
                            </span>
                            {item.displayText}
                          </div>

                          <div>
                            <label className="text-[10px] uppercase font-semibold text-indigo-300 flex items-center gap-1 mb-1">
                              <Volume2 className="w-3 h-3" /> Lời đọc TTS đã chuẩn hóa tiếng Việt (có thể sửa):
                            </label>
                            <textarea
                              rows={2}
                              value={item.ttsText}
                              onClick={(e) => e.stopPropagation()}
                              onChange={(e) => updateItem(item.id, { ttsText: e.target.value })}
                              className="w-full bg-studio-bg border border-studio-border focus:border-indigo-500 rounded-xl px-3 py-2 text-xs text-white outline-none"
                            />
                          </div>

                          <div className="grid grid-cols-2 gap-2">
                            <select
                              value={`${item.voiceProfile.voiceId}|${item.voiceProfile.pitch}`}
                              onClick={(e) => e.stopPropagation()}
                              onChange={(e) => {
                                const [vid, pch] = e.target.value.split('|');
                                const found = assets?.voiceProfiles.find(
                                  (vp) => vp.voiceId === vid && vp.pitch === pch
                                );
                                if (found) updateItem(item.id, { voiceProfile: found });
                              }}
                              className="bg-studio-bg border border-studio-border rounded-lg px-2 py-1.5 text-[11px] text-gray-200"
                            >
                              {(assets?.voiceProfiles || [item.voiceProfile]).map((vp) => (
                                <option key={`${vp.voiceId}-${vp.pitch}`} value={`${vp.voiceId}|${vp.pitch}`}>
                                  🎙 {vp.label}
                                </option>
                              ))}
                            </select>

                            <select
                              value={item.wiggleStyle}
                              onClick={(e) => e.stopPropagation()}
                              onChange={(e) => updateItem(item.id, { wiggleStyle: e.target.value as WiggleStyle })}
                              className="bg-studio-bg border border-studio-border rounded-lg px-2 py-1.5 text-[11px] text-gray-200"
                            >
                              {WIGGLE_LABELS.map((w) => (
                                <option key={w.id} value={w.id}>
                                  ✨ {w.label}
                                </option>
                              ))}
                            </select>
                          </div>
                        </div>

                        {/* Sticker Wiggling Slot */}
                        <div className="md:col-span-4 bg-studio-bg/80 border border-studio-border rounded-xl p-3 flex flex-col items-center gap-2">
                          <div className="w-24 h-24 rounded-xl bg-slate-900/90 border border-studio-border/60 flex items-center justify-center overflow-hidden p-2">
                            {item.stickerUrl ? (
                              <img
                                src={item.stickerUrl}
                                alt={item.emotion}
                                className={`w-full h-full object-contain ${wiggleCls}`}
                              />
                            ) : (
                              <Sticker className="w-8 h-8 text-gray-500" />
                            )}
                          </div>
                          <div className="w-full flex gap-1.5">
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                setPickerTargetId(item.id);
                                setPickerEmotionFilter(item.emotion);
                                setUploadEmotion(item.emotion);
                              }}
                              className="flex-1 bg-indigo-500/20 hover:bg-indigo-500/35 border border-indigo-400/40 text-indigo-200 text-[11px] font-bold py-1.5 px-2 rounded-lg transition"
                            >
                              Đổi Sticker
                            </button>
                            <select
                              value={item.anchorCorner}
                              onClick={(e) => e.stopPropagation()}
                              onChange={(e) => updateItem(item.id, { anchorCorner: e.target.value as AnchorCorner })}
                              className="bg-studio-surface border border-studio-border rounded-lg px-1.5 py-1 text-[10px] text-gray-300"
                              title="Vị trí góc Sticker"
                            >
                              <option value="bottom_right">Dưới Phải</option>
                              <option value="top_right">Trên Phải</option>
                              <option value="bottom_left">Dưới Trái</option>
                            </select>
                          </div>
                        </div>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Right: 9:16 Live Preview & Rendered MP4 Output */}
          <div className="lg:col-span-5 lg:sticky lg:top-20 space-y-4">
            <div className="bg-studio-surface border border-studio-border rounded-2xl p-4 sm:p-5 shadow-xl space-y-4">
              <div className="flex items-center justify-between">
                <h3 className="text-sm font-bold text-white flex items-center gap-2">
                  <Film className="w-4 h-4 text-fuchsia-400" />
                  Xem trước khung hình dọc 9:16
                </h3>
                {job?.status === 'done' && (
                  <span className="inline-flex items-center gap-1 text-[11px] font-bold text-emerald-300 bg-emerald-500/15 border border-emerald-500/35 px-2.5 py-0.5 rounded-full">
                    <CheckCircle2 className="w-3.5 h-3.5" />
                    {job.durationSec}s • 1080×1920
                  </span>
                )}
              </div>

              {/* Job Progress Banner */}
              {isRenderingNow && job && (
                <div className="bg-indigo-500/10 border border-indigo-500/35 rounded-xl p-3.5 space-y-2">
                  <div className="flex items-center justify-between text-xs font-semibold text-indigo-200">
                    <span className="flex items-center gap-2">
                      <Loader2 className="w-4 h-4 animate-spin text-indigo-400" />
                      {job.message || 'Đang dựng video...'}
                    </span>
                    <span>{job.progress}%</span>
                  </div>
                  <div className="w-full h-2 bg-studio-bg rounded-full overflow-hidden">
                    <div
                      className="h-full bg-gradient-to-r from-indigo-500 via-purple-500 to-fuchsia-500 transition-all duration-300"
                      style={{ width: `${job.progress}%` }}
                    />
                  </div>
                </div>
              )}

              {/* 9:16 Frame Player or Live CSS Card Preview */}
              <div className="mx-auto w-full max-w-[360px] aspect-[9/16] rounded-2xl overflow-hidden border border-studio-border bg-studio-bg relative shadow-2xl flex items-center justify-center">
                {job?.status === 'done' && job.videoUrl ? (
                  <video
                    key={job.videoUrl}
                    src={job.videoUrl}
                    controls
                    autoPlay
                    loop
                    playsInline
                    className="w-full h-full object-cover"
                  />
                ) : (
                  <div
                    className={`w-full h-full p-5 flex flex-col justify-between relative ${
                      settings.theme === 'dark'
                        ? 'bg-gradient-to-br from-slate-900 via-indigo-950 to-purple-950'
                        : 'bg-gradient-to-br from-slate-200 via-indigo-100 to-purple-100'
                    }`}
                  >
                    {/* Safe Zone subtle indicator */}
                    <div className="text-[10px] text-center opacity-60 font-medium pt-4">
                      Vùng an toàn Shorts/TikTok (1080×1920)
                    </div>

                    {activePreviewItem ? (
                      <div className="relative my-auto pr-4">
                        {activePreviewItem.role !== 'op' && post && (
                          <div
                            className={`mb-2 rounded-xl px-3 py-2 text-[10px] border backdrop-blur-sm ${
                              settings.theme === 'dark'
                                ? 'bg-slate-900/80 border-amber-400/30 text-gray-300'
                                : 'bg-white/85 border-slate-300 text-gray-700'
                            }`}
                          >
                            <span className="font-bold text-amber-400 block">Chủ thớt • @{post.op.username}</span>
                            <p className="truncate">{post.op.displayText}</p>
                          </div>
                        )}

                        <div
                          className={`rounded-2xl p-4 shadow-xl border ${
                            settings.theme === 'dark'
                              ? 'bg-zinc-900/95 border-zinc-700 text-zinc-100'
                              : 'bg-white border-slate-200 text-slate-900'
                          }`}
                        >
                          <div className="flex items-center gap-2.5 mb-2">
                            <div className="w-8 h-8 rounded-full bg-gradient-to-br from-indigo-500 to-pink-500 text-white text-xs font-extrabold flex items-center justify-center shrink-0">
                              {(activePreviewItem.displayName || activePreviewItem.username).charAt(0).toUpperCase()}
                            </div>
                            <div className="min-w-0">
                              <p className="text-xs font-bold truncate">{activePreviewItem.displayName}</p>
                              <p className="text-[10px] opacity-60 truncate">
                                @{activePreviewItem.username} • {activePreviewItem.timeAgo}
                              </p>
                            </div>
                          </div>
                          <p className="text-xs leading-relaxed font-medium">
                            {activePreviewItem.displayText}
                          </p>
                          <div className="flex items-center gap-4 mt-3 text-[10px] opacity-65">
                            <span>♥ {activePreviewItem.likeCount}</span>
                            <span>💬 {activePreviewItem.replyCount}</span>
                          </div>
                        </div>

                        {settings.showSticker && activePreviewItem.stickerUrl && (
                          <img
                            src={activePreviewItem.stickerUrl}
                            alt="sticker preview"
                            className={`w-20 h-20 object-contain absolute -bottom-7 right-2 drop-shadow-xl ${
                              WIGGLE_CLASS_MAP[activePreviewItem.wiggleStyle]
                            }`}
                          />
                        )}
                      </div>
                    ) : (
                      <div className="text-center space-y-2 opacity-60 my-auto">
                        <Sticker className="w-12 h-12 mx-auto" />
                        <p className="text-xs font-medium px-6">
                          Xem trước khung hình 9:16 và tải MP4 hoàn chỉnh tại đây
                        </p>
                      </div>
                    )}

                    {settings.showSubtitles && (
                      <div className="pb-6 flex justify-center">
                        <div className="bg-black/80 text-white text-xs font-extrabold px-3 py-1.5 rounded-xl border border-white/15">
                          Phụ đề <span className="text-yellow-300">Karaoke</span> đồng bộ
                        </div>
                      </div>
                    )}
                  </div>
                )}
              </div>

              {job?.status === 'done' && job.videoUrl && (
                <div className="flex gap-2.5 pt-1">
                  <a
                    href={job.videoUrl}
                    download={`threads_short_${job.jobId}.mp4`}
                    className="flex-1 inline-flex items-center justify-center gap-2 bg-emerald-500 hover:bg-emerald-400 text-slate-950 text-sm font-extrabold py-2.5 px-4 rounded-xl shadow-lg transition"
                  >
                    <Download className="w-4 h-4" />
                    Tải Video MP4 (1080×1920)
                  </a>
                </div>
              )}
            </div>
          </div>
        </section>
      </main>

      {/* Sticker Picker & Upload Modal */}
      {pickerTargetId && (
        <div
          className="fixed inset-0 z-50 bg-black/75 backdrop-blur-sm flex items-center justify-center p-4"
          onClick={() => setPickerTargetId(null)}
        >
          <div
            className="bg-studio-surface border border-studio-border rounded-2xl max-w-2xl w-full max-h-[85vh] flex flex-col overflow-hidden shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="px-5 py-4 border-b border-studio-border flex items-center justify-between">
              <div>
                <h3 className="text-base font-bold text-white flex items-center gap-2">
                  <Sticker className="w-5 h-5 text-fuchsia-400" />
                  Kho Sticker Lắc Lắc Viền Trắng
                </h3>
                <p className="text-xs text-gray-400">Chọn sticker có sẵn hoặc tải lên PNG/WebP/GIF mới</p>
              </div>
              <button
                type="button"
                onClick={() => setPickerTargetId(null)}
                className="p-1.5 rounded-lg hover:bg-studio-card text-gray-400 hover:text-white"
              >
                <X className="w-5 h-5" />
              </button>
            </div>

            {/* Emotion Filter Tabs */}
            <div className="px-5 py-3 border-b border-studio-border flex flex-wrap gap-1.5">
              <button
                type="button"
                onClick={() => setPickerEmotionFilter('all')}
                className={`text-xs px-3 py-1 rounded-full font-semibold ${
                  pickerEmotionFilter === 'all'
                    ? 'bg-indigo-500 text-white'
                    : 'bg-studio-card text-gray-300 hover:text-white'
                }`}
              >
                Tất cả
              </button>
              {(Object.keys(EMOTION_LABELS) as EmotionType[]).map((emo) => (
                <button
                  key={emo}
                  type="button"
                  onClick={() => {
                    setPickerEmotionFilter(emo);
                    setUploadEmotion(emo);
                  }}
                  className={`text-xs px-3 py-1 rounded-full font-semibold ${
                    pickerEmotionFilter === emo
                      ? 'bg-indigo-500 text-white'
                      : 'bg-studio-card text-gray-300 hover:text-white'
                  }`}
                >
                  {EMOTION_LABELS[emo].label}
                </button>
              ))}
            </div>

            {/* Stickers Grid */}
            <div className="p-5 overflow-y-auto grid grid-cols-3 sm:grid-cols-4 gap-3 flex-1">
              {pickerStickers.map((st) => (
                <button
                  key={st.id}
                  type="button"
                  onClick={() => {
                    updateItem(pickerTargetId, {
                      stickerId: st.id,
                      stickerUrl: st.url,
                      emotion: st.emotion,
                    });
                    setPickerTargetId(null);
                  }}
                  className="bg-studio-bg hover:bg-studio-card border border-studio-border hover:border-fuchsia-400 rounded-xl p-3 flex flex-col items-center gap-1.5 transition group"
                >
                  <img
                    src={st.url}
                    alt={st.filename}
                    className="w-20 h-20 object-contain group-hover:animate-sticker-pendulum"
                  />
                  <span className="text-[10px] text-gray-400 truncate w-full text-center">
                    {EMOTION_LABELS[st.emotion]?.label || st.emotion}
                  </span>
                </button>
              ))}
            </div>

            {/* Upload Custom Sticker Bar */}
            <div className="px-5 py-4 bg-studio-bg/90 border-t border-studio-border flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-2">
                <select
                  value={uploadEmotion}
                  onChange={(e) => setUploadEmotion(e.target.value as EmotionType)}
                  className="bg-studio-card border border-studio-border rounded-lg px-2.5 py-1.5 text-xs text-white"
                >
                  {(Object.keys(EMOTION_LABELS) as EmotionType[]).map((emo) => (
                    <option key={emo} value={emo}>
                      Cảm xúc: {EMOTION_LABELS[emo].label}
                    </option>
                  ))}
                </select>
                <label className="inline-flex items-center gap-1.5 text-xs text-gray-300 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={uploadOutline}
                    onChange={(e) => setUploadOutline(e.target.checked)}
                    className="accent-fuchsia-500"
                  />
                  Tự tạo viền trắng 8px
                </label>
              </div>

              <input
                ref={fileInputRef}
                type="file"
                accept=".png,.webp,.gif,image/png,image/webp,image/gif"
                onChange={handleUploadSticker}
                className="hidden"
              />
              <button
                type="button"
                onClick={() => fileInputRef.current?.click()}
                disabled={isUploadingSticker}
                className="inline-flex items-center gap-2 bg-fuchsia-500 hover:bg-fuchsia-400 text-slate-950 text-xs font-extrabold px-4 py-2 rounded-xl transition disabled:opacity-50"
              >
                {isUploadingSticker ? <Loader2 className="w-4 h-4 animate-spin" /> : <Plus className="w-4 h-4" />}
                <Upload className="w-3.5 h-3.5" />
                + Thêm Sticker của bạn
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
